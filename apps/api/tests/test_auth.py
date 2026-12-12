"""Lecturer authentication route tests."""

import pytest


@pytest.mark.asyncio
async def test_register_normalizes_email_and_sets_http_only_cookie(
    client, lecturer_credentials
):
    response = await client.post("/api/v1/auth/register", json=lecturer_credentials)

    assert response.status_code == 201
    assert response.json()["user"]["email"] == "lecturer@example.com"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "max-age=28800" in cookie
    assert response.headers["x-request-id"]


@pytest.mark.asyncio
async def test_login_and_wrong_password(client, lecturer_credentials):
    await client.post("/api/v1/auth/register", json=lecturer_credentials)
    success = await client.post(
        "/api/v1/auth/login",
        json={**lecturer_credentials, "email": "lecturer@example.com"},
    )
    wrong = await client.post(
        "/api/v1/auth/login",
        json={"email": "lecturer@example.com", "password": "incorrect password"},
    )

    assert success.status_code == 200
    assert wrong.status_code == 401
    assert wrong.json()["detail"]["code"] == "invalid_credentials"


@pytest.mark.asyncio
async def test_login_is_rate_limited_after_failed_attempts(client):
    payload = {"email": "nobody@example.com", "password": "incorrect password"}
    for _ in range(5):
        response = await client.post("/api/v1/auth/login", json=payload)
        assert response.status_code == 401

    limited = await client.post("/api/v1/auth/login", json=payload)
    assert limited.status_code == 429
    assert "retry-after" in limited.headers
