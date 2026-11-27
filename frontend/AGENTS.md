# Frontend guidance

## Overview

The frontend is a Next.js 16 application using React 19 and TypeScript. It is currently a static, client-side Kanban demo in `frontend/src/`.

The intended end state is a static export served by FastAPI. The frontend should not depend on a separate Next.js server.

## Commands

- Install dependencies: `npm install`
- Start development server: `npm run dev`
- Build: `npm run build`
- Unit/component tests: `npm run test:unit`
- Unit tests with watch mode: `npm run test:unit:watch`
- End-to-end tests: `npm run test:e2e`
- Run all tests: `npm run test:all`
- Coverage command: add coverage reporting to the Vitest invocation with the existing `@vitest/coverage-v8` package

## Source layout

- `src/app/page.tsx` is the root route and renders `KanbanBoard`.
- `src/components/AuthGate.tsx` checks the backend session and gates the board behind sign-in.
- `src/lib/boardApi.ts` validates backend board responses and sends board mutations.
- `src/lib/kanbanStorage.ts` reads the interim browser-saved board for one-time migration only.
- `src/app/layout.tsx` defines metadata and the two Next font variables.
- `src/app/globals.css` contains Tailwind imports and the shared color and surface CSS variables.
- `src/components/KanbanBoard.tsx` owns the current board state and drag-and-drop behavior.
- `src/components/KanbanColumn.tsx` renders a fixed column, column title, card list, and add-card form.
- `src/components/KanbanCard.tsx` renders sortable, editable state and card deletion controls.
- `src/components/KanbanCardPreview.tsx` renders the drag overlay.
- `src/components/NewCardForm.tsx` renders the add-card form.
- `src/lib/kanban.ts` contains board types, demo data, card IDs, and card movement logic.
- `src/components/*.test.tsx` and `src/lib/*.test.ts` contain Vitest component and logic tests.
- `tests/kanban.spec.ts` contains Playwright browser tests.

## Existing behavior

- The demo has exactly five fixed columns: Backlog, Discovery, In Progress, Review, and Done.
- Column titles are editable inputs.
- Cards can be created, deleted, reordered within a column, and moved between columns with dnd-kit.
- Card title and details are stored in `BoardData.cards`; column order and membership are stored in `Column.cardIds`.
- Board state is loaded from and saved through the backend API. Existing browser-local state is imported once only when the backend board is empty; it is not used as ongoing storage.
- The signed-in state is held in an HTTP-only backend session cookie; the browser never stores credentials or session tokens in JavaScript storage.
- The existing test setup uses jsdom for Vitest and Chromium for Playwright.

## Implementation conventions

- Keep React components small and typed.
- Use the `@/*` TypeScript alias for imports under `src`.
- Preserve strict TypeScript settings.
- Follow existing dnd-kit patterns and stable card/column IDs.
- Keep API state separate from reusable board utilities.
- Keep storage parsing validated and surface browser storage failures to the user.
- Use the existing CSS variables instead of introducing new theme values.
- Preserve desktop and mobile responsiveness.
- Use accessible names and test selectors for interactive controls.
- Do not change the fixed MVP column behavior unless the plan is amended.
- Never place secrets or API keys in frontend source or browser-visible configuration.

## Testing requirements

- Add focused unit/component tests for meaningful state transitions, validation, and failure states.
- Treat 80% coverage as a useful target when sensible, not a gate. Do not add low-value tests solely to reach a percentage.
- Playwright tests should cover complete browser workflows against the running application.
- Integration tests should include sign-in, board persistence, API failures, and AI-assisted board updates when those parts are implemented.
- Run at least `npm run test:unit`, `npm run test:e2e`, and `npm run build` before marking a frontend part complete.
