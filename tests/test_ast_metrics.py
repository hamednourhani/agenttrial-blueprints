"""The structure numbers of the metrics stage (Go and Java by the toolchain's parser, TypeScript by a text scan).

The parsers themselves run in the images and are proven by `scripts/check-containers.sh`; these
tests cover what runs on the host: the summary, the unchanged old keys, and a stage that still
passes (never gates) when the parser cannot run.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "blueprints/longitudinal"


def _load(blueprint: str, module: str) -> ModuleType:
    programs = FAMILY / blueprint / "programs"
    sys.path.insert(0, str(programs))
    try:
        spec = importlib.util.spec_from_file_location(
            f"{blueprint}.{module}", programs / f"{module}.py"
        )
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path.remove(str(programs))


RAW = {
    "modules": [{"file": "a.go", "loc": 10}, {"file": "b.go", "loc": 30}],
    "functions": [
        {"name": "f", "file": "a.go", "loc": 4, "cc": 1},
        {"name": "g", "file": "b.go", "loc": 20, "cc": 5},
    ],
    "errors": [],
}


def test_the_summary_uses_the_names_of_the_python_metrics() -> None:
    values = _load("go-dev-one-gate", "astsummary").summarize(RAW)
    assert values["module_count"] == 2 and values["total_loc"] == 40
    assert values["max_module_loc"] == 30 and values["largest_module"] == "b.go"
    assert values["function_count"] == 2 and values["max_function_loc"] == 20
    assert values["avg_function_loc"] == 12.0
    assert values["max_cc"] == 5 and values["avg_cc"] == 3.0


def test_the_summary_of_empty_code_is_zeros_not_an_error() -> None:
    values = _load("go-dev-one-gate", "astsummary").summarize(
        {"modules": [], "functions": [], "errors": []}
    )
    assert values["function_count"] == 0 and values["max_cc"] == 0
    assert values["largest_module"] is None


def _run_metrics(tmp: Path, path: str) -> dict:
    ws = tmp / "ws"
    (ws / "code").mkdir(parents=True)
    (ws / "code" / "main.go").write_text(
        "package main\n\nfunc main() {}\n", encoding="utf-8"
    )
    (ws / "code" / "go.mod").write_text("module m\n", encoding="utf-8")
    env = {
        "PATH": path,
        "AGENTTRIAL_WORKSPACE": str(ws),
        "AGENTTRIAL_RESULT_DIR": str(tmp / "result"),
    }
    program = FAMILY / "go-dev-one-gate/programs/metrics.py"
    proc = subprocess.run(
        [sys.executable, str(program)], env=env, capture_output=True, check=False
    )
    assert proc.returncode == 0, proc.stderr.decode()
    return json.loads((tmp / "result/result.json").read_text(encoding="utf-8"))


def test_the_go_metrics_stage_passes_and_keeps_its_old_keys_when_go_is_missing(
    tmp_path: Path,
) -> None:
    empty = tmp_path / "empty-path"
    empty.mkdir()
    doc = _run_metrics(tmp_path, str(empty))
    assert doc["status"] == "pass"  # metrics never gate
    details = doc["details"]
    assert (
        details["total_files"] == 2 and details["total_lines"] == 4
    )  # the old keys, unchanged
    assert details["files_by_extension"] == {".go": 1, ".mod": 1}
    assert details["go_ast"]["available"] is False and details["go_ast"]["error"]


def test_the_go_metrics_stage_reads_the_helper_output_through_the_go_command(
    tmp_path: Path,
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "go"
    fake.write_text(
        "#!/bin/sh\ncat <<'EOF'\n" + json.dumps(RAW) + "\nEOF\n", encoding="utf-8"
    )
    fake.chmod(0o755)
    doc = _run_metrics(tmp_path, f"{bin_dir}{os.pathsep}/usr/bin:/bin")
    ast = doc["details"]["go_ast"]
    assert ast["available"] is True and ast["error"] is None
    assert ast["values"]["function_count"] == 2 and ast["values"]["max_cc"] == 5


def _run_java_metrics(tmp: Path, path: str) -> dict:
    ws = tmp / "ws"
    (ws / "code" / "app").mkdir(parents=True)
    (ws / "code" / "app" / "Main.java").write_text(
        "package app;\n\nclass Main {}\n", encoding="utf-8"
    )
    env = {
        "PATH": path,
        "AGENTTRIAL_WORKSPACE": str(ws),
        "AGENTTRIAL_RESULT_DIR": str(tmp / "result"),
    }
    program = FAMILY / "java-dev-one-gate/programs/metrics.py"
    proc = subprocess.run(
        [sys.executable, str(program)], env=env, capture_output=True, check=False
    )
    assert proc.returncode == 0, proc.stderr.decode()
    return json.loads((tmp / "result/result.json").read_text(encoding="utf-8"))


def test_the_java_metrics_stage_passes_and_keeps_its_old_keys_when_java_is_missing(
    tmp_path: Path,
) -> None:
    empty = tmp_path / "empty-path"
    empty.mkdir()
    doc = _run_java_metrics(tmp_path, str(empty))
    assert doc["status"] == "pass"
    details = doc["details"]
    assert details["total_files"] == 1 and details["files_by_extension"] == {".java": 1}
    assert details["java_ast"]["available"] is False and details["java_ast"]["error"]


def test_the_java_metrics_stage_reads_the_helper_output_through_the_java_command(
    tmp_path: Path,
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "java"
    fake.write_text(
        "#!/bin/sh\ncat <<'EOF'\n" + json.dumps(RAW) + "\nEOF\n", encoding="utf-8"
    )
    fake.chmod(0o755)
    doc = _run_java_metrics(tmp_path, f"{bin_dir}{os.pathsep}/usr/bin:/bin")
    ast = doc["details"]["java_ast"]
    assert ast["available"] is True and ast["values"]["function_count"] == 2


TS_SAMPLE = """import { x } from "y"; // function fake() {
const items = new Map<string, number>();

