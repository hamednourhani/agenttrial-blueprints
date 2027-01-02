"""Shared helpers for the Python stages of the chess duel: where things are, how a result and a JSON file are written."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def workspace() -> Path:
    return Path(os.environ.get("AGENTTRIAL_WORKSPACE", "/workspace"))


def result_dir() -> Path:
    return Path(os.environ.get("AGENTTRIAL_RESULT_DIR", "/result"))


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


def env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if raw not in ("", "true", "false"):
        raise ValueError(f"{name} must be true or false, not '{raw}'")
    return default if not raw else raw == "true"


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")


def write_result(
    status: str,
    summary: str,
    details: dict[str, Any] | None = None,
    usage: dict[str, Any] | None = None,
) -> None:
    doc: dict[str, Any] = {"status": status, "summary": summary[:1900]}
    if details:
        doc["details"] = details
    if usage:
        doc["usage"] = usage
    write_json(result_dir() / "result.json", doc)
