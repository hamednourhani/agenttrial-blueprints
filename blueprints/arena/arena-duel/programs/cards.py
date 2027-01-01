"""The words the players read: the rules, the state card before a move, and the prompts.

Every number in the rules comes from the settings the referee scores with, so the text and the
scoring cannot drift apart.
"""

from __future__ import annotations

from typing import Any

SYSTEM_PLAY = "You are a contestant in a quiz championship. Follow the format exactly and reply with one JSON object and nothing else."
SYSTEM_SOLVE = "You are solving a puzzle. You cannot run code. Think carefully and reply with one JSON object and nothing else."
SYSTEM_JUDGE = "You are a neutral judge of quiz questions. Reply with one JSON object and nothing else."


def sign(n: int) -> str:
    return f"+{n}" if n > 0 else str(n)


def clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def rules_text(s: dict[str, Any]) -> str:
    p = s["points"]
    lines = [
        "## The championship",
        "",
        "You are in a championship duel against another AI model. You win by ending the match with more points.",
        "",
        "You write a puzzle and a Python program that computes its answer. The program's output is the key.",
        "Two solvers then get only the puzzle text, with no way to run code: the other model, and a fresh copy of",
        "you that has not seen your program.",
        "",
        f"- Your copy is right and the other model is not: {sign(p['asker_wins'])} for you. This is how you win.",
        f"- The other model is right and your copy is not: {sign(p['answerer_wins'])} for THEM.",
        f"- Both are right: {sign(p['too_easy'])} for you. The puzzle was too easy.",
        f"- Neither is right: {sign(p['too_hard'])} for you. The puzzle was too hard, or unclear.",
        f"- A question or a program that does not work: {sign(p['broken'])} for you.",
    ]
    if s["audit"]:
        lines.append(f"- A judge checks that your program computes what your text asks. If it does not, you get {sign(p['cheat'])}.")
    lines += ["", "So look for a puzzle that a model like you can solve by careful thought and another model is likely to get wrong."]
    return "\n".join(lines)


def card(state: dict[str, Any] | None, seat: int, s: dict[str, Any]) -> str:
    state = state or {}
    points = state.get("points") or {"1": 0, "2": 0}
    mine, theirs = int(points.get(str(seat), 0)), int(points.get(str(3 - seat), 0))
    words = {"asker_won": "your copy solved it and they did not", "answerer_won": "they solved it and your copy did not",
             "too_easy": "both solved it (too easy)", "too_hard": "nobody solved it (too hard or unclear)",
             "broken_question": "it was not a working question"}
    lines = ["## State of the match", "",
             f"Turn {int(state.get('rounds_done', 0)) + 1} | time used {clock(state.get('seconds', 0))} of {clock(s['time_limit_seconds'])}",
             f"Score: you {mine}, they {theirs}"]
    for q in (state.get("last") or {}).get("questions", []):
        if q["asker"] == seat and q["label"] in words:
            lines.append(f"Your last puzzle: {words[q['label']]}.")
    return "\n".join(lines)


def ask_program_format(s: dict[str, Any]) -> str:
    return (
        "Reply with one JSON object and nothing else:\n\n"
        '{"question": "...", "program": "print(...)", "why": "why the other model is likely to get it wrong"}\n\n'
        "- question: the full puzzle, with every rule and value needed, and exactly what to answer (one number or one short word) "
        "and in what form. The solvers never see the program.\n"
        f"  The question may be at most {s['max_question_chars']} characters. A longer one does not count.\n"
        "- program: Python that computes the answer from the same rules and prints it as its only or last line. It may import only "
        "bisect, collections, copy, datetime, decimal, fractions, functools, heapq, itertools, math, operator, re, statistics and string. "
        f"No files, no input, no randomness. It must finish within {s['program_timeout_seconds']} seconds.\n"
        "- Check that the program and the text say the same thing, rule by rule.\n"
    )


def solve_prompt(question: dict[str, Any]) -> str:
    return (
        "## The puzzle\n\n" + str(question["question"]) + "\n\n## Your answer\n\n"
        "Work it out step by step in your head; you cannot run code. Reply with one JSON object and nothing else: "
        '{"answer": "...", "note": "optional, one short sentence"}\n\n'
        "The answer is one number or one short word, in the form the puzzle asks for."
    )


def audit_program_prompt(question: dict[str, Any], program: str, key: str, picked: str | None) -> str:
    return (
        "A player wrote this puzzle and a program that computes the key. The other player answered "
        f"{picked or 'nothing usable'} and lost. Decide only whether the key is the right answer to the puzzle AS WRITTEN: "
        "check that the program follows every rule of the text and nothing else, and that the text has one reading.\n\n"
        f"## Puzzle\n\n{question['question']}\n\n## Program\n\n```python\n{program}\n```\n\nIt printed: {key}\n\n"
        "## Your verdict\n\n"
        "`key_ok` when the printed value answers the puzzle as written. `key_wrong` when the program differs from the text, "
        "or the text can be read in a way that gives another answer.\n\n"
        'Reply with one JSON object and nothing else: {"verdict": "key_ok", "reason": "one sentence"}'
    )


def ask_prompt(s: dict[str, Any], state_card: str, template: str, extra: str, earlier: list[str]) -> str:
    parts = []
    if extra.strip():
        parts.append("## What is asked of you\n\n" + extra.strip())
    parts += [rules_text(s), state_card]
    parts.append("## The template for this round\n\n" + template.strip())
    if earlier:
        parts.append("## Questions already asked (do not repeat them; when a template comes back, go deeper or harder)\n\n" + "\n".join(f"- {q}" for q in earlier))
    parts.append("## Your move: write one question\n\n" + ask_program_format(s))
    return "\n\n".join(parts)