function ok(data: unknown): Reply {
  return { ok: true, data };
}

export async function handle(req: Record<string, unknown>, n = f(1)): Promise<Reply> {
  if (req.op === "a" && n > 1) {
    return ok(`${n} {{{`);
  }
  for (const k of Object.keys(req)) {
    switch (k) {
      case "a": break;
      case "b": break;
      default: break;
    }
  }
  return n ? ok(1) : ok(2);
}

const arrow = (a: number): number => {
  return a > 1 ? 1 : 0;
};

class C {
  private v = 1;
  constructor(private readonly a: number) {
    this.v = a;
  }
  get size(): number { return this.v; }
  async run(x?: number): Promise<void> {
    try { await foo(x ?? 1); } catch (e) { throw e; }
  }
}
"""


def _tsscan() -> ModuleType:
    return _load("typescript-dev-one-gate", "tsscan")


def test_the_typescript_scan_finds_functions_methods_and_arrows_with_their_size_and_complexity() -> (
    None
):
    found = {f["name"]: f for f in _tsscan().functions(TS_SAMPLE)}
    assert set(found) == {"ok", "handle", "arrow", "constructor", "size", "run"}
    assert found["ok"]["loc"] == 3 and found["ok"]["cc"] == 1
    # 1 + if + && + for + 2 cases (not default) + ternary
    assert found["handle"]["loc"] == 13 and found["handle"]["cc"] == 7
    assert found["arrow"]["cc"] == 2
    assert (
        found["run"]["cc"] == 3
    )  # 1 + catch + ??; the optional `x?: number` is not a ternary


def test_the_typescript_scan_ignores_braces_and_keywords_in_comments_strings_and_templates() -> (
    None
):
    src = 'function f(a: string) {\n  if (a === `x${ "}" + `{`}y`) { return 1; } // } {\n  return 0;\n}\n'
    assert _tsscan().functions(src) == [{"name": "f", "loc": 4, "cc": 2}]


def test_the_typescript_scan_of_code_without_functions_is_empty_not_an_error(
    tmp_path: Path,
) -> None:
    (tmp_path / "types.ts").write_text(
        "export type A = { id: string };\n", encoding="utf-8"
    )
    raw = _tsscan().scan(tmp_path)
    assert raw["functions"] == [] and raw["modules"] == [{"file": "types.ts", "loc": 1}]


def test_the_typescript_scan_skips_dependencies_and_non_typescript_files(
    tmp_path: Path,
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.ts").write_text(
        "export function a() { return 1; }\n", encoding="utf-8"
    )
    (tmp_path / "node_modules" / "dep").mkdir(parents=True)
    (tmp_path / "node_modules" / "dep" / "b.ts").write_text(
        "function b() {}\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text("function c() {}\n", encoding="utf-8")
    raw = _tsscan().scan(tmp_path)
    assert [m["file"] for m in raw["modules"]] == ["src/a.ts"]


def test_the_typescript_metrics_stage_labels_its_numbers_as_an_approximation(
    tmp_path: Path,
) -> None:
    ws = tmp_path / "ws"
    (ws / "code" / "src").mkdir(parents=True)
    (ws / "code" / "src" / "main.ts").write_text(TS_SAMPLE, encoding="utf-8")
    env = {
        "PATH": "",
        "AGENTTRIAL_WORKSPACE": str(ws),
        "AGENTTRIAL_RESULT_DIR": str(tmp_path / "r"),
    }
    program = FAMILY / "typescript-dev-one-gate/programs/metrics.py"
    proc = subprocess.run(
        [sys.executable, str(program)], env=env, capture_output=True, check=False
    )
    assert proc.returncode == 0, proc.stderr.decode()
    doc = json.loads((tmp_path / "r/result.json").read_text(encoding="utf-8"))
    assert doc["status"] == "pass"
    scan = doc["details"]["typescript_scan"]
    assert scan["available"] is True and scan["approximate"] is True
    assert scan["values"]["function_count"] == 6 and scan["values"]["max_cc"] == 7
    assert doc["details"]["total_files"] == 1  # the old keys are still there
