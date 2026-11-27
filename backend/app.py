import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

app = FastAPI(title="Project Management MVP")
STATIC_DIR = Path(__file__).parent / "static"
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_SECRET", "local-development-session-secret"),
    max_age=60 * 60 * 24 * 14,
    same_site="lax",
)


class LoginRequest(BaseModel):
    username: str
    password: str


def require_user(request: Request) -> str:
    username = request.session.get("username")
    if not isinstance(username, str):
        raise HTTPException(status_code=401, detail="Not authenticated")
    return username


@app.post("/api/auth/login")
def login(credentials: LoginRequest, request: Request) -> dict[str, str]:
    if credentials.username != "user" or credentials.password != "password":
        raise HTTPException(status_code=401, detail="Invalid username or password")
    request.session["username"] = credentials.username
    return {"username": credentials.username}


@app.get("/api/auth/me")
def current_user(request: Request) -> dict[str, str]:
    return {"username": require_user(request)}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    request.session.clear()
    response.delete_cookie("session")
    return {"status": "logged_out"}


@app.get("/api/hello")
def hello() -> dict[str, str]:
    return {"message": "Hello from the FastAPI backend"}


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
