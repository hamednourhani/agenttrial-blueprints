#!/usr/bin/env python3
"""One readable page and one PGN file per chess-duel game, and a list of all of them.

    python3 scripts/chess-games.py <out folder> "with-guide=<experiment folder>" ["without-guide=<experiment folder>"]

It reads the record each game keeps (game/game.json and game.pgn, as the final stage saved them for
the task), so it needs no model and no chess library. Stdlib only. The replay link opens the moves on
lichess.org when a reader clicks it; this script sends nothing anywhere.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

MARK = {"legal": "yes", "illegal": "**no: illegal**", "unreadable": "**no: unreadable**",
        "provider_error": "no answer: provider error"}


def latest(folder: Path, prefix: str) -> Path | None:
    found = sorted(folder.glob(f"{prefix}-*"), key=lambda p: int(p.name.rsplit("-", 1)[1]))
    return found[-1] if found else None


def san_moves(pgn: str) -> list[str]:
    body = " ".join(line for line in pgn.splitlines() if not line.startswith("["))
    return [t for t in body.split() if not re.fullmatch(r"\d+\.+|1-0|0-1|1/2-1/2|\*", t)]


def thoughts(run: Path, arm: str, experiment: Path, task: str, number: int) -> Path | None:
    path = experiment / "workspaces" / arm / run.name / "answers" / "thinking" / task / f"try-{number:03d}.txt"
    return path if path.is_file() else None


def games_of(experiment: Path) -> list[dict[str, Any]]:
    """Every game that has a record: finished ones from final/, and the one still being played."""
    out = []
    for arm in sorted(p for p in (experiment / "workspaces").iterdir() if p.is_dir()):
        run = latest(arm, "run")
        if run is None:
            continue
        players = json.loads((experiment / "arms" / arm.name / "players" / "players.json").read_text(encoding="utf-8"))
        records: dict[str, tuple[Path, str]] = {}
        for final in sorted((run / "final").glob("*/score.json")):
            task = final.parent.name
            # the whole record of a finished game, as it was when its final stage ran
            saved = final.parent / "game.json"
            if saved.is_file():
                records[task] = (saved, (final.parent / "game.pgn").read_text(encoding="utf-8"))
        live = run / "game" / "game.json"
        task_file = run / "task.md"
        if live.is_file() and task_file.is_file():
            number = re.search(r"^# Game (\S+)", task_file.read_text(encoding="utf-8"), re.M)
            task = f"game_{int(number.group(1)):02d}" if number and number.group(1).isdigit() else "game"
            pgn = (run / "game" / "game.pgn").read_text(encoding="utf-8")
            if all(pgn != other for _, other in records.values()):  # not a finished game seen twice
                records.setdefault(task, (live, pgn))
        for task, (record, pgn) in sorted(records.items()):
            out.append({"arm": arm.name, "task": task, "run": run, "pgn": pgn,
                        "models": {s: players[f"seat_{s}"]["model"] for s in (1, 2)},
                        "game": json.loads(record.read_text(encoding="utf-8"))})
    return out


def outcome(game: dict[str, Any], models: dict[int, str]) -> str:
    result = game["result"]
    if result is None:
        return "not finished"
    how = result["ended_by"] + (f", tie-break on {result['tiebreak']}" if result.get("tiebreak") else "")
    who = {None: "no result", 0: "draw"}.get(result["winner"]) or f"{models[result['winner']]} wins"
    return f"{who} ({how})"


def page(entry: dict[str, Any], experiment: Path, out: Path, title: str, stem: str) -> str:
    game, models = entry["game"], entry["models"]
    white = game["white_seat"]
    moves = san_moves(entry["pgn"])
    lines = [f"# {models[white]} (white) vs {models[3 - white]} (black)", "",
             f"{title}, {entry['task']}. **{outcome(game, models)}**", ""]
    if moves and "fen" not in entry["pgn"].lower():
        lines += [f"[Replay on Lichess](https://lichess.org/analysis/pgn/{quote('_'.join(moves))}) | [PGN]({stem}.pgn)", ""]
    else:
        lines += [f"[PGN]({stem}.pgn)", ""]
    lines += ["| Move | Who | Colour | Answer | Played? | Seconds | Thinking tokens | Thinking |",
              "| ---: | --- | --- | --- | --- | ---: | ---: | --- |"]
    before = len(game.get("opening", []))
    if before:
        lines[-2:-2] = [f"The game starts after {before} moves that were already played.", ""]
    played = before
    for a in game["attempts"]:
        shown = a["move"] or "-"
        if a["verdict"] == "legal":
            shown = f"{moves[played]} ({a['move']})"
            played += 1
        verdict = MARK[a["verdict"]] + (" (cut off at the token limit)" if a.get("finish_reason") == "length" else "")
        text = thoughts(entry["run"], entry["arm"], experiment, entry["task"], a["try"])
        link = ""
        if text:
            name = f"{stem}-thinking/try-{a['try']:03d}.txt"
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            (out / name).write_text(text.read_text(encoding="utf-8"), encoding="utf-8")
            link = f"[read]({name})"
        number = (before + a["ply"] + 1) // 2
        lines.append(f"| {number} | {models[a['seat']]} | {a['color']} | {shown} | {verdict} | {a['seconds']:g} | "
                     f"{a['usage'].get('reasoning_tokens', 0):,} | {link} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> None:
    if len(argv) < 2:
        raise SystemExit(__doc__)
    root = Path(argv[0])
    index = ["# All games", "", "| Tournament | Pair | Game | White | Black | Result | Moves |",
             "| --- | --- | --- | --- | --- | --- | ---: |"]
    for arg in argv[1:]:
        title, sep, folder = arg.partition("=")
        experiment = Path(folder if sep else arg)
        title = title if sep else experiment.name
        out = root / title
        out.mkdir(parents=True, exist_ok=True)
        for entry in games_of(experiment):
            stem = f"{entry['arm']}-{entry['task']}"
            (out / f"{stem}.md").write_text(page(entry, experiment, out, title, stem), encoding="utf-8")
            (out / f"{stem}.pgn").write_text(entry["pgn"], encoding="utf-8")
            game, models = entry["game"], entry["models"]
            plies = sum(a["verdict"] == "legal" for a in game["attempts"])
            index.append(f"| {title} | [{entry['arm']}]({title}/{stem}.md) | {entry['task']} | "
                         f"{models[game['white_seat']]} | {models[3 - game['white_seat']]} | "
                         f"{outcome(game, models)} | {(plies + 1) // 2} |")
    (root / "README.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    sys.stdout.write(f"wrote {len(index) - 4} games to {root}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
