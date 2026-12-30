"""How an answer is compared with a key. Pure functions: no files, no model, no network.

A key is a JSON object with a `rule`:
  location  `targets`: [{id, file, line, within?, scenario?}]. A finding hits a target when it names
            the same scenario, or the same file and a line within `within` lines. A key with no
            targets is a clean case: any finding is a false alarm.
  contains  `contains`: [words]; correct when the answer text holds every one (case ignored).
  choice    `answer`: text, `accept`?: [more texts]; correct when the answer equals one of them.
An answer is a JSON object with `findings` (a list of {issue, file, line, scenario, severity}) and
optionally `answer` (a string).
"""

from __future__ import annotations

import json
import re
from typing import Any


def parse_answer(text: str) -> dict[str, Any]:
    """The answer object, or {"unreadable": reason}. A reply that is not usable is named, never guessed."""
    raw = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text.strip())
    start, end = raw.find("{"), raw.rfind("}")
    try:
        doc = json.loads(raw[start : end + 1]) if 0 <= start < end else None
    except ValueError:
        doc = None
    if not isinstance(doc, dict):
        return {"unreadable": "the reply is not a JSON object"}
    findings = doc.get("findings", [])
    if not isinstance(findings, list) or not all(isinstance(f, dict) for f in findings):
        return {"unreadable": "`findings` is not a list of objects"}
    answer = doc.get("answer")
    return {"findings": findings, "answer": None if answer is None else str(answer)}


def _path(value: Any) -> str:
    return re.sub(r"^(\./)+", "", str(value or "").replace("\\", "/").strip())


def _hits(finding: dict[str, Any], target: dict[str, Any], default_within: int) -> bool:
    scenario = target.get("scenario")
    if scenario and finding.get("scenario") == scenario:
        return True
    ours, theirs = _path(finding.get("file")), _path(target.get("file"))
    if not ours or not theirs or not (ours == theirs or ours.endswith("/" + theirs) or theirs.endswith("/" + ours)):
        return False
    line = finding.get("line")
    if isinstance(line, bool) or not isinstance(line, (int, float)):
        return False
    return abs(int(line) - int(target["line"])) <= int(target.get("within", default_within))


def match_location(
    findings: list[dict[str, Any]], targets: list[dict[str, Any]], default_within: int
) -> dict[str, Any]:
    """Each finding can hit at most one target, and each target is hit at most once."""
    used: set[int] = set()
    caught: list[str] = []
    missed: list[str] = []
    for target in targets:
        for index, finding in enumerate(findings):
            if index not in used and _hits(finding, target, default_within):
                used.add(index)
                caught.append(str(target["id"]))
                break
        else:
            missed.append(str(target["id"]))
    unmatched = [f for i, f in enumerate(findings) if i not in used]
    return {"caught": caught, "missed": missed, "unmatched": unmatched}


def match_contains(answer: dict[str, Any], words: list[str]) -> bool:
    text = " ".join([answer.get("answer") or ""] + [str(f.get("issue", "")) for f in answer["findings"]]).lower()
    return bool(words) and all(str(w).lower() in text for w in words)


def match_choice(answer: dict[str, Any], key: dict[str, Any]) -> bool:
    options = [str(key["answer"])] + [str(a) for a in key.get("accept", [])]
    return (answer.get("answer") or "").strip().lower() in {o.strip().lower() for o in options}
