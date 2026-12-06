# Code Review

Date: 2026-12-03. Branch: `switch-ai-model` (at `c56a165`). Scope: all tracked files: backend, frontend, tests, Docker and scripts, and docs.

## Summary

The codebase is in good shape for an MVP. Ownership scoping is consistent, every mutation runs in one transaction, the AI path is atomic, and both test suites are broad. The main problems:

1. A real UI bug: the card edit form can show stale data and overwrite AI changes.
2. Duplicated logic in the backend. The move algorithm is copied almost line for line between the HTTP route and the AI path.
3. The JSON schema sent to the AI provider claims to be `strict` but does not follow strict-mode rules.
4. A public default session secret in the container.
5. Leftover scaffolding: `/api/hello`, `/api/ai/connectivity`, `OpenRouterService.ask`, and a hand-written `.env` parser.

Verification run during this review:

| Check | Result |
|---|---|
| `uv run pytest` | 55 passed, 1 failed (`test_root_serves_static_page`, the documented placeholder gotcha) |
| `npm run test:unit` | 28 passed |
| `npm run lint` | clean |
| `npx tsc --noEmit` | 150 errors, all in test files (missing Vitest global types) |
| E2E (Playwright) | not run, because it deletes all cards on the live board |

## Remediation status (2026-12-03)

All High and Medium items are fixed. Low items were fixed on 2026-12-04; see below.

| Item | Fix |
|---|---|
| H1 | Edit copies the current `card` values into the form before opening. Covered by the new `KanbanCard.test.tsx`. |
| H2 | `SESSION_SECRET` from the environment, otherwise a random `secrets.token_urlsafe(32)` per start. Documented in the README. |
| H3 | AI models are strict-compliant: `updates`, create `details`, and the nullable edit `title`/`details` are required, and there are no defaults. A new test checks every object's `required`. Confirmed with a live request to `nvidia/nemotron-3.5-super-vl:free`. |
| M1, M2 | Shared helpers `insert_card`, `update_card`, `remove_card`, `relocate_card` and `place_cards`; the routes and `apply_ai_update` (now a `match`) use them. `read_board` uses `get_board_response`. |
| M3 | A single offset shift and then the final order, with no temporary position. (Negative positions, as suggested above, would violate `CHECK (position >= 0)`.) |
| M4 | Invalid AI IDs or positions return 502 "The AI proposed an invalid board change; nothing was changed." The tests were updated. |
| M5 | The board JSON is in the system message, and history follows it. A test asserts this. |
| M6 | `vitest.d.ts` references `vitest/globals`. `tsc --noEmit` is clean. |
| M7 | `uv.lock` is committed, and the image uses `uv sync --frozen --no-dev` and `uv run --no-sync`. |
| M8 | dnd-kit `attributes` are on the Move button, and `KeyboardSensor` is registered. A new E2E test covers moving a card with the keyboard. |

Retest: backend 57 passed (only the known L8 placeholder test fails outside Docker). Frontend: 29 unit tests passed, lint and `tsc` clean. E2E: 13 of 13 passed against the rebuilt container, and the board data matched a backup taken before the run.

## Low remediation (2026-12-04)

| Item | Fix |
|---|---|
| L1 | Removed `/api/hello`, `/api/ai/connectivity`, `OpenRouterService.ask` and their tests. The secret-leak check moved to the structured error tests. |
| L2 | The `.env` fallback parser is gone; the key comes only from the environment. Local runs use `uv run --env-file .env uvicorn ...`. |
| L3 | Logout only clears the session. |
| L4 | The SQL CHECK is built from `FIXED_COLUMNS`. `boardApi.ts` exports `columnKeys`, which the unit tests use. The backend `Literal` and order check went away with L6. |
| L5 | Chat failures show only in the sidebar. The board banner appears only if the follow-up board refresh fails. |
| L6 | Removed `kanbanStorage.ts`, `POST /api/board/import`, the `Legacy*` models, and the migration code in `loadBoard`, along with their tests. |
| L7 | `frontend/test-results` and `playwright-report` are ignored and the committed file is removed. `.dockerignore` excludes `.env`, `data`, `frontend/out` and `.pytest_cache`. The duplicate dev `httpx` entry is removed and `uv.lock` is updated. The `httpx2` warning is still tracked. |
| L8 | The test asserts only a 200 HTML response, so it passes outside Docker. |
| L9 | `mkdir` runs in `initialize_database`. The conversation row is created with `INSERT ... ON CONFLICT DO NOTHING`. The AI `message` uses the 5000-character `ChatText` limit, with a test case. |

Also fixed: the E2E drag test failed intermittently, sometimes dropping the card one column too far right. Cause: dnd-kit auto-scroll briefly used the source card list's rect for the board scroll container when the drop target changed from a card to a column, and scrolled the board under the pointer. Auto-scroll is now off (`autoScroll={false}`). Retest: drag test 15 of 15, full E2E 12 of 12 twice, backend 48 passed, frontend 25 unit tests passed.

