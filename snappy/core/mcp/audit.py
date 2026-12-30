"""Persist MCP client credentials and request metadata without tool payloads."""

import hashlib
import secrets
import sqlite3
from collections.abc import Callable
from contextlib import closing, contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic
from uuid import uuid4

from loguru import logger

_current_request: ContextVar[str] = ContextVar("mcp_audit_request", default="")


class McpStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _connection(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0.15)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS clients (name TEXT PRIMARY KEY, digest TEXT UNIQUE)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, date TEXT, "
                "client TEXT, tool TEXT, status TEXT, elapsed_ms INTEGER)"
            )
            yield db

    def clients(self) -> list[str]:
        with self._connection() as db:
            return [row[0] for row in db.execute("SELECT name FROM clients ORDER BY name")]

    def issue(self, name: str) -> str:
        token = secrets.token_urlsafe(32)
        with self._connection() as db:
            db.execute(
                "INSERT INTO clients VALUES (?, ?) "
                "ON CONFLICT(name) DO UPDATE SET digest=excluded.digest",
                (name, self._digest(token)),
            )
        return token

    def revoke(self, name: str):
        with self._connection() as db:
            db.execute("DELETE FROM clients WHERE name = ?", (name,))

    @staticmethod
    def _digest(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def authenticate(self, token: str) -> str | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT name FROM clients WHERE digest = ?", (self._digest(token),)
            ).fetchone()
            return row[0] if row else None

    def start(self, client: str, tool: str) -> str:
        now = datetime.now(timezone.utc)
        identifier = uuid4().hex
        with self._connection() as db:
            db.execute(
                "DELETE FROM requests WHERE date < ?", ((now - timedelta(days=90)).isoformat(),)
            )
            db.execute(
                "INSERT INTO requests VALUES (?, ?, ?, ?, 'running', NULL)",
                (identifier, now.isoformat(timespec="seconds"), client, tool),
            )
        return identifier

    def finish(self, identifier: str, status: str, elapsed_ms: int):
        with self._connection() as db:
            db.execute(
                "UPDATE requests SET status = ?, elapsed_ms = ? WHERE id = ?",
                (status, elapsed_ms, identifier),
            )

    def clear_requests(self):
        """Delete the recorded MCP request history without changing client credentials."""
        with self._connection() as db:
            db.execute("DELETE FROM requests")

    def requests(self, *, exclude_id: str = "") -> list[tuple]:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
        with self._connection() as db:
            return db.execute(
                "SELECT date, client, tool, status, elapsed_ms FROM requests "
                "WHERE date >= ? AND id != ? ORDER BY rowid DESC LIMIT 500",
                (cutoff, exclude_id),
            ).fetchall()

    def activity_rows(self) -> list[tuple]:
        """Read the visible audit window, excluding the request performing the query."""
        return self.requests(exclude_id=_current_request.get())


def record_request(
    store: McpStore, client: str, tool: str, action: Callable[..., dict], *args
) -> dict:
    """Track duration and outcome without storing arguments or results."""
    started = monotonic()
    identifier = store.start(client, tool)
    token = _current_request.set(identifier)
    status = "failed"
    try:
        result = action(*args)
        if result.get("status") == "cancelled":
            status = "cancelled"
        else:
            status = "partial" if result.get("partial") else "completed"
        return result
    finally:
        _current_request.reset(token)
        try:
            store.finish(identifier, status, round((monotonic() - started) * 1000))
        except (OSError, sqlite3.Error) as error:
            logger.warning("Could not finalize MCP request history ({})", type(error).__name__)
