#!/usr/bin/env python3
"""Join what the judge said with what the gate found, try by try, for a python-dev-judge-gate run.

    scripts/judge-report.py <path to a run folder, or any folder above it>

Standard library only. It counts; it does not decide which judge findings are real. Every false
alarm and every off-list finding is listed with the task, the try and the sentence, so a person
(or a replay of the final code) can decide.

A judge result and a gate result are paired when they come from the same task and the same try.
Judge findings about scenarios of earlier tasks are compared with the gate's failed ids of that
try, which cover every task so far.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PATTERN = re.compile(r"tasks/(?P<task>[^/]+)/(?P<stage>judge|gate)/try-(?P<try>\d+)/attempt-(?P<attempt>\d+)/result/result.json$")


def load(root: Path) -> dict[tuple[str, int], dict[str, dict[str, Any]]]:
    """(task, try) -> {"judge": details, "gate": details}, the last attempt of each."""
    found: dict[tuple[str, int], dict[str, tuple[int, dict[str, Any]]]] = {}
    for path in sorted(root.rglob("result.json")):
        m = PATTERN.search(path.as_posix())
        if not m:
            continue
        key = (m["task"], int(m["try"]))
        details = json.loads(path.read_text(encoding="utf-8")).get("details") or {}
        slot = found.setdefault(key, {})
        if m["stage"] not in slot or int(m["attempt"]) >= slot[m["stage"]][0]:
            slot[m["stage"]] = (int(m["attempt"]), details)
    return {k: {s: d for s, (_, d) in v.items()} for k, v in found.items()}


def summarize(pairs: dict[tuple[str, int], dict[str, dict[str, Any]]]) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    false_alarms: list[dict[str, Any]] = []
    off_list: list[dict[str, Any]] = []
    for (task, number), parts in sorted(pairs.items()):
        judge, gate = parts.get("judge"), parts.get("gate")
        if judge is None or gate is None:
            counts["unpaired_tries"] += 1
            continue
        if not judge.get("available") or "parse_error" in judge:
            counts["judge_not_usable"] += 1
            continue
        counts["tries"] += 1
        failed = set(gate.get("failed_ids") or [])
        violated = set(judge.get("violated_ids") or [])
        unsure = set(judge.get("unsure_ids") or [])
        counts["caught"] += len(violated & failed)
        counts["missed"] += len(failed - violated - unsure)
        counts["unsure_but_failed"] += len(failed & unsure)
        counts["false_alarm"] += len(violated - failed)
        for sid in sorted(violated - failed):
            sentence = next((e.get("issue") for e in judge.get("on_list", []) if e.get("scenario") == sid), None)
            false_alarms.append({"task": task, "try": number, "scenario": sid, "issue": sentence})
        for entry in judge.get("off_list", []):
            counts["off_list"] += 1
            off_list.append({"task": task, "try": number, "gate": "failed" if failed else "passed", **entry})
        counts["tries_judge_problem"] += judge.get("verdict") == "problem"
        counts["tries_gate_failed"] += bool(failed)
        counts["tries_both_clean"] += (judge.get("verdict") == "ok") and not failed
    return {"counts": dict(counts), "false_alarms": false_alarms, "off_list": off_list}


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    out = summarize(load(Path(sys.argv[1])))
    c = out["counts"]
    print("Judge against the gate (counts of listed scenarios, summed over tries)")
    for name in ("tries", "caught", "missed", "unsure_but_failed", "false_alarm", "off_list",
                 "tries_judge_problem", "tries_gate_failed", "tries_both_clean",
                 "judge_not_usable", "unpaired_tries"):
        print(f"  {name:22} {c.get(name, 0)}")
    for title, rows in (("False alarms (judge said violated, gate passed): check each one", out["false_alarms"]),
                        ("Off the list (no listed scenario covers it): check each one", out["off_list"])):
        print(f"\n{title}: {len(rows)}")
        for row in rows:
            print("  " + json.dumps(row, sort_keys=True))


if __name__ == "__main__":
    main()
