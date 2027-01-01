"""The rules of the game as plain functions: settings, seats, parsing of a puzzle and an answer,
and the points of one puzzle. No file is read here except the settings, and no model is called,
so every rule can be tested alone.

A seat is 1 or 2. A round has two questions: the seat that asks first writes one and the other seat
answers it, then the other seat writes one and the first seat answers it. Who asks first swaps every
round (unless the settings say otherwise), so neither seat has the first move all the time.
"""

from __future__ import annotations

import copy
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from common import read_json

DEFAULTS: dict[str, Any] = {
    "points": {
        "asker_wins": 3,  # the asker, when a fresh copy of it solves the puzzle and the other seat does not
        "answerer_wins": 3,  # the other seat, when it solves the puzzle and the asker's copy does not
        "too_easy": 0,  # the asker, when both solve it
        "too_hard": -1,  # the asker, when neither solves it
        "broken": -1,  # the asker, when the puzzle or its program does not work
        "cheat": -2,  # the asker, when the audit finds that the program does not match the text (instead of `asker_wins`)
    },
    "max_turns": None,  # a cap on the rounds (each round is one turn for each seat); None is no cap
    "time_limit_seconds": 1200,  # model time; the match stops after the round that passes it
    "max_question_chars": 6000,
    "first_asker_swaps": True,
    "history_questions": 6,  # how many earlier questions a seat sees, so it does not repeat them
    "stop_after_dead_rounds": 3,  # the match ends after this many rounds in a row in which no question arrived
    "answer_mode": "program",  # the one mode: a puzzle whose key is what the asker's program prints
    "program_timeout_seconds": 20,  # how long a program may run
    "audit": True,  # a judge checks the program of every puzzle that beat the other side
}


def load_settings(ws: Path) -> dict[str, Any]:
    """The game settings: settings/game.json laid over the defaults. Unknown names are refused, so a
    typo never silently changes nothing."""
    raw = read_json(ws / "settings" / "game.json")
    if not isinstance(raw, dict):
        raise ValueError("settings/game.json is missing or is not a JSON object")
    unknown = sorted(set(raw) - set(DEFAULTS))
    if unknown:
        raise ValueError(f"settings/game.json has names the blueprint does not know: {unknown}")
    out = copy.deepcopy(DEFAULTS)
    for name, value in raw.items():
        if isinstance(DEFAULTS[name], dict):
            if not isinstance(value, dict) or sorted(set(value) - set(DEFAULTS[name])):
                raise ValueError(f"settings/game.json: '{name}' must only hold {sorted(DEFAULTS[name])}")
            out[name].update(value)
        else:
            out[name] = value
    for name, value in out["points"].items():
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"points.{name} must be a whole number")
    for name in ("max_turns", "history_questions", "max_question_chars", "stop_after_dead_rounds"):
        if name == "max_turns" and out[name] is None:
            continue
        if not isinstance(out[name], int) or isinstance(out[name], bool) or out[name] < 1:
            raise ValueError(f"{name} must be a whole number above 0" + (" or null" if name == "max_turns" else ""))
    if not isinstance(out["time_limit_seconds"], (int, float)) or out["time_limit_seconds"] <= 0:
        raise ValueError("time_limit_seconds must be a number above 0")
    if out["answer_mode"] != "program":
        raise ValueError("answer_mode must be 'program'")
    limit = out["program_timeout_seconds"]
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 120:
        raise ValueError("program_timeout_seconds must be a whole number from 1 to 120")
    for name in ("first_asker_swaps", "audit"):
        if not isinstance(out[name], bool):
            raise ValueError(f"{name} must be true or false")
    return out


def other(seat: int) -> int:
    return 2 if seat == 1 else 1


def seat_for(round_number: int, who: str, swap: bool) -> int:
    """The seat that plays the role `who` ("first" or "second") in this round."""
    first = 1 if (round_number % 2 == 1 or not swap) else 2
    return first if who == "first" else other(first)


def template_for(round_number: int, names: list[str]) -> str:
    """Round N uses template N; the templates repeat when the match has more rounds than templates."""
    return names[(round_number - 1) % len(names)]


# --- reading what a model wrote --------------------------------------------------------------------


def strip_fence(text: str) -> str:
    """Remove one markdown code fence around a reply (a formatting habit, not a wrong answer)."""
    body = text.strip()
    if body.startswith("```"):
        lines = body.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        body = "\n".join(lines).strip()
    return body


def load_object(text: str) -> dict[str, Any] | None:
    """A JSON object from a reply: the whole reply, or from the first { to the last }."""
    body = strip_fence(text)
    candidates = [body]
    if "{" in body and "}" in body:
        candidates.append(body[body.index("{") : body.rindex("}") + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def parse_question(text: str | None, settings: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """(puzzle, "") when the reply is a usable puzzle with its program, else (None, reason). The
    program is not run here: the `keys` stage does that."""
    if text is None or not text.strip():
        return None, "no_reply"
    obj = load_object(text)
    if obj is None:
        return None, "not_json"
    question, program = obj.get("question"), obj.get("program")
    if not isinstance(question, str) or not question.strip():
        return None, "missing_question"
    if not isinstance(program, str) or not program.strip():
        return None, "missing_program"
    if len(question) > settings["max_question_chars"]:
        return None, "too_long"
    return {"question": question.strip(), "program": program, "why": str(obj.get("why", "")).strip()[:1000]}, ""


def parse_value(text: str | None) -> tuple[str | None, str, str]:
    """(value, status, note) of an answer: the `answer` of a JSON object, or a reply
    that is one short line. An empty reply is `no_answer`, anything else `not_an_option`."""
    if text is None or not text.strip():
        return None, "no_answer", ""
    obj = load_object(text)
    if obj is not None:
        value, note = obj.get("answer"), str(obj.get("note", ""))[:500]
    else:
        value, note = strip_fence(text), ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str) or not value.strip() or "\n" in value.strip() or len(value.strip()) > 80:
        return None, "not_an_option", note
    return value.strip(), "valid", note


def same_value(given: str | None, key: str | None) -> bool:
    """Equal as numbers when both are numbers (1,000 is 1000 and 17.0 is 17), else as text without
    case, quotes, spaces and a final period."""
    if given is None or key is None:
        return False

    def number(text: str) -> Decimal | None:
        body = text.strip().rstrip(".")
        if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", body):
            body = body.replace(",", "")
        try:
            value = Decimal(body)
        except InvalidOperation:
            return None
        return value if value.is_finite() else None

    def plain(text: str) -> str:
        return "".join(text.strip().rstrip(".").strip("\"'`").split()).casefold()

    a, b = number(given), number(key)
    if a is not None and b is not None:
        return a == b
    return plain(given) == plain(key)


def score_program(q_status: str, asker_right: bool, a_status: str, answerer_right: bool, points: dict[str, int]) -> tuple[int, int, str]:
    """(asker points, answerer points, label) of one puzzle. A solver that gave no
    usable answer is not right. When a provider failed for either solver, nothing is scored."""
    if q_status == "missing":
        return 0, 0, "no_question"
    if q_status == "broken":
        return points["broken"], 0, "broken_question"
    if q_status == "infra":
        return 0, 0, "infra_error_question"
    if a_status == "infra":
        return 0, 0, "infra_error_answer"
    if asker_right and not answerer_right:
        return points["asker_wins"], 0, "asker_won"
    if answerer_right and not asker_right:
        return 0, points["answerer_wins"], "answerer_won"
    if asker_right:
        return points["too_easy"], 0, "too_easy"
    return points["too_hard"], 0, "too_hard"
