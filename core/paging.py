"""Keyset (cursor) pagination for newest-first lists.

A cursor is the (sort value, id) of the last item already returned, base64url-encoded JSON. It is opaque to
clients and carries no secret: it only says where the next page starts. Keyset paging stays correct when rows are
added between requests (no item is skipped or repeated because of an offset shift)."""
from __future__ import annotations

import base64
import json
import sqlite3

from core import db
from core.errors import invalid

MAX_PAGE = 200


def encode(sort_value: str, row_id: str) -> str:
    raw = json.dumps([sort_value, row_id], separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode(cursor: str) -> tuple[str, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise invalid("The cursor is not valid; start again without one", "cursor") from exc
    if not (isinstance(value, list) and len(value) == 2 and all(isinstance(v, str) for v in value)):
        raise invalid("The cursor is not valid; start again without one", "cursor")
    return value[0], value[1]


def page(conn: sqlite3.Connection, select_sql: str, params: tuple, sort_col: str, id_col: str,
         page_size: int, cursor: str | None, sort_key: str | None = None, id_key: str = "id") -> dict:
    """Run `select_sql` (which must end in a WHERE clause, without ORDER BY or LIMIT) newest-first, one page at a
    time. Returns {"items": [...], "next_cursor": str | None}."""
    if not 1 <= page_size <= MAX_PAGE:
        raise invalid(f"page_size must be 1 to {MAX_PAGE}", "page_size")
    sql, args = select_sql, list(params)
    if cursor:
        after_value, after_id = decode(cursor)
        sql += f" AND ({sort_col} < ? OR ({sort_col} = ? AND {id_col} < ?))"
        args += [after_value, after_value, after_id]
    sql += f" ORDER BY {sort_col} DESC, {id_col} DESC LIMIT ?"
    rows = db.rows(conn, sql, tuple(args) + (page_size + 1,))
    more = len(rows) > page_size
    rows = rows[:page_size]
    last = rows[-1] if rows else None
    key = sort_key or sort_col.split(".")[-1]
    return {"items": rows, "next_cursor": encode(last[key], last[id_key]) if more and last else None}
