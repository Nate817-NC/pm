import os
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from backend.database import connect_database, initialize_database
from backend.openrouter import (
    OpenRouterError,
    OpenRouterService,
)

STATIC_DIR = Path(__file__).parent / "static"
DEFAULT_DATABASE_PATH = Path(__file__).parent.parent / "data" / "pm.sqlite3"
BoardTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
CardDetails = Annotated[str, StringConstraints(max_length=5000)]
CardId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
OPENROUTER_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
OPENROUTER_TIMEOUT_SECONDS = 30


class LoginRequest(BaseModel):
    username: str
    password: str


class RenameColumnRequest(BaseModel):
    title: BoardTitle


class CreateCardRequest(BaseModel):
    title: BoardTitle
    details: CardDetails = ""


class EditCardRequest(BaseModel):
    title: BoardTitle
    details: CardDetails = ""


class MoveCardRequest(BaseModel):
    column_id: str
    position: int = Field(ge=0)


class LegacyCardRequest(BaseModel):
    id: CardId
    title: BoardTitle
    details: CardDetails


class LegacyColumnRequest(BaseModel):
    column_key: Literal["backlog", "discovery", "progress", "review", "done"]
    title: BoardTitle
    cards: list[LegacyCardRequest]


class LegacyBoardImportRequest(BaseModel):
    columns: list[LegacyColumnRequest] = Field(min_length=5, max_length=5)


def get_connection(request: Request) -> Iterator[sqlite3.Connection]:
    connection = connect_database(request.app.state.database_path)
    try:
        yield connection
    finally:
        connection.close()


def require_user(request: Request) -> str:
    username = request.session.get("username")
    if not isinstance(username, str):
        raise HTTPException(status_code=401, detail="Not authenticated")
    return username


def get_user_board(connection: sqlite3.Connection, username: str) -> sqlite3.Row:
    board = connection.execute(
        """
        SELECT boards.id, boards.title
        FROM boards
        JOIN users ON users.id = boards.user_id
        WHERE users.username = ?
        """,
        (username,),
    ).fetchone()
    if board is None:
        raise HTTPException(status_code=404, detail="Board not found")
    return board


def get_owned_column(
    connection: sqlite3.Connection, board_id: str, column_id: str
) -> sqlite3.Row:
    column = connection.execute(
        """
        SELECT id, board_id, column_key, position, title, created_at, updated_at
        FROM board_columns
        WHERE id = ? AND board_id = ?
        """,
        (column_id, board_id),
    ).fetchone()
    if column is None:
        raise HTTPException(status_code=404, detail="Column not found")
    return column


def get_owned_card(
    connection: sqlite3.Connection, board_id: str, card_id: str
) -> sqlite3.Row:
    card = connection.execute(
        """
        SELECT cards.id, cards.column_id, cards.title, cards.details,
               cards.position, cards.created_at, cards.updated_at
        FROM cards
        JOIN board_columns ON board_columns.id = cards.column_id
        WHERE cards.id = ? AND board_columns.board_id = ?
        """,
        (card_id, board_id),
    ).fetchone()
    if card is None:
        raise HTTPException(status_code=404, detail="Card not found")
    return card


def card_response(card: sqlite3.Row) -> dict[str, object]:
    return {
        "id": card["id"],
        "column_id": card["column_id"],
        "title": card["title"],
        "details": card["details"],
        "position": card["position"],
        "created_at": card["created_at"],
        "updated_at": card["updated_at"],
    }


