"""Metrics stage: how big the code is and how it is shaped. Never gates, never fails the run.

`baseline` (files and lines of everything under `code/`) is always there. `typescript_scan` holds
function and file numbers found by scanning the text (`tsscan.py`; an approximation, not a
parser: `approximate` is true). If the scan fails, `available` is false and `error` says why,
and the stage still passes.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import tsscan
from astsummary import summarize

SKIP = {".git", "build", "node_modules", "target", "bin", "obj", ".gradle", "__pycache__", "dist"}


def baseline(code: Path) -> dict:
    files = lines = 0
    by_ext: dict[str, int] = {}
    for path in sorted(code.rglob("*")):
        if not path.is_file() or SKIP & set(path.relative_to(code).parts):
            continue
        files += 1
        by_ext[path.suffix or "(none)"] = by_ext.get(path.suffix or "(none)", 0) + 1
        try:
            lines += len(path.read_text(encoding="utf-8").splitlines())
        except UnicodeDecodeError:
            continue
    return {"total_files": files, "total_lines": lines, "files_by_extension": by_ext}


def typescript_scan(code: Path) -> dict:
    try:
        raw = tsscan.scan(code)
        return {
            "available": True, "approximate": True, "method": "text scan, not a parser",
            "values": summarize(raw), "error": None,
        }  # fmt: skip
    except Exception as exc:  # a side measurement must never fail the run
        return {"available": False, "approximate": True, "error": f"{type(exc).__name__}: {exc}"[:400]}


def main() -> None:
    ws = Path(os.environ.get("AGENTTRIAL_WORKSPACE", "/workspace"))
    code = ws / "code"
    details = {**baseline(code), "typescript_scan": typescript_scan(code)}
    doc = {"status": "pass", "summary": "metrics collected", "details": details}
    out = Path(os.environ.get("AGENTTRIAL_RESULT_DIR", "/result"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
