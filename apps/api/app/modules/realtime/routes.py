"""HTTP endpoints for one-time WebSocket tickets and session lifecycle."""

import json
import logging
import secrets
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.rate_limit import client_ip, enforce_limit, get_redis
from app.core.security import decode_lecturer_token
from app.db.models import User
from app.db.session import get_session
from app.modules.auth.routes import current_lecturer
from app.modules.auth.service import get_user
from app.modules.realtime.lifecycle import (
    ClassroomNotFoundError,
    SessionTransitionError,
    end_session,
    resolve_participant_classroom,
    start_session,
    validate_lecturer_ownership,
)
from app.modules.realtime.mock_source import mock_source
from app.modules.realtime.presence import count_participants
from app.modules.realtime.schemas import (
    EndSessionResponse,
    StartSessionResponse,
    TicketRequest,
    TicketResponse,
)
from app.modules.realtime.transport import (
    publish_ended,
    publish_participant_count,
    publish_started,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/realtime", tags=["realtime"])


async def optional_lecturer(
    request: Request, session: AsyncSession = Depends(get_session)
) -> User | None:
    """Resolve an optional lecturer cookie without rejecting student requests."""
    token = request.cookies.get("lecturer_session")
    if token is None:
        return None
    try:
        payload = decode_lecturer_token(token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized", "message": "Please log in."},
        ) from exc
    user = await get_user(session, str(payload["sub"]))
    if user is None:
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized", "message": "Please log in."},
        )
    return user


def require_web_origin(request: Request) -> None:
    """Require an exact configured origin for ticket and lifecycle browser calls."""
    if request.headers.get("origin") != get_settings().web_origin:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "invalid_origin",
                "message": "Request origin is not allowed.",
            },
        )


@router.post("/ticket", response_model=TicketResponse)
async def create_ticket(
    body: TicketRequest,
    request: Request,
    lecturer: User | None = Depends(optional_lecturer),
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> TicketResponse:
    """Issue a one-time short-lived ticket to an owned lecturer or student."""
    require_web_origin(request)
    await enforce_limit(f"ws:ticket:{client_ip(request)}", 150, 60)
    participant_id = None
    role: str
    if lecturer is not None:
        try:
            await validate_lecturer_ownership(session, body.classroom_id, lecturer.id)
        except ClassroomNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "classroom_not_found",
                    "message": "Classroom not found.",
                },
            ) from exc
        role = "lecturer"
    else:
        participant_token = request.headers.get("x-participant-token")
        if not participant_token:
            raise HTTPException(
                status_code=401,
                detail={
                    "code": "unauthorized",
                    "message": "A classroom participant token is required.",
                },
            )
        resolved = await resolve_participant_classroom(
            session, body.classroom_id, participant_token
        )
        if resolved is None:
            raise HTTPException(
                status_code=401,
                detail={
                    "code": "unauthorized",
                    "message": "Participant token is invalid.",
                },
            )
        _, participant = resolved
        participant_id = str(participant.id)
        role = "participant"
    ticket = secrets.token_urlsafe(32)
    ttl = get_settings().websocket_ticket_ttl_seconds
    value = {
        "classroom_id": str(body.classroom_id),
        "role": role,
        "participant_id": participant_id,
    }
    await redis.set(f"realtime:ticket:{ticket}", json.dumps(value), ex=ttl, nx=True)
    return TicketResponse(ticket=ticket, expires_in=ttl)


@router.post(
    "/classrooms/{classroom_id}/start",
    response_model=StartSessionResponse,
)
async def start(
    classroom_id: str,
    request: Request,
    lecturer: User = Depends(current_lecturer),
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> StartSessionResponse:
    """Start a classroom once and run the mock source on this API instance."""
    require_web_origin(request)
    try:
        classroom_uuid = UUID(classroom_id)
        live_session = await start_session(session, classroom_uuid, lecturer.id)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_classroom_id",
                "message": "Classroom ID is invalid.",
            },
        ) from exc
    except ClassroomNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "classroom_not_found", "message": "Classroom not found."},
        ) from exc
    except SessionTransitionError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "invalid_transition",
                "message": "Only a waiting classroom can be started.",
            },
        ) from exc
    await publish_started(redis, live_session.classroom_id, live_session.id)
    await publish_participant_count(
        redis,
        live_session.classroom_id,
        live_session.id,
        await count_participants(redis, live_session.classroom_id),
    )
    await mock_source.start(live_session.classroom_id, live_session.id)
    logger.info(
        "Classroom session started",
        extra={"session_id": str(live_session.id), "classroom_id": str(classroom_id)},
    )
    return StartSessionResponse(session_id=live_session.id, status="in_progress")


@router.post(
    "/classrooms/{classroom_id}/end",
    response_model=EndSessionResponse,
)
async def end(
    classroom_id: str,
    request: Request,
    lecturer: User = Depends(current_lecturer),
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> EndSessionResponse:
    """Flush a partial, stop the local mock source, then end the session."""
    require_web_origin(request)
    try:
        classroom_uuid = UUID(classroom_id)
        await validate_lecturer_ownership(session, classroom_uuid, lecturer.id)
        await mock_source.stop_anywhere(classroom_uuid, flush_partial=True)
        live_session = await end_session(session, classroom_uuid, lecturer.id)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_classroom_id",
                "message": "Classroom ID is invalid.",
            },
        ) from exc
    except ClassroomNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "classroom_not_found", "message": "Classroom not found."},
        ) from exc
    except SessionTransitionError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "invalid_transition",
                "message": "Only an active classroom can be ended.",
            },
        ) from exc
    await publish_ended(redis, classroom_uuid, live_session.id)
    logger.info(
        "Classroom session ended",
        extra={"session_id": str(live_session.id), "classroom_id": str(classroom_id)},
    )
    return EndSessionResponse(session_id=live_session.id, status="ended")