def create_app(database_path: Path | None = None) -> FastAPI:
    resolved_database_path = database_path or Path(
        os.getenv("DATABASE_PATH", str(DEFAULT_DATABASE_PATH))
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        initialize_database(resolved_database_path)
        application.state.database_path = resolved_database_path
        yield

    application = FastAPI(title="Project Management MVP", lifespan=lifespan)
    application.add_middleware(
        SessionMiddleware,
        secret_key=os.getenv("SESSION_SECRET", "local-development-session-secret"),
        max_age=60 * 60 * 24 * 14,
        same_site="lax",
    )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exception: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
            for error in exception.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request", "errors": errors},
        )

    @application.post("/api/auth/login")
    def login(credentials: LoginRequest, request: Request) -> dict[str, str]:
        if credentials.username != "user" or credentials.password != "password":
            raise HTTPException(
                status_code=401, detail="Invalid username or password"
            )
        request.session["username"] = credentials.username
        return {"username": credentials.username}

    @application.get("/api/auth/me")
    def current_user(request: Request) -> dict[str, str]:
        return {"username": require_user(request)}

    @application.post("/api/auth/logout")
    def logout(request: Request, response: Response) -> dict[str, str]:
        request.session.clear()
        response.delete_cookie("session")
        return {"status": "logged_out"}

    @application.get("/api/hello")
    def hello() -> dict[str, str]:
        return {"message": "Hello from the FastAPI backend"}

    @application.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.post("/api/ai/connectivity")
    def ai_connectivity(request: Request) -> dict[str, str]:
        require_user(request)
        try:
            answer = OpenRouterService(
                model=OPENROUTER_MODEL,
                timeout_seconds=OPENROUTER_TIMEOUT_SECONDS,
            ).ask("What is 2+2? Reply with only the answer.")
        except OpenRouterError as error:
            raise HTTPException(status_code=error.status_code, detail=error.detail)
        return {"answer": answer, "model": OPENROUTER_MODEL}

    @application.get("/api/board")
    def read_board(
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, object]:
        username = require_user(request)
        board = get_user_board(connection, username)
        columns = connection.execute(
            """
            SELECT id, column_key, position, title
            FROM board_columns
            WHERE board_id = ?
            ORDER BY position
            """,
            (board["id"],),
        ).fetchall()
        board_columns = []
        for column in columns:
            cards = connection.execute(
                """
                SELECT id, column_id, title, details, position, created_at, updated_at
                FROM cards
                WHERE column_id = ?
                ORDER BY position
                """,
                (column["id"],),
            ).fetchall()
            board_columns.append(
                {
                    **dict(column),
                    "cards": [card_response(card) for card in cards],
                }
            )
        return {
            "id": board["id"],
            "title": board["title"],
            "columns": board_columns,
        }

    @application.post("/api/board/import", status_code=201)
    def import_legacy_board(
        body: LegacyBoardImportRequest,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, str]:
        username = require_user(request)
        board = get_user_board(connection, username)
        if [column.column_key for column in body.columns] != [
            "backlog",
            "discovery",
            "progress",
            "review",
            "done",
        ]:
            raise HTTPException(
                status_code=422,
                detail="Legacy board columns are not in the fixed order",
            )
        card_ids = [
            card.id for column in body.columns for card in column.cards
        ]
        if len(card_ids) != len(set(card_ids)):
            raise HTTPException(status_code=422, detail="Duplicate legacy card IDs")

        with connection:
            connection.execute("BEGIN IMMEDIATE")
            card_count = connection.execute(
                """
                SELECT count(*)
                FROM cards
                JOIN board_columns ON board_columns.id = cards.column_id
                WHERE board_columns.board_id = ?
                """,
                (board["id"],),
            ).fetchone()[0]
            if card_count:
                raise HTTPException(
                    status_code=409, detail="Board already contains cards"
                )

            for column in body.columns:
                stored_column = connection.execute(
                    """
                    SELECT id FROM board_columns
                    WHERE board_id = ? AND column_key = ?
                    """,
                    (board["id"], column.column_key),
                ).fetchone()
                if stored_column is None:
                    raise HTTPException(status_code=404, detail="Column not found")
                for position, card in enumerate(column.cards):
                    if connection.execute(
                        "SELECT 1 FROM cards WHERE id = ?", (card.id,)
                    ).fetchone():
                        raise HTTPException(
                            status_code=409, detail="Legacy card ID already exists"
                        )
                    connection.execute(
                        """
                        INSERT INTO cards (id, column_id, title, details, position)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            card.id,
                            stored_column["id"],
                            card.title,
                            card.details,
                            position,
                        ),
                    )
                connection.execute(
                    """
                    UPDATE board_columns
                    SET title = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE id = ?
                    """,
                    (column.title, stored_column["id"]),
                )
        return {"status": "imported"}

    @application.patch("/api/board/columns/{column_id}")
    def rename_column(
        column_id: str,
        body: RenameColumnRequest,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, object]:
        username = require_user(request)
        board = get_user_board(connection, username)
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            get_owned_column(connection, board["id"], column_id)
            connection.execute(
                """
                UPDATE board_columns
                SET title = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE id = ? AND board_id = ?
                """,
                (body.title, column_id, board["id"]),
            )
        return dict(get_owned_column(connection, board["id"], column_id))

    @application.post("/api/board/columns/{column_id}/cards", status_code=201)
    def create_card(
        column_id: str,
        body: CreateCardRequest,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, object]:
        username = require_user(request)
        board = get_user_board(connection, username)
        card_id = str(uuid.uuid4())
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            get_owned_column(connection, board["id"], column_id)
            position = connection.execute(
                "SELECT coalesce(max(position) + 1, 0) FROM cards WHERE column_id = ?",
                (column_id,),
            ).fetchone()[0]
            connection.execute(
                """
                INSERT INTO cards (id, column_id, title, details, position)
                VALUES (?, ?, ?, ?, ?)
                """,
                (card_id, column_id, body.title, body.details, position),
            )
        return card_response(get_owned_card(connection, board["id"], card_id))

    @application.patch("/api/board/cards/{card_id}")
    def edit_card(
        card_id: str,
        body: EditCardRequest,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, object]:
        username = require_user(request)
        board = get_user_board(connection, username)
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            get_owned_card(connection, board["id"], card_id)
            connection.execute(
                """
                UPDATE cards
                SET title = ?, details = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE id = ?
                """,
                (body.title, body.details, card_id),
            )
        return card_response(get_owned_card(connection, board["id"], card_id))

    @application.delete("/api/board/cards/{card_id}")
    def delete_card(
        card_id: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, str]:
        username = require_user(request)
        board = get_user_board(connection, username)
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            card = get_owned_card(connection, board["id"], card_id)
            connection.execute("DELETE FROM cards WHERE id = ?", (card_id,))
            remaining_cards = connection.execute(
                "SELECT id FROM cards WHERE column_id = ? ORDER BY position",
                (card["column_id"],),
            ).fetchall()
            for position, remaining in enumerate(remaining_cards):
                connection.execute(
                    "UPDATE cards SET position = ? WHERE id = ?",
                    (position, remaining["id"]),
                )
        return {"status": "deleted"}

    @application.put("/api/board/cards/{card_id}/position")
    def move_card(
        card_id: str,
        body: MoveCardRequest,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, object]:
        username = require_user(request)
        board = get_user_board(connection, username)
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            card = get_owned_card(connection, board["id"], card_id)
            get_owned_column(connection, board["id"], body.column_id)
            source_column_id = card["column_id"]
            source_cards = connection.execute(
                "SELECT id, position FROM cards WHERE column_id = ? ORDER BY position",
                (source_column_id,),
            ).fetchall()
            source_order_ids = [row["id"] for row in source_cards if row["id"] != card_id]
            if source_column_id == body.column_id:
                ordered_ids = source_order_ids.copy()
                if body.position > len(ordered_ids):
                    raise HTTPException(
                        status_code=422, detail="Position is outside the column"
                    )
                ordered_ids.insert(body.position, card_id)
                affected_ids = [row["id"] for row in source_cards]
                affected_columns = (source_column_id,)
            else:
                destination_cards = connection.execute(
                    "SELECT id, position FROM cards WHERE column_id = ? ORDER BY position",
                    (body.column_id,),
                ).fetchall()
                if body.position > len(destination_cards):
                    raise HTTPException(
                        status_code=422, detail="Position is outside the column"
                    )
                ordered_ids = [row["id"] for row in destination_cards]
                ordered_ids.insert(body.position, card_id)
                affected_ids = [
                    row["id"] for row in (*source_cards, *destination_cards)
                ]
                affected_columns = (source_column_id, body.column_id)

            highest_position = max(
                (row["position"] for row in (*source_cards,)),
                default=-1,
            )
            if source_column_id != body.column_id:
                highest_position = max(
                    highest_position,
                    max((row["position"] for row in destination_cards), default=-1),
                )
            offset = highest_position + len(affected_ids) + 2
            placeholders = ",".join("?" for _ in affected_columns)
            connection.execute(
                f"""
                UPDATE cards SET position = position + ?
                WHERE column_id IN ({placeholders})
                """,
                (offset, *affected_columns),
            )
            if source_column_id != body.column_id:
                temporary_position = highest_position + offset + 1
                connection.execute(
                    "UPDATE cards SET column_id = ?, position = ? WHERE id = ?",
                    (body.column_id, temporary_position, card_id),
                )
                for position, ordered_id in enumerate(source_order_ids):
                    connection.execute(
                        "UPDATE cards SET position = ? WHERE id = ?",
                        (position, ordered_id),
                    )
            for position, ordered_id in enumerate(ordered_ids):
                connection.execute(
                    "UPDATE cards SET position = ? WHERE id = ?",
                    (position, ordered_id),
                )
        return card_response(get_owned_card(connection, board["id"], card_id))

    application.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return application


app = create_app()
