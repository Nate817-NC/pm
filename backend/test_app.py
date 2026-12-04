import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import backend.app as app_module
from backend.app import app, create_app
from backend.database import FIXED_COLUMNS, connect_database
from backend.openrouter import OpenRouterError, OpenRouterService


@pytest.fixture
def database_path(tmp_path: Path) -> Path:
    return tmp_path / "pm.sqlite3"


@pytest.fixture
def client(database_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(database_path)) as test_client:
        yield test_client


def test_root_serves_static_page() -> None:
    response = TestClient(app).get("/")

    assert response.status_code == 200
    assert "Kanban Studio" in response.text


def test_hello_endpoint(client: TestClient) -> None:
    response = client.get("/api/hello")

    assert response.status_code == 200
    assert response.json() == {"message": "Hello from the FastAPI backend"}


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_database_creation_and_mvp_seeding(database_path: Path) -> None:
    with TestClient(create_app(database_path)):
        connection = connect_database(database_path)
        try:
            assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
            user = connection.execute(
                "SELECT id, username FROM users"
            ).fetchone()
            board = connection.execute(
                "SELECT id, user_id, title FROM boards"
            ).fetchone()
            columns = connection.execute(
                """
                SELECT column_key, position, title FROM board_columns
                ORDER BY position
                """
            ).fetchall()
        finally:
            connection.close()

    assert user["username"] == "user"
    assert board["user_id"] == user["id"]
    assert board["title"] == "My Board"
    assert [(row["column_key"], row["position"], row["title"]) for row in columns] == [
        (key, position, title)
        for position, (key, title) in enumerate(FIXED_COLUMNS)
    ]


def test_database_enforces_foreign_keys(database_path: Path) -> None:
    with TestClient(create_app(database_path)):
        connection = connect_database(database_path)
        try:
            assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO boards (id, user_id) VALUES (?, ?)",
                    ("orphan-board", "missing-user"),
                )
        finally:
            connection.close()


def test_legacy_board_import_preserves_saved_data(client: TestClient) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    columns = [
        {
            "column_key": column_key,
            "title": f"Saved {title}",
            "cards": (
                [{"id": "legacy-card", "title": "Saved card", "details": "Notes"}]
                if column_key == "backlog"
                else []
            ),
        }
        for column_key, title in FIXED_COLUMNS
    ]

    imported = client.post("/api/board/import", json={"columns": columns})
    board = client.get("/api/board").json()

    assert imported.status_code == 201
    assert board["columns"][0]["title"] == "Saved Backlog"
    assert board["columns"][0]["cards"][0]["id"] == "legacy-card"
    assert board["columns"][0]["cards"][0]["details"] == "Notes"


