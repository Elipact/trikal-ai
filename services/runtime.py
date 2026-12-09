"""Switches the owner can change in the Setup tab without restarting the server.

They override the matching environment settings (ENABLE_MEDIA, ENABLE_URL_INGESTION,
BOOK_HUNTER_ENABLED, BOOK_HUNTER_ALLOW_NONCOMMERCIAL, MAX_UPLOAD_BYTES) once set; until then the environment value applies. Stored in owner_settings.
"""
from __future__ import annotations

import dataclasses
import sqlite3

from core import db
from core.config import Settings

SWITCHES = {
    "enable_media": "rt_enable_media",
    "enable_url_ingestion": "rt_enable_url_ingestion",
    "book_hunter_enabled": "rt_book_hunter_enabled",
    "book_hunter_allow_noncommercial": "rt_book_hunter_allow_nc",
    "book_hunter_allow_no_derivatives": "rt_book_hunter_allow_nd",
}
UPLOAD_KEY = "rt_max_upload_mb"
UPLOAD_MB_RANGE = (1, 200)


def _get(conn: sqlite3.Connection, owner_id: str, key: str) -> str | None:
    row = db.one(conn, "SELECT value FROM owner_settings WHERE owner_id=? AND key=?", (owner_id, key))
    return row["value"] if row else None


def effective(conn: sqlite3.Connection, settings: Settings, owner_id: str | None = None) -> Settings:
    owner_id = owner_id or db.local_owner_id(conn)
    changes = {}
    for field, key in SWITCHES.items():
        v = _get(conn, owner_id, key)
        if v is not None:
            changes[field] = v == "1"
    mb = _get(conn, owner_id, UPLOAD_KEY)
    if mb is not None and mb.isdigit():
        changes["max_upload_bytes"] = int(mb) * 1_000_000
    return dataclasses.replace(settings, **changes) if changes else settings


def set_value(conn: sqlite3.Connection, owner_id: str, key: str, value: str) -> None:
    conn.execute("""INSERT INTO owner_settings(owner_id,key,value,updated_at) VALUES(?,?,?,?)
                    ON CONFLICT(owner_id,key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
                 (owner_id, key, value, db.now()))
