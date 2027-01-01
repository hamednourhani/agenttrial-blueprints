"""Answer stage: two solvers get the puzzle of one seat, and nothing else.

The other seat solves it, and so does a fresh copy of the asker that has not seen the program. Both
read the same words. The stage reads `shared/` and never the keys: the flow does not list `sealed/`
for it. The referee decides who was right.

WHO is `first` or `second`: the role of the seat that answers in this round.
"""

from __future__ import annotations

import os
from typing import Any

import cards
import game
import model
import rounds
from common import current_round, jsonable, read_json, round_name, workspace, write_json, write_result


def solve(ws: Any, seat: int, stub_key: str, prompt: str, out: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    """One model's answer, written into `out`; returns (served model, usage)."""
    got = model.reply(ws, str(seat), stub_key, cards.SYSTEM_SOLVE, prompt)
    out["reply"] = (got["text"] or "")[:2000]
    out["finish_reason"] = got["finish_reason"]
    if got["ok"]:
        out["letter"], out["status"], out["note"] = game.parse_value(got["text"])
    else:
        out["letter"], out["status"], out["note"] = None, "infra", ""
    return got["served_model"], {"seconds": round(got["seconds"], 2), **got["usage"]}


def main() -> None:
    ws = workspace()
    try:
        settings = game.load_settings(ws)
        rnd = current_round()
        seat = game.seat_for(rnd, os.environ["WHO"], settings["first_asker_swaps"])
        if not os.environ.get("STUB_SCRIPT", "").strip():
            model.player(ws, str(seat))
    except (ValueError, KeyError) as exc:
        write_result("error", f"cannot start: {str(exc)[:300]}")
        return
    asker = game.other(seat)
    asked = read_json(rounds.shared_file(ws, rnd, asker)) or {}
    out: dict[str, Any] = {"round": rnd, "asker": asker, "answerer": seat, "letter": None, "note": "", "reply": ""}
    usage: dict[str, Any] = {"seconds": 0.0}
    served = None
    if not asked.get("valid"):
        out["status"] = "skipped"  # nothing to answer: the question is missing or broken
    else:
        # the same prompt, without a state card, for the other seat and for a fresh copy of the asker
        prompt = cards.solve_prompt(asked)
        served, usage = solve(ws, seat, f"{rnd}:{seat}:answer", prompt, out)
        own: dict[str, Any] = {}
        _, own_usage = solve(ws, asker, f"{rnd}:{asker}:self", prompt, own)
        out["self"] = own
        if own["status"] == "infra":
            out["status"] = "infra"
        for name, value in own_usage.items():
            usage[name] = round(usage.get(name, 0) + value, 6)
    write_json(rounds.answer_file(ws, rnd, asker), out)
    write_result("pass", f"{round_name(rnd)}: seat {seat} answer is {out['status']}",
                 jsonable({"seat": seat, "status": out["status"], "served_model": served}), usage)


if __name__ == "__main__":
    main()