## Actions

Priority: **High** = a bug or security issue worth fixing now; **Medium** = correctness risk or significant maintenance cost; **Low** = cleanup.

### High

**H1. The card edit form can show stale values and overwrite newer data**
`frontend/src/components/KanbanCard.tsx:17-18`. `title` and `details` are set from props only on the first render. If the AI (or another tab) edits a card, clicking Edit opens the form with the old values, and Save writes them back, which silently reverts the newer change.
Action: copy the current values in when entering edit mode, for example `onClick={() => { setTitle(card.title); setDetails(card.details); setIsEditing(true); }}`. Add a unit test that rerenders with a changed `card` prop and then opens the editor.

**H2. Public default session secret**
`backend/app.py:399` falls back to `"local-development-session-secret"`, and `docker-compose.yml` does not set `SESSION_SECRET`. Anyone who knows the default can forge a session cookie. This matters less for a local-only MVP, but it is the configuration that ships.
Action: require `SESSION_SECRET` from `.env` and document it in the README next to `OPENROUTER_API_KEY`. The simpler alternative is to generate a random secret at startup with `secrets.token_urlsafe()`; sessions would then end on each restart, which is acceptable for this MVP.

**H3. The structured-output schema is marked `strict` but is not strict-compliant**
`backend/openrouter.py:117-123` sends `StructuredAIResponse.model_json_schema()` with `"strict": True`. Running the schema generator shows:
- top level: `required` is only `["message"]`, so `updates` is optional
- `EditCardUpdate`: `title` and `details` are not required and carry `default: null`

Strict mode (OpenAI-compatible providers) requires every property to be listed in `required`, and does not allow `default`. A provider that enforces this will reject the request. One that does not will silently ignore the constraint. Either way, the behavior depends on which provider OpenRouter routes the free model to.
Action: make `updates` required (no default), make the edit fields required but nullable (`str | None` with no default), and remove the `title` and `default` keys from the generated schema. Otherwise, set `strict` to `False` and rely on the Pydantic validation that already runs after the call. Pick one and test it against the real model.

### Medium

**M1. The move algorithm is duplicated**
`backend/app.py:312-382` (`apply_ai_update`) and `backend/app.py:681-747` (`move_card` route) are essentially the same 70 lines. CLAUDE.md already warns that the two must be kept in sync, which shows the duplication is a known risk.
Action: extract helpers, for example `insert_card(connection, board_id, column_id, title, details) -> str`, `update_card(...)`, `delete_card_and_compact(...)` and `move_card_to(connection, board_id, card_id, column_id, position)`. Have both the routes and `apply_ai_update` call them. `apply_ai_update` then becomes a four-branch dispatcher, and the CLAUDE.md note can be removed.

**M2. The board-read logic is duplicated**
`read_board` (`backend/app.py:456-493`) reimplements `get_board_response` (`backend/app.py:222-254`).
Action: make `read_board` return `get_board_response(connection, get_user_board(connection, username))`.

**M3. The move offset arithmetic is more complex than it needs to be**
The two-phase shift computes `highest_position + len(affected_ids) + 2` plus a separate temporary position. Positions are always non-negative, so a simpler collision-free scheme works: set `position = -1 - position` for the affected columns, move the card, then renumber `0..n-1`. Do this together with M1 so there is only one copy to change. The existing tests (`test_board_crud_and_card_ordering`, `test_mid_move_database_failure_rolls_back_ordering`, `test_ai_chat_reorders_within_column_and_rejects_invalid_positions`) cover it.

**M4. AI mistakes are reported as client errors**
When the model references an unknown card or column ID, `get_owned_card` and `get_owned_column` raise 404 inside `ai_chat`. An out-of-range position raises 422. The user did nothing wrong, so the sidebar shows "Card not found", which is confusing. The test at `backend/test_app.py:863` asserts the 404.
Action: in `ai_chat`, catch `HTTPException` around the `apply_ai_update` loop and re-raise it as 502 with a message such as "The AI proposed an invalid board change; nothing was changed." The transaction still rolls back. Update the test.

**M5. Board context placement in the prompt**
`backend/app.py:778-797` sends the board JSON as the first `user` message, before up to 30 history messages. As the conversation grows, the current board ends up far from the new request and looks like stale context.
Action: put the board JSON in the system message, or immediately before the new user message.

**M6. 150 TypeScript errors in test files**
`frontend/src/test/vitest.d.ts` references `vitest`, which does not declare the globals (`describe`, `it`, `expect`). The tests run because `globals: true` is set at runtime, but type checking fails and editors show errors.
Action: change the reference to `/// <reference types="vitest/globals" />`, then confirm that `npx tsc --noEmit` is clean.

