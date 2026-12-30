"""Turns the per-file and per-function numbers of a language helper into one summary.

The names are the ones the Python blueprint's metrics use (`function_count`, `max_function_loc`,
`max_cc`, ...), so the languages can be put side by side. Standard library only. Never judges.
"""

from __future__ import annotations

from typing import Any


def summarize(raw: dict[str, Any]) -> dict[str, Any]:
    """`raw` has `modules` [{file, loc}], `functions` [{name, file, loc, cc}] and `errors`."""
    modules = raw.get("modules", [])
    functions = raw.get("functions", [])
    locs = [m["loc"] for m in modules]
    func_locs = [f["loc"] for f in functions]
    ccs = [f["cc"] for f in functions]
    biggest = max(modules, key=lambda m: m["loc"])["file"] if modules else None
    return {
        "module_count": len(modules),
        "total_loc": sum(locs),
        "avg_module_loc": round(sum(locs) / len(locs), 2) if locs else 0.0,
        "max_module_loc": max(locs) if locs else 0,
        "largest_module": biggest,
        "function_count": len(functions),
        "avg_function_loc": round(sum(func_locs) / len(functions), 2) if functions else 0.0,
        "max_function_loc": max(func_locs) if functions else 0,
        "max_cc": max(ccs) if ccs else 0,
        "avg_cc": round(sum(ccs) / len(ccs), 2) if ccs else 0.0,
        "files_with_errors": len(raw.get("errors", [])),
    }
