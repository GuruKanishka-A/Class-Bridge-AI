"""Scripted caption source that uses the same final-caption publisher as STT."""

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID, uuid4

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.rate_limit import get_redis
from app.db.session import SessionFactory
from app.modules.realtime.transport import publish_caption_final, publish_partial

logger = logging.getLogger(__name__)
MOCK_TRANSCRIPT_PATH = Path(__file__).with_name("mock_lecture.txt")
WORDS_PER_MINUTE = 150


@dataclass
class MockRun:
    """State for one running, instance-local mock transcript."""

    session_id: UUID
    task: asyncio.Task[None] | None = None
    current_text: str = ""
    current_start_ms: int = 0
    current_end_ms: int = 0
    control_task: asyncio.Task[None] | None = None
    control_ready: asyncio.Event = field(default_factory=asyncio.Event)


class MockCaptionSource:
    """Manage one cancellable scripted transcript task per classroom."""

    def __init__(
        self,
        redis: Redis | None = None,
        sessions: async_sessionmaker[AsyncSession] | None = None,
        speed: float | None = None,
    ) -> None:
        self.redis = redis
        self.sessions = sessions
        self.instance_id = str(uuid4())
        self.speed = (
            speed if speed is not None else get_settings().mock_transcript_speed
        )
        if self.speed <= 0:
            raise ValueError("Mock transcript speed must be greater than zero")
        self.runs: dict[UUID, MockRun] = {}

    async def start(self, classroom_id: UUID, session_id: UUID) -> None:
        """Start playback once in the API instance handling the start request."""
        current = self.runs.get(classroom_id)
        if current is not None:
            return
        run = MockRun(session_id=session_id)
        run.control_task = asyncio.create_task(self._listen_control(classroom_id, run))
        try:
            await asyncio.wait_for(run.control_ready.wait(), timeout=5)
        except TimeoutError:
            run.control_task.cancel()
            await asyncio.gather(run.control_task, return_exceptions=True)
            raise
        run.task = asyncio.create_task(self._play(classroom_id, session_id, run))
        self.runs[classroom_id] = run
        run.task.add_done_callback(
            lambda completed: self._forget(classroom_id, completed)
        )

    def _forget(self, classroom_id: UUID, task: asyncio.Task[None]) -> None:
        """Log a failed source task without losing its cross-instance stop listener."""
        if not task.cancelled() and task.exception() is not None:
            logger.error(
                "Mock caption source failed",
                exc_info=task.exception(),
                extra={"classroom_id": str(classroom_id)},
            )

    async def _play(self, classroom_id: UUID, session_id: UUID, run: MockRun) -> None:
        """Emit partial word growth and persisted sentence finals at speech rate."""
        redis = await self._redis_client()
        text = MOCK_TRANSCRIPT_PATH.read_text(encoding="utf-8")
        words_per_sentence = re.findall(r"[^.!?]+[.!?]?", text)
        sentence_start = time.monotonic()
        elapsed_ms = 0
        word_delay = 60 / (WORDS_PER_MINUTE * self.speed)
        for sentence in words_per_sentence:
            words = sentence.split()
            if not words:
                continue
            run.current_start_ms = elapsed_ms
            progressive: list[str] = []
            for word in words:
                await asyncio.sleep(word_delay)
                elapsed_ms = int((time.monotonic() - sentence_start) * 1000)
                progressive.append(word)
                run.current_text = " ".join(progressive)
                await publish_partial(
                    redis,
                    classroom_id,
                    session_id,
                    run.current_text,
                    run.current_start_ms,
                )
                run.current_end_ms = elapsed_ms
            async with self._session_factory()() as db:
                await publish_caption_final(
                    redis,
                    db,
                    session_id,
                    run.current_start_ms,
                    elapsed_ms,
                    run.current_text,
                )
            run.current_text = ""
            run.current_end_ms = elapsed_ms
            pause = 0.65 if sentence.rstrip().endswith((".", "?", "!")) else 0.1
            await asyncio.sleep(pause / self.speed)
            elapsed_ms = int((time.monotonic() - sentence_start) * 1000)

    async def _listen_control(self, classroom_id: UUID, run: MockRun) -> None:
        """Receive end requests from an API instance other than the source owner."""
        redis = await self._redis_client()
        async with redis.pubsub() as pubsub:
            await pubsub.subscribe(f"realtime:mock-control:{classroom_id}")
            run.control_ready.set()
            async for message in pubsub.listen():
                if message["type"] != "message":
                    continue
                payload = json.loads(message["data"])
                if payload.get("command") != "stop":
                    continue
                await self._stop_local(classroom_id, run, flush_partial=True)
                await redis.publish(
                    f"realtime:mock-ack:{payload['request_id']}",
                    self.instance_id,
                )
                return

    async def _stop_local(
        self, classroom_id: UUID, run: MockRun, flush_partial: bool
    ) -> None:
        """Stop one owned source and optionally persist its current partial."""
        task = run.task
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        control = run.control_task
        if (
            control is not None
            and control is not asyncio.current_task()
            and not control.done()
        ):
            control.cancel()
            await asyncio.gather(control, return_exceptions=True)
        if self.runs.get(classroom_id) is run:
            self.runs.pop(classroom_id, None)
        if flush_partial and run.current_text.strip():
            async with self._session_factory()() as db:
                await publish_caption_final(
                    await self._redis_client(),
                    db,
                    run.session_id,
                    run.current_start_ms,
                    run.current_end_ms,
                    run.current_text,
                )
            run.current_text = ""

    async def stop_anywhere(self, classroom_id: UUID, flush_partial: bool) -> None:
        """Stop locally or ask the source-owning API instance to flush and stop."""
        run = self.runs.get(classroom_id)
        if run is not None:
            await self._stop_local(classroom_id, run, flush_partial)
            return
        redis = await self._redis_client()
        request_id = str(uuid4())
        async with redis.pubsub() as pubsub:
            await pubsub.subscribe(f"realtime:mock-ack:{request_id}")
            await redis.publish(
                f"realtime:mock-control:{classroom_id}",
                json.dumps({"command": "stop", "request_id": request_id}),
            )
            try:
                await asyncio.wait_for(self._wait_for_ack(pubsub), timeout=2.0)
            except TimeoutError:
                logger.info(
                    "No remote mock source acknowledged stop",
                    extra={"classroom_id": str(classroom_id)},
                )

    async def _wait_for_ack(self, pubsub) -> None:
        """Wait until the source-owning instance confirms it stopped."""
        async for message in pubsub.listen():
            if message["type"] == "message":
                return

    async def stop_all(self) -> None:
        """Cancel all instance-local mock tasks during graceful shutdown."""
        runs = list(self.runs.items())
        for classroom_id, run in runs:
            await self._stop_local(classroom_id, run, flush_partial=False)
        self.runs.clear()

    async def _redis_client(self) -> Redis:
        """Return the injected or application-scoped Redis client."""
        return self.redis if self.redis is not None else await get_redis()

    def _session_factory(self) -> async_sessionmaker[AsyncSession]:
        """Return the injected or application-scoped database session factory."""
        return self.sessions if self.sessions is not None else SessionFactory


mock_source = MockCaptionSource()
