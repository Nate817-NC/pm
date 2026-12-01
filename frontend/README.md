# Kanban Studio

## Build

The app needs the backend; run it with the scripts described in the root README.

```bash
npm install
npm run build
```

## Tests

```bash
npm run test:unit
npm run test:e2e
```

Set `PM_BASE_URL=http://localhost:8000` for end-to-end tests with the container running. They temporarily replace the board's cards.