def test_legacy_import_rejects_nonempty_board_and_duplicate_ids(
    client: TestClient,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    board = client.get("/api/board").json()
    card = client.post(
        f"/api/board/columns/{board['columns'][0]['id']}/cards",
        json={"title": "Existing card"},
    ).json()
    valid_columns = [
        {"column_key": key, "title": title, "cards": []}
        for key, title in FIXED_COLUMNS
    ]

    nonempty = client.post(
        "/api/board/import",
        json={"columns": valid_columns},
    )
    duplicate_columns = [
        {
            "column_key": key,
            "title": title,
            "cards": (
                [{"id": "duplicate", "title": "Card", "details": ""}]
                if key in ("backlog", "review")
                else []
            ),
        }
        for key, title in FIXED_COLUMNS
    ]
    duplicate = client.post(
        "/api/board/import",
        json={"columns": duplicate_columns},
    )

    assert nonempty.status_code == 409
    assert duplicate.status_code == 422
    assert client.get("/api/board").json()["columns"][0]["cards"][0]["id"] == card["id"]


def test_legacy_import_rolls_back_on_card_id_collision(
    client: TestClient, database_path: Path
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    connection = connect_database(database_path)
    try:
        connection.execute(
            "INSERT INTO users (id, username) VALUES ('other-user', 'other')"
        )
        connection.execute(
            "INSERT INTO boards (id, user_id) VALUES ('other-board', 'other-user')"
        )
        connection.execute(
            """
            INSERT INTO board_columns (id, board_id, column_key, position, title)
            VALUES ('other-column', 'other-board', 'backlog', 0, 'Backlog')
            """
        )
        connection.execute(
            """
            INSERT INTO cards (id, column_id, title, position)
            VALUES ('conflicting-id', 'other-column', 'Other card', 0)
            """
        )
        connection.commit()
    finally:
        connection.close()

    columns = [
        {
            "column_key": key,
            "title": f"Imported {title}",
            "cards": (
                [{"id": "new-legacy-id", "title": "First", "details": ""}]
                if key == "backlog"
                else (
                    [{"id": "conflicting-id", "title": "Collision", "details": ""}]
                    if key == "review"
                    else []
                )
            ),
        }
        for key, title in FIXED_COLUMNS
    ]
    response = client.post("/api/board/import", json={"columns": columns})
    board = client.get("/api/board").json()

    assert response.status_code == 409
    assert board["columns"][0]["title"] == "Backlog"
    assert board["columns"][0]["cards"] == []


def test_login_rejects_invalid_credentials(client: TestClient) -> None:
    invalid_username = client.post(
        "/api/auth/login",
        json={"username": "other", "password": "password"},
    )
    invalid_password = client.post(
        "/api/auth/login",
        json={"username": "user", "password": "wrong"},
    )

    assert invalid_username.status_code == 401
    assert invalid_password.status_code == 401
    assert invalid_password.json() == {"detail": "Invalid username or password"}


def test_login_sets_session_and_logout_clears_it(client: TestClient) -> None:
    login_response = client.post(
        "/api/auth/login",
        json={"username": "user", "password": "password"},
    )

    assert login_response.status_code == 200
    assert login_response.json() == {"username": "user"}
    assert "httponly" in login_response.headers["set-cookie"].lower()
    assert client.get("/api/auth/me").json() == {"username": "user"}

    logout_response = client.post("/api/auth/logout")

    assert logout_response.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_current_user_and_board_require_a_valid_session(client: TestClient) -> None:
    assert client.get("/api/auth/me").status_code == 401
    response = client.get("/api/board")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_login_requires_credentials_with_consistent_validation_shape(
    client: TestClient,
) -> None:
    response = client.post("/api/auth/login", json={})

    assert response.status_code == 422
    assert response.json()["detail"] == "Invalid request"
    assert response.json()["errors"]


def test_board_crud_and_card_ordering(client: TestClient) -> None:
    assert client.post(
        "/api/auth/login",
        json={"username": "user", "password": "password"},
    ).status_code == 200

    board = client.get("/api/board").json()
    assert board["title"] == "My Board"
    assert len(board["columns"]) == 5
    columns = {column["column_key"]: column for column in board["columns"]}

    invalid_rename = client.patch(
        f"/api/board/columns/{columns['discovery']['id']}",
        json={"title": "   "},
    )
    missing_card_title = client.post(
        f"/api/board/columns/{columns['backlog']['id']}/cards",
        json={"details": "Title is required"},
    )
    assert invalid_rename.status_code == 422
    assert missing_card_title.status_code == 422

    renamed = client.patch(
        f"/api/board/columns/{columns['discovery']['id']}",
        json={"title": "Explore"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Explore"

    backlog_id = columns["backlog"]["id"]
    review_id = columns["review"]["id"]
    first = client.post(
        f"/api/board/columns/{backlog_id}/cards",
        json={"title": "First", "details": "Initial details"},
    )
    second = client.post(
        f"/api/board/columns/{backlog_id}/cards",
        json={"title": "Second"},
    )
    third = client.post(
        f"/api/board/columns/{backlog_id}/cards",
        json={"title": "Third"},
    )
    assert first.status_code == second.status_code == third.status_code == 201
    assert (
        first.json()["position"],
        second.json()["position"],
        third.json()["position"],
    ) == (0, 1, 2)

    edited = client.patch(
        f"/api/board/cards/{first.json()['id']}",
        json={"title": "First updated", "details": "Updated details"},
    )
    assert edited.status_code == 200
    assert edited.json()["title"] == "First updated"
    assert edited.json()["details"] == "Updated details"

    moved = client.put(
        f"/api/board/cards/{second.json()['id']}/position",
        json={"column_id": review_id, "position": 0},
    )
    assert moved.status_code == 200
    assert moved.json()["column_id"] == review_id
    assert moved.json()["position"] == 0

    review_card = client.post(
        f"/api/board/columns/{review_id}/cards",
        json={"title": "Review card"},
    ).json()
    moved_within = client.put(
        f"/api/board/cards/{second.json()['id']}/position",
        json={"column_id": review_id, "position": 1},
    )
    assert moved_within.status_code == 200
    assert moved_within.json()["position"] == 1
    reordered = client.put(
        f"/api/board/cards/{second.json()['id']}/position",
        json={"column_id": review_id, "position": 0},
    )
    assert reordered.status_code == 200

    current_board = client.get("/api/board").json()
    columns_by_id = {column["id"]: column for column in current_board["columns"]}
    assert [card["id"] for card in columns_by_id[review_id]["cards"]] == [
        second.json()["id"],
        review_card["id"],
    ]
    assert [
        (card["id"], card["position"])
        for card in columns_by_id[backlog_id]["cards"]
    ] == [
        (first.json()["id"], 0),
        (third.json()["id"], 1),
    ]

    deleted = client.delete(f"/api/board/cards/{first.json()['id']}")
    assert deleted.status_code == 200
    assert deleted.json() == {"status": "deleted"}
    remaining = client.get("/api/board").json()["columns"][0]["cards"]
    assert [(card["id"], card["position"]) for card in remaining] == [
        (third.json()["id"], 0)
    ]


def test_failed_move_rolls_back_and_unknown_ids_are_not_found(
    client: TestClient,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    board = client.get("/api/board").json()
    backlog_id = board["columns"][0]["id"]
    card = client.post(
        f"/api/board/columns/{backlog_id}/cards",
        json={"title": "Keep in backlog"},
    ).json()

    invalid_position = client.put(
        f"/api/board/cards/{card['id']}/position",
        json={"column_id": backlog_id, "position": 2},
    )
    unknown_column = client.patch(
        "/api/board/columns/not-a-column",
        json={"title": "No column"},
    )
    unknown_card = client.delete("/api/board/cards/not-a-card")

    assert invalid_position.status_code == 422
    assert invalid_position.json()["detail"] == "Position is outside the column"
    assert unknown_column.status_code == 404
    assert unknown_column.json() == {"detail": "Column not found"}
    assert unknown_card.status_code == 404
    assert unknown_card.json() == {"detail": "Card not found"}
    after_failure = client.get("/api/board").json()
    assert after_failure["columns"][0]["cards"][0]["id"] == card["id"]
    assert after_failure["columns"][0]["cards"][0]["position"] == 0


def test_mid_move_database_failure_rolls_back_ordering(database_path: Path) -> None:
    with TestClient(
        create_app(database_path),
        raise_server_exceptions=False,
    ) as rollback_client:
        rollback_client.post(
            "/api/auth/login",
            json={"username": "user", "password": "password"},
        )
        board = rollback_client.get("/api/board").json()
        backlog_id = board["columns"][0]["id"]
        review_id = board["columns"][3]["id"]
        first = rollback_client.post(
            f"/api/board/columns/{backlog_id}/cards",
            json={"title": "First"},
        ).json()
        moving = rollback_client.post(
            f"/api/board/columns/{backlog_id}/cards",
            json={"title": "Moving"},
        ).json()

        connection = connect_database(database_path)
        try:
            connection.execute(
                f"""
                CREATE TRIGGER fail_final_card_position
                BEFORE UPDATE OF position ON cards
                WHEN NEW.id = '{moving["id"]}' AND NEW.position = 0 AND OLD.position > 0
                BEGIN
                  SELECT RAISE(ABORT, 'forced position failure');
                END
                """
            )
            connection.commit()
        finally:
            connection.close()

        failed_move = rollback_client.put(
            f"/api/board/cards/{moving['id']}/position",
            json={"column_id": review_id, "position": 0},
        )
        board_after_failure = rollback_client.get("/api/board").json()

    assert failed_move.status_code == 500
    columns = {column["id"]: column for column in board_after_failure["columns"]}
    assert [
        (card["id"], card["position"])
        for card in columns[backlog_id]["cards"]
    ] == [(first["id"], 0), (moving["id"], 1)]
    assert columns[review_id]["cards"] == []


def test_another_users_board_ids_cannot_be_used(client: TestClient, database_path: Path) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    connection = connect_database(database_path)
    try:
        other_user_id = "other-user"
        other_board_id = "other-board"
        other_column_id = "other-column"
        other_card_id = "other-card"
        connection.execute(
            "INSERT INTO users (id, username) VALUES (?, ?)",
            (other_user_id, "other"),
        )
        connection.execute(
            "INSERT INTO boards (id, user_id, title) VALUES (?, ?, ?)",
            (other_board_id, other_user_id, "Private board"),
        )
        connection.execute(
            """
            INSERT INTO board_columns (id, board_id, column_key, position, title)
            VALUES (?, ?, ?, ?, ?)
            """,
            (other_column_id, other_board_id, "backlog", 0, "Other backlog"),
        )
        connection.execute(
            """
            INSERT INTO cards (id, column_id, title, position)
            VALUES (?, ?, ?, ?)
            """,
            (other_card_id, other_column_id, "Private card", 0),
        )
        connection.commit()
    finally:
        connection.close()

    assert client.patch(
        f"/api/board/columns/{other_column_id}",
        json={"title": "Changed"},
    ).status_code == 404
    assert client.patch(
        f"/api/board/cards/{other_card_id}",
        json={"title": "Changed", "details": ""},
    ).status_code == 404
    assert client.delete(f"/api/board/cards/{other_card_id}").status_code == 404
    assert client.get("/api/board").json()["title"] == "My Board"


def test_board_state_survives_application_restart(database_path: Path) -> None:
    with TestClient(create_app(database_path)) as first_client:
        first_client.post(
            "/api/auth/login",
            json={"username": "user", "password": "password"},
        )
        board = first_client.get("/api/board").json()
        column_id = board["columns"][0]["id"]
        created = first_client.post(
            f"/api/board/columns/{column_id}/cards",
            json={"title": "Persist me", "details": "Across restarts"},
        )
        assert created.status_code == 201

    with TestClient(create_app(database_path)) as restarted_client:
        restarted_client.post(
            "/api/auth/login",
            json={"username": "user", "password": "password"},
        )
        board_after_restart = restarted_client.get("/api/board").json()

    assert board_after_restart["columns"][0]["cards"][0]["title"] == "Persist me"
    assert board_after_restart["columns"][0]["cards"][0]["details"] == "Across restarts"


def test_newer_schema_version_fails_startup(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA user_version = 99")
    connection.close()
    with pytest.raises(RuntimeError, match="newer than supported"):
        with TestClient(create_app(database_path)):
            pass


def test_ai_connectivity_requires_authentication(client: TestClient) -> None:
    response = client.post("/api/ai/connectivity")

    assert response.status_code == 401


def test_ai_connectivity_success(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})

    class SuccessfulService:
        def __init__(self, model: str, timeout_seconds: float) -> None:
            assert model == "nvidia/nemotron-3.5-super-vl:free"
            assert timeout_seconds == 30

        def ask(self, prompt: str) -> str:
            assert prompt == "What is 2+2? Reply with only the answer."
            return "4"

    monkeypatch.setattr(app_module, "OpenRouterService", SuccessfulService)

    response = client.post("/api/ai/connectivity")

    assert response.status_code == 200
    assert response.json() == {
        "answer": "4",
        "model": "nvidia/nemotron-3.5-super-vl:free",
    }


def test_openrouter_request_and_success_parsing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-secret")
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers["authorization"]
        captured["body"] = request.read()
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "4"}}]},
            request=request,
        )

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    service = OpenRouterService(
        model="test/model",
        timeout_seconds=30,
        client=http_client,
    )

    answer = service.ask("What is 2+2?")
    http_client.close()

    assert answer == "4"
    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert captured["authorization"] == "Bearer test-secret"
    assert b'"model":"test/model"' in captured["body"]


