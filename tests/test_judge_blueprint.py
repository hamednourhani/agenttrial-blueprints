"""The python-dev-judge-gate blueprint: the judge stage, its flow, and the report that joins it to the gate.

The judge program runs as an image runs it (a separate process, environment variables, a temporary
workspace) against a loopback fake of a chat endpoint. No Docker and no model are needed.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

from fake_endpoint import completion, serve

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "blueprints/longitudinal"
BP = FAMILY / "python-dev-judge-gate"
OLD = FAMILY / "python-dev-one-gate"
EXAMPLE = ROOT / "examples/python-dev-judge-gate"
KEY_VALUE = "loopback-key-value-0002"


def _load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
    return module


judge = _load(BP / "programs/judge.py", "judge_program")
report = _load(ROOT / "scripts/judge-report.py", "judge_report")


def _flow() -> dict[str, Any]:
    return yaml.safe_load((BP / "flows/default.yaml").read_text(encoding="utf-8"))["spec"]


def _workspace(tmp_path: Path, unit: str = "task_01") -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    shutil.copytree(EXAMPLE / "files/expected", ws / "expected")
    shutil.copy(EXAMPLE / f"tasks/{unit}.md", ws / "task.md")
    (ws / "code/app").mkdir(parents=True)
    (ws / "code/app/__init__.py").write_text("def create_system():\n    return object()\n", encoding="utf-8")
    return ws


def _run(ws: Path, unit: str = "task_01", **env: str) -> dict[str, Any]:
    full = {
        **{k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT")},
        "AGENTTRIAL_WORKSPACE": str(ws),
        "AGENTTRIAL_RESULT_DIR": str(ws.parent / "result"),
        "AGENTTRIAL_UNIT": unit,
        "AGENTTRIAL_TRY": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PROVIDER_RETRIES": "0",
        **env,
    }
    proc = subprocess.run(
        [sys.executable, str(BP / "programs/judge.py")],
        env=full, capture_output=True, text=True, timeout=120, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads((ws.parent / "result/result.json").read_text(encoding="utf-8"))


def _reply(doc: Any) -> Any:
    text = doc if isinstance(doc, str) else json.dumps(doc)
    return lambda body, headers: (200, completion({"role": "assistant", "content": text}, prompt_tokens=1000, completion_tokens=100))


# --- nothing else in the blueprint changed -------------------------------------------------------


def test_everything_but_the_judge_is_a_copy_of_python_dev_one_gate() -> None:
    """The judge blueprint differs from the plain one only by the judge; a drift would be a new experiment."""
    for rel in ("programs", "images", "stages/agent.yaml", "stages/smoke.yaml", "stages/gate.yaml",
                "stages/metrics.yaml", "requirements-agent.txt", "requirements-checks.txt"):
        old, new = OLD / rel, BP / rel
        files = [p.relative_to(old) for p in sorted(old.rglob("*")) if p.is_file() and "__pycache__" not in p.parts] if old.is_dir() else [Path()]
        assert files, rel
        for f in files:
            assert (old / f).read_bytes() == (new / f).read_bytes(), f"{rel}/{f} differs from python-dev-one-gate"
    assert {p.name for p in (BP / "programs").iterdir()} - {p.name for p in (OLD / "programs").iterdir()} == {"judge.py"}


def test_the_old_python_blueprint_has_no_judge() -> None:
    assert not (OLD / "stages/judge.yaml").exists() and not (OLD / "programs/judge.py").exists()
    assert "judge" not in (OLD / "flows/default.yaml").read_text(encoding="utf-8")


# --- the flow keeps the judge away from the agent and the hidden scenarios -------------------------


def test_the_judge_runs_before_the_gate_and_only_records() -> None:
    task = _flow()["task"]
    loop_a = task[0]["loop"]["stages"]
    assert [s.get("stage") for s in loop_a] == [None, "judge", "gate"]
    judge_stage = loop_a[1]
    assert set(judge_stage["read"]) == {"task.md", "code", "expected"}
    assert judge_stage["write"] == ["judge"]  # not under feedback: the agent never reads it
    assert task[1]["stage"] == "metrics"


def test_the_agent_cannot_read_what_the_judge_reads_or_writes() -> None:
    agent = _flow()["task"][0]["loop"]["stages"][0]["loop"]["stages"][0]
    assert agent["stage"] == "agent"
    assert not {"judge", "expected", "checks"} & set(agent["read"])


def test_the_judge_may_not_gate() -> None:
    """The stage only ever writes a pass (or nothing), whatever the model says."""
    source = (BP / "programs/judge.py").read_text(encoding="utf-8")
    statuses = {line.split("write_result(")[1].split(",")[0].strip() for line in source.splitlines() if "write_result(" in line and "def " not in line}
    assert statuses == {'"pass"'}


# --- parsing ---------------------------------------------------------------------------------------


KNOWN = {"task_01:a", "task_01:b"}


def test_a_fenced_reply_is_read_and_the_verdict_comes_from_the_lists() -> None:
    reply = '```json\n{"verdict": "ok", "violations": [{"scenario": "task_01:a", "issue": "x", "file": "f.py", "line": 3, "severity": "high"}]}\n```'
    out = judge.parse_reply(reply, KNOWN)
    assert out["verdict"] == "problem" and out["said"] == "ok"
    assert out["violated_ids"] == ["task_01:a"] and out["off_list"] == []


def test_a_finding_without_a_known_scenario_is_off_the_list() -> None:
    reply = json.dumps({"verdict": "problem", "violations": [
        {"scenario": None, "issue": "no check on empty names"},
        {"scenario": "task_09:invented", "issue": "y"}], "unsure": ["task_01:b", "task_01:zzz"]})
    out = judge.parse_reply(reply, KNOWN)
    assert len(out["off_list"]) == 2 and out["on_list"] == [] and out["violated_ids"] == []
    assert out["off_list"][1]["unknown_scenario"] == "task_09:invented"
    assert out["unsure_ids"] == ["task_01:b"]


def test_an_unreadable_reply_is_named_never_guessed() -> None:
    for text in ("I think it is fine.", "{not json", '{"violations": 7}', ""):
        assert "parse_error" in judge.parse_reply(text, KNOWN)


def test_the_expected_scenarios_are_cumulative_and_come_only_from_the_expected_folder(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    one = [i for i, _ in judge.read_expected(ws, "task_01")]
    two = [i for i, _ in judge.read_expected(ws, "task_02")]
    assert one and set(one) < set(two)
    assert all(i.startswith("task_01:") for i in one)


def test_a_retired_scenario_leaves_the_list_from_that_task_on(tmp_path: Path) -> None:
    (tmp_path / "expected").mkdir()
    (tmp_path / "expected/task_01.md").write_text("# x\n\n- task_01:a\n- task_01:b\n", encoding="utf-8")
    (tmp_path / "expected/task_02.md").write_text("- task_02:c\n- retired task_01:a\n", encoding="utf-8")
    assert [i for i, _ in judge.read_expected(tmp_path, "task_01")] == ["task_01:a", "task_01:b"]
    assert [i for i, _ in judge.read_expected(tmp_path, "task_02")] == ["task_01:b", "task_02:c"]


def test_the_prompt_names_scenarios_by_id_and_holds_no_hidden_input() -> None:
    hidden = json.loads((EXAMPLE / "files/checks/scenarios/task_01.json").read_text(encoding="utf-8"))
    prompt = judge.build_prompt("the task", [("task_01:ping_returns_ok", "task_01.md")], "=== a.py ===\n1: x = 1")
    assert "task_01:ping_returns_ok" in prompt and "the task" in prompt
    inputs = [json.dumps(step["request"], sort_keys=True) for sc in hidden["scenarios"] for step in sc["steps"]]
    assert inputs and not any(i in prompt for i in inputs)


# --- the program, over loopback http ----------------------------------------------------------------


def test_a_judge_reply_is_recorded_with_usage_and_cost(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    ids = [i for i, _ in judge.read_expected(ws, "task_01")]
    reply = {"verdict": "problem", "violations": [
        {"scenario": ids[1], "issue": "legacy ping missing", "file": "app/__init__.py", "line": 2, "severity": "high"},
        {"scenario": None, "issue": "create_system returns a bare object", "file": "app/__init__.py", "line": 2, "severity": "medium"}],
        "unsure": [ids[2]]}
    with serve(_reply(reply)) as endpoint:
        result = _run(ws, MODEL="judge-model", BASE_URL=endpoint.base_url, AGENT_API_KEY=KEY_VALUE,
                      PRICE_INPUT_UNCACHED="1.0", PRICE_INPUT_CACHED="0.5", PRICE_OUTPUT="2.0")
        sent = json.dumps(endpoint.requests)
        auth = endpoint.headers[0].get("authorization", "")
    assert result["status"] == "pass"
    d = result["details"]
    assert d["verdict"] == "problem" and d["violated_ids"] == [ids[1]] and d["unsure_ids"] == [ids[2]]
    assert len(d["off_list"]) == 1 and d["available"] is True and d["expected_total"] == len(ids)
    u = result["usage"]
    assert u["judge_calls"] == 1 and u["judge_problems"] == 1 and u["judge_tokens_in"] == 1000
    assert abs(u["judge_cost"] - (1000 * 1.0 + 100 * 2.0) / 1e6) < 1e-12
    assert "cost" not in u  # the report's cost column stays the agent's alone
    assert json.loads((ws / "judge/verdict.json").read_text(encoding="utf-8"))["violated_ids"] == [ids[1]]
    assert auth == f"Bearer {KEY_VALUE}" and "checks" not in sent and "feedback" not in os.listdir(ws)
    on_disk = "".join(p.read_text(encoding="utf-8", errors="replace") for p in ws.parent.rglob("*") if p.is_file())
    assert KEY_VALUE not in on_disk


def test_code_lines_are_numbered_in_the_prompt(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    with serve(_reply({"verdict": "ok", "violations": []})) as endpoint:
        result = _run(ws, MODEL="m", BASE_URL=endpoint.base_url)
        prompt = endpoint.requests[0]["messages"][1]["content"]
    assert result["details"]["verdict"] == "ok" and "usage" in result and "judge_problems" not in result["usage"]
    assert "=== app/__init__.py ===\n1: def create_system():" in prompt


def test_without_a_model_it_records_that_nothing_was_judged(tmp_path: Path) -> None:
    result = _run(_workspace(tmp_path))
    assert result["status"] == "pass" and result["details"]["available"] is False
    assert result["usage"] == {"judge_unavailable": 1}


def test_an_endpoint_error_is_recorded_and_never_blocks(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    with serve(lambda body, headers: (400, {"error": "bad"})) as endpoint:
        result = _run(ws, MODEL="m", BASE_URL=endpoint.base_url)
    assert result["status"] == "pass"
    assert result["details"]["available"] is False and result["details"]["error"] == "http 400"
    assert result["usage"] == {"judge_unavailable": 1}


def test_an_unreadable_reply_is_counted(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    with serve(_reply("looks fine to me")) as endpoint:
        result = _run(ws, MODEL="m", BASE_URL=endpoint.base_url)
    assert result["status"] == "pass" and "parse_error" in result["details"]
    assert result["usage"]["judge_unparsed"] == 1


def test_a_reply_cut_at_the_limit_is_named_and_its_start_is_kept(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    cut = lambda body, headers: (200, {**completion({"role": "assistant", "content": '{"verdict": "pro'}),  # noqa: E731
                                       "choices": [{"finish_reason": "length", "message": {"role": "assistant", "content": '{"verdict": "pro'}}]})
    with serve(cut) as endpoint:
        result = _run(ws, MODEL="m", BASE_URL=endpoint.base_url)
    assert "cut at the output limit" in result["details"]["parse_error"]
    assert result["details"]["reply_head"] == '{"verdict": "pro' and result["usage"]["judge_unparsed"] == 1


def test_reasoning_tokens_are_counted(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    def reply(body: Any, headers: Any) -> tuple[int, dict[str, Any]]:
        doc = completion({"role": "assistant", "content": json.dumps({"verdict": "ok", "violations": []})})
        doc["usage"]["completion_tokens_details"] = {"reasoning_tokens": 7}
        return 200, doc
    with serve(reply) as endpoint:
        result = _run(ws, MODEL="m", BASE_URL=endpoint.base_url)
    assert result["usage"]["judge_reasoning_tokens"] == 7


def test_a_long_program_is_cut_by_file_and_the_cut_is_named(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    (ws / "code/app/big.py").write_text("\n".join(f"x{i} = {i}" for i in range(2000)), encoding="utf-8")
    with serve(_reply({"verdict": "ok", "violations": []})) as endpoint:
        result = _run(ws, MODEL="m", BASE_URL=endpoint.base_url, MAX_CODE_CHARS="500")
    assert result["details"]["code_files_cut"] == ["app/big.py"]


# --- the report ----------------------------------------------------------------------------------------


def _write(root: Path, task: str, stage: str, number: int, details: dict[str, Any]) -> None:
    path = root / f"tasks/{task}/{stage}/try-{number}/attempt-1/result"
    path.mkdir(parents=True)
    (path / "result.json").write_text(json.dumps({"status": "pass", "details": details}), encoding="utf-8")


def test_the_report_joins_judge_and_gate_by_task_and_try(tmp_path: Path) -> None:
    j = lambda **kw: {"available": True, "verdict": "problem", "violated_ids": [], "unsure_ids": [], "on_list": [], "off_list": [], **kw}  # noqa: E731
    _write(tmp_path, "task_01", "judge", 1, j(violated_ids=["a", "b"], on_list=[{"scenario": "b", "issue": "wrong b"}],
                                             off_list=[{"issue": "extra", "scenario": None}]))
    _write(tmp_path, "task_01", "gate", 1, {"failed_ids": ["a", "c"]})
    _write(tmp_path, "task_01", "judge", 2, j(verdict="ok"))
    _write(tmp_path, "task_01", "gate", 2, {"failed_ids": []})
    _write(tmp_path, "task_02", "judge", 1, {"available": False})
    _write(tmp_path, "task_02", "gate", 1, {"failed_ids": ["z"]})
    out = report.summarize(report.load(tmp_path))
    c = out["counts"]
    assert (c["caught"], c["missed"], c["false_alarm"], c["off_list"]) == (1, 1, 1, 1)
    assert c["tries"] == 2 and c["tries_both_clean"] == 1 and c["judge_not_usable"] == 1
    assert out["false_alarms"][0]["scenario"] == "b" and out["false_alarms"][0]["issue"] == "wrong b"
    assert out["off_list"][0]["gate"] == "failed"
