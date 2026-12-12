"""Classroom management and anonymous student join endpoints."""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import client_ip, enforce_limit
from app.db.models import User
from app.db.session import get_session
from app.modules.auth.routes import current_lecturer
from app.modules.classrooms.schemas import (
    ClassroomCreate,
    ClassroomResponse,
    ClassroomStatusResponse,
    ParticipantResponse,
    StudentJoinRequest,
    StudentJoinResponse,
)
from app.modules.classrooms.service import (
    JoinCodeCollisionError,
    create_classroom,
    get_classroom_by_code,
    get_owned_classroom,
    is_join_code_valid_shape,
    join_classroom,
)

router = APIRouter(tags=["classrooms"])
logger = logging.getLogger(__name__)


@router.post("/classrooms", response_model=ClassroomResponse, status_code=201)
async def create(
    body: ClassroomCreate,
    lecturer: User = Depends(current_lecturer),
    session: AsyncSession = Depends(get_session),
) -> ClassroomResponse:
    """Create a classroom for the authenticated lecturer."""
    try:
        classroom = await create_classroom(
            session,
            lecturer.id,
            body.course,
            body.topic,
            body.duration_minutes,
        )
    except JoinCodeCollisionError as exc:
        logger.exception("Join code allocation exhausted")
        raise HTTPException(
            status_code=503,
            detail={
                "code": "join_code_unavailable",
                "message": "Could not allocate a join code. Please retry.",
            },
        ) from exc
    return ClassroomResponse.model_validate(classroom)


@router.get("/classrooms/{classroom_id}", response_model=ClassroomResponse)
async def get_by_id(
    classroom_id: UUID,
    lecturer: User = Depends(current_lecturer),
    session: AsyncSession = Depends(get_session),
) -> ClassroomResponse:
    """Return a classroom belonging to the authenticated lecturer."""
    classroom = await get_owned_classroom(session, classroom_id, lecturer.id)
    if classroom is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "classroom_not_found", "message": "Classroom not found."},
        )
    return ClassroomResponse.model_validate(classroom)


@router.get(
    "/classrooms/join/{join_code}/status", response_model=ClassroomStatusResponse
)
async def get_status(
    join_code: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> ClassroomStatusResponse:
    """Return public status, with independent polling and stricter 404 budgets."""
    ip = client_ip(request)
    await enforce_limit(f"status:all:{ip}", 30, 60)
    classroom = None
    if is_join_code_valid_shape(join_code.upper()):
        classroom = await get_classroom_by_code(session, join_code.upper())
    if classroom is None:
        await enforce_limit(f"status:404:{ip}", 5, 60)
        logger.info("Classroom status lookup missed")
        raise HTTPException(
            status_code=404,
            detail={
                "code": "classroom_not_found",
                "message": "No classroom matches that code.",
            },
        )
    return ClassroomStatusResponse(
        classroom_id=classroom.id,
        join_code=classroom.join_code,
        course=classroom.course,
        topic=classroom.topic,
        status=classroom.status,
    )


@router.post("/participants/join", response_model=StudentJoinResponse, status_code=201)
async def join(
    body: StudentJoinRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> StudentJoinResponse:
    """Join by code; count failed attempts separately from successful joins."""
    ip = client_ip(request)
    normalized_code = body.join_code.strip().upper()
    classroom = None
    if is_join_code_valid_shape(normalized_code):
        classroom = await get_classroom_by_code(session, normalized_code)
    if classroom is None:
        await enforce_limit(f"join:failed:{ip}", 10, 60)
        logger.info("Student join lookup missed", extra={"ip": ip})
        raise HTTPException(
            status_code=404,
            detail={
                "code": "invalid_join_code",
                "message": "That join code is invalid. Check it and try again.",
            },
        )
    await enforce_limit(f"join:success:{ip}", 100, 60)
    participant, token = await join_classroom(session, classroom, body.display_name)
    logger.info("Student joined classroom", extra={"classroom_id": str(classroom.id)})
    return StudentJoinResponse(
        participant=ParticipantResponse(
            id=participant.id, display_name=participant.display_name
        ),
        classroom=ClassroomStatusResponse(
            classroom_id=classroom.id,
            join_code=classroom.join_code,
            course=classroom.course,
            topic=classroom.topic,
            status=classroom.status,
        ),
        participant_token=token,
    )
