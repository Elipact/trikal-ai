"""Out-of-process text extraction for binary document formats.

Run as:  python -m services.extract_worker <path> <original filename>
Prints one JSON object on stdout: {"sections": [[locator, text], ...]} or
{"error": {"code": ..., "message": ...}}. The parent enforces a time limit and
is not harmed if a crafted file crashes or hangs this process.
"""
from __future__ import annotations

import json
import pathlib
import sys


def main(argv: list[str]) -> int:
    from core.errors import ApiError
    from services import knowledge
    try:
        data = pathlib.Path(argv[1]).read_bytes()
        out = {"sections": knowledge.extract(argv[2], data)}
    except ApiError as exc:
        out = {"error": {"code": exc.code, "message": exc.message}}
    except Exception as exc:  # never leak a traceback to the caller
        out = {"error": {"code": "corrupt", "message": f"Parser failed ({type(exc).__name__})"}}
    sys.stdout.buffer.write(json.dumps(out).encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
