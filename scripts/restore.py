"""Restore a TRIKAL AI backup. STOP THE SERVER FIRST.

    .venv/Scripts/python -m scripts.restore <backup folder> [--to <database path>]

The target defaults to TRIKAL_DB (or data/private/trikal.sqlite3). Whatever is at the target now
is moved aside to "<database>.pre-restore-<timestamp>"; nothing is deleted. The backup is checked
against its manifest first and refused if anything differs.
"""
from __future__ import annotations

import json
import pathlib
import sys

from core.config import Settings
from services import backup


def main(argv: list[str]) -> int:
    args = argv[1:]
    target = None
    if "--to" in args:
        i = args.index("--to")
        if i + 1 >= len(args):
            print(__doc__)
            return 2
        target = pathlib.Path(args[i + 1])
        del args[i:i + 2]
    if len(args) != 1:
        print(__doc__)
        return 2
    target = target or Settings.from_env().db_path
    try:
        print(json.dumps(backup.restore(pathlib.Path(args[0]), target), indent=2))
    except backup.BackupError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
