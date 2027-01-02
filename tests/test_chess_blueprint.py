"""The chess-duel blueprint: the flow, the settings, whole games played by the stage programs on a
temporary workspace (canned replies and a loopback fake of a chat endpoint), and the standings.

The programs run as an image runs them (a separate process, environment variables, a temporary
workspace). No Docker and no model are needed; Node and npm are, for the referee.
"""

from __future__ import annotations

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
BP = ROOT / "blueprints/arena/chess-duel"
EXAMPLE = ROOT / "examples/chess-duel"
KEY_1, KEY_2 = "loopback-key-one-0001", "loopback-key-two-0002"
FOOLS_MATE = ["f2f3", "e7e5", "g2g4", "d8h4"]


def _yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["spec"]


@pytest.fixture(scope="module")
def programs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The stage programs next to their pinned Node package, as the image lays them out."""
    folder = tmp_path_factory.mktemp("chess-programs")
    shutil.copytree(BP / "programs", folder, dirs_exist_ok=True)
    for name in ("package.json", "package-lock.json"):
        shutil.copy(BP / name, folder / name)
    subprocess.run(["npm", "ci", "--omit=dev", "--ignore-scripts"], cwd=folder, check=True, capture_output=True)
    return folder


class Game:
    """One task on a temporary workspace: setup, then move and referee until the referee passes."""

    def __init__(self, programs: Path, root: Path, white: int = 1, fen: str = "", env: dict[str, str] | None = None) -> None:
        self.programs, self.ws, self.result, self.env = programs, root / "ws", root / "result", env or {}
        self.ws.mkdir(parents=True)
        task = f"# Game\n\nwhite: seat_{white}\n" + (f"fen: {fen}\n" if fen else "")
        (self.ws / "task.md").write_text(task, encoding="utf-8")
        self.tries = 0

    def stage(self, *command: str, env: dict[str, str] | None = None) -> dict[str, Any]:
        shutil.rmtree(self.result, ignore_errors=True)
        runner = "node" if command[0].endswith(".mjs") else sys.executable
        full = {"PATH": os.environ["PATH"], "AGENTTRIAL_WORKSPACE": str(self.ws),
                "AGENTTRIAL_RESULT_DIR": str(self.result), "AGENTTRIAL_UNIT": "game_01",
                "AGENTTRIAL_TRY": str(self.tries), **self.env, **(env or {})}
        subprocess.run([runner, str(self.programs / command[0]), *command[1:]], env=full, check=True, capture_output=True)
        return json.loads((self.result / "result.json").read_text(encoding="utf-8"))

    def turn(self, move: str | None, env: dict[str, str] | None = None) -> dict[str, Any]:
        self.tries += 1
        answers = self.ws / "answers"
        answers.mkdir(exist_ok=True)
        status = "ok" if move else "unreadable"
        (answers / "move.json").write_text(
            json.dumps({"try": self.tries, "status": status, "move": move, "seconds": 1.0, "usage": {}}), encoding="utf-8")
        return self.stage("referee.mjs", "referee", env=env)

    def play(self, moves: list[str | None], env: dict[str, str] | None = None) -> dict[str, Any]:
        assert self.stage("referee.mjs", "setup")["status"] == "pass"
        last: dict[str, Any] = {}
        for move in moves:
            last = self.turn(move, env)
        return last

    def state(self) -> dict[str, Any]:
        return json.loads((self.ws / "state/state.json").read_text(encoding="utf-8"))

    def final(self, env: dict[str, str] | None = None) -> dict[str, Any]:
        return self.stage("final.py", env=env)


# --- the flow and the settings ------------------------------------------------------------------


def test_the_flow_is_setup_then_a_loop_of_move_and_referee_then_final() -> None:
    task = _yaml(BP / "flows/default.yaml")["task"]
    assert task[0]["stage"] == "setup" and task[2]["stage"] == "final"
    assert [s["stage"] for s in task[1]["loop"]["stages"]] == ["move", "referee"]
    move = task[1]["loop"]["stages"][0]
    assert move["write"] == ["answers"] and "game" not in move["read"]


def test_only_the_move_stage_has_the_network_and_keys() -> None:
    for name in ("setup", "referee", "final"):
        run = _yaml(BP / f"stages/{name}.yaml")["run"]
        assert "network" not in run and "pass_env" not in run, name
    assert _yaml(BP / "stages/move.yaml")["run"]["pass_env"] == ["AGENT_API_KEY_1", "AGENT_API_KEY_2"]


def test_the_loop_allows_the_tries_the_referee_checks_against() -> None:
    tries = _yaml(BP / "flows/default.yaml")["task"][1]["loop"]["max_tries"]
    env = _yaml(BP / "stages/referee.yaml")["run"]["env"]
    assert env["LOOP_CEILING"] == str(tries) == "600"
    assert int(env["MAX_PLIES"]) * int(env["MAX_ATTEMPTS_PER_MOVE"]) <= tries


def test_the_legal_moves_are_not_shown_by_default() -> None:
    assert _yaml(BP / "stages/move.yaml")["run"]["env"]["SHOW_LEGAL_MOVES"] == "false"


def test_the_example_suite_validates_with_the_stub_arm() -> None:
    assert main(["validate", str(EXAMPLE), "--blueprint", str(BP), "--arm", "stub"]) == 0


def test_the_readme_lists_every_setting_with_its_default() -> None:
    readme = (BP / "README.md").read_text(encoding="utf-8")
    for path in sorted((BP / "stages").glob("*.yaml")):
        for name, default in _yaml(path)["run"].get("env", {}).items():
            row = next((line for line in readme.splitlines() if line.startswith("| `") and f"`{name}`" in line.split("|")[1]), "")
            assert f"`{default}`" in row, name


# --- games -------------------------------------------------------------------------------------


def test_checkmate_wins_and_the_report_counts_the_refused_attempt(programs: Path, tmp_path: Path) -> None:
    game = Game(programs, tmp_path)
    last = game.play(["e2e5", *FOOLS_MATE])
    assert last["status"] == "pass" and last["details"]["result"] == {"winner": 2, "ended_by": "checkmate"}
    done = game.final()
    assert done["usage"]["points_seat_2"] == 1 and done["usage"]["illegal_seat_1"] == 1
    assert done["usage"]["first_try_legal_seat_1"] == 1 and done["usage"]["plies"] == 4
    summary = (game.ws / "final/game_01/summary.md").read_text(encoding="utf-8")
    assert "**Winner: seat 2 wins**" in summary and "| **total points** | 0 | 1 |" in summary
    assert "d8h4" not in summary and "Qh4" in (game.ws / "final/game_01/game.pgn").read_text(encoding="utf-8")


def test_a_refused_move_keeps_the_turn_and_is_told_to_the_next_attempt(programs: Path, tmp_path: Path) -> None:
    game = Game(programs, tmp_path, white=2)
    assert game.play(["Nf3"])["status"] == "fail"
    state = game.state()
    assert state["seat"] == 2 and state["color"] == "white"
    assert state["refused"] == [{"move": "Nf3", "verdict": "unreadable"}]


@pytest.mark.parametrize("attempts", ["1", "3", "5"])
def test_the_forfeit_comes_after_the_set_number_of_refused_attempts(programs: Path, tmp_path: Path, attempts: str) -> None:
    game = Game(programs, tmp_path, env={"MAX_ATTEMPTS_PER_MOVE": attempts})
    game.play(["a1a1"] * (int(attempts) - 1))
    last = game.turn(None)
    assert last["details"]["result"] == {"winner": 2, "ended_by": "forfeit"}


@pytest.mark.parametrize(("env", "winner", "by"), [
    ({}, 1, "material"),
    ({"TIEBREAK": "none"}, 0, ""),
    ({"TIEBREAK": "illegal"}, 2, "illegal"),
    ({"PIECE_VALUES": "p=0,n=3,b=3,r=5,q=9"}, 2, "illegal"),
])
def test_the_move_limit_is_decided_by_the_settings(
        programs: Path, tmp_path: Path, env: dict[str, str], winner: int, by: str) -> None:
    game = Game(programs, tmp_path, env={"MAX_PLIES": "3", **env})
    last = game.play(["a1a1", "e2e4", "d7d5", "e4d5"])
    assert last["details"]["result"] == {"winner": winner, "ended_by": "ply_limit", "tiebreak": by}


def test_a_start_position_and_stalemate(programs: Path, tmp_path: Path) -> None:
    game = Game(programs, tmp_path, fen="7k/8/5K2/8/8/8/8/6Q1 w - - 0 1")
    last = game.play(["g1g6"])
    assert last["details"]["result"] == {"winner": 0, "ended_by": "draw_rule", "rule": "stalemate"}
    done = game.final({"DRAW_POINTS": "2"})
    assert done["usage"]["points_seat_1"] == done["usage"]["points_seat_2"] == 2


@pytest.mark.parametrize(("claim", "status"), [("true", "pass"), ("false", "fail")])
def test_repetition_ends_the_game_only_when_draws_are_claimed(
        programs: Path, tmp_path: Path, claim: str, status: str) -> None:
    game = Game(programs, tmp_path, env={"CLAIM_DRAWS": claim})
    last = game.play(["g1f3", "g8f6", "f3g1", "f6g8"] * 2)
    assert last["status"] == status


def test_a_dead_provider_ends_the_game_with_no_result(programs: Path, tmp_path: Path) -> None:
    game = Game(programs, tmp_path)
    game.stage("referee.mjs", "setup")
    for _ in range(3):
        game.tries += 1
        (game.ws / "answers").mkdir(exist_ok=True)
        (game.ws / "answers/move.json").write_text(json.dumps(
            {"try": game.tries, "status": "provider_error", "move": None, "seconds": 0.0, "usage": {}}), encoding="utf-8")
        last = game.stage("referee.mjs", "referee")
    assert last["details"]["result"] == {"winner": None, "ended_by": "provider_errors"}
    done = game.final()
    assert done["usage"]["no_result"] == 1 and done["usage"]["points_seat_1"] == done["usage"]["points_seat_2"] == 0


@pytest.mark.parametrize("env", [
    {"MAX_PLIES": "201"}, {"MAX_PLIES": "0"}, {"TIEBREAK": "coin"}, {"CLAIM_DRAWS": "yes"}, {"PIECE_VALUES": "p=one"},
])
def test_a_bad_setting_is_an_error_not_a_guess(programs: Path, tmp_path: Path, env: dict[str, str]) -> None:
    game = Game(programs, tmp_path, env=env)
    assert game.play(["e2e4"])["status"] == "error"


# --- the move stage against a fake endpoint -----------------------------------------------------


def _arm_players(game: Game, url: str) -> None:
    players = game.ws / "players"
    players.mkdir()
    seat = {"base_url": url, "price_input_uncached": 1.0, "price_input_cached": 1.0, "price_output": 2.0}
    (players / "players.json").write_text(json.dumps(
        {"seat_1": {"model": "one", **seat}, "seat_2": {"model": "two", **seat}}), encoding="utf-8")


@pytest.mark.parametrize("show", ["true", "false"])
def test_the_move_stage_asks_the_side_to_move_and_shows_the_legal_moves_only_when_set(
        programs: Path, tmp_path: Path, show: str) -> None:
    game = Game(programs, tmp_path, env={"AGENT_API_KEY_1": KEY_1, "AGENT_API_KEY_2": KEY_2})
    game.stage("referee.mjs", "setup")
    reply = completion({"role": "assistant", "content": 'I play {"move": "E2E4"}'}, prompt_tokens=100, completion_tokens=50)
    with serve(lambda body, headers: (200, reply)) as server:
        _arm_players(game, server.base_url)
        game.tries = 1
        moved = game.stage("move.py", env={"SHOW_LEGAL_MOVES": show})
        body, headers = server.requests[0], server.headers[0]
    assert moved["details"]["move"] == "e2e4" and moved["usage"]["tokens_in_seat_1"] == 100
    assert body["model"] == "one" and headers["authorization"] == f"Bearer {KEY_1}"
    prompt = body["messages"][1]["content"]
    assert ("The legal moves are:" in prompt) is (show == "true")
    assert "You play white" in prompt and "Moves so far: none yet" in prompt
    last = game.stage("referee.mjs", "referee")
    assert last["details"]["usage"]["tokens_out"] == 50
    score = json.loads((game.ws / "game/game.json").read_text(encoding="utf-8"))
    assert score["attempts"][0]["usage"]["cost"] == pytest.approx((100 * 1.0 + 50 * 2.0) / 1_000_000)


# --- the standings ------------------------------------------------------------------------------


def _experiment(root: Path, programs: Path, moves: list[str]) -> Path:
    exp = root / "exp"
    players = exp / "arms/a-vs-b/players"
    players.mkdir(parents=True)
    (players / "players.json").write_text(json.dumps({"seat_1": {"model": "a"}, "seat_2": {"model": "b"}}), encoding="utf-8")
    game = Game(programs, root / "game")
    game.play(list(moves))
    done = game.final()
    result = exp / "runs/a-vs-b/run-01/results/tasks/game_01/final/attempt-1/result"
    result.mkdir(parents=True)
    (result / "result.json").write_text(json.dumps(done), encoding="utf-8")
    (exp / "runs/a-vs-b/run-01/results/tasks/game_02").mkdir(parents=True)
    return exp


def test_the_standings_name_a_winner_give_totals_and_list_unfinished_games(programs: Path, tmp_path: Path) -> None:
    with_guide = _experiment(tmp_path / "x", programs, FOOLS_MATE)
    without = _experiment(tmp_path / "y", programs, ["a1a1"] * 3)
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts/chess-standings.py"), f"Guide={with_guide}", f"No guide={without}"],
        check=True, capture_output=True, text=True).stdout
    assert "| 1 | b | 1 | 1 | 0 | 0 | 1 |" in out and "| Replies cut off at the token limit | 0 | 0 |" in out and "**Winner: b**" in out
    assert "Unfinished games, not counted: a-vs-b game_02" in out
    assert "## Side by side" in out and "| Forfeits | 0 | 1 |" in out and "| Winner | b | b |" in out
    assert "| Cost | unknown | unknown |" in out


def test_the_game_pages_show_every_attempt_and_the_saved_thinking(programs: Path, tmp_path: Path) -> None:
    game = Game(programs, tmp_path / "game")
    game.play(["e2e5", *FOOLS_MATE])
    game.final()
    exp = tmp_path / "exp"
    (exp / "arms/a-vs-b/players").mkdir(parents=True)
    (exp / "arms/a-vs-b/players/players.json").write_text(
        json.dumps({"seat_1": {"model": "a"}, "seat_2": {"model": "b"}}), encoding="utf-8")
    run = exp / "workspaces/a-vs-b/run-01"
    shutil.copytree(game.ws, run)
    (run / "answers/thinking/game_01").mkdir(parents=True)
    (run / "answers/thinking/game_01/try-001.txt").write_text("I push the e pawn far", encoding="utf-8")
    out = tmp_path / "games"
    subprocess.run([sys.executable, str(ROOT / "scripts/chess-games.py"), str(out), f"guide={exp}"], check=True)
    page = (out / "guide/a-vs-b-game_01.md").read_text(encoding="utf-8")
    assert "**b wins (checkmate)**" in page and "lichess.org/analysis/pgn/f3_e5_g4_Qh4%23)" in page
    assert "| 1 | a | white | e2e5 | **no: illegal** |" in page and "Qh4# (d8h4) | yes" in page
    assert (out / "guide/a-vs-b-game_01-thinking/try-001.txt").read_text() == "I push the e pawn far"
    assert "| guide | [a-vs-b](guide/a-vs-b-game_01.md) |" in (out / "README.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(("fen", "move", "san"), [
    ("7k/P7/8/8/8/8/8/K7 w - - 0 1", "a7a8q", "a8=Q+"),
    ("4k3/8/8/8/8/8/8/4K2R w K - 0 1", "e1g1", "O-O"),
    ("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5d6", "exd6"),
])
def test_promotion_castling_and_en_passant_are_played(
        programs: Path, tmp_path: Path, fen: str, move: str, san: str) -> None:
    game = Game(programs, tmp_path, fen=fen)
    assert game.play([move])["details"]["verdict"] == "legal"
    assert game.state()["history"] == [san]


def test_a_reply_cut_off_at_the_token_limit_is_counted_as_such(programs: Path, tmp_path: Path) -> None:
    game = Game(programs, tmp_path, env={"AGENT_API_KEY_1": KEY_1, "MAX_ATTEMPTS_PER_MOVE": "1"})
    game.stage("referee.mjs", "setup")
    reply = completion({"role": "assistant", "content": "", "reasoning_content": "still thinking"})
    reply["choices"][0]["finish_reason"] = "length"
    with serve(lambda body, headers: (200, reply)) as server:
        _arm_players(game, server.base_url)
        game.tries = 1
        game.stage("move.py")
    game.stage("referee.mjs", "referee")
    assert game.final()["usage"]["cut_off_seat_1"] == 1
    assert (game.ws / "answers/thinking/game_01/try-001.txt").read_text(encoding="utf-8") == "still thinking"


@pytest.mark.parametrize(("env", "sent", "hint"), [
    ({"MAX_RESPONSE_TOKENS": "64000", "REQUEST_TIMEOUT": "600"}, 64000,
     "at most 64,000 output tokens, your thinking included and 600 seconds"),
    ({"MAX_RESPONSE_TOKENS": "none", "REQUEST_TIMEOUT": "600"}, None, "at most 600 seconds"),
    ({"MAX_RESPONSE_TOKENS": "none", "REQUEST_TIMEOUT": "none"}, None, ""),
    ({"MAX_RESPONSE_TOKENS": "64000", "SHOW_LIMITS": "false"}, 64000, ""),
])
def test_a_model_is_told_the_limits_that_are_set_and_no_others(
        programs: Path, tmp_path: Path, env: dict[str, str], sent: int | None, hint: str) -> None:
    game = Game(programs, tmp_path, env={"AGENT_API_KEY_1": KEY_1})
    game.stage("referee.mjs", "setup")
    reply = completion({"role": "assistant", "content": '{"move": "e2e4"}'})
    with serve(lambda body, headers: (200, reply)) as server:
        _arm_players(game, server.base_url)
        game.tries = 1
        assert game.stage("move.py", env=env)["details"]["move"] == "e2e4"
        body = server.requests[0]
    prompt = body["messages"][1]["content"]
    assert body.get("max_tokens") == sent
    assert (hint in prompt and prompt.startswith("Limits")) if hint else "Limits" not in prompt


def test_a_game_goes_on_from_moves_already_played(programs: Path, tmp_path: Path) -> None:
    game = Game(programs, tmp_path)
    (game.ws / "task.md").write_text("# Game 1\n\nwhite: seat_1\nmoves: f2f3 e7e5 g2g4\n", encoding="utf-8")
    assert game.stage("referee.mjs", "setup")["status"] == "pass"
    state = game.state()
    assert state["color"] == "black" and state["seat"] == 2 and state["history"] == ["f3", "e5", "g4"]
    assert game.turn("d8h4")["details"]["result"] == {"winner": 2, "ended_by": "checkmate"}
    assert game.final()["usage"]["plies"] == 1


def test_an_illegal_move_in_the_played_moves_is_an_error(programs: Path, tmp_path: Path) -> None:
    game = Game(programs, tmp_path)
    (game.ws / "task.md").write_text("white: seat_1\nmoves: e2e5\n", encoding="utf-8")
    assert game.stage("referee.mjs", "setup")["status"] == "error"
