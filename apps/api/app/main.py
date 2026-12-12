"""FastAPI application entry point."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.logging import configure_logging, request_id_var
from app.core.rate_limit import close_redis
from app.modules.auth.routes import router as auth_router
from app.modules.classrooms.routes import router as classroom_router
from app.modules.realtime.gateway import realtime_websocket
from app.modules.realtime.mock_source import mock_source
from app.modules.realtime.routes import router as realtime_router

configure_logging()
logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Release shared resources during graceful application shutdown."""
    yield
    await mock_source.stop_all()
    await close_redis()


app = FastAPI(title="ClassBridge AI API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.web_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Request-ID", "X-Participant-Token"],
)


@app.middleware("http")
async def request_context(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Attach a correlation ID to logs and response headers for each request."""
    request_id = request.headers.get("x-request-id", str(uuid4()))
    if not request_id or len(request_id) > 128:
        request_id = str(uuid4())
    token = request_id_var.set(request_id)
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "HTTP request completed",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
            },
        )
        return response
    except Exception:
        logger.exception(
            "HTTP request failed",
            extra={"method": request.method, "path": request.url.path},
        )
        return JSONResponse(
            status_code=500,
            content={
                "detail": {
                    "code": "internal_error",
                    "message": "An unexpected error occurred.",
                }
            },
            headers={"X-Request-ID": request_id},
        )
    finally:
        request_id_var.reset(token)


@app.get("/healthz", tags=["health"])
async def healthz() -> dict[str, str]:
    """Liveness endpoint used by Compose and CI."""
    return {"status": "ok"}


app.include_router(auth_router, prefix="/api/v1")
app.include_router(classroom_router, prefix="/api/v1")
app.include_router(realtime_router, prefix="/api/v1")
app.add_api_websocket_route("/api/v1/realtime/ws", realtime_websocket)
