#!/usr/bin/env python3
"""Standings and numbers of chess-duel tournaments, as markdown on standard output.

    python3 scripts/chess-standings.py "With the guide=<experiment folder>" "Without=<experiment folder>"

One experiment folder is one tournament; every arm in it is one pair of models. With two or more
folders a side by side comparison follows. It only adds up what the final stage of each game wrote
(no model, stdlib only). A game that has no result is listed as unfinished, never guessed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

SUMMED = ("legal", "illegal", "unreadable", "cut_off", "provider_error", "moves_asked", "first_try_legal",
          "calls", "tokens_in", "tokens_out", "reasoning_tokens", "model_seconds", "points")


def latest(folder: Path, prefix: str) -> Path | None:
    found = sorted(folder.glob(f"{prefix}-*"), key=lambda p: int(p.name.rsplit("-", 1)[1]))
    return found[-1] if found else None


def read_tournament(experiment: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """The finished games of every arm, each with the model of both seats, and the unfinished ones."""
    games: list[dict[str, Any]] = []
    unfinished: list[str] = []
    runs = experiment / "runs"
    if not runs.is_dir():
        raise SystemExit(f"{experiment}: no runs folder, is this an experiment folder?")
    for arm in sorted(p for p in runs.iterdir() if p.is_dir()):
        run = latest(arm, "run")
        if run is None:
            continue
        players = json.loads((experiment / "arms" / arm.name / "players" / "players.json").read_text(encoding="utf-8"))
        models = {n: players[f"seat_{n}"]["model"] for n in ("1", "2")}
        if models["1"] == models["2"]:
            models["2"] += " (seat 2)"
        # the suite's tasks, so a game that was never started is also listed
        wanted = {p.stem for p in (experiment / "snapshot" / "tasks").glob("*.md")}
        wanted |= {p.name for p in (run / "results" / "tasks").glob("*") if p.is_dir()}
        for task in (run / "results" / "tasks" / name for name in sorted(wanted)):
            attempt = latest(task / "final", "attempt")
            result = attempt / "result" / "result.json" if attempt else None
            if result is None or not result.is_file() or "details" not in (doc := json.loads(result.read_text(encoding="utf-8"))):
                unfinished.append(f"{arm.name} {task.name}")
                continue
            games.append({"arm": arm.name, "game": task.name, "models": models, **doc["details"]})
    return games, unfinished


def restart_cost(experiment: Path) -> float:
    """What was paid in games that stalled and were started again: not part of any game's numbers."""
    total = 0.0
    for result in experiment.glob("runs/*/run-*/results/stalled/**/move/**/result.json"):
        usage = json.loads(result.read_text(encoding="utf-8")).get("usage") or {}
        total += sum(v for k, v in usage.items() if k.startswith("cost_seat_"))
    return total


