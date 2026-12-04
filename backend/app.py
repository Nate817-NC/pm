import json
import os
import secrets
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)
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
ChatText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)
]
CardId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
OPENROUTER_MODEL = "nvidia/nemotron-3.5-super-vl:free"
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


class AIChatRequest(BaseModel):
    message: ChatText


# The AI response models are sent to the provider as a strict JSON schema:
# every property is required and none has a default. Optional values are
# expressed as required, nullable fields.
class CreateCardUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["create"]
    column_id: CardId
    title: BoardTitle
    details: CardDetails


class EditCardUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["edit"]
    card_id: CardId
    title: BoardTitle | None
    details: CardDetails | None

    @model_validator(mode="after")
    def require_edit_field(self) -> "EditCardUpdate":
        if self.title is None and self.details is None:
            raise ValueError("Edit update requires title or details")
        return self


class MoveCardUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["move"]
    card_id: CardId
    column_id: CardId
    position: int = Field(ge=0)


class DeleteCardUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["delete"]
    card_id: CardId


AIUpdate = (
    CreateCardUpdate
    | EditCardUpdate
    | MoveCardUpdate
    | DeleteCardUpdate
)


class StructuredAIResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1),
    ]
    updates: list[AIUpdate]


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


def get_board_response(
    connection: sqlite3.Connection,
    board: sqlite3.Row,
) -> dict[str, object]:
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
        board_columns.append({
            **dict(column),
            "cards": [card_response(card) for card in cards],
        })
    return {
        "id": board["id"],
        "title": board["title"],
        "columns": board_columns,
    }


# Card mutations shared by the HTTP routes and AI updates. Callers run them
# inside a transaction; each verifies that the IDs belong to the board.
def column_card_ids(connection: sqlite3.Connection, column_id: str) -> list[str]:
    rows = connection.execute(
        "SELECT id FROM cards WHERE column_id = ? ORDER BY position",
        (column_id,),
    ).fetchall()
    return [row["id"] for row in rows]


def place_cards(
    connection: sqlite3.Connection, column_id: str, card_ids: list[str]
) -> None:
    for position, card_id in enumerate(card_ids):
        connection.execute(
            "UPDATE cards SET column_id = ?, position = ? WHERE id = ?",
            (column_id, position, card_id),
        )


def insert_card(
    connection: sqlite3.Connection,
    board_id: str,
    column_id: str,
    title: str,
    details: str,
) -> str:
    get_owned_column(connection, board_id, column_id)
    card_id = str(uuid.uuid4())
    connection.execute(
        """
        INSERT INTO cards (id, column_id, title, details, position)
        VALUES (?, ?, ?, ?,
            (SELECT coalesce(max(position) + 1, 0) FROM cards WHERE column_id = ?))
        """,
        (card_id, column_id, title, details, column_id),
    )
    return card_id


def update_card(
    connection: sqlite3.Connection,
    board_id: str,
    card_id: str,
    title: str,
    details: str,
) -> None:
    get_owned_card(connection, board_id, card_id)
    connection.execute(
        """
        UPDATE cards
        SET title = ?, details = ?,
            updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
        WHERE id = ?
        """,
        (title, details, card_id),
    )


def remove_card(connection: sqlite3.Connection, board_id: str, card_id: str) -> None:
    card = get_owned_card(connection, board_id, card_id)
    connection.execute("DELETE FROM cards WHERE id = ?", (card_id,))
    place_cards(connection, card["column_id"], column_card_ids(connection, card["column_id"]))


def relocate_card(
    connection: sqlite3.Connection,
    board_id: str,
    card_id: str,
    column_id: str,
    position: int,
) -> None:
    card = get_owned_card(connection, board_id, card_id)
    get_owned_column(connection, board_id, column_id)
    source_column_id = card["column_id"]
    source_ids = [
        other_id
        for other_id in column_card_ids(connection, source_column_id)
        if other_id != card_id
    ]
    destination_ids = (
        source_ids.copy()
        if column_id == source_column_id
        else column_card_ids(connection, column_id)
    )
    if position > len(destination_ids):
        raise HTTPException(status_code=422, detail="Position is outside the column")
    destination_ids.insert(position, card_id)

    # Positions are unique per column, so first shift every affected card
    # above any final position, then write the final 0..n-1 order.
    offset = len(source_ids) + len(destination_ids) + 1
    connection.execute(
        "UPDATE cards SET position = position + ? WHERE column_id IN (?, ?)",
        (offset, source_column_id, column_id),
    )
    if column_id != source_column_id:
        place_cards(connection, source_column_id, source_ids)
    place_cards(connection, column_id, destination_ids)


