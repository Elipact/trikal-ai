"""The owner's book list: every title they want, where it stands, and which library sources cover it.

Statuses:
- in_library: the work asked for is in the library.
- stand_in:   an older public-domain edition or translation of the same work is in the library; the
              edition asked for is in copyright and can be bought and added.
- available:  a legal copy exists but has not been added (for example a very large set).
- to_buy:     in copyright; buy it, then upload it and link it here.
- unclear:    the legal status of the copies found is not confirmed.
- not_found:  no legal copy found, or the title could not be identified.

A status of in_library or stand_in is only shown as such while at least one linked source still
exists; if the owner deletes those books from the library the item reads "available" again.
No AI is involved anywhere here.
"""
from __future__ import annotations

import sqlite3

from core import db
from core.errors import invalid, not_found

STATUSES = ("in_library", "stand_in", "available", "to_buy", "unclear", "not_found")
HAVE = ("in_library", "stand_in")
MAX_ITEMS = 2000


def _clean(value: object, limit: int, field: str, required: bool = False) -> str:
    text = " ".join(str(value or "").split())
    if required and not text:
        raise invalid(f"{field} is required", field)
    if len(text) > limit:
        raise invalid(f"{field} is longer than {limit} characters", field)
    return text


def _item(conn: sqlite3.Connection, owner_id: str, item_id: str) -> dict:
    row = db.one(conn, "SELECT * FROM book_list_items WHERE id=? AND owner_id=?", (item_id, owner_id))
    if not row:
        raise not_found("Book list item")
    return row


def _public(row: dict, sources: list[dict]) -> dict:
    shown = row["status"] if row["status"] not in HAVE or sources else "available"
    return {"id": row["id"], "category": row["category"], "title": row["title"], "status": shown,
            "recorded_status": row["status"], "note": row["note"], "buy_from": row["buy_from"], "sources": sources,
            "updated_at": row["updated_at"]}


