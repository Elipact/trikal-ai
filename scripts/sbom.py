"""Write a software bill of materials for the installed environment.

    .venv/Scripts/python -m scripts.sbom            # writes docs/security/sbom.json

Lists every installed distribution with its version and the licence it declares in its own
metadata. Declared licences are not legal advice and are not checked against the code.
"""
from __future__ import annotations

import json
import pathlib
import sys
from datetime import datetime, timezone
from importlib import metadata

OUT = pathlib.Path(__file__).resolve().parents[1] / "docs" / "security" / "sbom.json"
DEV_ONLY = {"pytest", "pluggy", "iniconfig", "pygments", "packaging", "httpx", "httpcore", "h11", "certifi",
            "idna", "anyio", "colorama", "pip"}


def components() -> list[dict]:
    out = []
    for dist in metadata.distributions():
        m = dist.metadata
        name = m["Name"]
        if not name:
            continue
        classifiers = [c.split("::")[-1].strip() for c in (m.get_all("Classifier") or []) if c.startswith("License")]
        licence = m.get("License-Expression") or "; ".join(classifiers) or (m.get("License") or "").split("\n")[0][:80]
        out.append({"name": name, "version": m["Version"], "license_declared": licence or "not declared",
                    "scope": "test" if name.lower() in DEV_ONLY else "runtime"})
    return sorted(out, key=lambda c: c["name"].lower())


def main() -> int:
    comps = components()
    doc = {"format": "trikal-sbom-1", "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
           "python": sys.version.split()[0], "components": comps,
           "note": "Licences are as declared by each package. pyswisseph is AGPL-3.0: see LICENSES.md."}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print(f"{len(comps)} components -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
