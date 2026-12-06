# Project Management MVP Plan

## Project-wide standards

- Implement the smallest complete solution for each part before moving to the next part.
- Keep the MVP limited to one board, five fixed columns, one supported sign-in, and the two-way Kanban and AI workflows defined below.
- Do not add authentication providers, multi-board behavior, separate frontend hosting, or extra database features unless the plan is amended.
- Preserve the existing visual system: navy `#032147`, blue `#209dd7`, purple `#753991`, yellow `#ecad0a`, and gray `#888888`.
- Use Next.js for the frontend, FastAPI for the backend, uv for Python dependencies, SQLite for persistence, and Docker for local execution.
- Use the existing npm scripts, pytest or the project's selected Python test runner, and Playwright for browser integration tests.
- For every part, add focused tests for meaningful behavior, likely failure cases, and important edge cases, with robust integration coverage of externally visible workflows.
- Treat 80% unit test coverage as a useful target when it is sensible, not a gate. Do not add low-value tests just to reach a percentage; lower coverage is acceptable when the remaining code is low risk.
- Stop and obtain approval at the plan gate in Part 1 and the database sign-off gate in Part 5.

## Part 1: Plan

### Checklist

- [x] Enrich this plan with implementation steps, test steps, and success criteria for every part.
- [x] Create [frontend/AGENTS.md](../frontend/AGENTS.md) describing the existing frontend structure and conventions.
- [x] Confirm backend and scripts guidance will be expanded when implementation reaches each respective area.
- [x] Resolve open design questions and obtain user approval for this plan before Part 2.

### Tests

- [x] Review all checklist items and links for completeness.
- [x] Confirm each subsequent part identifies both unit and integration tests.
- [x] Define a targeted testing approach that prioritizes valuable coverage over a numeric threshold.

### Success criteria

- This document contains actionable, ordered work for Parts 1 through 10.
- Frontend guidance exists and accurately describes the current Next.js application.
- The user explicitly approves the plan before implementation begins.

## Part 2: Scaffolding

### Checklist

- [x] Create Docker infrastructure for a single local container.
- [x] Configure the Python backend as a FastAPI application using uv.
- [x] Add a health/API example endpoint that verifies backend availability.
- [x] Serve a small example static page at `/`.
- [x] Add a browser-visible API call so the page demonstrates frontend-to-backend connectivity.
- [x] Add cross-platform start and stop scripts for Mac, Windows, and Linux in `scripts/`.
- [x] Document required environment setup and local container commands.

### Unit tests

- [x] Test application startup and route registration.
- [x] Test the example API response and relevant validation/error paths.
- [x] Test configuration loading needed by the container.
- [x] Add focused tests for routes and application behavior; assess coverage without adding tests solely to reach a threshold.

### Integration tests

- [x] Build the Docker image successfully.
- [x] Start the container and verify `/` returns HTTP 200.
- [x] Verify the example static page can call the API successfully.
- [x] Stop the container and verify its process/container is removed or stopped.
- [x] Repeat start/stop smoke coverage on each available target platform.

### Success criteria

- [x] `GET /` serves a static hello-world experience.
- [x] `GET` or `POST` to the example API returns a known, testable result.
- [x] The container starts and Docker Compose stops it successfully.
- [x] Tests cover the important added backend behavior; coverage is reported as a diagnostic, not a gate.

## Part 3: Add in Frontend

### Checklist

- [x] Configure Next.js to build a static export suitable for FastAPI to serve.
- [x] Remove assumptions that require a separate Next.js runtime.
- [x] Integrate the existing demo board at `/`.
- [x] Preserve five fixed columns and rename, create, edit, delete, and drag behavior.
- [x] Make the board responsive and preserve the specified color scheme.
- [x] Add or update loading and empty-column states only where needed for the demo.

### Unit tests

- [x] Verify the board renders five named fixed columns.
- [x] Verify card rendering and card lookup data structures.
- [x] Verify column renaming behavior.
- [x] Verify card creation, editing, deletion, and ID generation.
- [x] Verify card reordering within a column.
- [x] Verify card movement between columns, including movement to an empty column.
- [x] Verify invalid drag targets and unknown card or column IDs return the board unchanged.
- [x] Add focused tests for frontend board behavior and report coverage without treating a percentage as a gate.

### Integration tests

- [x] Build the static Next.js export successfully.
- [x] Verify `/` loads the complete board from the FastAPI container.
- [x] Rename a column and verify the rendered title.
- [x] Add, edit, delete, and move cards through the real browser UI.
- [x] Verify the board remains usable at desktop and representative mobile viewport sizes.
- [x] Verify the static export navigation and asset paths do not require `/frontend`.

### Success criteria

