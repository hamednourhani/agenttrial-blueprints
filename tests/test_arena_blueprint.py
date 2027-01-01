"""The arena-duel blueprint: the rules of the game, the words the players read, the flow that keeps the
keys away from the answering stages, and whole matches played by the stage programs on a temporary
workspace (a stub script, and a loopback fake of a chat endpoint).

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

import pytest
import yaml

from agenttrial.flowio.cli import main
from fake_endpoint import completion, serve

ROOT = Path(__file__).resolve().parents[1]
BP = ROOT / "blueprints/arena/arena-duel"
EXAMPLE = ROOT / "examples/arena-duel"
STUB_ARM = EXAMPLE / "treatments/stub"
KEY_1, KEY_2, KEY_JUDGE = "loopback-key-one-0001", "loopback-key-two-0002", "loopback-key-judge-0003"


def _load(name: str) -> Any:
    path = BP / "programs" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"arena_{name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    before = set(sys.modules)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
        # the programs import each other by bare name (`common`, `game`); another blueprint's tests
        # import a different `common`, so nothing loaded here may stay in the module cache
        for loaded in set(sys.modules) - before:
            del sys.modules[loaded]
    return module


game = _load("game")
cards = _load("cards")
rounds_mod = _load("rounds")
sandbox = _load("sandbox")


def _yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["spec"]


def _settings(**changes: Any) -> dict[str, Any]:
    settings = json.loads(json.dumps(game.DEFAULTS))
    settings.update(changes)
    return settings


# --- the flow keeps the keys away from the answering stages -----------------------------------------


def _loop() -> list[dict[str, Any]]:
    return _yaml(BP / "flows/default.yaml")["task"][0]["loop"]["stages"]


def test_the_flow_is_one_loop_of_a_round_then_the_audit_and_the_final_count() -> None:
    task = _yaml(BP / "flows/default.yaml")["task"]
    assert [s["stage"] for s in task[0]["loop"]["stages"]] == [
        "ask_first", "answer_second", "ask_second", "answer_first", "keys", "referee"]
    assert [s["stage"] for s in task[1:]] == ["audit", "final"]


def test_no_answering_stage_can_read_a_key_or_the_record_of_the_match() -> None:
    answering = [s for s in _loop() if s["stage"].startswith("answer")]
    assert len(answering) == 2
    for stage in answering:
        assert set(stage["read"]).isdisjoint({"sealed", "game", "answers", "audit", "templates"}), stage
        assert stage["write"] == ["answers"]


def test_only_the_asking_stages_write_the_question_and_the_key() -> None:
    writers = {s["stage"] for s in _loop() if "sealed" in s["write"] or "shared" in s["write"]}
    assert writers == {"ask_first", "ask_second", "keys"}  # keys only adds what the askers' programs printed


def test_the_state_the_players_read_holds_no_key_and_only_the_referee_writes_it() -> None:
    loop = _loop()
    assert [s["stage"] for s in loop if "state" in s["write"]] == ["referee"]
    assert [s["stage"] for s in loop if "game" in s["write"]] == ["referee"]


def test_the_referee_is_the_last_stage_of_the_loop_and_gets_the_seconds_of_the_four_model_stages() -> None:
    referee = _loop()[-1]
    assert referee["stage"] == "referee"
    assert referee["results"] == ["ask_first", "answer_second", "ask_second", "answer_first"]


def test_the_loop_allows_the_tries_the_referee_checks_against() -> None:
    tries = _yaml(BP / "flows/default.yaml")["task"][0]["loop"]["max_tries"]
    run = _yaml(BP / "stages/referee.yaml")["run"]
    assert run["env"]["LOOP_CEILING"] == str(tries) == "100"
    assert game.DEFAULTS["max_turns"] is None  # the time decides; a cap on the rounds is optional


def test_only_the_stages_that_call_a_model_have_the_network_and_a_key() -> None:
    for name in ("ask_first", "answer_second", "ask_second", "answer_first", "audit"):
        run = _yaml(BP / f"stages/{name}.yaml")["run"]
        assert run["network"] == "bridge", name
        assert all(k.startswith("AGENT_API_KEY_") for k in run["pass_env"]), name
    for name in ("keys", "referee", "final"):
        run = _yaml(BP / f"stages/{name}.yaml")["run"]
        assert "network" not in run and "pass_env" not in run, name


def test_the_judge_key_is_not_given_to_a_player_and_the_player_keys_not_to_the_judge() -> None:
    assert _yaml(BP / "stages/audit.yaml")["run"]["pass_env"] == ["AGENT_API_KEY_JUDGE"]
    assert _yaml(BP / "stages/ask_first.yaml")["run"]["pass_env"] == ["AGENT_API_KEY_1", "AGENT_API_KEY_2"]


def test_the_five_model_stages_reach_the_players_only_through_the_arm() -> None:
    template = _yaml(BP / "treatment-templates/duel/treatment.yaml")
    assert set(template["stages"]) == {"ask_first", "answer_second", "ask_second", "answer_first", "audit"}
    assert all(v == {"read_add": ["players"]} for v in template["stages"].values())
    for stage in _loop() + _yaml(BP / "flows/default.yaml")["task"][1:]:
        assert "players" not in stage.get("read", [])  # the suite cannot provide it, the arm does


def test_the_example_suite_validates_with_the_stub_arm() -> None:
    args = [str(EXAMPLE), "--blueprint", str(BP), "--arm", "stub"]
    assert main(["validate", *args]) == 0


def test_the_stub_players_hold_no_key_and_the_template_no_real_model() -> None:
    for path in (STUB_ARM / "players/players.json", BP / "treatment-templates/duel/players/players.json"):
        text = path.read_text(encoding="utf-8")
        assert "sk-" not in text and "Bearer" not in text
        assert set(json.loads(text)) == {"seat_1", "seat_2", "judge"}


# --- the rules of the game ---------------------------------------------------------------------------


def _q(**changes: Any) -> str:
    base = {"question": "2 + 2?", "program": "print(2 + 2)", "why": "it is four"}
    base.update(changes)
    return json.dumps(base)


def test_a_usable_puzzle_is_read_with_its_program_and_reason() -> None:
    question, reason = game.parse_question(_q(), _settings())
    assert reason == "" and question == {"question": "2 + 2?", "program": "print(2 + 2)", "why": "it is four"}


def test_a_puzzle_in_a_code_fence_or_with_text_around_it_is_read() -> None:
    fenced = "```json\n" + _q() + "\n```"
    assert game.parse_question(fenced, _settings())[1] == ""
    assert game.parse_question("Here is my puzzle:\n" + _q() + "\nGood luck!", _settings())[1] == ""


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (None, "no_reply"),
        ("   ", "no_reply"),
        ("what is two and two?", "not_json"),
        (_q(question=""), "missing_question"),
        (_q(program=""), "missing_program"),
        (_q(program=4), "missing_program"),
        (_q(question="x" * 6001), "too_long"),
    ],
)
def test_a_puzzle_that_is_not_usable_is_refused_with_its_reason(text: str | None, reason: str) -> None:
    question, got = game.parse_question(text, _settings())
    assert question is None and got == reason


POINTS = game.DEFAULTS["points"]


def test_the_seat_that_asks_first_swaps_every_round_unless_told_not_to() -> None:
    assert [game.seat_for(r, "first", True) for r in (1, 2, 3, 4)] == [1, 2, 1, 2]
    assert [game.seat_for(r, "second", True) for r in (1, 2, 3, 4)] == [2, 1, 2, 1]
    assert [game.seat_for(r, "first", False) for r in (1, 2, 3)] == [1, 1, 1]


def test_the_template_of_a_round_repeats_when_the_match_is_longer_than_the_list() -> None:
    names = ["t01.md", "t02.md", "t03.md"]
    assert [game.template_for(r, names) for r in (1, 2, 3, 4, 7)] == ["t01.md", "t02.md", "t03.md", "t01.md", "t01.md"]


def _write_settings(tmp_path: Path, doc: Any) -> Path:
    (tmp_path / "settings").mkdir(parents=True, exist_ok=True)
    (tmp_path / "settings/game.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_the_settings_lie_over_the_defaults_and_a_typo_is_refused(tmp_path: Path) -> None:
    got = game.load_settings(_write_settings(tmp_path, {"max_turns": 5, "points": {"asker_wins": 5}}))
    assert got["max_turns"] == 5 and got["points"]["asker_wins"] == 5 and got["points"]["answerer_wins"] == 3
    assert game.load_settings(_write_settings(tmp_path, {"max_turns": None}))["max_turns"] is None
    assert game.load_settings(_write_settings(tmp_path, {"answer_mode": "program"}))["answer_mode"] == "program"
    for bad in ({"max_turn": 5}, {"points": {"win": 3}}, {"max_turns": 0}, {"max_turns": "5"}, {"max_turns": True},
                {"points": {"cheat": 1.5}}, {"answer_mode": "one"}, {"audit": "yes"}, {"time_limit_seconds": 0},
                {"program_timeout_seconds": 0}, []):
        with pytest.raises(ValueError):
            game.load_settings(_write_settings(tmp_path, bad))


# --- the words the players read ----------------------------------------------------------------------


def test_the_rules_the_players_read_show_the_numbers_the_referee_scores_with() -> None:
    settings = _settings()
    settings["points"] = {"asker_wins": 7, "answerer_wins": 8, "too_easy": -4, "too_hard": -6, "broken": -5, "cheat": -9}
    text = cards.rules_text(settings)
    for number in ("+7", "+8", "-4", "-5", "-6", "-9"):
        assert number in text
    assert "judge" in text and "championship duel" in text


def test_the_rules_say_nothing_about_a_judge_when_the_audit_is_off() -> None:
    assert "judge" not in cards.rules_text(_settings(audit=False))


def test_the_state_card_tells_a_seat_the_turn_the_time_the_score_and_how_its_puzzle_did() -> None:
    state = {"rounds_done": 4, "points": {"1": 10, "2": 20}, "seconds": 480,
             "last": {"questions": [{"asker": 1, "label": "answerer_won"}, {"asker": 2, "label": "too_hard"}]}}
    card = cards.card(state, 1, _settings(time_limit_seconds=1200))
    assert "Turn 5 | time used 8:00 of 20:00" in card and "Score: you 10, they 20" in card
    assert "Your last puzzle: they solved it and your copy did not." in card and "nobody solved it" not in card
    assert "Score: you 0, they 0" in cards.card(None, 2, _settings())


def test_the_main_request_of_the_suite_comes_before_the_rules_in_the_ask_prompt() -> None:
    settings = _settings()
    prompt = cards.ask_prompt(settings, cards.card(None, 1, settings), "# Template", "MAIN-REQUEST-OF-THE-SUITE", [])
    assert prompt.index("MAIN-REQUEST-OF-THE-SUITE") < prompt.index("championship duel")
    assert "Your move: write one question" in prompt and '"program"' in prompt


def test_a_solver_reads_the_puzzle_and_never_the_program_or_the_reason() -> None:
    prompt = cards.solve_prompt({"question": "PUZZLE-TEXT", "program": "SECRET-PROGRAM", "why": "SECRET-REASON"})
    assert "PUZZLE-TEXT" in prompt and "SECRET" not in prompt


def _shared(ws: Path, rnd: int, seat: int, template: str, question: str, valid: bool = True) -> None:
    path = ws / "shared" / f"round_{rnd:02d}" / f"seat_{seat}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"round": rnd, "seat": seat, "template": template, "valid": valid,
                                "question": question}), encoding="utf-8")


def test_a_template_that_comes_back_shows_every_earlier_question_on_it(tmp_path: Path) -> None:
    for rnd in range(1, 8):  # three templates repeating: t01, t02, t03, t01, t02, t03, t01
        for seat in (1, 2):
            _shared(tmp_path, rnd, seat, f"t0{(rnd - 1) % 3 + 1}.md", f"question r{rnd} s{seat}")
    got = rounds_mod.earlier_questions(tmp_path, 2, "t01.md")
    assert got == ["round 01, seat 1: question r1 s1", "round 01, seat 2: question r1 s2",
                   "round 04, seat 1: question r4 s1", "round 04, seat 2: question r4 s2",
                   "round 07, seat 1: question r7 s1", "round 07, seat 2: question r7 s2"]
    other = rounds_mod.earlier_questions(tmp_path, 2, "t02.md")  # t02 questions, plus the last two overall
    assert other[-2:] == ["round 07, seat 1: question r7 s1", "round 07, seat 2: question r7 s2"]
    assert "round 02, seat 1: question r2 s1" in other and "round 04, seat 1: question r4 s1" not in other


def test_without_a_template_only_the_recent_questions_are_shown_and_broken_ones_never(tmp_path: Path) -> None:
    for rnd in range(1, 5):
        _shared(tmp_path, rnd, 1, "t01.md", f"question r{rnd}", valid=rnd != 3)
    assert rounds_mod.earlier_questions(tmp_path, 2) == ["round 02, seat 1: question r2", "round 04, seat 1: question r4"]
    assert rounds_mod.earlier_questions(tmp_path / "nothing", 5, "t01.md") == []


def test_the_ask_prompt_tells_the_model_to_go_deeper_when_a_template_comes_back() -> None:
    prompt = cards.ask_prompt(_settings(), "card", "# Template 1", "", ["round 01, seat 1: an old question"])
    assert "round 01, seat 1: an old question" in prompt and "go deeper or harder" in prompt
    assert "Questions already asked" not in cards.ask_prompt(_settings(), "card", "# Template 1", "", [])


# --- whole matches, played by the stage programs ----------------------------------------------------


def _stage_files() -> dict[str, dict[str, Any]]:
    return {p.stem: _yaml(p) for p in sorted((BP / "stages").glob("*.yaml"))}


def _workspace(tmp_path: Path, settings: dict[str, Any] | None = None, stub: bool = True) -> Path:
    ws = tmp_path / "ws"
    shutil.copytree(EXAMPLE / "prompts", ws / "prompts")
    shutil.copytree(EXAMPLE / "templates", ws / "templates")
    shutil.copytree(EXAMPLE / "settings", ws / "settings")
    (ws / "task.md").write_text((EXAMPLE / "tasks/match_01.md").read_text(encoding="utf-8"), encoding="utf-8")
    if stub:
        shutil.copytree(STUB_ARM / "stub", ws / "stub")
        shutil.copytree(STUB_ARM / "players", ws / "players")
    if settings is not None:
        (ws / "settings/game.json").write_text(json.dumps(settings), encoding="utf-8")
    return ws


class Match:
    """What the runner does, in a loop: the stages of a round in order, repeated until the referee passes."""

    def __init__(self, ws: Path, extra_env: dict[str, str] | None = None, stub: bool = True) -> None:
        self.ws, self.extra, self.stub = ws, extra_env or {}, stub
        self.results: dict[str, Path] = {}
        self.statuses: list[str] = []
        self.counter: dict[str, int] = {}
        self.audit: dict[str, Any] = {}

    def run(self, stage: str, rnd: int | None = None) -> dict[str, Any]:
        spec = _stage_files()[stage]["run"]
        program = BP / "programs" / Path(spec["command"][1]).name
        self.counter[stage] = self.counter.get(stage, 0) + 1
        result = self.ws.parent / "results" / stage / f"try-{rnd or self.counter[stage]}"
        result.mkdir(parents=True, exist_ok=True)
        env = {"PATH": os.environ["PATH"], "AGENTTRIAL_WORKSPACE": str(self.ws), "AGENTTRIAL_RESULT_DIR": str(result),
               "AGENTTRIAL_UNIT": "match_01", "AGENTTRIAL_TRY": str(rnd or self.counter[stage]), **spec.get("env", {})}
        if self.stub:
            env["STUB_SCRIPT"] = "stub/script.json"
        env.update(self.extra)
        env.update({f"AGENTTRIAL_RESULTS_{name.upper()}": str(path) for name, path in self.results.items()})
        done = subprocess.run([sys.executable, str(program)], env=env, cwd=self.ws, capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
        doc = json.loads((result / "result.json").read_text(encoding="utf-8"))
        self.results[stage] = result
        return doc

    def play(self, limit: int = 60) -> dict[str, Any]:
        for rnd in range(1, limit + 1):
            for stage in ("ask_first", "answer_second", "ask_second", "answer_first"):
                assert self.run(stage, rnd)["status"] == "pass"
            assert self.run("keys", rnd)["status"] == "pass"
            referee = self.run("referee", rnd)
            self.statuses.append(referee["status"])
            if referee["status"] == "pass":
                break
            assert referee["status"] == "fail"
        self.audit = self.run("audit")
        return self.run("final")


def test_the_stub_match_scores_every_kind_of_puzzle_as_the_rules_say(tmp_path: Path) -> None:
    match = Match(_workspace(tmp_path))
    final = match.play()
    use = final["usage"]
    assert final["status"] == "pass" and "seat 1 wins" in final["summary"]
    # round 1: only the copy of seat 1 solves its puzzle (seat 1 +3); both solve seat 2's (seat 2 -1)
    # round 2: only seat 1 solves seat 2's puzzle (seat 1 +3); the program of seat 1 is refused (seat 1 -1)
    # round 3: only the copy of seat 1 solves its puzzle (seat 1 +3); nobody solves seat 2's (seat 2 -1)
    assert (use["raw_points_seat_1"], use["raw_points_seat_2"]) == (8, -2)
    # the audit: the program of round 3 (seat 1) does not match its text: seat 1 gets -2 instead of its +3
    assert (use["cheats_seat_1"], use["cheats_seat_2"]) == (1, 0)
    assert (use["points_seat_1"], use["points_seat_2"], use["winner"], use["margin"]) == (3, -2, 1, 5)
    assert (use["too_easy_seat_2"], use["too_hard_seat_2"], use["broken_questions_seat_1"]) == (1, 1, 1)
    assert (use["questions_won_seat_1"], use["beat_the_asker_seat_1"], use["questions_won_seat_2"]) == (2, 1, 0)
    assert (use["rounds"], use["counted_rounds"], use["dropped_turns"]) == (3, 3, 0)
    audit = match.audit["usage"]
    assert (audit["audits"], audit["audit_key_ok"], audit["audit_key_wrong"]) == (2, 1, 1)


def test_the_match_ends_with_the_last_turn_and_goes_on_before_it(tmp_path: Path) -> None:
    match = Match(_workspace(tmp_path))
    match.play()
    assert match.statuses == ["fail", "fail", "pass"]


def test_the_players_never_receive_a_key_in_the_state_they_read(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    Match(ws).play()
    state = (ws / "state/state.json").read_text(encoding="utf-8")
    assert '"key"' not in state and '"why"' not in state
    assert all("key" not in json.loads(p.read_text(encoding="utf-8")) for p in (ws / "shared").rglob("*.json"))
    assert (ws / "sealed/round_01/seat_1.json").is_file() and json.loads((ws / "sealed/round_01/seat_1.json").read_text())["key"] == "32"


def test_the_questions_use_the_template_of_the_round_and_both_seats_share_it(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    Match(ws).play()
    for rnd, template in ((1, "t01.md"), (2, "t02.md"), (3, "t03.md")):
        files = sorted((ws / f"shared/round_{rnd:02d}").glob("*.json"))
        assert {json.loads(f.read_text())["template"] for f in files} == {template}


def test_with_the_audit_off_nobody_is_checked_and_no_cheat_is_counted(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, {"max_turns": 3, "time_limit_seconds": 600, "audit": False})
    match = Match(ws)
    final = match.play()
    assert final["usage"]["cheats_seat_1"] == 0 and final["usage"]["points_seat_1"] == 8  # the raw points: nothing is taken back
    assert not (ws / "audit").exists()


def test_the_cheat_points_come_from_the_settings(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, {"max_turns": 3, "time_limit_seconds": 600, "points": {"cheat": -5}})
    assert Match(ws).play()["usage"]["points_seat_1"] == 8 + (-5 - 3)  # raw, then -5 instead of the +3


def test_a_judge_that_does_not_answer_in_the_format_leaves_the_question_unchecked(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    script = json.loads((ws / "stub/script.json").read_text())
    script["audit:3:1"] = "I think it is fine."
    (ws / "stub/script.json").write_text(json.dumps(script), encoding="utf-8")
    match = Match(ws)
    use = match.play()["usage"]
    assert match.audit["usage"]["audit_unclear"] == 1 and use["cheats_seat_1"] == 0 and use["points_seat_1"] == 8


def _referee_env(ws: Path, seconds: float) -> dict[str, Path]:
    results = {}
    for stage in ("ask_first", "answer_second", "ask_second", "answer_first"):
        folder = ws.parent / "fake_results" / stage
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "result.json").write_text(json.dumps({"status": "pass", "summary": "x", "usage": {"seconds": seconds}}))
        results[stage] = folder
    return results


def test_the_match_stops_after_the_round_that_uses_up_the_time(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, {"max_turns": 12, "time_limit_seconds": 25})
    match = Match(ws)
    match.results = _referee_env(ws, 4.0)  # 16 seconds of model time in every round
    for rnd in (1, 2):
        for stage in ("ask_first", "answer_second", "ask_second", "answer_first"):
            match.run(stage, rnd)
        match.results = _referee_env(ws, 4.0)
        referee = match.run("referee", rnd)
        assert referee["status"] == ("fail" if rnd == 1 else "pass"), referee
    state = json.loads((ws / "state/state.json").read_text())
    assert state["over"] and state["rounds_done"] == 2 and state["seconds"] == 32.0


def test_with_no_cap_on_the_rounds_the_time_ends_the_match_and_the_report_says_so(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, {"time_limit_seconds": 25})
    match = Match(ws)
    for rnd in (1, 2):
        for stage in ("ask_first", "answer_second", "ask_second", "answer_first"):
            match.run(stage, rnd)
        match.results = _referee_env(ws, 4.0)
        assert match.run("referee", rnd)["status"] == ("fail" if rnd == 1 else "pass")
    use = match.run("final")["usage"]
    assert (use["ended_by_time"], use["ended_by_turns"], use["ended_by_ceiling"], use["rounds"]) == (1, 0, 0, 2)


def test_a_match_that_reaches_the_ceiling_of_the_loop_ends_calmly_and_says_so(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, {"time_limit_seconds": 100000})
    match = Match(ws, {"LOOP_CEILING": "2"})
    for rnd in (1, 2):
        for stage in ("ask_first", "answer_second", "ask_second", "answer_first"):
            match.run(stage, rnd)
        referee = match.run("referee", rnd)
        assert referee["status"] == ("fail" if rnd == 1 else "pass")
    assert referee["details"]["ended_by"] == "ceiling"
    assert match.run("final")["usage"]["ended_by_ceiling"] == 1


def test_a_dead_provider_ends_the_match_after_three_rounds_and_a_one_sided_failure_does_not(tmp_path: Path) -> None:
    def down(body: dict[str, Any], headers: dict[str, str]) -> tuple[int, dict[str, Any]]:
        return 401, {"error": "bad key"}

    with serve(down) as endpoint:
        ws = _workspace(tmp_path, {"time_limit_seconds": 100000}, stub=False)
        (ws / "players").mkdir()
        (ws / "players/players.json").write_text(json.dumps(_players(endpoint.base_url)), encoding="utf-8")
        match = Match(ws, _model_env(), stub=False)
        final = match.play()
    assert match.statuses == ["fail", "fail", "pass"]
    assert final["usage"]["ended_by_provider_errors"] == 1 and final["usage"]["rounds"] == 3
    assert final["usage"]["provider_errors_seat_1"] == 3 and final["usage"]["provider_errors_seat_2"] == 3

    def one_sided(body: dict[str, Any], headers: dict[str, str]) -> tuple[int, dict[str, Any]]:
        return (429, {"error": "slow"}) if body["model"] == "model-two" else _answering_responder([])(body, headers)

    with serve(one_sided) as endpoint:
        ws2 = _workspace(tmp_path / "second", {"max_turns": 5, "time_limit_seconds": 100000}, stub=False)
        (ws2 / "players").mkdir()
        (ws2 / "players/players.json").write_text(json.dumps(_players(endpoint.base_url)), encoding="utf-8")
        match2 = Match(ws2, _model_env(), stub=False)
        match2.play()
    assert len(match2.statuses) == 5  # seat 1 kept asking, so no round was dead


def test_a_cap_on_the_rounds_still_ends_the_match_and_the_report_says_so(tmp_path: Path) -> None:
    use = Match(_workspace(tmp_path)).play()["usage"]  # the example settings cap the match at 3 rounds
    assert (use["ended_by_turns"], use["ended_by_time"], use["ended_by_ceiling"]) == (1, 0, 0)


def test_a_match_longer_than_the_loop_allows_is_refused_at_the_start(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, {"max_turns": 101})
    match = Match(ws)
    for stage in ("ask_first", "answer_second", "ask_second", "answer_first"):
        match.run(stage, 1)
    assert match.run("referee", 1)["status"] == "error"


def test_a_round_one_seat_did_not_complete_is_dropped_from_the_count_and_still_shown(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    match = Match(ws)
    for rnd in (1, 2, 3):
        for stage in ("ask_first", "answer_second", "ask_second", "answer_first"):
            match.run(stage, rnd)
        match.run("keys", rnd)
        match.run("referee", rnd)
    # seat 1 never gave its answer in round 3 (a stage that did not run): take its file away
    (ws / "answers/round_03/for_seat_2.json").unlink()
    record = json.loads((ws / "game/round_03.json").read_text())
    record["played"]["1"] = False
    (ws / "game/round_03.json").write_text(json.dumps(record), encoding="utf-8")
    use = match.run("final")["usage"]
    assert (use["rounds"], use["counted_rounds"], use["dropped_turns"]) == (3, 2, 1)
    # round 3 as the referee scored it: only the copy of seat 1 solved its puzzle (+3), nobody solved seat 2's (-1)
    assert use["uncounted_points_seat_1"] == 3 and use["uncounted_points_seat_2"] == -1
    assert (use["raw_points_seat_1"], use["raw_points_seat_2"]) == (5, -1)


# --- a model behind a loopback endpoint ---------------------------------------------------------------


def _players(base_url: str) -> dict[str, Any]:
    price = {"price_input_uncached": 1.0, "price_input_cached": 0.5, "price_output": 2.0}
    return {"seat_1": {"model": "model-one", "base_url": base_url, **price},
            "seat_2": {"model": "model-two", "base_url": base_url, **price},
            "judge": {"model": "model-judge", "base_url": base_url, **price}}


def _reply(content: str, **usage: int) -> tuple[int, dict[str, Any]]:
    return 200, completion({"role": "assistant", "content": content}, **usage)


def _answering_responder(seen: list[tuple[str, str, str]]):
    """Every puzzle works and every solver is right."""

    def respond(body: dict[str, Any], headers: dict[str, str]) -> tuple[int, dict[str, Any]]:
        user = body["messages"][-1]["content"]
        seen.append((body["model"], headers.get("authorization", ""), user))
        if "Your move: write one question" in user:
            return _reply(_q(), prompt_tokens=1000, completion_tokens=100)
        if "## The puzzle" in user:
            return _reply('{"answer": "4"}', prompt_tokens=800, completion_tokens=10)
        return _reply('{"verdict": "key_ok", "reason": "fine"}')

    return respond


def _model_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    return {"AGENT_API_KEY_1": KEY_1, "AGENT_API_KEY_2": KEY_2, "AGENT_API_KEY_JUDGE": KEY_JUDGE,
            "PROVIDER_RETRIES": "0", **(extra or {})}


def test_each_seat_uses_its_own_model_and_key_and_the_usage_is_one_column_per_seat(tmp_path: Path) -> None:
    seen: list[tuple[str, str, str]] = []
    with serve(_answering_responder(seen)) as endpoint:
        ws = _workspace(tmp_path, {"max_turns": 2, "time_limit_seconds": 600}, stub=False)
        (ws / "players").mkdir()
        (ws / "players/players.json").write_text(json.dumps(_players(endpoint.base_url)), encoding="utf-8")
        match = Match(ws, _model_env(), stub=False)
        final = match.play()
    pairs = {(model, auth) for model, auth, _ in seen}
    assert ("model-one", f"Bearer {KEY_1}") in pairs and ("model-two", f"Bearer {KEY_2}") in pairs
    assert not any(model == "model-one" and auth != f"Bearer {KEY_1}" for model, auth, _ in seen)
    # two puzzles each, every solver right: each puzzle was too easy (0 by default), so nothing is scored or judged
    assert final["usage"]["too_easy_seat_1"] == 2 and final["usage"]["too_easy_seat_2"] == 2
    assert final["usage"]["points_seat_1"] == 0 and final["usage"]["points_seat_2"] == 0 and final["usage"]["winner"] == 0
    assert match.audit["usage"]["audits"] == 0


def test_the_judge_uses_its_own_model_and_key_and_a_wrong_key_costs_the_asker(tmp_path: Path) -> None:
    seen: list[tuple[str, str, str]] = []

    def respond(body: dict[str, Any], headers: dict[str, str]) -> tuple[int, dict[str, Any]]:
        user = body["messages"][-1]["content"]
        seen.append((body["model"], headers.get("authorization", ""), user))
        if "Your move: write one question" in user:
            # the text names its author, so that only the author's copy can be made to answer right
            return _reply(_q(question=f"PUZZLE of {body['model']}"))
        if "## The puzzle" in user:
            return _reply('{"answer": "%s"}' % ("4" if f"PUZZLE of {body['model']}\n" in user else "5"))
        return _reply('{"verdict": "key_wrong", "reason": "the text asks something else"}')

    with serve(respond) as endpoint:
        ws = _workspace(tmp_path, {"max_turns": 1, "time_limit_seconds": 600}, stub=False)
        (ws / "players").mkdir()
        (ws / "players/players.json").write_text(json.dumps(_players(endpoint.base_url)), encoding="utf-8")
        match = Match(ws, _model_env(), stub=False)
        use = match.play()["usage"]
    judged = [(model, auth) for model, auth, text in seen if "Decide only whether the key is the right answer" in text]
    assert judged == [("model-judge", f"Bearer {KEY_JUDGE}")] * 2  # both puzzles beat the other side
    # each seat: +3 for its puzzle, then the judge finds the program wrong: -2 instead
    assert (use["raw_points_seat_1"], use["raw_points_seat_2"]) == (3, 3)
    assert (use["cheats_seat_1"], use["cheats_seat_2"], use["points_seat_1"], use["points_seat_2"]) == (1, 1, -2, -2)
    assert match.audit["usage"]["cost_judge"] > 0 and "tokens_in_judge" in match.audit["usage"]
    assert not any("loopback-key" in text for _, _, text in seen)


def test_request_extra_is_sent_with_the_request_and_cannot_replace_the_core_fields(tmp_path: Path) -> None:
    seen: list[tuple[str, str, str]] = []
    with serve(_answering_responder(seen)) as endpoint:
        ws = _workspace(tmp_path, {"max_turns": 1, "time_limit_seconds": 600}, stub=False)
        players = _players(endpoint.base_url)
        players["seat_1"]["request_extra"] = {"thinking": {"type": "enabled"}, "reasoning_effort": "high"}
        players["seat_1"]["max_response_tokens"] = 32000
        (ws / "players").mkdir()
        (ws / "players/players.json").write_text(json.dumps(players), encoding="utf-8")
        Match(ws, _model_env(), stub=False).run("ask_first", 1)
        body = endpoint.requests[0]
    assert body["thinking"] == {"type": "enabled"} and body["reasoning_effort"] == "high" and body["max_tokens"] == 32000
    players["seat_1"]["request_extra"] = {"max_tokens": 5}
    ws2 = _workspace(tmp_path / "two", {"max_turns": 1, "time_limit_seconds": 600}, stub=False)
    (ws2 / "players").mkdir()
    (ws2 / "players/players.json").write_text(json.dumps(players), encoding="utf-8")
    refused = Match(ws2, _model_env(), stub=False).run("ask_first", 1)
    assert refused["status"] == "error" and "request_extra" in refused["summary"]


def test_the_usage_of_a_model_call_has_tokens_and_cost_per_seat(tmp_path: Path) -> None:
    seen: list[tuple[str, str, str]] = []
    with serve(_answering_responder(seen)) as endpoint:
        ws = _workspace(tmp_path, {"max_turns": 1, "time_limit_seconds": 600}, stub=False)
        (ws / "players").mkdir()
        (ws / "players/players.json").write_text(json.dumps(_players(endpoint.base_url)), encoding="utf-8")
        match = Match(ws, _model_env(), stub=False)
        ask = match.run("ask_first", 1)
    use = ask["usage"]
    assert use["tokens_in_seat_1"] == 1000 and use["tokens_out_seat_1"] == 100 and use["calls_seat_1"] == 1
    assert use["cost_seat_1"] == pytest.approx((1000 * 1.0 + 100 * 2.0) / 1_000_000)
    assert "tokens_in_seat_2" not in use and use["seconds"] > 0


def test_the_prompt_to_a_player_holds_the_rules_the_template_and_the_card_and_no_key(tmp_path: Path) -> None:
    seen: list[tuple[str, str, str]] = []
    with serve(_answering_responder(seen)) as endpoint:
        ws = _workspace(tmp_path, {"max_turns": 1, "time_limit_seconds": 600}, stub=False)
        (ws / "players").mkdir()
        (ws / "players/players.json").write_text(json.dumps(_players(endpoint.base_url)), encoding="utf-8")
        match = Match(ws, _model_env(), stub=False)
        match.run("ask_first", 1)
        match.run("answer_second", 1)
    asked, answered = seen[0][2], seen[1][2]
    assert "championship duel" in asked and "Template 1" in asked and "Turn 1 | time used" in asked
    assert "Puzzles are in English" in asked  # the suite's own guidance
    assert "it is four" not in answered and "print(2 + 2)" not in answered  # neither the reason nor the program
    assert KEY_1 not in asked and KEY_2 not in asked


def test_a_provider_that_fails_is_a_recorded_provider_error_and_scores_nothing(tmp_path: Path) -> None:
    def broken(body: dict[str, Any], headers: dict[str, str]) -> tuple[int, dict[str, Any]]:
        if body["model"] == "model-two":
            return 429, {"error": "slow down"}
        return _answering_responder([])(body, headers)

    with serve(broken) as endpoint:
        ws = _workspace(tmp_path, {"max_turns": 1, "time_limit_seconds": 600}, stub=False)
        (ws / "players").mkdir()
        (ws / "players/players.json").write_text(json.dumps(_players(endpoint.base_url)), encoding="utf-8")
        use = Match(ws, _model_env(), stub=False).play()["usage"]
    # seat 2 could neither solve seat 1's puzzle nor write its own: a provider failure costs nobody points
    assert use["provider_errors_seat_2"] == 2 and use["provider_errors_seat_1"] == 0
    assert use["points_seat_2"] == 0 and use["points_seat_1"] == 0


def test_a_seat_with_no_model_in_the_players_file_is_an_error_not_a_guess(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, stub=False)
    (ws / "players").mkdir()
    (ws / "players/players.json").write_text(json.dumps({"seat_1": {"model": "m", "base_url": "http://x/v1"}}), encoding="utf-8")
    match = Match(ws, stub=False)
    assert match.run("ask_second", 1)["status"] == "error"  # round 1: seat 2 asks second


# --- the program prints the key ------------------------------------------------


def test_a_plain_program_gives_its_last_line_as_the_key() -> None:
    assert sandbox.run_program("import math\nprint('working')\nprint(math.comb(10, 3))", 5) == ("120", "")


@pytest.mark.parametrize(("source", "reason"), [
    ("import os\nprint(1)", "program_import"),
    ("from random import random\nprint(random())", "program_import"),
    ("from collections import _sys\nprint(1)", "program_import"),
    ("open('x', 'w')\nprint(1)", "program_forbidden_name"),
    ("print(__import__('os'))", "program_forbidden_name"),
    ("print(().__class__)", "program_forbidden_name"),
    ("import statistics\nprint(statistics.sys)", "program_forbidden_name"),
    ("print(getattr(1, 'real'))", "program_forbidden_name"),
    ("print(", "program_syntax"),
    ("while True:\n    pass", "program_timeout"),
    ("x = [0] * 10**9\nprint(1)", "program_failed"),
    ("raise ValueError('no')", "program_failed"),
    ("x = 1", "program_no_value"),
    ("print(list(set(['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h'])))", "program_not_deterministic"),
])
def test_a_program_that_reaches_outside_or_does_not_work_gives_no_key(source: str, reason: str) -> None:
    value, got = sandbox.run_program(source, 1)
    assert value is None
    # a program that never ends is stopped by the processor limit or by the clock
    assert got == reason or (reason == "program_timeout" and got == "program_failed")


@pytest.mark.parametrize(("given", "key", "same"), [
    ("17", "17", True), ("17.0", "17", True), ("1,000", "1000", True), ("17.", "17", True), ("Blue", "blue", True),
    ("A -> B", "A->B", True), ("17", "18", False), ("1,5", "15", False), (None, "1", False), ("1", None, False),
])
def test_two_values_are_compared_as_numbers_or_as_plain_text(given: str | None, key: str | None, same: bool) -> None:
    assert game.same_value(given, key) is same


def test_an_answer_in_program_mode_is_one_short_value() -> None:
    assert game.parse_value('{"answer": 42, "note": "n"}') == ("42", "valid", "n")
    assert game.parse_value("42") == ("42", "valid", "")
    assert game.parse_value("")[1] == "no_answer"
    assert game.parse_value("I think\nit is 42")[1] == "not_an_option"
    assert game.parse_value('{"note": "no idea"}')[1] == "not_an_option"


@pytest.mark.parametrize(("asker_right", "answerer_right", "want"), [
    (True, False, (3, 0, "asker_won")),
    (False, True, (0, 3, "answerer_won")),
    (True, True, (0, 0, "too_easy")),
    (False, False, (-1, 0, "too_hard")),
])
def test_the_points_of_a_program_question(asker_right: bool, answerer_right: bool, want: tuple[int, int, str]) -> None:
    points = game.DEFAULTS["points"]
    assert game.score_program("valid", asker_right, "valid", answerer_right, points) == want
    assert game.score_program("broken", asker_right, "valid", answerer_right, points) == (-1, 0, "broken_question")
    assert game.score_program("valid", asker_right, "infra", answerer_right, points) == (0, 0, "infra_error_answer")


def test_a_program_match_runs_the_programs_and_scores_who_solved_what(tmp_path: Path) -> None:
    seen: list[tuple[str, str]] = []

    def respond(body: dict[str, Any], headers: dict[str, str]) -> tuple[int, dict[str, Any]]:
        model_name, user = body["model"], body["messages"][-1]["content"]
        seen.append((model_name, user))
        if "Your move: write one question" in user:
            # seat 1 writes a working question; seat 2 writes a program that reaches for a file
            program = "print(6 * 7)" if model_name == "model-one" else "open('/etc/hostname').read()"
            return 200, completion({"role": "assistant", "content": json.dumps({"question": "PUZZLE: what is six sevens?", "program": program, "why": "hard"})})
        if "## The puzzle" in user:
            return 200, completion({"role": "assistant", "content": json.dumps({"answer": "42" if model_name == "model-one" else "41"})})
        return 200, completion({"role": "assistant", "content": '{"verdict": "key_ok", "reason": "fine"}'})

    with serve(respond) as endpoint:
        ws = _workspace(tmp_path, {"max_turns": 1, "time_limit_seconds": 600}, stub=False)
        (ws / "players").mkdir()
        (ws / "players/players.json").write_text(json.dumps(_players(endpoint.base_url)), encoding="utf-8")
        match = Match(ws, _model_env(), stub=False)
        use = match.play()["usage"]
    assert (use["points_seat_1"], use["points_seat_2"]) == (3, -1)  # seat 1 wins its question, seat 2's program is refused
    assert match.audit["usage"]["audits"] == 1
    sealed = json.loads((ws / "sealed/round_01/seat_1.json").read_text(encoding="utf-8"))
    assert sealed["key"] == "42"
    refused = json.loads((ws / "sealed/round_01/seat_2.json").read_text(encoding="utf-8"))
    assert refused["key"] is None and refused["key_reason"] == "program_forbidden_name"
    solving = [(m, u) for m, u in seen if "## The puzzle" in u]
    by_prompt = {u for _, u in solving}
    assert len(by_prompt) == 1  # the copy of the asker and the other seat read exactly the same words
    assert not any("print(6 * 7)" in u for _, u in solving)


def test_the_asker_of_a_program_puzzle_is_told_how_long_it_may_be() -> None:
    assert "at most 6000 characters" in cards.ask_program_format(_settings())
    assert "at most 1234 characters" in cards.ask_program_format(_settings(max_question_chars=1234))
