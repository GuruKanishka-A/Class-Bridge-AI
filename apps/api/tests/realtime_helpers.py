"""Helpers for exercising real WebSocket connections on multiple API ports."""

import asyncio
import socket
from collections.abc import AsyncIterator

import uvicorn

from app.main import app

WEB_ORIGIN = "http://localhost:3000"


def _available_port() -> int:
    """Reserve an ephemeral local TCP port number."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


async def start_api_servers(count: int = 1) -> AsyncIterator[list[int]]:
    """Run independent Uvicorn API workers on distinct local ports."""
    servers: list[uvicorn.Server] = []
    tasks: list[asyncio.Task[None]] = []
    ports = [_available_port() for _ in range(count)]
    for port in ports:
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=port,
                log_level="critical",
                lifespan="off",
                ws_ping_interval=20,
                ws_ping_timeout=20,
            )
        )
        servers.append(server)
        tasks.append(asyncio.create_task(server.serve()))
    for _ in range(200):
        if all(server.started for server in servers):
            break
        if any(task.done() for task in tasks):
            raise RuntimeError("A realtime test API instance failed to start")
        await asyncio.sleep(0.05)
    else:
        raise TimeoutError("Realtime test API instances did not become ready")
    try:
        yield ports
    finally:
        for server in servers:
            server.should_exit = True
        await asyncio.gather(*tasks, return_exceptions=True)