**M7. Builds are not reproducible**
`uv.lock` is not committed, and the Dockerfile runs `uv sync --no-dev` with no lock. The CMD uses `uv run`, which can re-sync at container start.
Action: commit `uv.lock`, copy it into the image, run `uv sync --frozen --no-dev`, and use `uv run --no-sync` (or `.venv/bin/uvicorn`) in the CMD. Update the CLAUDE.md gotcha.

**M8. Drag and drop is pointer-only, and cards have conflicting accessibility roles**
`KanbanCard.tsx:59` spreads the dnd-kit `attributes` (`role="button"`, `tabIndex=0`) onto the `<article>`, which contains three real buttons. The result is a focusable "button" that does nothing on Enter or Space, wrapped around nested interactive elements. No `KeyboardSensor` is registered (`KanbanBoard.tsx:205`).
Action: spread `attributes` onto the Move button together with `listeners`, and add `useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })`.

### Low

**L1. Remove leftover scaffolding**
- `GET /api/hello` (`app.py:436`) and its test.
- `POST /api/ai/connectivity` (`app.py:444`) and `OpenRouterService.ask` (`openrouter.py:46-108`). These were the Part 8 connectivity check. `ask` duplicates the request and error handling in `ask_structured`. Remove them or merge them into one private `_post(payload)` helper. Update the `docs/DATABASE.md` route list.

**L2. Hand-written `.env` parser**
`openrouter.py:20-32` reimplements dotenv parsing for local `uvicorn` runs. Docker Compose already injects `.env`, and `.vscode/settings.json` sets `python.terminal.useEnvFile`. Action: delete the fallback and read only `os.getenv("OPENROUTER_API_KEY")`. Document `uv run --env-file .env uvicorn ...` for local runs.

**L3. Redundant cookie deletion on logout**
`app.py:433`: `request.session.clear()` already makes `SessionMiddleware` expire the cookie. Remove `response.delete_cookie("session")` and the unused `Response` parameter.

**L4. The fixed column list exists in many places**
The keys appear in `database.py` (twice), `app.py:75` and `app.py:503-509`, `boardApi.ts:4`, `kanbanStorage.ts:4`, and the E2E reset. Action: in the backend, derive both the `Literal` and the import order check from `FIXED_COLUMNS`. In the frontend, export one `columnKeys` from `boardApi.ts` and import it in `kanbanStorage.ts`.

**L5. Duplicate error display for chat failures**
A failed chat sets an error both in the sidebar (`AIChatSidebar.tsx:63`) and in the board banner (`KanbanBoard.tsx:183`). Action: keep only the sidebar error for chat failures, and use the banner only if the follow-up board refresh fails.

**L6. The legacy localStorage import is now dead weight**
`kanbanStorage.ts`, `POST /api/board/import`, the `Legacy*` models, and about 40 lines of `loadBoard` exist only for a one-time migration from the pre-backend demo. Once you know the migration has run (or if no real data was ever stored), remove them. This would remove most of the complexity in `loadBoard`.

**L7. Repo hygiene**
- `frontend/test-results/.last-run.json` is committed. Add `/test-results/` and `/playwright-report/` to `frontend/.gitignore` and remove the file from git.
- `.dockerignore` should exclude `.env`, `data/`, `frontend/out`, and `.pytest_cache`. `.env` is not currently copied into the image, but it does not need to be in the build context.
- `pyproject.toml`: `httpx` is listed in both the main and dev dependencies; drop the dev entry.
- The pytest warning recommends `httpx2` for Starlette's TestClient. Track it, but no change is needed yet.

**L8. `test_root_serves_static_page` fails outside Docker**
This is a known gotcha, but a failing test in the default `uv run pytest` hides real failures. Action: assert only that `/` returns 200 HTML, or skip the test when `backend/static/index.html` is the placeholder.

**L9. Minor backend details**
- `connect_database` runs `mkdir` on every request (`database.py:23`). Move it into `initialize_database`.
- In `ai_chat`, the conversation row lookup and creation could be one `INSERT ... ON CONFLICT(user_id) DO NOTHING` followed by a select.
- `StructuredAIResponse.message` has no `max_length`. Add one (for example 5000) to match user messages.

## What is working well

- Every query scopes through the authenticated user's board. Tests cover cross-user IDs for both the HTTP routes and the AI updates.
- Mutations run under `BEGIN IMMEDIATE` with rollback on any exception. AI updates and both chat messages commit atomically, and there is a test for a database failure partway through a move.
- The frontend has a single serialized mutation queue with the backend as the authority, and strict response parsing in `boardApi.ts`.
- The schema migrations are forward-only and versioned, and there is an explicit guard against newer schemas.
- Secrets never appear in responses or logs, and there is a test for this.

## Suggested order

1. H1, H2, M6 (small and contained).
2. H3, then confirm against the real model.
3. M1 + M2 + M3 together as one backend refactor, then M4.
4. L1, L2, L3, L7 as a cleanup commit.
5. M7, M8, and the remaining items as time allows.
