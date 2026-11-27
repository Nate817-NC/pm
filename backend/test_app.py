from fastapi.testclient import TestClient

from backend.app import app

client = TestClient(app)


def test_root_serves_static_page() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "Kanban Studio" in response.text


def test_hello_endpoint() -> None:
    response = client.get("/api/hello")

    assert response.status_code == 200
    assert response.json() == {"message": "Hello from the FastAPI backend"}


def test_health_endpoint() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_login_rejects_invalid_credentials() -> None:
    with TestClient(app) as auth_client:
        invalid_username = auth_client.post(
            "/api/auth/login",
            json={"username": "other", "password": "password"},
        )
        invalid_password = auth_client.post(
            "/api/auth/login",
            json={"username": "user", "password": "wrong"},
        )

    assert invalid_username.status_code == 401
    assert invalid_password.status_code == 401
    assert invalid_password.json() == {"detail": "Invalid username or password"}


def test_login_sets_session_and_logout_clears_it() -> None:
    with TestClient(app) as auth_client:
        login_response = auth_client.post(
            "/api/auth/login",
            json={"username": "user", "password": "password"},
        )

        assert login_response.status_code == 200
        assert login_response.json() == {"username": "user"}
        assert "httponly" in login_response.headers["set-cookie"].lower()
        assert auth_client.get("/api/auth/me").json() == {"username": "user"}

        logout_response = auth_client.post("/api/auth/logout")

        assert logout_response.status_code == 200
        assert auth_client.get("/api/auth/me").status_code == 401


def test_current_user_requires_a_valid_session() -> None:
    with TestClient(app) as auth_client:
        response = auth_client.get("/api/auth/me")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_login_requires_credentials() -> None:
    with TestClient(app) as auth_client:
        missing = auth_client.post("/api/auth/login", json={})
        empty = auth_client.post(
            "/api/auth/login",
            json={"username": "", "password": ""},
        )

    assert missing.status_code == 422
    assert empty.status_code == 401
