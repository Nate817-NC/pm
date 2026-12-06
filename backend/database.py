import sqlite3
import uuid
from pathlib import Path

SCHEMA_VERSION = 2
FIXED_COLUMNS = (
    ("backlog", "Backlog"),
    ("discovery", "Discovery"),
    ("progress", "In Progress"),
    ("review", "Review"),
    ("done", "Done"),
)
COLUMN_KEYS = tuple(key for key, _title in FIXED_COLUMNS)

CREATE_TABLES = (
    """
    CREATE TABLE users (
      id TEXT PRIMARY KEY NOT NULL,
      username TEXT NOT NULL COLLATE NOCASE UNIQUE
        CHECK (length(trim(username)) > 0),
      created_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )
    """,
    """
    CREATE TABLE boards (
      id TEXT PRIMARY KEY NOT NULL,
      user_id TEXT NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
      title TEXT NOT NULL DEFAULT 'My Board'
        CHECK (length(trim(title)) > 0),
      created_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )
    """,
    f"""
    CREATE TABLE board_columns (
      id TEXT PRIMARY KEY NOT NULL,
      board_id TEXT NOT NULL REFERENCES boards(id) ON DELETE CASCADE,
      column_key TEXT NOT NULL
        CHECK (column_key IN ({", ".join(f"'{key}'" for key in COLUMN_KEYS)})),
      position INTEGER NOT NULL CHECK (position BETWEEN 0 AND 4),
      title TEXT NOT NULL CHECK (length(trim(title)) > 0),
      created_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      UNIQUE (board_id, column_key),
      UNIQUE (board_id, position)
    )
    """,
    """
    CREATE TABLE cards (
      id TEXT PRIMARY KEY NOT NULL,
      column_id TEXT NOT NULL REFERENCES board_columns(id) ON DELETE CASCADE,
      title TEXT NOT NULL CHECK (length(trim(title)) > 0),
      details TEXT NOT NULL DEFAULT '',
      position INTEGER NOT NULL CHECK (position >= 0),
      created_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      UNIQUE (column_id, position)
    )
    """,
)

CONVERSATION_TABLES = (
    """
    CREATE TABLE conversations (
      id TEXT PRIMARY KEY NOT NULL,
      user_id TEXT NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
      created_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )
    """,
    """
    CREATE TABLE conversation_messages (
      id TEXT PRIMARY KEY NOT NULL,
      conversation_id TEXT NOT NULL
        REFERENCES conversations(id) ON DELETE CASCADE,
      role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
      content TEXT NOT NULL,
      position INTEGER NOT NULL CHECK (position >= 0),
      created_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      UNIQUE (conversation_id, position)
    )
    """,
)


def connect_database(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path, timeout=5, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def initialize_database(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = connect_database(path)
    try:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(
                f"Database schema version {version} is newer than supported "
                f"version {SCHEMA_VERSION}."
            )
        if version == SCHEMA_VERSION:
            return

        with connection:
            connection.execute("BEGIN IMMEDIATE")
            if version == 0:
                for statement in CREATE_TABLES:
                    connection.execute(statement)

                user_id = str(uuid.uuid4())
                board_id = str(uuid.uuid4())
                connection.execute(
                    "INSERT INTO users (id, username) VALUES (?, ?)",
                    (user_id, "user"),
                )
                connection.execute(
                    "INSERT INTO boards (id, user_id, title) VALUES (?, ?, ?)",
                    (board_id, user_id, "My Board"),
                )
                for position, (column_key, title) in enumerate(FIXED_COLUMNS):
                    connection.execute(
                        """
                        INSERT INTO board_columns
                            (id, board_id, column_key, position, title)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (str(uuid.uuid4()), board_id, column_key, position, title),
                    )

            if version in (0, 1):
                for statement in CONVERSATION_TABLES:
                    connection.execute(statement)

            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    finally:
        connection.close()
