"""Auth persistence and business logic."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.db.models import User


class EmailAlreadyRegistered(Exception):
    """Raised when the normalized email is already registered."""


async def register_user(session: AsyncSession, email: str, password: str) -> User:
    """Create a lecturer account using normalized lowercase email."""
    normalized_email = email.strip().lower()
    existing = await session.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise EmailAlreadyRegistered
    user = User(email=normalized_email, password_hash=hash_password(password))
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        existing = await session.scalar(
            select(User).where(User.email == normalized_email)
        )
        if existing is not None:
            raise EmailAlreadyRegistered from exc
        raise
    await session.refresh(user)
    return user


async def authenticate_user(
    session: AsyncSession, email: str, password: str
) -> User | None:
    """Return the matching user only when the password is correct."""
    normalized_email = email.strip().lower()
    user = await session.scalar(select(User).where(User.email == normalized_email))
    if user is None or not verify_password(password, user.password_hash):
        return None
    return user


async def get_user(session: AsyncSession, user_id: str) -> User | None:
    """Load a lecturer account by identifier."""
    return await session.get(User, user_id)
