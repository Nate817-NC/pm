# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Requirements, color scheme, and coding standards:

@AGENTS.md

Read `backend/AGENTS.md`, `frontend/AGENTS.md`, or `scripts/AGENTS.md` before working in that directory. `docs/PLAN.md` tracks progress and design decisions; `docs/DATABASE.md` is the approved schema, ordering, and API contract.

## Commands

App (run from the repository root; needs Docker and `.env`; serves http://localhost:8000):

- Start (rebuilds the image): `.\scripts\start.ps1`, `scripts\start.bat`, or `./scripts/start.sh`
- Stop: `.\scripts\stop.ps1`, `scripts\stop.bat`, or `./scripts/stop.sh`

Backend (run from the repository root):

- All tests: `uv run pytest`
- Single test: `uv run pytest backend/test_app.py -k test_health_endpoint`
- Dev server: `uv run uvicorn backend.app:app --reload --port 8000`

Frontend (run from `frontend/`):

- Install: `npm ci`
- Build static export to `out/`: `npm run build`
- Lint: `npm run lint`
- Unit tests: `npm run test:unit`
- Single unit test: `npx vitest run src/lib/kanban.test.ts -t "test name"`
- E2E against the running container (PowerShell): `$env:PM_BASE_URL = "http://localhost:8000"; npm run test:e2e`
- Single E2E test: append `-- -g "test name"`

### Gotchas

- `next dev` has no API proxy, so the app cannot sign in on port 3000. Playwright defaults to that port; always set `PM_BASE_URL`.
- The signed-in E2E tests delete all cards on the target board, then recreate them afterward with new IDs. An interrupted run can lose board data.
- `backend/static/index.html` is a scaffold placeholder that the Docker build overwrites with the Next.js export. Outside Docker, `uv run uvicorn` serves the placeholder and `test_root_serves_static_page` fails because it expects the real export.
- `uv.lock` is checked in and the image installs with `uv sync --frozen`. After changing `pyproject.toml`, run `uv lock` and commit the lockfile.
- Without `SESSION_SECRET` in `.env`, the server generates a random session key at startup, so a restart signs everyone out.

## Architecture

One container: the Dockerfile builds the Next.js static export and copies it into `backend/static`, and FastAPI serves it at `/` alongside `/api/*`. The static mount is registered last in `create_app()`, so new API routes must go above it.

### Backend

- All routes are closures inside `create_app(database_path)` in `backend/app.py`; tests pass a temporary path. The database is initialized in the lifespan handler, so tests must use `TestClient` as a context manager for database routes.
- Each authenticated route calls `require_user(request)` explicitly (it is not a dependency), then scopes through `get_user_board`, `get_owned_column`, and `get_owned_card`.
- Mutations run in `with connection:` plus `BEGIN IMMEDIATE`; raising `HTTPException` inside the block rolls back.
- Card positions are contiguous from 0 and `UNIQUE (column_id, position)`. Moves first shift affected rows by an offset to avoid collisions, then renumber.
- Card mutations live in shared helpers (`insert_card`, `update_card`, `remove_card`, `relocate_card`) used by both the HTTP routes and `apply_ai_update`. Each verifies board ownership; callers provide the transaction.
- Schema changes are forward-only migrations in `initialize_database`: bump `SCHEMA_VERSION`, which is stored in `PRAGMA user_version`, and update the docs in `docs/`.

### AI chat

`POST /api/ai/chat` sends a system prompt, the full board JSON, the last 30 stored messages, and the new message to OpenRouter, using the JSON schema of `StructuredAIResponse` as a strict response format (every property required, no defaults; edit fields are nullable). The board JSON is part of the system message. The reply is validated, then all updates and both chat messages are written in one transaction; any failure changes nothing, and an update with an unknown ID or bad position returns 502. The response includes the refreshed board and full history.

### Frontend

- `AuthGate` checks the session and renders `KanbanBoard`, which owns board state and renders `AIChatSidebar`.
- The backend is authoritative; there are no optimistic updates. Every mutation goes through `enqueueMutation` in `KanbanBoard.tsx`, which serializes writes and refetches the board afterward. `handleAIChat` uses the same queue but takes the board from the chat response.
- `lib/boardApi.ts` is the board and chat API boundary. `parseBoardResponse` strictly checks the five column keys in order and contiguous card positions, and flattens the nested response into `{ columns, cards }`. Changes to the board response shape must be made there too.
- The five column keys are repeated in `boardApi.ts`, `database.py` (constant and SQL CHECK), and `app.py`. Columns have a UUID `id` and a stable `key`; test IDs use the key (`column-backlog`).
- `lib/kanbanStorage.ts` is only a one-time import of boards from the earlier localStorage version.
