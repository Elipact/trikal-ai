"""Import a prototype v0.1 `trikal.sqlite3` into the current TRIKAL AI database.

    .venv/Scripts/python -m scripts.import_v01_db C:/path/to/trikal.sqlite3

The target database comes from TRIKAL_DB (default data/private/trikal.sqlite3).
The legacy file is read-only and left untouched. Nothing is committed if any
row fails to import.
"""
from __future__ import annotations

import json
import sys

from core import db
from core.config import Settings
from services.legacy_import import LegacyImportError, import_v01


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    settings = Settings.from_env()
    db.migrate(settings.db_path)
    conn = db.connect(settings.db_path)
    try:
        report = import_v01(conn, db.local_owner_id(conn), argv[1])
        conn.commit()
    except (LegacyImportError, Exception) as exc:
        conn.rollback()
        print(f"Import failed, nothing was written: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
