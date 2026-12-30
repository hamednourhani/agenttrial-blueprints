"""Metrics stage: how big the code is and how it is shaped. Never gates, never fails the run.

`baseline` (files and lines of everything under `code/`) is always there. `go_ast` holds the
function and file numbers read with Go's own parser (`astmetrics.go`); if the parser cannot run,
`available` is false and `error` says why, and the stage still passes.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from astsummary import summarize

SKIP = {".git", "build", "node_modules", "target", "bin", "obj", ".gradle", "__pycache__", "vendor"}
HELPER = Path(__file__).with_name("astmetrics.go")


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


def go_ast(code: Path) -> dict:
    try:
        proc = subprocess.run(
            ["go", "run", str(HELPER), str(code)],
            capture_output=True, text=True, timeout=120, check=False,
        )  # fmt: skip
        if proc.returncode != 0:
            return {"available": False, "error": (proc.stderr or "go run failed").strip()[-400:]}
        return {"available": True, "values": summarize(json.loads(proc.stdout)), "error": None}
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return {"available": False, "error": f"{type(exc).__name__}: {exc}"[:400]}


def main() -> None:
    ws = Path(os.environ.get("AGENTTRIAL_WORKSPACE", "/workspace"))
    code = ws / "code"
    details = {**baseline(code), "go_ast": go_ast(code)}
    doc = {"status": "pass", "summary": "metrics collected", "details": details}
    out = Path(os.environ.get("AGENTTRIAL_RESULT_DIR", "/result"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