def test_openrouter_missing_key_does_not_return_or_log_secrets(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(
        "backend.openrouter.ROOT_ENV_PATH",
        tmp_path / "missing.env",
    )

    with pytest.raises(OpenRouterError) as raised:
        OpenRouterService("test/model", 30).ask("Hello")

    assert raised.value.status_code == 503
    assert raised.value.detail == "OpenRouter is not configured"


@pytest.mark.parametrize(
    ("transport_response", "expected_status", "expected_detail"),
    [
        (
            lambda request: httpx.Response(401, json={"error": "unauthorized"}, request=request),
            502,
            "OpenRouter rejected the request",
        ),
        (
            lambda request: httpx.Response(200, json={"unexpected": True}, request=request),
            502,
            "OpenRouter returned an invalid response",
        ),
    ],
)
def test_openrouter_http_and_malformed_response_errors(
    monkeypatch: pytest.MonkeyPatch,
    transport_response: object,
    expected_status: int,
    expected_detail: str,
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-secret")
    http_client = httpx.Client(
        transport=httpx.MockTransport(transport_response),
    )

    with pytest.raises(OpenRouterError) as raised:
        OpenRouterService("test/model", 30, http_client).ask("Hello")
    http_client.close()

    assert raised.value.status_code == expected_status
    assert raised.value.detail == expected_detail
    assert "test-secret" not in str(raised.value)


def test_openrouter_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-secret")

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    http_client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(OpenRouterError) as raised:
        OpenRouterService("test/model", 30, http_client).ask("Hello")
    http_client.close()

    assert raised.value.status_code == 504
    assert raised.value.detail == "OpenRouter request timed out"
    assert "test-secret" not in str(raised.value)


def test_ai_chat_requires_authentication(client: TestClient) -> None:
    response = client.post("/api/ai/chat", json={"message": "Hello"})

    assert response.status_code == 401


def test_ai_chat_text_only_persists_history(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    captured: dict[str, object] = {}

    class TextOnlyService:
        def __init__(self, model: str, timeout_seconds: float) -> None:
            captured["model"] = model
            captured["timeout"] = timeout_seconds

        def ask_structured(
            self,
            messages: list[dict[str, str]],
            response_schema: dict[str, object],
        ) -> dict[str, object]:
            captured["messages"] = messages
            captured["schema"] = response_schema
            return {"message": "What would you like to change?", "updates": []}

    monkeypatch.setattr(app_module, "OpenRouterService", TextOnlyService)

    response = client.post("/api/ai/chat", json={"message": "Hello"})

    assert response.status_code == 200
    assert response.json()["message"] == "What would you like to change?"
    assert response.json()["updates_applied"] == 0
    assert response.json()["history"] == [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "What would you like to change?"},
    ]
    messages = captured["messages"]
    assert isinstance(messages, list)
    assert messages[0]["role"] == "system"
    assert "Current board JSON:" in messages[0]["content"]
    assert messages[-1] == {"role": "user", "content": "Hello"}
    assert captured["model"] == "nvidia/nemotron-3.5-super-vl:free"
    assert captured["timeout"] == 30
    assert isinstance(captured["schema"], dict)


def test_ai_chat_applies_mixed_updates_atomically(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    board = client.get("/api/board").json()
    backlog_id = board["columns"][0]["id"]
    review_id = board["columns"][3]["id"]
    existing = client.post(
        f"/api/board/columns/{backlog_id}/cards",
        json={"title": "Existing", "details": "Old"},
    ).json()

    class MixedService:
        def __init__(self, model: str, timeout_seconds: float) -> None:
            pass

        def ask_structured(
            self,
            messages: list[dict[str, str]],
            response_schema: dict[str, object],
        ) -> dict[str, object]:
            return {
                "message": "Updated the board.",
                "updates": [
                    {
                        "operation": "create",
                        "column_id": backlog_id,
                        "title": "Created",
                        "details": "New",
                    },
                    {
                        "operation": "edit",
                        "card_id": existing["id"],
                        "title": "Existing updated",
                        "details": "New details",
                    },
                    {
                        "operation": "move",
                        "card_id": existing["id"],
                        "column_id": review_id,
                        "position": 0,
                    },
                    {
                        "operation": "delete",
                        "card_id": "missing-card",
                    },
                ],
            }

    monkeypatch.setattr(app_module, "OpenRouterService", MixedService)

    response = client.post(
        "/api/ai/chat",
        json={"message": "Create and update cards"},
    )

    assert response.status_code == 502
    after_failure = client.get("/api/board").json()
    assert [
        {
            "id": card["id"],
            "title": card["title"],
            "details": card["details"],
        }
        for card in after_failure["columns"][0]["cards"]
    ] == [{
        "id": existing["id"],
        "title": "Existing",
        "details": "Old",
    }]
    assert after_failure["columns"][3]["cards"] == []


def test_ai_chat_persists_successful_create_edit_move_and_delete_batch(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    board = client.get("/api/board").json()
    backlog_id = board["columns"][0]["id"]
    review_id = board["columns"][3]["id"]
    cards = {
        title: client.post(
            f"/api/board/columns/{backlog_id}/cards",
            json={"title": title, "details": "Original"},
        ).json()
        for title in ("Edit me", "Move me", "Delete me")
    }

    class SuccessfulBatchService:
        def __init__(self, model: str, timeout_seconds: float) -> None:
            pass

        def ask_structured(
            self,
            messages: list[dict[str, str]],
            response_schema: dict[str, object],
        ) -> dict[str, object]:
            return {
                "message": "Applied four changes.",
                "updates": [
                    {
                        "operation": "create",
                        "column_id": backlog_id,
                        "title": "New AI task",
                        "details": "Created",
                    },
                    {
                        "operation": "edit",
                        "card_id": cards["Edit me"]["id"],
                        "title": "Edited by AI",
                        "details": "Updated",
                    },
                    {
                        "operation": "move",
                        "card_id": cards["Move me"]["id"],
                        "column_id": review_id,
                        "position": 0,
                    },
                    {
                        "operation": "delete",
                        "card_id": cards["Delete me"]["id"],
                    },
                ],
            }

    monkeypatch.setattr(app_module, "OpenRouterService", SuccessfulBatchService)

    response = client.post("/api/ai/chat", json={"message": "Update my tasks"})

    assert response.status_code == 200
    assert response.json()["updates_applied"] == 4
    updated_board = response.json()["board"]
    assert [
        (card["title"], card["details"], card["position"])
        for card in updated_board["columns"][0]["cards"]
    ] == [
        ("Edited by AI", "Updated", 0),
        ("New AI task", "Created", 1),
    ]
    assert [
        (card["title"], card["position"])
        for card in updated_board["columns"][3]["cards"]
    ] == [("Move me", 0)]


@pytest.mark.parametrize(
    ("operation", "target"),
    [
        ("create", "missing"),
        ("create", "foreign"),
        ("edit", "missing"),
        ("edit", "foreign"),
        ("move", "foreign"),
        ("delete", "foreign"),
    ],
)
def test_ai_chat_rejects_unknown_and_other_users_ids_without_mutation(
    client: TestClient,
    database_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    target: str,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    board_before = client.get("/api/board").json()
    connection = connect_database(database_path)
    try:
        connection.execute(
            "INSERT INTO users (id, username) VALUES ('private-user', 'private')"
        )
        connection.execute(
            "INSERT INTO boards (id, user_id, title) "
            "VALUES ('private-board', 'private-user', 'Private board')"
        )
        connection.execute(
            """
            INSERT INTO board_columns (id, board_id, column_key, position, title)
            VALUES ('private-column', 'private-board', 'backlog', 0, 'Private')
            """
        )
        connection.execute(
            """
            INSERT INTO cards (id, column_id, title, position)
            VALUES ('private-card', 'private-column', 'Private card', 0)
            """
        )
        connection.commit()
    finally:
        connection.close()

    target_id = (
        "private-column" if operation == "create" else "private-card"
    ) if target == "foreign" else "unknown-id"
    if operation == "create":
        update: dict[str, object] = {
            "operation": "create",
            "column_id": target_id,
            "title": "Unauthorized card",
            "details": "",
        }
    elif operation == "move":
        update = {
            "operation": "move",
            "card_id": target_id,
            "column_id": board_before["columns"][0]["id"],
            "position": 0,
        }
    elif operation == "delete":
        update = {"operation": "delete", "card_id": target_id}
    else:
        update = {
            "operation": "edit",
            "card_id": target_id,
            "title": "Unauthorized edit",
            "details": None,
        }

    class UnauthorizedUpdateService:
        def __init__(self, model: str, timeout_seconds: float) -> None:
            pass

        def ask_structured(
            self,
            messages: list[dict[str, str]],
            response_schema: dict[str, object],
        ) -> dict[str, object]:
            return {"message": "Attempting an update.", "updates": [update]}

    monkeypatch.setattr(app_module, "OpenRouterService", UnauthorizedUpdateService)

    response = client.post("/api/ai/chat", json={"message": "Change a card"})

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "The AI proposed an invalid board change; nothing was changed."
    )
    assert client.get("/api/board").json() == board_before
    assert client.get("/api/ai/chat/history").json() == {"history": []}


@pytest.mark.parametrize(
    "structured_response",
    [
        {"message": " ", "updates": []},
        {"message": "Invalid", "updates": [{"operation": "unsupported"}]},
        {
            "message": "Invalid",
            "updates": [{
                "operation": "create",
                "column_id": "column",
                "title": "",
                "extra": "forbidden",
            }],
        },
        {
            "message": "Invalid",
            "updates": [{"operation": "edit", "card_id": "card"}],
        },
        {
            "message": "Invalid",
            "updates": [{
                "operation": "move",
                "card_id": "card",
                "column_id": "column",
                "position": -1,
            }],
        },
    ],
)
def test_ai_chat_rejects_malformed_structured_updates(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    structured_response: dict[str, object],
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    board_before = client.get("/api/board").json()

    class InvalidStructuredService:
        def __init__(self, model: str, timeout_seconds: float) -> None:
            pass

        def ask_structured(
            self,
            messages: list[dict[str, str]],
            response_schema: dict[str, object],
        ) -> dict[str, object]:
            return structured_response

    monkeypatch.setattr(app_module, "OpenRouterService", InvalidStructuredService)

    response = client.post("/api/ai/chat", json={"message": "Apply this"})

    assert response.status_code == 502
    assert "secret" not in response.text.lower()
    assert client.get("/api/board").json() == board_before
    assert client.get("/api/ai/chat/history").json() == {"history": []}


def test_ai_chat_malformed_output_leaves_board_and_history_unchanged(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    board_before = client.get("/api/board").json()

    class MalformedService:
        def __init__(self, model: str, timeout_seconds: float) -> None:
            pass

        def ask_structured(
            self,
            messages: list[dict[str, str]],
            response_schema: dict[str, object],
        ) -> dict[str, object]:
            return {
                "message": "",
                "updates": [{"operation": "unsupported", "card_id": "x"}],
            }

    monkeypatch.setattr(app_module, "OpenRouterService", MalformedService)

    response = client.post("/api/ai/chat", json={"message": "Do something"})
    board_after = client.get("/api/board").json()

    assert response.status_code == 502
    assert board_after == board_before
    connection = connect_database(client.app.state.database_path)
    try:
        assert connection.execute(
            "SELECT count(*) FROM conversation_messages"
        ).fetchone()[0] == 0
    finally:
        connection.close()


def test_ai_chat_provider_failure_is_safe_and_does_not_persist(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    board_before = client.get("/api/board").json()

    class FailedService:
        def __init__(self, model: str, timeout_seconds: float) -> None:
            pass

        def ask_structured(
            self,
            messages: list[dict[str, str]],
            response_schema: dict[str, object],
        ) -> dict[str, object]:
            raise OpenRouterError(504, "OpenRouter request timed out")

    monkeypatch.setattr(app_module, "OpenRouterService", FailedService)

    response = client.post("/api/ai/chat", json={"message": "Do not apply"})

    assert response.status_code == 504
    assert response.json() == {"detail": "OpenRouter request timed out"}
    assert client.get("/api/board").json() == board_before
    assert client.get("/api/ai/chat/history").json() == {"history": []}


def test_ai_chat_history_includes_previous_messages(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    captured: list[list[dict[str, str]]] = []

    class HistoryService:
        def __init__(self, model: str, timeout_seconds: float) -> None:
            pass

        def ask_structured(
            self,
            messages: list[dict[str, str]],
            response_schema: dict[str, object],
        ) -> dict[str, object]:
            captured.append(messages)
            return {
                "message": "Remembered.",
                "updates": [],
            }

    monkeypatch.setattr(app_module, "OpenRouterService", HistoryService)
    client.post("/api/ai/chat", json={"message": "First message"})
    client.post("/api/ai/chat", json={"message": "Second message"})

    second_request_messages = captured[1]
    assert {"role": "user", "content": "First message"} in second_request_messages
    assert {"role": "assistant", "content": "Remembered."} in second_request_messages


def test_schema_v1_migrates_to_v2(database_path: Path) -> None:
    with TestClient(create_app(database_path)):
        connection = connect_database(database_path)
        try:
            connection.execute("DROP TABLE conversation_messages")
            connection.execute("DROP TABLE conversations")
            connection.execute("PRAGMA user_version = 1")
            connection.commit()
        finally:
            connection.close()

    with TestClient(create_app(database_path)):
        connection = connect_database(database_path)
        try:
            assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
            assert connection.execute(
                "SELECT count(*) FROM sqlite_master "
                "WHERE type = 'table' AND name = 'conversations'"
            ).fetchone()[0] == 1
            assert connection.execute(
                "SELECT count(*) FROM sqlite_master "
                "WHERE type = 'table' AND name = 'conversation_messages'"
            ).fetchone()[0] == 1
        finally:
            connection.close()


def test_openrouter_structured_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-secret")
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = request.read()
        return httpx.Response(
            200,
            json={
                "choices": [{
                    "message": {
                        "content": '{"message":"No changes","updates":[]}'
                    }
                }]
            },
            request=request,
        )

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    service = OpenRouterService("test/model", 30, http_client)
    result = service.ask_structured(
        [{"role": "user", "content": "Hello"}],
        {"type": "object"},
    )
    http_client.close()

    assert result == {"message": "No changes", "updates": []}
    body = captured["body"]
    assert b'"response_format"' in body
    assert b'"strict":true' in body
    assert b'"test/model"' in body


def test_ai_chat_history_is_user_scoped_and_persisted(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})

    class HistoryService:
        def __init__(self, model: str, timeout_seconds: float) -> None:
            pass

        def ask_structured(
            self,
            messages: list[dict[str, str]],
            response_schema: dict[str, object],
        ) -> dict[str, object]:
            return {"message": "Stored", "updates": []}

    monkeypatch.setattr(app_module, "OpenRouterService", HistoryService)
    client.post("/api/ai/chat", json={"message": "Persist this"})

    history = client.get("/api/ai/chat/history")
    assert history.status_code == 200
    assert history.json()["history"] == [
        {"role": "user", "content": "Persist this"},
        {"role": "assistant", "content": "Stored"},
    ]

    client.post("/api/auth/logout")
    assert client.get("/api/ai/chat/history").status_code == 401


def structured_service(response: dict[str, object]) -> type:
    class StructuredService:
        def __init__(self, model: str, timeout_seconds: float) -> None:
            pass

        def ask_structured(
            self,
            messages: list[dict[str, str]],
            response_schema: dict[str, object],
        ) -> dict[str, object]:
            return response

    return StructuredService


def test_ai_chat_message_length_limits(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    monkeypatch.setattr(
        app_module,
        "OpenRouterService",
        structured_service({"message": "Received", "updates": []}),
    )

    accepted = client.post("/api/ai/chat", json={"message": "a" * 5000})
    assert accepted.status_code == 200
    assert accepted.json()["history"][0]["content"] == "a" * 5000
    for message in ("a" * 5001, "   "):
        rejected = client.post("/api/ai/chat", json={"message": message})
        assert rejected.status_code == 422


def test_ai_chat_reorders_within_column_and_rejects_invalid_positions(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    columns = client.get("/api/board").json()["columns"]
    backlog_id, review_id = columns[0]["id"], columns[3]["id"]
    first, second, third = (
        client.post(
            f"/api/board/columns/{backlog_id}/cards", json={"title": title}
        ).json()["id"]
        for title in ("First", "Second", "Third")
    )

    def move(column_id: str, position: int) -> httpx.Response:
        monkeypatch.setattr(
            app_module,
            "OpenRouterService",
            structured_service({
                "message": "Moved",
                "updates": [{
                    "operation": "move",
                    "card_id": third,
                    "column_id": column_id,
                    "position": position,
                }],
            }),
        )
        return client.post("/api/ai/chat", json={"message": "Move Third"})

    moved = move(backlog_id, 0)
    assert moved.status_code == 200
    cards = moved.json()["board"]["columns"][0]["cards"]
    assert [card["id"] for card in cards] == [third, first, second]
    assert [card["position"] for card in cards] == [0, 1, 2]

    for column_id, position in ((backlog_id, 3), (review_id, 1)):
        assert move(column_id, position).status_code == 502
    assert client.get("/api/board").json() == moved.json()["board"]
    history = client.get("/api/ai/chat/history").json()["history"]
    assert history == moved.json()["history"]


@pytest.mark.parametrize(
    ("status_code", "body", "expected_detail"),
    [
        (429, {"error": "rate limited"}, "OpenRouter rejected the request"),
        (200, {"unexpected": True}, "OpenRouter returned an invalid response"),
        (
            200,
            {"choices": [{"message": {"content": None}}]},
            "OpenRouter returned an invalid response",
        ),
        (
            200,
            {"choices": [{"message": {"content": "not json"}}]},
            "OpenRouter returned malformed structured output",
        ),
        (
            200,
            {"choices": [{"message": {"content": "[]"}}]},
            "OpenRouter returned malformed structured output",
        ),
    ],
)
def test_openrouter_structured_response_errors(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    body: dict[str, object],
    expected_detail: str,
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-secret")
    transport = httpx.MockTransport(
        lambda request: httpx.Response(status_code, json=body)
    )

    with httpx.Client(transport=transport) as http_client:
        with pytest.raises(OpenRouterError) as raised:
            OpenRouterService("test/model", 30, http_client).ask_structured([], {})

    assert raised.value.status_code == 502
    assert raised.value.detail == expected_detail


@pytest.mark.parametrize(
    ("exception", "expected_status", "expected_detail"),
    [
        (httpx.ReadTimeout("timed out"), 504, "OpenRouter request timed out"),
        (httpx.ConnectError("refused"), 502, "OpenRouter is unavailable"),
    ],
)
def test_openrouter_structured_network_errors(
    monkeypatch: pytest.MonkeyPatch,
    exception: httpx.HTTPError,
    expected_status: int,
    expected_detail: str,
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-secret")

    def handler(request: httpx.Request) -> httpx.Response:
        raise exception

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        with pytest.raises(OpenRouterError) as raised:
            OpenRouterService("test/model", 30, http_client).ask_structured([], {})

    assert raised.value.status_code == expected_status
    assert raised.value.detail == expected_detail


def test_openrouter_structured_missing_key(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr("backend.openrouter.ROOT_ENV_PATH", tmp_path / "missing.env")

    with pytest.raises(OpenRouterError) as raised:
        OpenRouterService("test/model", 30).ask_structured([], {})

    assert raised.value.status_code == 503


def test_ai_response_schema_is_strict_mode_compatible() -> None:
    schema = app_module.StructuredAIResponse.model_json_schema()
    objects = [schema, *schema["$defs"].values()]
    for definition in objects:
        assert definition["additionalProperties"] is False
        assert sorted(definition["required"]) == sorted(definition["properties"])
    assert "default" not in json.dumps(schema)


def test_ai_chat_edit_with_null_field_keeps_existing_value(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.post("/api/auth/login", json={"username": "user", "password": "password"})
    backlog_id = client.get("/api/board").json()["columns"][0]["id"]
    card = client.post(
        f"/api/board/columns/{backlog_id}/cards",
        json={"title": "Keep title", "details": "Old details"},
    ).json()
    monkeypatch.setattr(
        app_module,
        "OpenRouterService",
        structured_service({
            "message": "Edited",
            "updates": [{
                "operation": "edit",
                "card_id": card["id"],
                "title": None,
                "details": "New details",
            }],
        }),
    )

    response = client.post("/api/ai/chat", json={"message": "Edit details"})

    assert response.status_code == 200
    edited = response.json()["board"]["columns"][0]["cards"][0]
    assert (edited["title"], edited["details"]) == ("Keep title", "New details")
