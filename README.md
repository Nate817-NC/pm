# Project Management MVP

## Run locally

Requires Docker and a `.env` file in the project root containing `OPENROUTER_API_KEY=<key>`. Optionally add `SESSION_SECRET=<random string>` so sign-ins survive restarts.

Windows PowerShell:

```powershell
.\scripts\start.ps1
```

Windows Command Prompt:

```bat
scripts\start.bat
```

macOS or Linux:

```sh
./scripts/start.sh
```

Open `http://localhost:8000`.

Sign in with username `user` and password `password`.

Board changes are saved in SQLite and persist across sign-out, reload, and container restarts. A previously browser-saved board is imported the first time it connects to the backend.

## Stop

Use `stop.ps1`, `stop.bat`, or `stop.sh` for the corresponding platform.
