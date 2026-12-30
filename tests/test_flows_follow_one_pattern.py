"""All four blueprints run the same flow: the 0.7.0 behavior as two loops.

    loop A (10 tries): loop B (4 tries: first turn and 3 smoke retries): agent, smoke; then gate
    metrics (once, after the loops)

The reads and writes are the same too, so a change to one flow is a change to all four.
"""

from __future__ import annotations

from pathlib import Path

import yaml

FAMILY = Path(__file__).resolve().parents[1] / "blueprints/longitudinal"
FLOWS = sorted(FAMILY.glob("*-dev-one-gate/flows/default.yaml"))


def _spec(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["spec"]


def test_there_are_four_blueprints_and_their_flows_are_identical() -> None:
    assert len(FLOWS) == 4
    first = _spec(FLOWS[0])
    assert all(_spec(path) == first for path in FLOWS[1:])


def test_the_flow_is_a_smoke_loop_inside_the_task_loop() -> None:
    task = _spec(FLOWS[0])["task"]
    outer, metrics = task
    assert outer["loop"]["max_tries"] == 10
    inner, gate = outer["loop"]["stages"]
    assert inner["loop"]["max_tries"] == 4  # the first turn and 3 smoke retries
    assert [s["stage"] for s in inner["loop"]["stages"]] == ["agent", "smoke"]
    assert gate["stage"] == "gate" and metrics["stage"] == "metrics"
