"""Every blueprint in the repository is covered by tests, and a new one cannot slip in untested.

A blueprint is covered when its programs are tested and its example suite validates against it.
Programs: a blueprint with `programs/check.py` is covered by `test_language_blueprints.py`
automatically (every test runs once per blueprint). Any other layout needs its own tests and a
line in OWN_TESTS below, so adding a blueprint without tests fails here.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agenttrial.flowio.cli import main

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "blueprints/longitudinal"
BLUEPRINTS = sorted(d.name for d in FAMILY.iterdir() if d.is_dir())
# blueprints whose programs are not check.py, and the test file that runs them
OWN_TESTS = {
    "python-dev-one-gate": "tests/test_blueprint_programs.py",
    "python-dev-judge-gate": "tests/test_judge_blueprint.py",
}


@pytest.mark.parametrize("name", BLUEPRINTS)
def test_the_programs_of_every_blueprint_are_tested(name: str) -> None:
    if name in OWN_TESTS:
        assert (ROOT / OWN_TESTS[name]).is_file()
        return
    assert (FAMILY / name / "programs/check.py").is_file(), (
        f"{name} has no tests: use programs/check.py (tested for every blueprint) "
        "or write its tests and list them in OWN_TESTS"
    )


@pytest.mark.parametrize("name", BLUEPRINTS)
def test_every_blueprint_has_an_example_suite_that_validates_against_it(name: str) -> None:
    blueprint, example = FAMILY / name, ROOT / "examples" / name
    assert example.is_dir(), f"{name} needs an example suite in examples/{name}"
    assert (blueprint / "images/checks/Dockerfile").is_file()
    assert (blueprint / "images/agent/Dockerfile").is_file()
    env = (blueprint / "environments/checks-image.yaml").read_text(encoding="utf-8")
    assert f"agenttrial-{name}-checks:dev" in env and "images/checks/Dockerfile" in env
    args = [str(example), "--blueprint", str(blueprint)]
    assert main(["validate", *args]) == 0
    assert main(["validate", *args, "--arm", "stub"]) == 0
