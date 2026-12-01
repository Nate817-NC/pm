# Backend guidance

## Overview

The backend is FastAPI and runs inside the uv-based Docker image. It serves static files and JSON API routes.

The application serves the static frontend and handles MVP sign-in through signed HTTP-only session cookies. It persists one board per user in SQLite and exposes authenticated board and card routes.

## Commands

- Run locally with uv: `uv run uvicorn backend.app:app --reload --port 8000`
- Run tests with uv: `uv run pytest`
- Run coverage: `uv run pytest --cov=backend --cov-report=term-missing`
- Start container: `scripts/start.ps1`, `scripts/start.bat`, or `scripts/start.sh`
- Stop container: `scripts/stop.ps1`, `scripts/stop.bat`, or `scripts/stop.sh`

## Source layout

- `app.py` creates the FastAPI application and registers routes.
- `database.py` initializes the SQLite schema, seeds the MVP board, and opens connections.
- `require_user` in `app.py` validates the signed-in user for authenticated routes.
- `openrouter.py` is the OpenRouter client.
- `static/index.html` is a placeholder that the Docker build replaces with the frontend export.
- `test_app.py` contains backend HTTP, route, and persistence tests.

## Implementation conventions

- Use type annotations for route handlers and response data.
- Keep route modules and persistence code small and focused.
- Use SQLite only for application persistence; use temporary databases for tests.
- Use `DATABASE_PATH` to select the SQLite file; Docker Compose mounts `/data` on a named volume.
- Keep each card mutation in a transaction and scope board data to the signed-in user.
- `POST /api/board/import` is a one-time, empty-board-only import for interim browser-saved data.
- Use uv for Python dependencies and Docker runtime commands.
- Never log or return `OPENROUTER_API_KEY` or other secrets.
- Preserve `/` as the application entry route.
- Use FastAPI's TestClient for route tests.

## Testing requirements

- Add focused tests for important route behavior, validation failures, persistence, authorization, and external-service failures.
- Treat 80% coverage as a useful target when sensible, not a gate; do not pad suites with low-value tests.
- Use temporary databases and mocked external HTTP services unless a test explicitly validates real connectivity.
- Run backend tests and Docker integration smoke tests before marking a backend part complete.