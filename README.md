# ClassBridge AI

An accessibility and learning-support app for deaf and hard-of-hearing students. Phase 1 demonstrates live caption delivery with a scripted transcript; it does not yet capture audio or use speech recognition. ClassBridge AI supplements—not replaces—interpreters and other accommodations.

## Quick start

Requirements: Docker Compose v2.20+. From the repository root:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Compose starts PostgreSQL with pgvector and an isolated `classbridge_test` database, Redis, the API, and the web app. The API container waits for healthy data services, applies Alembic migrations as a separate one-shot service, and only then starts. Check `http://localhost:8000/healthz` and `http://localhost:3000`.

Register a lecturer at `/register`, create a classroom, then open `/join` in another browser/device and enter its code. The lecturer receives an 8-hour httpOnly JWT cookie; participant credentials are returned once and held by the browser in `sessionStorage`.

On the lecturer dashboard, choose **Start session** to replay the checked-in mock lecture. Students switch from the waiting room to live captions over WebSockets without reloading.

## Local development and tests

Backend (Python 3.12+, PostgreSQL and Redis available). From the repository root, start the data services and set local development values in the current PowerShell session:

```powershell
docker compose up -d postgres redis
$env:DATABASE_URL = "postgresql+asyncpg://classbridge:local-dev-change-me@localhost:5432/classbridge"
$env:TEST_DATABASE_URL = "postgresql+asyncpg://classbridge:local-dev-change-me@localhost:5432/classbridge_test"
$env:REDIS_URL = "redis://localhost:6379/0"
$env:JWT_SECRET = "local-development-secret-change-before-deployment-000"
$env:WEB_ORIGIN = "http://localhost:3000"
cd apps/api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m alembic upgrade head
pytest
ruff check .
black --check .
```

Frontend (Node.js 20+):

```powershell
npm ci
npm run dev --workspace @classbridge/web
npm run typecheck --workspace @classbridge/web
npm run lint --workspace @classbridge/web
npm run test:e2e --workspace @classbridge/web
```

Run the API from `apps/api` with `uvicorn app.main:app --reload`, and run the frontend in another terminal with `npm run dev --workspace @classbridge/web`. Playwright expects the web app at `http://localhost:3000`, API at `http://localhost:8000`, and the isolated test database configured by `TEST_DATABASE_URL`. Run `npm run test:e2e:install --workspace @classbridge/web` once to install its browser. The isolated test database is reset by pytest; never point `TEST_DATABASE_URL` at a database with data you need.

CI runs Python and TypeScript linting, pytest against a dedicated PostgreSQL test database and Redis service, OpenAPI type regeneration verification, Playwright, and Docker image builds.

## Decisions and known gaps

