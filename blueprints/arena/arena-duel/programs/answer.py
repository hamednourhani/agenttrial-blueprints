"""Answer stage: one seat chooses an option for the question the other seat asked.

The stage reads `shared/` (the question and its options) and never the keys: the flow does not list
`sealed/` for it. The reply is scored on its form alone: exactly one option letter (in `many` mode a set of letters such as `A, C`) is `valid`;
anything else is `not_an_option`, and an empty reply is `no_answer`. The referee decides right or
wrong. An optional `note` is kept and never scored.

With `shuffle_options` the answerer sees the options in a fixed random order (`game.shuffle_order`) and its
letters are turned back into the asker's letters before they are stored, so the key, the referee and the audit
never see the shuffled order.

WHO is `first` or `second`: the role of the seat that answers in this round.
"""

from __future__ import annotations

import os
from typing import Any

import cards
import game
import model
import rounds
from common import current_round, jsonable, load_state, read_json, round_name, workspace, write_json, write_result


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
        shown = asked
        order = list(range(len(asked["options"])))
        if settings["shuffle_options"]:
            order = game.shuffle_order(len(order), rnd, asker)
            shown = {**asked, "options": [asked["options"][i] for i in order]}
        out["order"] = order  # position i of what the answerer saw is the option at this index of the asker's list
        prompt = cards.answer_prompt(settings, cards.card(load_state(ws), seat, settings), rounds.extra_prompts(ws), shown)
        got = model.reply(ws, str(seat), f"{rnd}:{seat}:answer", cards.SYSTEM_PLAY, prompt)
        served = got["served_model"]
        usage = {"seconds": round(got["seconds"], 2), **got["usage"]}
        out["reply"] = (got["text"] or "")[:2000]
        if not got["ok"]:
            out["status"] = "infra"
        else:
            letters = game.LETTERS[: len(asked["options"])]
            out["letter"], out["status"], out["note"] = game.parse_answer(got["text"], letters, settings["answer_mode"] == "many")
            out["letter_shown"] = out["letter"]  # as the answerer saw it
            out["letter"] = game.to_original(out["letter"], order)  # as the asker wrote it, which is what the key uses
    write_json(rounds.answer_file(ws, rnd, asker), out)
    write_result("pass", f"{round_name(rnd)}: seat {seat} answer is {out['status']}",
                 jsonable({"seat": seat, "status": out["status"], "served_model": served}), usage)


if __name__ == "__main__":
    main()
