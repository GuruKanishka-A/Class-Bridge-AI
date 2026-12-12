"""Shared integration-test setup using an isolated PostgreSQL database."""

import os

os.environ["DATABASE_URL"] = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://classbridge:local-dev-change-me@localhost:5432/classbridge_test",
)
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("JWT_SECRET", "test-only-secret-with-more-than-32-characters")

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.rate_limit import close_redis, get_redis
from app.db import models  # noqa: F401
from app.db.base import Base
from app.db.session import get_session
from app.main import app

test_engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
TestSessionFactory = async_sessionmaker(test_engine, expire_on_commit=False)


@pytest_asyncio.fixture(scope="session")
async def database_schema():
    """Create and drop only the dedicated test database schema."""
    async with test_engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
        await connection.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    await test_engine.dispose()


@pytest_asyncio.fixture
async def reset_state(database_schema):
    """Keep test data and rate-limit counters isolated per test."""
    async with TestSessionFactory() as session:
        for table in reversed(Base.metadata.sorted_tables):
            await session.execute(table.delete())
        await session.commit()
    redis = await get_redis()
    await redis.flushdb()
    yield


@pytest_asyncio.fixture
async def client(reset_state):
    """Provide an async API client with the test database session dependency."""

    async def test_session():
        async with TestSessionFactory() as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def lecturer_credentials():
    """Return a unique valid lecturer credential pair."""
    return {
        "email": "LECTURER@example.com",
        "password": "ClassBridge Password 123!",
    }


@pytest_asyncio.fixture
async def authenticated_lecturer(client, lecturer_credentials):
    """Register a lecturer and preserve the authenticated client cookie."""
    response = await client.post("/api/v1/auth/register", json=lecturer_credentials)
    assert response.status_code == 201
    return response.json()["user"]


@pytest_asyncio.fixture(scope="session", autouse=True)
async def redis_lifecycle():
    """Close the shared Redis client after the test session."""
    yield
    await close_redis()
