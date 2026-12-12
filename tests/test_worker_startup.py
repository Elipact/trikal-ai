"""Workers survive a locked database at start-up (seen on the live server: during a redeploy the old container
still held the file, recovery raised 'database is locked' and the worker thread ended, so queued books never ran)."""
import sqlite3
import threading

import pytest

from core import db
from services import ingestion


def test_retry_locked_waits_until_the_lock_is_gone():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise sqlite3.OperationalError("database is locked")

    assert db.retry_locked(flaky, threading.Event(), first_wait=0.01) is True
    assert len(calls) == 3


def test_retry_locked_stops_on_stop_event_and_raises_other_errors():
    stop = threading.Event()
    stop.set()
    assert db.retry_locked(lambda: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")), stop) is False
    with pytest.raises(sqlite3.OperationalError):
        db.retry_locked(lambda: (_ for _ in ()).throw(sqlite3.OperationalError("no such table: x")), threading.Event())


def test_ingestion_worker_keeps_running_after_a_locked_start(settings, monkeypatch):
    db.migrate(settings.db_path)
    calls = {"recover": 0, "pending": 0}

    def recover(_s):
        calls["recover"] += 1
        if calls["recover"] < 2:
            raise sqlite3.OperationalError("database is locked")
        return 0

    def pending(_s):
        calls["pending"] += 1
        return 0

    monkeypatch.setattr(ingestion, "recover_interrupted", recover)
    monkeypatch.setattr(ingestion, "run_pending", pending)
    monkeypatch.setattr(db, "retry_locked", lambda fn, ev, first_wait=0.01, max_wait=0.05:
                        _orig(fn, ev, 0.01, 0.05))
    w = ingestion.Worker(settings, poll_seconds=0.01)
    w.start()
    for _ in range(200):
        if calls["pending"] >= 2:
            break
        threading.Event().wait(0.01)
    w.stop()
    w.join(2)
    assert calls["recover"] == 2 and calls["pending"] >= 2


_orig = db.retry_locked
