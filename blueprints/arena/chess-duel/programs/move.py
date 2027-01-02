"""Move stage: the model of the side to move names one move.

It reads state/state.json (the position, never a verdict of its own), asks the model, and writes
answers/move.json. It does not judge: the referee does. With SHOW_LEGAL_MOVES=true the prompt also
lists every legal move. With SAVE_THINKING the model's thinking, where the provider returns it, is
kept in answers/thinking/<task>/try-NNN.txt. A provider that cannot be reached is recorded as `provider_error`.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import model
from common import env_bool, read_json, workspace, write_json, write_result

SYSTEM = (
    "You are playing a game of chess. Answer with one JSON object and nothing else: "
    '{"move": "<your move in UCI notation>"}. UCI notation is the start square then the end square, '
    "for example e2e4 or g1f3; for a promotion add the piece letter, for example e7e8q."
)


def history_text(history: list[str], white_moved_first: bool) -> str:
    """The moves so far, numbered in pairs. A game that starts with black to move opens with `...`."""
    moves = history if white_moved_first else ["...", *history]
    pairs = [" ".join(moves[i:i + 2]) for i in range(0, len(moves), 2)]
    return " ".join(f"{number}. {pair}" for number, pair in enumerate(pairs, 1)) or "none yet"


def limits_hint(tokens: int | None, seconds: int | None) -> str:
    """What the player is told about its limits; nothing when there are none."""
    parts = ([f"{tokens:,} output tokens, your thinking included"] if tokens else []) + (
        [f"{seconds} seconds"] if seconds else [])
    if not parts:
        return ""
    return (f"Limits for this answer: at most {' and '.join(parts)}. If you go over, no move is received "
            "and the attempt is lost. Plan your thinking so that you answer well within this.")


def prompt_for(state: dict[str, Any], show_legal: bool, hint: str = "") -> str:
    history = state["history"]
    white_first = (state["color"] == "white") == (len(history) % 2 == 0)
    lines = [
        *([hint, ""] if hint else []),
        f"You play {state['color']}. It is your move.",
        "",
        f"Position (FEN): {state['fen']}",
        "",
        "Board (capital letters are white):",
        state["board"],
        "",
        f"Moves so far: {history_text(history, white_first)}",
    ]
    if state["refused"]:
        refused = ", ".join(f"{r['move'] or 'no readable move'} ({r['verdict']})" for r in state["refused"])
        lines += ["", f"Already refused for this move: {refused}. Answer with a different, legal move."]
    if show_legal:
        lines += ["", f"The legal moves are: {', '.join(state['legal'])}", "Pick one of them."]
    return "\n".join(lines)


def parse_move(text: str | None) -> str | None:
    """The `move` of the last JSON object in the reply that has one, lower case; None when there is none."""
    decoder = json.JSONDecoder()
    found: str | None = None
    source = text or ""
    for start, char in enumerate(source):
        if char != "{":
            continue
        try:
            doc, _ = decoder.raw_decode(source, start)
        except ValueError:
            continue
        if isinstance(doc, dict) and isinstance(doc.get("move"), str):
            found = doc["move"].strip().lower()[:20]
    return found or None


def main() -> None:
    ws = workspace()
    try:
        show_legal = env_bool("SHOW_LEGAL_MOVES", False)
        save_thinking = env_bool("SAVE_THINKING", True)
        show_limits = env_bool("SHOW_LIMITS", True)
        state = read_json(ws / "state" / "state.json")
        if not isinstance(state, dict) or state.get("over"):
            raise ValueError("there is no game to move in: did setup run?")
        seat = int(state["seat"])
        attempt = int(os.environ["AGENTTRIAL_TRY"])
        stub = os.environ.get("STUB_SCRIPT", "").strip()
        cfg = {} if stub else model.player(ws, str(seat))
        hint = limits_hint(model.token_limit(cfg), model.time_limit()) if show_limits else ""
    except (ValueError, KeyError) as exc:
        write_result("error", f"cannot start: {str(exc)[:300]}")
        return
    key = f"{os.environ.get('AGENTTRIAL_UNIT', '')}:{attempt}"
    got = model.reply(ws, str(seat), key, SYSTEM, prompt_for(state, show_legal, hint))
    move = parse_move(got["text"]) if got["ok"] else None
    status = "provider_error" if not got["ok"] else "ok" if move else "unreadable"
    seconds = round(got["seconds"], 2)
    write_json(ws / "answers" / "move.json", {
        "try": attempt, "seat": seat, "status": status, "move": move, "seconds": seconds,
        "reply": (got["text"] or "")[:2000], "finish_reason": got["finish_reason"], "served_model": got["served_model"],
        "usage": {k.removesuffix(f"_seat_{seat}"): v for k, v in got["usage"].items()},
    })
    if save_thinking and got.get("thinking"):
        unit = re.sub(r"[^A-Za-z0-9_.-]", "_", os.environ.get("AGENTTRIAL_UNIT", "")).strip(".") or "game"
        thoughts = ws / "answers" / "thinking" / unit / f"try-{attempt:03d}.txt"
        thoughts.parent.mkdir(parents=True, exist_ok=True)
        thoughts.write_text(got["thinking"], encoding="utf-8")
    usage = {"seconds": seconds, f"seconds_seat_{seat}": seconds, **got["usage"]}
    write_result("pass", f"seat {seat} answered {move or status}",
                 {"seat": seat, "status": status, "move": move, "error": got["error"], "show_legal_moves": show_legal, "limits_hint": hint,
                  "served_model": got["served_model"], "finish_reason": got["finish_reason"]}, usage)


if __name__ == "__main__":
    main()
