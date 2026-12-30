"""Function and file sizes of TypeScript code, found by scanning the text (no parser).

This is an approximation and is reported as one (`typescript_scan`, not an AST): the node image
has no TypeScript parser and the image is not changed for a side measurement. What it does:

1. Blank out comments, strings and template literals (keeping line breaks), so braces and
   keywords inside them are not counted. Regular expression literals are not recognised.
2. Find function bodies: `function` declarations, block-bodied arrow functions (`=> {`) and
   methods (`name(...) {`, also with a return type).
3. Size = lines from the declaration to the closing brace. Complexity = 1 plus `if`, `for`,
   `while`, `case`, `catch`, `&&`, `||`, `??` and the ternary `?` inside the body. A nested
   function counts in its outer function too.

Standard library only. It never judges the code.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

SUFFIXES = {".ts", ".tsx", ".mts", ".cts"}
SKIP = {".git", "node_modules", "dist", "build", "coverage", ".next", "out"}
NOT_A_NAME = {
    "if", "for", "while", "switch", "catch", "with", "return", "function", "typeof", "await",
    "new", "else", "do", "in", "of", "void", "delete", "throw", "yield", "super", "import",
}  # fmt: skip


def _spaces(text: str) -> str:
    """Spaces of the same length, keeping line breaks."""
    return "".join(c if c == "\n" else " " for c in text)


def blank(src: str) -> str:
    """The same text with comments, strings and templates replaced by spaces (newlines kept)."""
    out: list[str] = []
    i, n = 0, len(src)
    templates: list[int] = []  # brace depth at each open `${` inside a template literal
    depth = 0
    in_template = False
    while i < n:
        c = src[i]
        two = src[i : i + 2]
        if in_template:
            if c == "\\":
                out.append(_spaces(src[i : i + 2]))
                i += 2
            elif c == "`":
                in_template = False
                out.append(" ")
                i += 1
            elif two == "${":
                templates.append(depth)
                depth += 1
                in_template = False
                out.append("  ")
                i += 2
            else:
                out.append(_spaces(c))
                i += 1
        elif two == "//":
            j = src.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
        elif two == "/*":
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(_spaces(src[i:j]))
            i = j
        elif c in "'\"":
            j = i + 1
            while j < n and src[j] != c and src[j] != "\n":
                j += 2 if src[j] == "\\" else 1
            j = min(j + 1, n)
            out.append(" " * (j - i))
            i = j
        elif c == "`":
            in_template = True
            out.append(" ")
            i += 1
        else:
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if templates and depth == templates[-1]:
                    templates.pop()
                    in_template = True
                    out.append(" ")
                    i += 1
                    continue
            out.append(c)
            i += 1
    return "".join(out)


def _match(text: str, start: int, open_c: str, close_c: str) -> int:
    """Index of the bracket that closes the one at `start`, or -1."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] == open_c:
            depth += 1
        elif text[i] == close_c:
            depth -= 1
            if depth == 0:
                return i
    return -1


_IDENT = r"[A-Za-z_$][\w$]*"
_FUNCTION = re.compile(rf"\bfunction\b\s*\*?\s*({_IDENT})?\s*(?:<[^()]*?>)?\s*\(")
_ARROW = re.compile(r"=>\s*\{")
_METHOD = re.compile(rf"(?<![\w$.])(?:(?:public|private|protected|static|async|readonly|override|get|set)\s+)*({_IDENT})\s*(?:<[^()]*?>)?\s*\(")
_NAMED_ARROW = re.compile(rf"({_IDENT})\s*(?::[^=]+)?=\s*(?:async\s*)?(?:<[^()]*?>)?\s*\(?[^=]*$")
_TERNARY = re.compile(r"(?<!\?)\?(?![.?:,)])")
_WORDS = re.compile(r"\b(?:if|for|while|case|catch)\b")
_OPS = re.compile(r"&&|\|\||\?\?")


def _body_after_params(text: str, open_paren: int) -> int:
    """The `{` of the body that follows the parameter list starting at `open_paren`, or -1."""
    close = _match(text, open_paren, "(", ")")
    if close < 0:
        return -1
    rest = text[close + 1 :]
    m = re.match(r"\s*(?::\s*[^{};=]*?)?\s*\{", rest)
    return close + m.end() if m else -1


def complexity(body: str) -> int:
    return 1 + len(_WORDS.findall(body)) + len(_OPS.findall(body)) + len(_TERNARY.findall(body))


def functions(src: str) -> list[dict[str, Any]]:
    text = blank(src)
    line_of = [0]
    for m in re.finditer("\n", text):
        line_of.append(m.end())

    def line(pos: int) -> int:
        lo, hi = 0, len(line_of)
        while lo < hi - 1:
            mid = (lo + hi) // 2
            if line_of[mid] <= pos:
                lo = mid
            else:
                hi = mid
        return lo + 1

    found: dict[int, dict[str, Any]] = {}  # opening brace index -> function

    def add(name: str, decl: int, brace: int) -> None:
        end = _match(text, brace, "{", "}")
        if end < 0 or brace in found:
            return
        found[brace] = {
            "name": name, "loc": line(end) - line(decl) + 1, "cc": complexity(text[brace : end + 1]),
        }  # fmt: skip

    for m in _FUNCTION.finditer(text):
        brace = _body_after_params(text, m.end() - 1)
        if brace >= 0:
            add(m.group(1) or "(anonymous)", m.start(), brace)
    for m in _ARROW.finditer(text):
        brace = m.end() - 1
        head = text[max(0, m.start() - 200) : m.start()]
        named = _NAMED_ARROW.search(head.rsplit("\n", 1)[-1] if "\n" in head else head)
        add(named.group(1) if named else "(arrow)", m.start(), brace)
    for m in _METHOD.finditer(text):
        if m.group(1) in NOT_A_NAME:
            continue
        before = text[: m.start()].rstrip()
        if before and before[-1] not in "{};,":
            continue  # a call in the middle of an expression, not a method
        brace = _body_after_params(text, m.end() - 1)
        if brace >= 0:
            add(m.group(1), m.start(), brace)
    return [found[k] for k in sorted(found)]


def scan(code: Path) -> dict[str, Any]:
    """The `raw` form `astsummary.summarize` reads: modules, functions, errors."""
    modules: list[dict[str, Any]] = []
    funcs: list[dict[str, Any]] = []
    errors: list[str] = []
    for path in sorted(code.rglob("*")):
        rel = path.relative_to(code)
        if not path.is_file() or path.suffix not in SUFFIXES or SKIP & set(rel.parts):
            continue
        try:
            src = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{rel}: {type(exc).__name__}")
            continue
        lines = src.count("\n") + (0 if not src or src.endswith("\n") else 1)
        modules.append({"file": str(rel), "loc": lines})
        funcs += [{**f, "file": str(rel)} for f in functions(src)]
    return {"modules": modules, "functions": funcs, "errors": errors}
