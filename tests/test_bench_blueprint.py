"""The bench-answer-score blueprint: the matching rules, the score stage, the answer stage over a
loopback fake of a chat endpoint, and the flow that keeps the key away from the model.

The programs run as an image runs them (a separate process, environment variables, a temporary
workspace). No Docker and no model are needed.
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
BP = ROOT / "blueprints/bench/bench-answer-score"
EXAMPLE = ROOT / "examples/bench-answer-score"
KEY_VALUE = "loopback-key-value-0003"


def _load(name: str) -> Any:
    path = BP / "programs" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"bench_{name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    before = set(sys.modules)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
        # the programs import each other by bare name (`common`, `model`); another blueprint's tests
        # import a different `common`, so nothing loaded here may stay in the module cache
        for name in set(sys.modules) - before:
            del sys.modules[name]
    return module


matching = _load("matching")
scoring = _load("score")
answering = _load("answer")


def _flow() -> dict[str, Any]:
    return yaml.safe_load((BP / "flows/default.yaml").read_text(encoding="utf-8"))["spec"]


# --- the flow keeps the key and the model apart ----------------------------------------------------


def test_the_flow_is_answer_then_score_with_no_loop() -> None:
    task = _flow()["task"]
    assert [s["stage"] for s in task] == ["answer", "score"]


def test_the_model_never_reads_the_key_and_the_scorer_never_reads_the_case() -> None:
    answer, score = _flow()["task"]
    assert "key" not in answer["read"] and answer["write"] == ["answer"]
    assert set(answer["read"]) == {"task.md", "prompts", "cases"}
    assert set(score["read"]) == {"answer", "key"}  # no case, no prompt: it only compares


def test_only_the_answer_stage_has_the_network_and_the_key() -> None:
    answer = yaml.safe_load((BP / "stages/answer.yaml").read_text(encoding="utf-8"))["spec"]["run"]
    score = yaml.safe_load((BP / "stages/score.yaml").read_text(encoding="utf-8"))["spec"]["run"]
    assert answer["network"] == "bridge" and answer["pass_env"] == ["AGENT_API_KEY"]
    assert "network" not in score and "pass_env" not in score


# --- the matching rules ------------------------------------------------------------------------------


TARGET = {"id": "b1", "file": "app/calc.py", "line": 10, "within": 2}


def _hit(finding: dict[str, Any], target: dict[str, Any] = TARGET, within: int = 5) -> bool:
    return bool(matching.match_location([finding], [target], within)["caught"])


def test_a_finding_hits_by_file_and_line_within_the_window() -> None:
    assert _hit({"file": "app/calc.py", "line": 12})
    assert not _hit({"file": "app/calc.py", "line": 13})
    assert not _hit({"file": "app/other.py", "line": 10})


def test_paths_are_compared_loosely_but_not_by_a_partial_name() -> None:
    assert _hit({"file": "./app/calc.py", "line": 10})
    assert _hit({"file": "workspace/app/calc.py", "line": 10})
    assert not _hit({"file": "xapp/calc.py", "line": 10}) and not _hit({"file": "calc.py.bak", "line": 10})


def test_a_line_that_is_not_a_number_does_not_hit() -> None:
    for line in (None, "10", True):
        assert not _hit({"file": "app/calc.py", "line": line})


def test_the_default_window_applies_when_the_target_has_none() -> None:
    bare = {"id": "b", "file": "a.py", "line": 10}
    assert _hit({"file": "a.py", "line": 14}, bare, within=5)
    assert not _hit({"file": "a.py", "line": 16}, bare, within=5)


def test_a_scenario_id_hits_without_a_line_and_the_result_says_how() -> None:
    target = {"id": "b", "file": "a.py", "line": 1, "scenario": "task_01:x"}
    assert _hit({"scenario": "task_01:x"}, target) and not _hit({"scenario": "task_01:y"}, target)
    several = {**target, "scenario": ["task_01:x", "task_01:y"]}
    assert _hit({"scenario": "task_01:y"}, several)
    assert matching.match_location([{"scenario": "task_01:x"}], [target], 5)["by"] == {"b": "scenario"}
    assert matching.match_location([{"file": "a.py", "line": 2}], [target], 5)["by"] == {"b": "location"}


def test_one_finding_hits_one_target_and_the_rest_is_unmatched() -> None:
    targets = [{"id": "a", "file": "a.py", "line": 5}, {"id": "b", "file": "a.py", "line": 6}]
    one = [{"file": "a.py", "line": 5}]
    got = matching.match_location(one, targets, 5)
    assert got["caught"] == ["a"] and got["missed"] == ["b"]
    two = [{"file": "a.py", "line": 5}, {"file": "z.py", "line": 1}]
    assert matching.match_location(two, targets[:1], 5)["unmatched"] == [{"file": "z.py", "line": 1}]


def test_contains_and_choice() -> None:
    answer = {"findings": [{"issue": "Skips the FIRST price"}], "answer": "No, it does not"}
    assert matching.match_contains(answer, ["first", "price"])
    assert not matching.match_contains(answer, ["first", "tax"]) and not matching.match_contains(answer, [])
    assert matching.match_choice({"findings": [], "answer": " NO "}, {"answer": "no"})
    assert matching.match_choice({"findings": [], "answer": "n"}, {"answer": "no", "accept": ["n"]})
    assert not matching.match_choice({"findings": []}, {"answer": "no"})


def test_a_reply_that_cannot_be_read_is_named_never_guessed() -> None:
    for text in ("looks fine", "{not json", '{"findings": 7}', '{"findings": ["x"]}', ""):
        assert "unreadable" in matching.parse_answer(text)
    fenced = '```json\n{"findings": [{"file": "a.py", "line": 1}]}\n```'
    assert matching.parse_answer(fenced)["findings"][0]["line"] == 1


# --- one case, scored -------------------------------------------------------------------------------


def _bug_key(**extra: Any) -> dict[str, Any]:
    return {"rule": "location", "tags": ["Subtle", "off list"], "targets": [TARGET], **extra}


def test_a_bug_case_counts_targets_and_tags() -> None:
    reply = json.dumps({"findings": [{"file": "app/calc.py", "line": 11}, {"file": "z.py", "line": 1}]})
    details, usage = scoring.score(_bug_key(), reply, 5)
    assert details["outcome"] == "caught" and details["tags"] == ["subtle", "off_list"]
    assert usage == {"caught": 1, "caught_subtle": 1, "caught_off_list": 1, "missed": 0,
                     "missed_subtle": 0, "missed_off_list": 0, "unmatched_findings": 1}


def test_a_missed_bug_and_a_wrong_place() -> None:
    details, usage = scoring.score(_bug_key(), '{"findings": [{"file": "app/calc.py", "line": 90}]}', 5)
    assert details["outcome"] == "missed" and usage["missed"] == 1 and usage["unmatched_findings"] == 1


def test_a_clean_case_is_correct_or_a_false_alarm() -> None:
    clean = {"rule": "location", "tags": ["clean"], "targets": []}
    assert scoring.score(clean, '{"findings": []}', 5)[0]["outcome"] == "correct_clean"
    details, usage = scoring.score(clean, '{"findings": [{"issue": "x", "file": "a.py", "line": 1}]}', 5)
    assert details["outcome"] == "false_alarm" and usage == {"false_alarms": 1, "false_alarms_clean": 1}


def test_an_unreadable_reply_is_its_own_outcome_and_counts_as_neither_hit_nor_miss() -> None:
    details, usage = scoring.score(_bug_key(), "I could not decide.", 5)
    assert details["outcome"] == "unreadable" and usage == {"unreadable": 1}


def test_an_unknown_rule_is_named() -> None:
    details, _ = scoring.score({"rule": "vibes"}, '{"findings": []}', 5)
    assert details["outcome"] == "unreadable" and "unknown rule" in details["reason"]


# --- the programs, over loopback http ------------------------------------------------------------------


def _workspace(tmp_path: Path, case: str = "case_01") -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    shutil.copytree(EXAMPLE / "prompts", ws / "prompts")
    shutil.copytree(EXAMPLE / "cases", ws / "cases")
    shutil.copy(EXAMPLE / f"tasks/{case}.md", ws / "task.md")
    return ws


def _run(program: str, ws: Path, unit: str = "case_01", **env: str) -> dict[str, Any]:
    full = {
        **{k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT")},
        "AGENTTRIAL_WORKSPACE": str(ws),
        "AGENTTRIAL_RESULT_DIR": str(ws.parent / "result"),
        "AGENTTRIAL_UNIT": unit,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PROVIDER_RETRIES": "0",
        **env,
    }
    proc = subprocess.run([sys.executable, str(BP / "programs" / f"{program}.py")], env=full,
                          capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads((ws.parent / "result/result.json").read_text(encoding="utf-8"))


def _reply(text: str) -> Any:
    return lambda body, headers: (200, completion({"role": "assistant", "content": text},
                                                  prompt_tokens=1000, completion_tokens=100))


def test_the_prompt_holds_the_instructions_the_task_and_the_numbered_case_but_no_key(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    with serve(_reply('{"findings": []}')) as endpoint:
        _run("answer", ws, MODEL="m", BASE_URL=endpoint.base_url, AGENT_API_KEY=KEY_VALUE)
        sent = endpoint.requests[0]["messages"]
        auth = endpoint.headers[0].get("authorization", "")
    prompt = sent[1]["content"]
    assert "You review a small Python program" in prompt and "Find any defect" in prompt
    assert "=== app/calc.py ===\n1: def total(prices):\n2:     result = 0\n3:     for price in prices[1:]:" in prompt
    assert "skips_first_price" not in json.dumps(sent) and auth == f"Bearer {KEY_VALUE}"


def test_the_reply_is_kept_word_for_word_with_usage_and_cost(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    text = '```json\n{"findings": []}\n```  trailing words'
    with serve(_reply(text)) as endpoint:
        result = _run("answer", ws, MODEL="m", BASE_URL=endpoint.base_url, PRICE_INPUT_UNCACHED="1.0",
                      PRICE_INPUT_CACHED="0.5", PRICE_OUTPUT="2.0")
    assert result["status"] == "pass" and result["usage"]["tokens_in"] == 1000
    assert abs(result["usage"]["cost"] - (1000 * 1.0 + 100 * 2.0) / 1e6) < 1e-12
    assert json.loads((ws / "answer/case_01.json").read_text(encoding="utf-8"))["reply"] == text


def test_a_model_that_cannot_be_reached_is_an_error_and_writes_no_answer(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    with serve(lambda body, headers: (401, {"error": "no"})) as endpoint:
        result = _run("answer", ws, MODEL="m", BASE_URL=endpoint.base_url)
    assert result["status"] == "error" and "http 401" in result["summary"]
    assert not (ws / "answer").exists()  # a missing answer is never scored as a miss


def test_no_model_set_is_an_error_not_an_empty_answer(tmp_path: Path) -> None:
    result = _run("answer", _workspace(tmp_path))
    assert result["status"] == "error" and "MODEL" in result["summary"]


def test_a_long_case_is_cut_by_file_and_binary_files_are_skipped(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    (ws / "cases/case_01/app/big.py").write_text("\n".join(f"x{i} = {i}" for i in range(2000)), encoding="utf-8")
    (ws / "cases/case_01/app/blob.bin").write_bytes(b"\xff\xfe\x00\x01")
    with serve(_reply('{"findings": []}')) as endpoint:
        result = _run("answer", ws, MODEL="m", BASE_URL=endpoint.base_url, MAX_CASE_CHARS="500")
        prompt = endpoint.requests[0]["messages"][1]["content"]
    assert result["details"]["case_files_cut"] == ["app/big.py"] and "blob.bin" not in prompt


def test_the_stub_replays_a_canned_reply_without_a_model(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    shutil.copytree(EXAMPLE / "treatments/stub/stub", ws / "stub")
    result = _run("answer", ws, STUB_ANSWERS="stub/answers.json")
    assert result["status"] == "pass" and result["usage"] == {"answers": 1}
    assert "skips the first price" in json.loads((ws / "answer/case_01.json").read_text(encoding="utf-8"))["reply"]


def test_the_score_stage_reads_the_answer_and_the_key_and_always_passes(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "answer").mkdir(parents=True)
    (ws / "key").mkdir()
    shutil.copy(EXAMPLE / "key/case_01.json", ws / "key/case_01.json")
    reply = json.dumps({"findings": [{"file": "app/calc.py", "line": 3, "issue": "x"}]})
    (ws / "answer/case_01.json").write_text(json.dumps({"case": "case_01", "reply": reply}), encoding="utf-8")
    result = _run("score", ws)
    assert result["status"] == "pass" and result["details"]["outcome"] == "caught"
    assert result["usage"]["caught_easy"] == 1
    assert json.loads((ws / "score/case_01.json").read_text(encoding="utf-8"))["case"] == "case_01"


def test_a_missing_answer_or_key_is_an_error(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "key").mkdir(parents=True)
    shutil.copy(EXAMPLE / "key/case_01.json", ws / "key/case_01.json")
    assert _run("score", ws)["status"] == "error"