- [x] The Docker-served root route displays the complete demo Kanban board.
- [x] No Next.js development server is required in normal local operation.
- [x] Existing board interactions work in static-export mode.
- [x] Tests cover key changed frontend behavior; coverage is reported as a diagnostic, not a gate.

## Part 4: Add in Fake User Sign-In

### Checklist

- [x] Add a sign-in view for the first visit to `/`.
- [x] Accept only the fixed MVP credentials `user` and `password`.
- [x] Show clear feedback for invalid credentials.
- [x] Keep the signed-in state in a signed HTTP-only cookie for 14 days.
- [x] Provide a logout action that returns the user to sign-in.
- [x] Prevent unauthenticated access to Kanban controls.
- [x] Keep the implementation structured so real database-backed users can replace it later.

### Unit tests

- [x] Test valid credential acceptance.
- [x] Test invalid username and invalid password cases.
- [x] Test missing/empty fields.
- [x] Test sign-in state transitions and logout.
- [x] Test rendering guards that hide Kanban controls while signed out.
- [x] Add focused tests for credential validation, session transitions, and signed-out rendering; report coverage without padding tests.

### Integration tests

- [x] Visit `/` while signed out and verify sign-in is shown instead of the board.
- [x] Submit invalid credentials and verify a visible error.
- [x] Submit `user` / `password` and verify the board appears.
- [x] Reload within the configured session scope and verify the signed-in state behavior is consistent.
- [x] Log out and verify the board is hidden and sign-in is restored.
- [x] Verify direct protected API calls fail or are denied for an unauthenticated request.

### Success criteria

- [x] The only accepted MVP credentials are `user` / `password`.
- [x] Signed-out users cannot view or modify the board.
- [x] Logout reliably returns to the sign-in screen.
- [x] Tests cover the important authentication paths; coverage is used as a diagnostic rather than a release threshold.

## Part 5: Database Modeling

### Checklist

- [x] Design a normalized SQLite schema that supports multiple future users while enforcing one board per user for MVP.
- [x] Model users, boards, fixed board columns, and cards.
- [x] Include stable IDs and foreign-key relationships.
- [x] Define card position or ordering so drag operations are deterministic.
- [x] Define timestamps and delete behavior consistently.
- [x] Save the proposed schema as JSON in `docs/`, as requested.
- [x] Document migration, initialization, concurrency, persistence, and future multi-user assumptions.
- [x] Ask the user to review and sign off on the database approach before backend implementation.

### Tests

- [x] Validate the JSON schema document and execute its DDL against SQLite.
- [x] Verify the modeled relationships represent one user, one MVP board, five fixed columns, and multiple ordered cards.
- [x] Verify the documented operations cover create, rename, move, edit, and delete.
- [x] Review the document for destructive or ambiguous migration behavior.

### Success criteria

- [x] A concrete JSON database schema exists in `docs/`.
- [x] The approach is documented with clear table relationships and MVP limits.
- [x] The schema supports the intended API operations without speculative features.
- [x] The user explicitly approves the schema before Part 6.

### Approved design decisions

- The schema and its migration, ordering, transaction, and ownership rules are documented in [DATABASE.md](./DATABASE.md) and [database-schema.json](./database-schema.json).
- The MVP login remains hardcoded; the database stores a user identity but not the hardcoded password.
- Store SQLite data in the named Docker volume, version the schema with `PRAGMA user_version`, and use forward-only migrations without resetting user data.

## Part 6: Backend

### Checklist

- [x] Implement SQLite database initialization and create the database when it is absent.
- [x] Create application startup database migrations/initialization based on the approved schema.
- [x] Seed one default board and fixed column set for the MVP user.
- [x] Add API routes to read the signed-in user's board.
- [x] Add API routes to rename columns.
- [x] Add API routes to create, edit, delete, move, and reorder cards.
- [x] Apply user ownership checks to every board mutation.
- [x] Return consistent JSON errors for validation, not-found, and unauthorized states.

### Implementation decisions

- Open one SQLite connection per request, enforce foreign keys, and use a five-second busy timeout. Connections are not shared across requests.
- Disable SQLite's same-thread restriction because FastAPI may set up and finalize a synchronous yielded dependency on different worker threads.
- Keep each board mutation transactional and preserve contiguous card positions when creating, moving, reordering, or deleting cards.

### Unit tests

- [x] Test database creation and schema initialization on an empty database.
- [x] Test default user and board seeding.
- [x] Test every route's valid request and response shape.
- [x] Test invalid IDs, missing fields, duplicate/invalid operations, and unauthorized access.
- [x] Test card movement between and within columns.
- [x] Test column rename constraints and fixed-column count.
- [x] Add focused tests for route behavior, database initialization, and ownership checks; report coverage without padding tests.

