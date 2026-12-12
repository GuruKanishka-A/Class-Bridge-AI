"""Lecturer registration and session endpoints."""

import logging
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import APIKeyCookie
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.rate_limit import client_ip, enforce_limit, get_redis
from app.core.security import create_lecturer_token, decode_lecturer_token
from app.db.models import User
from app.db.session import get_session
from app.modules.auth.schemas import AuthRequest, AuthResponse, UserResponse
from app.modules.auth.service import (
    EmailAlreadyRegistered,
    authenticate_user,
    get_user,
    register_user,
)

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)
cookie_scheme = APIKeyCookie(name="lecturer_session", auto_error=False)


def check_origin(request: Request) -> None:
    """Require the configured browser origin for state-changing auth requests."""
    origin = request.headers.get("origin")
    if origin is not None and origin != get_settings().web_origin:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "invalid_origin",
                "message": "Request origin is not allowed.",
            },
        )


def set_session_cookie(response: Response, user_id: UUID) -> None:
    """Set an httpOnly lecturer cookie with the configured JWT lifetime."""
    settings = get_settings()
    response.set_cookie(
        "lecturer_session",
        create_lecturer_token(user_id),
        httponly=True,
        secure=settings.web_origin.startswith("https://"),
        samesite="lax",
        max_age=settings.jwt_expire_hours * 3600,
        path="/",
    )


async def current_lecturer(
    token: str | None = Depends(cookie_scheme),
    session: AsyncSession = Depends(get_session),
) -> User:
    """Resolve and return the currently authenticated lecturer."""
    if token is None:
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized", "message": "Please log in."},
        )
    try:
        payload = decode_lecturer_token(token)
        user_id = UUID(payload["sub"])
    except (jwt.InvalidTokenError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized", "message": "Please log in."},
        ) from exc
    user = await get_user(session, str(user_id))
    if user is None:
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized", "message": "Please log in."},
        )
    return user


@router.post("/register", response_model=AuthResponse, status_code=201)
async def register(
    body: AuthRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> AuthResponse:
    """Register a lecturer and start their authenticated session."""
    check_origin(request)
    try:
        user = await register_user(session, str(body.email), body.password)
    except EmailAlreadyRegistered as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "email_registered",
                "message": "An account with this email already exists.",
            },
        ) from exc
    set_session_cookie(response, user.id)
    logger.info("Lecturer registered")
    return AuthResponse(user=UserResponse.model_validate(user))


@router.post("/login", response_model=AuthResponse)
async def login(
    body: AuthRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> AuthResponse:
    """Authenticate a lecturer using an IP/email failure budget."""
    check_origin(request)
    email_key = str(body.email).strip().lower()
    redis_count_key = f"login:blocked:{client_ip(request)}:{email_key}"
    redis = await get_redis()
    if int(await redis.get(redis_count_key) or 0) >= 5:
        await enforce_limit(redis_count_key, 5, 900)
    user = await authenticate_user(session, email_key, body.password)
    if user is None:
        attempts = await redis.incr(redis_count_key)
        if attempts == 1:
            await redis.expire(redis_count_key, 900)
        logger.warning("Lecturer login failed")
        raise HTTPException(
            status_code=401,
            detail={
                "code": "invalid_credentials",
                "message": "Email or password is incorrect.",
            },
        )
    await redis.delete(redis_count_key)
    set_session_cookie(response, user.id)
    logger.info("Lecturer logged in")
    return AuthResponse(user=UserResponse.model_validate(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response) -> Response:
    """Clear the lecturer session cookie."""
    check_origin(request)
    response.delete_cookie("lecturer_session", path="/", httponly=True, samesite="lax")
    return response


@router.get("/me", response_model=AuthResponse)
async def me(user: User = Depends(current_lecturer)) -> AuthResponse:
    """Return the authenticated lecturer profile."""
    return AuthResponse(user=UserResponse.model_validate(user))
