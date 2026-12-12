"""Keyset (cursor) pagination on the list routes: every item exactly once, newest first, stable when rows are added
between pages, old plain-list responses unchanged, bad cursors refused."""
import pytest

from core import paging


def upload(client, i):
    r = client.post("/api/v1/sources", files={"file": (f"n{i}.txt", f"note number {i} about Shani".encode())},
                    data={"title": f"Note {i}"})
    assert r.status_code in (200, 201, 202), r.text


def walk(client, path, size):
    seen, cursor = [], None
    for _ in range(50):
        params = {"page_size": size} | ({"cursor": cursor} if cursor else {})
        r = client.get(path, params=params)
        assert r.status_code == 200, r.text
        body = r.json()
        seen += body["items"]
        cursor = body["next_cursor"]
        if not cursor:
            return seen
    raise AssertionError("pagination did not end")


def test_cursor_round_trip_and_bad_cursors():
    c = paging.encode("2026-12-13T01:00:00Z", "abc")
    assert paging.decode(c) == ("2026-12-13T01:00:00Z", "abc")
    for bad in ("!!!", paging.encode("x", "y")[:-3] + "A", "WzEsMl0"):   # junk, truncated, [1,2]
        with pytest.raises(Exception):
            paging.decode(bad)


def test_chats_page_through_every_item_once(client):
    ids = [client.post("/api/v1/assistant/chats", json={}).json()["id"] for _ in range(7)]
    seen = walk(client, "/api/v1/assistant/chats", 3)
    assert sorted(c["id"] for c in seen) == sorted(ids) and len(seen) == 7
    keys = [(c["updated_at"], c["id"]) for c in seen]
    assert keys == sorted(keys, reverse=True)
    # without paging parameters the old plain list comes back
    assert isinstance(client.get("/api/v1/assistant/chats").json(), list)


def test_new_rows_between_pages_do_not_shift_later_pages(client):
    for _ in range(5):
        client.post("/api/v1/assistant/chats", json={})
    first = client.get("/api/v1/assistant/chats", params={"page_size": 2}).json()
    client.post("/api/v1/assistant/chats", json={})          # a newer row appears
    rest = walk_from(client, first["next_cursor"])
    assert len(first["items"]) + len(rest) == 5                # the new row is not mixed into older pages
    assert not {c["id"] for c in first["items"]} & {c["id"] for c in rest}


def walk_from(client, cursor):
    out = []
    while cursor:
        body = client.get("/api/v1/assistant/chats", params={"cursor": cursor, "page_size": 2}).json()
        out += body["items"]
        cursor = body["next_cursor"]
    return out


def test_sources_and_jobs_page(client):
    for i in range(4):
        upload(client, i)
    plain = client.get("/api/v1/sources").json()
    paged = walk(client, "/api/v1/sources", 3)
    assert [s["id"] for s in paged] == [s["id"] for s in sorted(plain, key=lambda s: (s["created_at"], s["id"]), reverse=True)]
    jobs = walk(client, "/api/v1/ingestion-jobs", 3)
    assert len(jobs) == len(client.get("/api/v1/ingestion-jobs", params={"limit": 200}).json())


@pytest.mark.parametrize("params", [{"cursor": "not-a-cursor"}, {"page_size": 0}, {"page_size": 201}])
def test_bad_paging_input_is_a_clear_422(client, params):
    r = client.get("/api/v1/assistant/chats", params=params | ({"page_size": 5} if "cursor" in params else {}))
    assert r.status_code == 422
    assert r.json()["error"]["field"] in ("cursor", "page_size")