### Integration tests

- [x] Start FastAPI against a temporary SQLite database.
- [x] Execute the complete read/create/edit/move/delete workflow through HTTP.
- [x] Restart the application and verify persisted board state remains.
- [x] Verify another future/user identity cannot read or mutate the MVP user's board.
- [x] Verify foreign-key constraints and transaction rollback for invalid operations.

### Success criteria

- [x] A new SQLite database is created and initialized automatically.
- [x] All board operations are exposed through tested API routes.
- [x] Persistence survives application restarts.
- [x] Backend tests cover important routes and data-access behavior; review coverage as a diagnostic, not a release threshold.

## Part 7: Frontend + Backend

### Checklist

- [x] Replace interim browser-local board storage with board API reads and writes.
- [x] Load the user's board after successful sign-in.
- [x] Add mutation calls for rename, add, edit, delete, and move operations.
- [x] Add a clear request pending state where needed without blocking the whole board.
- [x] Implement a simple, consistent error state and retry behavior.
- [x] Refresh or reconcile local state after successful mutations.
- [x] Remove browser local storage as the source of truth once backend persistence is active; retain a one-time migration for existing local boards.
- [x] Ensure drag operations call the backend and correctly handle failures.

### Implementation decisions

- The backend is authoritative. The frontend does not optimistically replace board state; after a successful mutation it reloads the board, and after a failed mutation it attempts reconciliation while showing an error.
- Serialize mutations within each browser instance so later operations use the most recently fetched board. Show pending status without blocking the board.
- (Removed 2026-12-04 with the code review cleanup.) Read browser storage only to migrate a legacy board. Import it transactionally only when the backend board has no cards; if the backend already has cards, keep it authoritative and do not merge. Remove the legacy storage key after a successful import.

### Unit tests

- [x] Test API response mapping into frontend board types.
- [x] Test request payloads for every supported board mutation.
- [x] Test loading, success, error, and retry state behavior.
- [x] Test failed mutations leave state unchanged, reconcile with the backend, and allow retry.
- [x] Test that a board refresh during a queued write preserves the in-progress form and completes both changes.
- [x] Add focused tests for API requests and changed state transitions; report coverage without padding tests.

### Integration tests

- [x] Load an empty and populated board through the backend.
- [x] Create, rename, edit, move, and delete cards through the browser.
- [x] Restart the container and verify browser changes persist.
- [x] Force API/network failures and verify visible errors and no false success state.
- [x] Verify concurrent browser operations do not lose or duplicate cards.
- [x] Run against the production static export, not only the Next.js development server.

### Success criteria

- [x] The UI is a thin presentation layer over persistent backend state.
- [x] Data survives refreshes and container restarts.
- [x] Failed operations are recoverable and do not falsely claim success.
- [x] Tests cover key frontend API/state behavior; coverage is used as a diagnostic rather than a release threshold.

## Part 8: AI Connectivity

### Checklist

- [x] Add a backend OpenRouter client.
- [x] Read `OPENROUTER_API_KEY` from the container environment. Local runs use `uv run --env-file .env`.
- [x] Configure `nvidia/nemotron-3.5-super-vl:free` as the model (originally `nvidia/nemotron-3-ultra-550b-a55b:free`).
- [x] Add a minimal authenticated AI endpoint for connectivity testing. (Removed 2026-12-04; `/api/ai/chat` covers it.)
- [x] Define timeout and non-sensitive error handling.
- [x] Do not log API keys or full secret-bearing configuration.

### Unit tests

- [x] Test request construction and model configuration.
- [x] Mock the OpenRouter HTTP client and test success parsing.
- [x] Test timeout, HTTP error, malformed response, and missing-key behavior.
- [x] Verify credentials are never included in logs or API responses.
- [x] Add focused tests for request construction, response parsing, and service failures; report coverage without padding tests.

### Integration tests

- [x] Use the real configured OpenRouter API for an allowed `2+2` connectivity test.
- [x] Verify the response contains the expected answer or a clearly defined service error.
- [x] Verify the container receives the environment key correctly.
- [x] Verify timeout and unavailable-service behavior are surfaced without exposing secrets.

### Success criteria

- A real OpenRouter `2+2` request returns successfully in a configured environment.
- Missing or invalid credentials produce a clear backend error.
- Tests cover important AI connectivity behavior; coverage is used as a diagnostic rather than a release threshold.

## Part 9: Structured AI Board Operations

### Checklist

- [x] Send the signed-in user's board JSON with each AI chat request.
- [x] Include conversation history with the request.
- [x] Request Structured Outputs containing a natural-language response and optional Kanban updates.
- [x] Define and validate a strict update payload for card create, edit, move, and delete operations.
- [x] Support one or more board changes in a single AI response.
- [x] Apply AI updates transactionally and enforce the fixed column set.
- [x] Persist approved conversation history and associate it with the user.

