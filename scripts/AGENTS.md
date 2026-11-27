# Scripts guidance

## Overview

This directory contains local start and stop scripts for Docker Compose.

- `start.ps1` and `stop.ps1` are for Windows PowerShell.
- `start.bat` and `stop.bat` are for Windows Command Prompt.
- `start.sh` and `stop.sh` are for macOS and Linux.

## Behavior

- Start scripts change to the repository root and run `docker compose up --build -d`.
- Stop scripts change to the repository root and run `docker compose down`.
- Scripts must not contain absolute machine-specific paths.
- Stop scripts should remove the MVP container and network created by Compose.