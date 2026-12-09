"""Back up the TRIKAL AI data folder.

    .venv/Scripts/python -m scripts.backup create [folder]     make a backup (default: <data>/backups)
    .venv/Scripts/python -m scripts.backup list [folder]       list backups
    .venv/Scripts/python -m scripts.backup verify <backup>     check a backup against its manifest

Backups are not encrypted. See services/backup.py for exactly what they contain.
"""
from __future__ import annotations

import json
import pathlib
import sys

from core.config import Settings
from services import backup


def main(argv: list[str]) -> int:
    settings = Settings.from_env()
    if len(argv) >= 2 and argv[1] == "create":
        out = backup.create(settings, pathlib.Path(argv[2]) if len(argv) > 2 else None)
        print(json.dumps({k: out[k] for k in ("path", "created_at", "schema_version", "counts")}, indent=2))
        print(f"{len(out['files'])} file(s). NOT encrypted: keep this folder private.")
        return 0
    if len(argv) >= 2 and argv[1] == "list":
        root = pathlib.Path(argv[2]) if len(argv) > 2 else backup.default_root(settings)
        print(json.dumps(backup.list_backups(root), indent=2))
        return 0
    if len(argv) == 3 and argv[1] == "verify":
        result = backup.verify(pathlib.Path(argv[2]))
        print("OK" if result["ok"] else "FAILED: " + "; ".join(result["problems"]))
        return 0 if result["ok"] else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv))
    except backup.BackupError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