### Unit tests

- [x] Test board JSON serialization and history context assembly.
- [x] Test valid structured responses for text-only replies.
- [x] Test successful AI create, edit, move, and delete operations, including a mixed batch.
- [x] Test mixed updates containing one or more operations.
- [x] Test malformed output, unknown card and column IDs, invalid fields, and unsupported operations comprehensively.
- [x] Test transactional rollback when any operation in a batch fails.
- [x] Add focused tests for structured responses, invalid updates, and transaction behavior; report coverage without padding tests.

### Integration tests

- [x] Send a real AI request containing board JSON and verify a valid structured response.
- [x] Exercise text-only conversation with no board changes.
- [x] Create a card and edit, move, or delete an existing card through a real AI response.
- [x] Execute a successful mixed batch and verify all operations persist atomically.
- [x] Repeat real AI requests and verify conversation history affects the response where relevant.
- [x] Simulate malformed AI output and verify the board remains unchanged.

Real-provider API requests have created, edited, moved, and deleted cards, applied three-operation batches, and used conversation history. The original model was not fully reliable: one batch placed its own reasoning text in a card's details and dropped the remaining operations. This passes schema validation.

### Success criteria

- Every AI chat request includes the board and conversation history.
- AI output is validated against a strict structured schema.
- Supported updates are applied transactionally to the authenticated user's board.
- Tests cover important backend AI behavior; coverage is used as a diagnostic rather than a release threshold.

## Part 10: AI Chat Sidebar

### Checklist

- [x] Add a beautiful responsive sidebar matching the existing design system.
- [x] Show the user's conversation history and distinguish AI and user messages.
- [x] Add text entry, send, pending, retry, and error states.
- [x] Call the structured AI backend with the current board context.
- [x] Refresh or reconcile the board automatically when the AI returns an update.
- [x] Prevent duplicate sends while a response is pending.
- [x] Preserve usability on representative mobile and desktop viewport sizes.

### Unit tests

- [x] Test message rendering and conversation state updates.
- [x] Test send validation and disabled/pending behavior.
- [x] Test API success, text-only success, board-update success, and error paths.
- [x] Test board refresh after structured updates.
- [x] Test retry without duplicating the previous user message.
- [x] Add focused tests for chat state, request outcomes, and board refresh; report coverage without padding tests.

### Integration tests

- [x] Send a chat message and receive a visible AI response.
- [x] Ask the AI to create a card and verify it appears immediately after backend confirmation.
- [x] Ask the AI to edit, move, or delete cards and verify the board updates.
- [x] Request multiple changes in one message and verify each operation.
- [x] Simulate service failure and verify the board remains unchanged and the UI reports an error.
- [x] Reload and verify persisted conversation and board state behave as designed.

Playwright chat coverage stubs the AI endpoints. Real-provider browser runs compared the UI with persisted state after each request:

- Original model (`nvidia/nemotron-3-ultra-550b-a55b:free`): create, edit, move, and history use passed. The one multi-change request failed with `404 Card not found` and rolled back; the cause was not captured and 16 later API repeats, split between two message orders, succeeded. Delete passed through the API only.
- Current model (`nvidia/nemotron-3.5-super-vl:free`), first tested in a temporary container: create, edit, move, delete, three-change batch, history use, and persistence across a container restart passed in both of two runs.

The multi-change and end-to-end items were closed with the current model, which then replaced the original.

### Success criteria

- [x] The sidebar supports complete user-to-AI conversation.
- [x] AI board updates appear automatically and match persisted backend state through a real provider workflow.
- [x] Chat and board failures are visible, recoverable, and do not corrupt board data.
- [x] Tests cover important frontend chat behavior; coverage is used as a diagnostic rather than a release threshold.

## MVP release checklist

- [x] Docker build succeeds with no missing runtime dependencies.
- [x] Start and stop scripts work on Mac, Windows, and Linux where available.
- [x] Sign-in, Kanban operations, persistence, and AI chat work end to end.
- [x] Review unit coverage and address meaningful untested risks; do not add tests solely to meet a percentage.
- [x] Robust integration tests pass against the containerized application.
- [x] SQLite data persists across container restarts.
- [x] No API key or secret is exposed in source, logs, browser responses, or test output.
- [x] Documentation and README setup instructions are concise and accurate.

Scripts were run in PowerShell, Command Prompt, Git Bash, and a Linux container; no Mac was available. Sign-in, Kanban operations, and persistence passed end to end; AI chat passed with the current model described in Part 10.