- **Lecturer auth:** an 8-hour HS256 JWT in an httpOnly, SameSite=Lax cookie (Secure outside local development). Browser HTTP requests use the same-origin Next.js `/api/v1` proxy, which forwards the cookie to the API; direct API access is also configured for the explicit web origin. This keeps bearer tokens out of JavaScript. State-changing browser routes validate the `Origin`.
- **Join codes:** six characters selected with the OS cryptographic RNG from `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`; a database unique constraint plus bounded retries handles collisions. Participant bearer tokens are random, stored only as SHA-256 hashes with an index, and held in `sessionStorage` in the client.
- **Rate limits:** Redis-backed failed join attempts are capped per IP independently of successful joins; successful joins and public status polling have separate generous caps, with a stricter 404 status budget. Login has a separate IP/email failure budget.
- **Realtime routing and authentication:** Ticket issuance and normal HTTP calls use the same-origin Next.js `/api/v1` proxy. The browser connects its WebSocket directly to `NEXT_PUBLIC_WS_BASE_URL` (local `ws://localhost:8000/...`; production `wss://<API-origin>/...`) and presents only a 30-second, single-use opaque ticket. Ticket issuance validates the configured web Origin and lecturer cookie or participant token; the WebSocket upgrade validates Origin again and consumes the ticket in Redis. Long-lived credentials are never put in the WebSocket URL. No Next.js WebSocket rewrite or Compose proxy is used.
- **Session and caption events:** a classroom has one separate persisted session row (`session_id` is not the classroom ID). Allowed states are `waiting → in_progress → ended`; a session cannot be restarted. Events are version 1: `session.started` (`session_id`, `status`), `caption.partial` (`session_id`, growing `text`, `t_start_ms`), `caption.final` (`session_id`, monotonic `seq`, timing offsets, immutable `text`), `session.ended` (`session_id`, `status`), and `participants.count` (`session_id`, distinct connected student count). Partials are rate-limited to at most 5 per second per session and are never persisted. Finals are committed before Redis publish and uniquely keyed by `(session_id, seq)`.
- **Replay and late join:** each client sends its last contiguous sequence. PostgreSQL is the source of truth and replays every missed final in order; the client deduplicates and requests replay again if it observes a sequence gap. A new connection with no prior cursor receives the latest 50 finals (configurable) before live delivery. A connection to an ended classroom receives recent history followed by `session.ended`. Ending during a partial flushes that in-progress text as a final before `session.ended`.
- **Presence and keepalive:** the browser sends an application heartbeat every 15 seconds; Uvicorn WebSocket protocol ping/pong is configured for a 20-second interval and timeout. The API expires Redis participant leases after 45 seconds without a refresh, so crashes self-heal; reconnect replaces the participant's old lease and lecturers are not included in the student count. Inbound WebSocket messages are capped at 4 KiB and 20 messages/second; tickets and connections have per-IP rate limits.
- **Mock source:** `apps/api/app/modules/realtime/mock_lecture.txt` is an original ML/biology-style lecture fixture. It emits growing word-by-word partials at a simulated 150 words per minute with sentence pauses; `MOCK_TRANSCRIPT_SPEED=1.0` is the default multiplier. The source uses the same `publish_caption_final` transport entry point as a future STT adapter. It runs only on the API instance that handled **Start session**, listens for Redis stop requests so **End session** can flush/cancel it even when routed to another API, and is cancelled on shutdown. A process crash can interrupt the mock; persisted finals remain replayable.
- **Running the load check:** start an active classroom, then run `python eval/realtime_load.py --join-code ABC234 --clients 100 --duration-seconds 30` (replace the sample code). It prints connected clients, connection errors, caption gaps, and measured duration. Record the host CPU, memory, Docker limits, and actual output when reporting results; no benchmark numbers are asserted here.
- **Two-instance check:** with Postgres and Redis running, launch two API processes on ports 8001 and 8002 using the same `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET`, and `WEB_ORIGIN`; set `NEXT_PUBLIC_WS_BASE_URL` to either instance for UI use. The backend integration test connects student WebSockets to both ports and verifies Redis fan-out.
- **Known gaps:** lecturer registration remains open; add invitations or administrative approval before public launch. Phase 1 uses a scripted source only—there is no audio capture, STT, glossary, upload, transcript export, or post-lecture AI. Redis pub/sub is at-most-once; PostgreSQL replay recovers final captions but not partials. A source-owner process crash stops mock playback; production STT will need a managed worker/lease strategy. Lighthouse and load results must be run in the target environment and reported as measured, not inferred.
- **Dependency advisory:** the production dependency audit is clean. The full npm audit reports three moderate advisories in Tailwind 3's development-only transitive selector-parsing toolchain; upgrading Tailwind to address them would be a separate major-version change.
- **Accessibility:** this is a walking skeleton, not a complete accessibility certification. The starter UI includes semantic labels, keyboard focus visibility, reduced-motion handling, and high-contrast colors; verify WCAG 2.2 AA with assistive technology and contrast testing before launch.

## Realtime tests

With the dedicated PostgreSQL test database and Redis service running, run:

```powershell
pytest apps/api/tests/test_realtime.py
npm run test:e2e --workspace @classbridge/web
```

The Python WebSocket tests cover ten-client fan-out, replay after a ten-second disconnect, and two Uvicorn instances on separate ports sharing Redis/PostgreSQL. Playwright covers session start, captions without a page reload, late joining, reconnect, keyboard caption controls, and an axe accessibility scan.

## Repository layout

```text
apps/api/                 FastAPI service, domain modules, migrations, pytest
apps/web/                 Next.js UI and Playwright journey
packages/shared-types/    OpenAPI-generated TypeScript contracts
infra/                    Docker Compose and database initialization
eval/                     Evaluation notes and future fixtures
```
