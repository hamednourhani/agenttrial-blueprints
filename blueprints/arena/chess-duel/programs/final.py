"""Final stage: counts one game. It uses no model.

It reads the referee's record (game/game.json) and writes the numbers of the report (points, wins,
legal, illegal and unreadable attempts per seat, how the game ended) and, under final/<task>/, the
summary, the score and the game in PGN. The points come from WIN_POINTS, DRAW_POINTS, LOSS_POINTS.
A game with no result (a dead provider) gives no points to anyone.
"""

from __future__ import annotations

import os
import re
import shutil
from typing import Any

from common import env_float, read_json, workspace, write_json, write_result

USAGE_KEYS = ("calls", "tokens_in", "tokens_out", "cached_tokens", "reasoning_tokens")
ENDINGS = ("checkmate", "draw_rule", "forfeit", "ply_limit", "ceiling", "provider_errors")


def num(value: float) -> str:
    return str(value) if isinstance(value, int) else f"{value:.10g}"


def tally(game: dict[str, Any], points: dict[str, float]) -> dict[str, Any]:
    result = game["result"]
    winner = result["winner"]
    seats = {}
    for seat in (1, 2):
        mine = [a for a in game["attempts"] if a["seat"] == seat]
        count = {v: sum(a["verdict"] == v for a in mine) for v in ("legal", "illegal", "unreadable", "provider_error")}
        first: dict[int, str] = {}
        for a in mine:
            if a["verdict"] != "provider_error":
                first.setdefault(a["ply"], a["verdict"])
        outcome = None if winner is None else "draw" if winner == 0 else "win" if winner == seat else "loss"
        seats[seat] = {
            **count,
            # replies that hit the token limit: such a failed try is the limit's doing, not the chess
            "cut_off": sum(a.get("finish_reason") == "length" for a in mine),
            "moves_asked": len(first),
            "first_try_legal": sum(v == "legal" for v in first.values()),
            "points": 0.0 if outcome is None else points[outcome],
            "wins": int(outcome == "win"),
            "color": "white" if seat == game["white_seat"] else "black",
            "model_seconds": round(sum(a["seconds"] for a in mine), 2),
            **{key: sum(a["usage"].get(key, 0) for a in mine) for key in USAGE_KEYS},
            # None when the arm gave no prices: an unknown cost is not a cost of zero
            "cost": sum(a["usage"].get("cost", 0) for a in mine) if all(
                "cost" in a["usage"] for a in mine if a["verdict"] != "provider_error") else None,
        }
    return {"winner": winner, "ended_by": result["ended_by"], "tiebreak": result.get("tiebreak", ""),
            "plies": sum(a["verdict"] == "legal" for a in game["attempts"]),
            # from the board going up to the last judged move, waiting included
            "game_seconds": round(game["attempts"][-1]["at"] - game["started"], 2),
            "started": game["started"], "ended": game["attempts"][-1]["at"], "seats": seats}


def main() -> None:
    ws = workspace()
    game = read_json(ws / "game" / "game.json")
    if not isinstance(game, dict) or not game.get("result"):
        write_result("error", "cannot count: the game has no result")
        return
    try:
        points = {"win": env_float("WIN_POINTS", 1), "draw": env_float("DRAW_POINTS", 0.5),
                  "loss": env_float("LOSS_POINTS", 0)}
    except ValueError as exc:
        write_result("error", f"cannot count: {str(exc)[:300]}")
        return
    t = tally(game, points)
    winner, s1, s2 = t["winner"], t["seats"][1], t["seats"][2]
    usage: dict[str, Any] = {"games": 1, "plies": t["plies"], "draws": int(winner == 0),
                             "no_result": int(winner is None), "game_seconds": t["game_seconds"], "decided_by_tiebreak": int(bool(t["tiebreak"])),
                             **{f"ended_by_{name}": int(t["ended_by"] == name) for name in ENDINGS}}
    for number, seat in t["seats"].items():
        usage.update({f"{key}_seat_{number}": seat[key] for key in
                      ("points", "wins", "legal", "illegal", "unreadable", "cut_off", "moves_asked", "first_try_legal")})
        usage[f"provider_errors_seat_{number}"] = seat["provider_error"]
    outcome = "no result" if winner is None else "draw" if winner == 0 else f"seat {winner} wins"
    how = t["ended_by"] + (f", tie-break on {t['tiebreak']}" if t["tiebreak"] else "")
    summary = f"{outcome} ({how}) after {t['plies']} moves; points: seat 1 {s1['points']:g}, seat 2 {s2['points']:g}"
    lines = ["# Result of the game", "", summary, "", "| | seat 1 | seat 2 |", "| --- | ---: | ---: |",
             f"| colour | {s1['color']} | {s2['color']} |"]
    for label, key in (("legal moves", "legal"), ("illegal attempts", "illegal"), ("unreadable answers", "unreadable"), ("replies cut off at the token limit", "cut_off"),
                       ("legal on the first try", "first_try_legal"), ("provider errors", "provider_error"),
                       ("model calls", "calls"), ("input tokens", "tokens_in"), ("output tokens", "tokens_out"),
                       ("thinking tokens (part of output)", "reasoning_tokens"), ("model seconds", "model_seconds"),
                       ("**total points**", "points")):
        lines.append(f"| {label} | {num(s1[key])} | {num(s2[key])} |")
    cost = " / ".join("unknown" if s["cost"] is None else f"${s['cost']:.4f}" for s in (s1, s2))
    total_tokens = sum(s[k] for s in (s1, s2) for k in ("tokens_in", "tokens_out"))
    lines += ["", f"Cost (seat 1 / seat 2): {cost}", f"Total tokens: {total_tokens}",
              f"Game time: {t['game_seconds']:g} seconds", "", f"**Winner: {outcome}**"]
    unit = re.sub(r"[^A-Za-z0-9_.-]", "_", os.environ.get("AGENTTRIAL_UNIT", "")).strip(".") or "game"
    out = ws / "final" / unit
    write_json(out / "score.json", t)
    write_json(out / "game.json", game)  # the next game overwrites game/, so each game keeps its record
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    shutil.copyfile(ws / "game" / "game.pgn", out / "game.pgn")
    write_result("pass", summary, t, usage)


if __name__ == "__main__":
    main()