def _sources_by_item(conn: sqlite3.Connection, owner_id: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in db.rows(conn, "SELECT l.item_id, s.id, s.title FROM book_list_sources l JOIN sources s ON s.id=l.source_id "
                           "JOIN book_list_items i ON i.id=l.item_id WHERE i.owner_id=? AND s.owner_id=? ORDER BY s.title",
                     (owner_id, owner_id)):
        out.setdefault(r["item_id"], []).append({"id": r["id"], "title": r["title"]})
    return out


def listing(conn: sqlite3.Connection, owner_id: str) -> dict:
    links = _sources_by_item(conn, owner_id)
    categories: dict[str, dict] = {}
    totals = {s: 0 for s in STATUSES}
    for row in db.rows(conn, "SELECT * FROM book_list_items WHERE owner_id=? ORDER BY position, title", (owner_id,)):
        item = _public(row, links.get(row["id"], []))
        cat = categories.setdefault(row["category"], {"name": row["category"], "items": [], "counts": {s: 0 for s in STATUSES}})
        cat["items"].append(item)
        cat["counts"][item["status"]] += 1
        totals[item["status"]] += 1
    return {"categories": list(categories.values()), "totals": totals, "titles": sum(totals.values()),
            "statuses": list(STATUSES)}


def _match_sources(conn: sqlite3.Connection, owner_id: str, prefixes: list[str]) -> list[str]:
    """Library sources whose title starts with one of the given texts (how a list file names books)."""
    found: list[str] = []
    for prefix in prefixes:
        prefix = " ".join(str(prefix).split())
        if len(prefix) < 4:
            continue
        like = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        for r in db.rows(conn, "SELECT id FROM sources WHERE owner_id=? AND title LIKE ? ESCAPE '\\' ORDER BY title",
                         (owner_id, like)):
            if r["id"] not in found:
                found.append(r["id"])
    return found


def _set_links(conn: sqlite3.Connection, owner_id: str, item_id: str, source_ids: list[str]) -> None:
    for sid in source_ids:
        if not db.one(conn, "SELECT 1 AS x FROM sources WHERE id=? AND owner_id=?", (sid, owner_id)):
            raise not_found("Source")
    conn.execute("DELETE FROM book_list_sources WHERE item_id=?", (item_id,))
    conn.executemany("INSERT OR IGNORE INTO book_list_sources(item_id, source_id) VALUES(?,?)",
                     [(item_id, sid) for sid in dict.fromkeys(source_ids)])


def import_items(conn: sqlite3.Connection, owner_id: str, items: list[dict], replace: bool = False) -> dict:
    """Load a list (for example docs/book_list.json). Existing titles are updated, new ones added.
    With ``replace`` the titles that are not in the file are removed. ``sources`` on an item is a
    list of title beginnings; the matching library sources are linked."""
    if len(items) > MAX_ITEMS:
        raise invalid(f"At most {MAX_ITEMS} titles", "items")
    ts, seen, added, updated, linked = db.now(), set(), 0, 0, 0
    for position, raw in enumerate(items):
        category = _clean(raw.get("category"), 80, "category", required=True)
        title = _clean(raw.get("title"), 300, "title", required=True)
        status = raw.get("status") or "to_buy"
        if status not in STATUSES:
            raise invalid(f"status must be one of {STATUSES}", "status")
        note, buy_from = _clean(raw.get("note"), 1000, "note"), _clean(raw.get("buy_from"), 200, "buy_from")
        if (category, title) in seen:
            raise invalid(f"'{title}' is listed twice in '{category}'", "items")
        seen.add((category, title))
        existing = db.one(conn, "SELECT id FROM book_list_items WHERE owner_id=? AND category=? AND title=?",
                          (owner_id, category, title))
        if existing:
            item_id = existing["id"]
            conn.execute("UPDATE book_list_items SET position=?, status=?, note=?, buy_from=?, updated_at=? WHERE id=?",
                         (position, status, note, buy_from, ts, item_id))
            updated += 1
        else:
            item_id = db.new_id()
            conn.execute("INSERT INTO book_list_items(id,owner_id,category,position,title,status,note,buy_from,created_at,"
                         "updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (item_id, owner_id, category, position, title, status, note, buy_from, ts, ts))
            added += 1
        if "sources" in raw:
            ids = _match_sources(conn, owner_id, list(raw.get("sources") or []))
            _set_links(conn, owner_id, item_id, ids)
            linked += len(ids)
    removed = 0
    if replace:
        for row in db.rows(conn, "SELECT id, category, title FROM book_list_items WHERE owner_id=?", (owner_id,)):
            if (row["category"], row["title"]) not in seen:
                conn.execute("DELETE FROM book_list_items WHERE id=?", (row["id"],))
                removed += 1
    db.audit(conn, owner_id, "book_list.import", "book_list", owner_id,
             {"added": added, "updated": updated, "removed": removed, "links": linked})
    return {"added": added, "updated": updated, "removed": removed, "links": linked} | {"titles": listing(conn, owner_id)["titles"]}


def add_item(conn: sqlite3.Connection, owner_id: str, category: str, title: str, status: str = "to_buy",
             note: str = "", buy_from: str = "") -> dict:
    category, title = _clean(category, 80, "category", required=True), _clean(title, 300, "title", required=True)
    if status not in STATUSES:
        raise invalid(f"status must be one of {STATUSES}", "status")
    if db.one(conn, "SELECT 1 AS x FROM book_list_items WHERE owner_id=? AND category=? AND title=?", (owner_id, category, title)):
        raise invalid("That title is already in this category", "title", "duplicate")
    if conn.execute("SELECT COUNT(*) FROM book_list_items WHERE owner_id=?", (owner_id,)).fetchone()[0] >= MAX_ITEMS:
        raise invalid(f"At most {MAX_ITEMS} titles", "title")
    position = conn.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM book_list_items WHERE owner_id=?", (owner_id,)).fetchone()[0]
    item_id, ts = db.new_id(), db.now()
    conn.execute("INSERT INTO book_list_items(id,owner_id,category,position,title,status,note,buy_from,created_at,updated_at) "
                 "VALUES(?,?,?,?,?,?,?,?,?,?)", (item_id, owner_id, category, position, title, status,
                                                 _clean(note, 1000, "note"), _clean(buy_from, 200, "buy_from"), ts, ts))
    db.audit(conn, owner_id, "book_list.add", "book_list_item", item_id, {"category": category})
    return _public(_item(conn, owner_id, item_id), [])


def update_item(conn: sqlite3.Connection, owner_id: str, item_id: str, changes: dict) -> dict:
    """Change status, note, where to buy, or the linked library sources. Linking a source to a title
    that was not in the library marks it in_library (the owner has added their copy)."""
    row = _item(conn, owner_id, item_id)
    cols: dict[str, object] = {}
    if changes.get("status") is not None:
        if changes["status"] not in STATUSES:
            raise invalid(f"status must be one of {STATUSES}", "status")
        cols["status"] = changes["status"]
    if changes.get("note") is not None:
        cols["note"] = _clean(changes["note"], 1000, "note")
    if changes.get("buy_from") is not None:
        cols["buy_from"] = _clean(changes["buy_from"], 200, "buy_from")
    if changes.get("source_ids") is not None:
        ids = [str(x) for x in changes["source_ids"]]
        if len(ids) > 50:
            raise invalid("At most 50 library sources per title", "source_ids")
        _set_links(conn, owner_id, item_id, ids)
        if ids and "status" not in cols and row["status"] not in HAVE:
            cols["status"] = "in_library"
    if cols:
        cols["updated_at"] = db.now()
        conn.execute(f"UPDATE book_list_items SET {', '.join(k + '=?' for k in cols)} WHERE id=?", (*cols.values(), item_id))
    db.audit(conn, owner_id, "book_list.update", "book_list_item", item_id, {"fields": sorted(k for k in changes if changes[k] is not None)})
    return _public(_item(conn, owner_id, item_id), _sources_by_item(conn, owner_id).get(item_id, []))


def delete_item(conn: sqlite3.Connection, owner_id: str, item_id: str) -> dict:
    """Remove a title from the list. Books in the library are not touched."""
    _item(conn, owner_id, item_id)
    conn.execute("DELETE FROM book_list_items WHERE id=?", (item_id,))
    db.audit(conn, owner_id, "book_list.delete", "book_list_item", item_id, {})
    return {"deleted": item_id}