def standings(games: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    table: dict[str, dict[str, Any]] = {}
    for game in games:
        for number, seat in game["seats"].items():
            row = table.setdefault(game["models"][number],
                                   {"games": 0, "wins": 0, "draws": 0, "losses": 0, "cost": 0.0, **dict.fromkeys(SUMMED, 0)})
            row["games"] += 1
            if game["winner"] == 0:
                row["draws"] += 1
            elif game["winner"] is not None:
                row["wins" if str(game["winner"]) == number else "losses"] += 1
            for key in SUMMED:
                row[key] += seat.get(key, 0)
            # one unknown cost makes the sum unknown: never count it as zero
            row["cost"] = None if row["cost"] is None or seat["cost"] is None else row["cost"] + seat["cost"]
    return table


def ranking(table: dict[str, dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    return sorted(table.items(), key=lambda kv: (-kv[1]["points"], kv[1]["illegal"] + kv[1]["unreadable"], kv[0]))


def winner_line(table: dict[str, dict[str, Any]]) -> str:
    rows = ranking(table)
    if not rows:
        return "**Winner: none yet**"
    best = (rows[0][1]["points"], rows[0][1]["illegal"] + rows[0][1]["unreadable"])
    top = [name for name, r in rows if (r["points"], r["illegal"] + r["unreadable"]) == best]
    return f"**Winner: {top[0]}**" if len(top) == 1 else f"**Winner: tie between {' and '.join(top)}**"


def money(value: float | None) -> str:
    return "unknown" if value is None else f"${value:.4f}"


def clock(seconds: float) -> str:
    minutes, sec = divmod(int(round(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m {sec:02d}s" if hours else f"{minutes}m {sec:02d}s"


def share(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "-"


def totals(games: list[dict[str, Any]]) -> dict[str, Any]:
    seats = [s for g in games for s in g["seats"].values()]
    costs = [s["cost"] for s in seats]
    return {
        "Games": len(games),
        "Moves": sum(g["plies"] for g in games),
        "Illegal attempts": sum(s["illegal"] for s in seats),
        "Unreadable answers": sum(s["unreadable"] for s in seats),
        "Replies cut off at the token limit": sum(s.get("cut_off", 0) for s in seats),
        "Forfeits": sum(g["ended_by"] == "forfeit" for g in games),
        "Checkmates": sum(g["ended_by"] == "checkmate" for g in games),
        "Draws": sum(g["winner"] == 0 for g in games),
        "Decided by tie-break": sum(bool(g["tiebreak"]) for g in games),
        "Input tokens": sum(s["tokens_in"] for s in seats),
        "Output tokens": sum(s["tokens_out"] for s in seats),
        "Total tokens": sum(s["tokens_in"] + s["tokens_out"] for s in seats),
        "Model time": clock(sum(s["model_seconds"] for s in seats)),
        "Game time, all games added": clock(sum(g["game_seconds"] for g in games)),
        "First move to last": clock(max(g["ended"] for g in games) - min(g["started"] for g in games)) if games else "-",
        "Cost": money(None if any(c is None for c in costs) else sum(costs)),
    }


def section(title: str, games: list[dict[str, Any]], unfinished: list[str], restarts: float) -> list[str]:
    table = standings(games)
    lines = [f"## {title}", "", "### Standings", "",
             "| # | Model | Games | Won | Drawn | Lost | Points | Illegal | Unreadable | Legal first try | "
             "Cut off | Tokens in | Tokens out | Model time | Cost |",
             "| ---: | --- |" + " ---: |" * 13]
    for place, (name, r) in enumerate(ranking(table), 1):
        lines.append(f"| {place} | {name} | {r['games']} | {r['wins']} | {r['draws']} | {r['losses']} | {r['points']:g} | "
                     f"{r['illegal']} | {r['unreadable']} | {share(r['first_try_legal'], r['moves_asked'])} | "
                     f"{r['cut_off']} | {r['tokens_in']:,} | {r['tokens_out']:,} | {clock(r['model_seconds'])} | {money(r['cost'])} |")
    lines += ["", winner_line(table), "", "### Every game", "",
              "| Pair | Game | White | Black | Winner | How it ended | Moves | Game time | Tokens white | Tokens black | Cost |",
              "| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for g in games:
        by_color = {s["color"]: (g["models"][n], s) for n, s in g["seats"].items()}
        (white, w), (black, b) = by_color["white"], by_color["black"]
        won = "no result" if g["winner"] is None else "draw" if g["winner"] == 0 else g["models"][str(g["winner"])]
        how = g["ended_by"] + (f" ({g['tiebreak']})" if g["tiebreak"] else "")
        cost = None if w["cost"] is None or b["cost"] is None else w["cost"] + b["cost"]
        lines.append(f"| {g['arm']} | {g['game']} | {white} | {black} | {won} | {how} | {g['plies']} | "
                     f"{clock(g['game_seconds'])} | {w['tokens_in'] + w['tokens_out']:,} | "
                     f"{b['tokens_in'] + b['tokens_out']:,} | {money(cost)} |")
    lines += ["", "### Tournament totals", "", "| | Total |", "| --- | ---: |"]
    lines += [f"| {k} | {v:,} |" if isinstance(v, int) else f"| {k} | {v} |" for k, v in totals(games).items()]
    if restarts:
        lines += ["", f"Also paid, in games that stalled and started again: {money(restarts)}"]
    if unfinished:
        lines += ["", f"**Unfinished games, not counted: {', '.join(unfinished)}**"]
    return [*lines, ""]


def report(named: list[tuple[str, Path]]) -> str:
    lines, every = ["# Chess duel results", ""], []
    for title, folder in named:
        games, unfinished = read_tournament(folder)
        every.append((title, games))
        lines += section(title, games, unfinished, restart_cost(folder))
    if len(every) > 1:
        columns = [totals(games) for _, games in every]
        lines += ["## Side by side", "", "| | " + " | ".join(t for t, _ in every) + " |",
                  "| --- |" + " ---: |" * len(every)]
        for key in columns[0]:
            cells = [f"{c[key]:,}" if isinstance(c[key], int) else str(c[key]) for c in columns]
            lines.append(f"| {key} | " + " | ".join(cells) + " |")
        lines.append("| Winner | " + " | ".join(winner_line(standings(g))[10:-2] for _, g in every) + " |")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> None:
    if not argv:
        raise SystemExit(__doc__)
    named = []
    for arg in argv:
        title, sep, folder = arg.partition("=")
        named.append((title, Path(folder)) if sep else (Path(arg).name, Path(arg)))
    sys.stdout.write(report(named))


if __name__ == "__main__":
    main(sys.argv[1:])