def apply_ai_update(
    connection: sqlite3.Connection,
    board_id: str,
    update: AIUpdate,
) -> None:
    match update:
        case CreateCardUpdate():
            insert_card(
                connection, board_id, update.column_id, update.title, update.details
            )
        case EditCardUpdate():
            card = get_owned_card(connection, board_id, update.card_id)
            update_card(
                connection,
                board_id,
                update.card_id,
                card["title"] if update.title is None else update.title,
                card["details"] if update.details is None else update.details,
            )
        case MoveCardUpdate():
            relocate_card(
                connection, board_id, update.card_id, update.column_id, update.position
            )
        case DeleteCardUpdate():
            remove_card(connection, board_id, update.card_id)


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
        # Without SESSION_SECRET, sessions last until the server restarts.
        secret_key=os.getenv("SESSION_SECRET") or secrets.token_urlsafe(32),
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
        return get_board_response(connection, get_user_board(connection, username))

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
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            card_id = insert_card(
                connection, board["id"], column_id, body.title, body.details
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
            update_card(connection, board["id"], card_id, body.title, body.details)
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
            remove_card(connection, board["id"], card_id)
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
            relocate_card(
                connection, board["id"], card_id, body.column_id, body.position
            )
        return card_response(get_owned_card(connection, board["id"], card_id))

    @application.post("/api/ai/chat")
    def ai_chat(
        body: AIChatRequest,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, object]:
        username = require_user(request)
        board = get_user_board(connection, username)
        board_json = get_board_response(connection, board)

        history_rows = connection.execute(
            """
            SELECT messages.role, messages.content
            FROM conversation_messages AS messages
            JOIN conversations AS conversations
              ON conversations.id = messages.conversation_id
            JOIN users ON users.id = conversations.user_id
            WHERE users.username = ?
            ORDER BY messages.position DESC
            LIMIT 30
            """,
            (username,),
        ).fetchall()
        history = [
            {"role": row["role"], "content": row["content"]}
            for row in reversed(history_rows)
        ]

        messages = [
            {
                "role": "system",
                "content": (
                    "You manage a Kanban board. Return a JSON object with "
                    "'message' and 'updates'. Use only create, edit, move, and "
                    "delete operations. Do not rename or add columns. "
                    "Use card and column IDs from the current board JSON. "
                    "In an edit, set title or details to null to keep it "
                    "unchanged.\n\nCurrent board JSON:\n"
                    + json.dumps(board_json, ensure_ascii=False)
                ),
            },
            *history,
            {"role": "user", "content": body.message},
        ]

        try:
            raw_response = OpenRouterService(
                model=OPENROUTER_MODEL,
                timeout_seconds=OPENROUTER_TIMEOUT_SECONDS,
            ).ask_structured(
                messages=messages,
                response_schema=StructuredAIResponse.model_json_schema(),
            )
            structured = StructuredAIResponse.model_validate(raw_response)
        except OpenRouterError as error:
            raise HTTPException(status_code=error.status_code, detail=error.detail)
        except ValidationError as error:
            raise HTTPException(
                status_code=502,
                detail="OpenRouter returned invalid structured board updates",
            ) from error

        with connection:
            connection.execute("BEGIN IMMEDIATE")
            board = get_user_board(connection, username)
            conversation = connection.execute(
                """
                SELECT conversations.id
                FROM conversations
                JOIN users ON users.id = conversations.user_id
                WHERE users.username = ?
                """,
                (username,),
            ).fetchone()
            if conversation is None:
                conversation_id = str(uuid.uuid4())
                user_row = connection.execute(
                    "SELECT id FROM users WHERE username = ?",
                    (username,),
                ).fetchone()
                connection.execute(
                    "INSERT INTO conversations (id, user_id) VALUES (?, ?)",
                    (conversation_id, user_row["id"]),
                )
            else:
                conversation_id = conversation["id"]

            try:
                for update in structured.updates:
                    apply_ai_update(connection, board["id"], update)
            except HTTPException as error:
                raise HTTPException(
                    status_code=502,
                    detail=(
                        "The AI proposed an invalid board change; "
                        "nothing was changed."
                    ),
                ) from error

            next_position = connection.execute(
                "SELECT coalesce(max(position) + 1, 0) "
                "FROM conversation_messages WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()[0]
            connection.execute(
                """
                INSERT INTO conversation_messages
                    (id, conversation_id, role, content, position)
                VALUES (?, ?, 'user', ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    conversation_id,
                    body.message,
                    next_position,
                ),
            )
            connection.execute(
                """
                INSERT INTO conversation_messages
                    (id, conversation_id, role, content, position)
                VALUES (?, ?, 'assistant', ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    conversation_id,
                    structured.message,
                    next_position + 1,
                ),
            )
            connection.execute(
                """
                UPDATE conversations
                SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE id = ?
                """,
                (conversation_id,),
            )

        refreshed_board = get_board_response(
            connection,
            get_user_board(connection, username),
        )
        persisted_history = connection.execute(
            """
            SELECT messages.role, messages.content
            FROM conversation_messages AS messages
            JOIN conversations ON conversations.id = messages.conversation_id
            JOIN users ON users.id = conversations.user_id
            WHERE users.username = ?
            ORDER BY messages.position
            """,
            (username,),
        ).fetchall()
        return {
            "message": structured.message,
            "updates_applied": len(structured.updates),
            "board": refreshed_board,
            "history": [
                {"role": row["role"], "content": row["content"]}
                for row in persisted_history
            ],
        }

    @application.get("/api/ai/chat/history")
    def ai_chat_history(
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, list[dict[str, str]]]:
        username = require_user(request)
        rows = connection.execute(
            """
            SELECT messages.role, messages.content
            FROM conversation_messages AS messages
            JOIN conversations ON conversations.id = messages.conversation_id
            JOIN users ON users.id = conversations.user_id
            WHERE users.username = ?
            ORDER BY messages.position
            """,
            (username,),
        ).fetchall()
        return {
            "history": [
                {"role": row["role"], "content": row["content"]}
                for row in rows
            ],
        }

    application.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return application


app = create_app()
