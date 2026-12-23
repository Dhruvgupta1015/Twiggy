"""Persistent, user-scoped chat history for Genie.

History is stored server-side so that tool results (including confirmation ids) survive
between turns, and so a client cannot forge earlier tool results. Every query filters by
user_id, so one user can never read another user's conversation.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

KINDS = ("user_text", "assistant_text", "tool_call", "tool_result")


def save(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    conversation_id: str,
    turn_id: str,
    kind: str,
    payload: dict[str, Any],
) -> None:
    if kind not in KINDS:
        raise ValueError(f"unknown history kind {kind!r}")
    conn.execute(
        """
        INSERT INTO chat_messages (user_id, conversation_id, turn_id, kind, payload, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            conversation_id,
            turn_id,
            kind,
            json.dumps(payload, ensure_ascii=False),
            datetime.now(timezone.utc).isoformat(),
        ),
    )


def load(conn: sqlite3.Connection, *, user_id: str, conversation_id: str, limit: int) -> list[dict[str, Any]]:
    """Return the most recent history items, oldest first.

    The window always starts at a user message, so a tool call is never separated from
    the user turn it belongs to. Models reject an unpaired function response.
    """
    rows = conn.execute(
        """
        SELECT kind, payload FROM (
            SELECT id, kind, payload FROM chat_messages
            WHERE user_id = ? AND conversation_id = ?
            ORDER BY id DESC LIMIT ?
        ) ORDER BY id ASC
        """,
        (user_id, conversation_id, limit),
    ).fetchall()
    items = [{"kind": row["kind"], **json.loads(row["payload"])} for row in rows]
    for index, item in enumerate(items):
        if item["kind"] == "user_text":
            return items[index:]
    return []
