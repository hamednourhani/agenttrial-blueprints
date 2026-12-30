"""The opt-in TypeScript type check (release 0.4.0) and the promise that the default did not change.

The compiler itself runs in the image and is proven by `scripts/check-containers.sh`; these tests
cover what runs on the host: the default build command is the one earlier runs used, the template
that turns the type check on is well formed, and both stages that build get the same command.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
BP = ROOT / "blueprints/longitudinal/typescript-dev-one-gate"

# The default build command of 0.1.0 to 0.3.0 (what exp06 ran on). It must not change silently:
# a different default would make earlier TypeScript runs and new ones incomparable.
DEFAULT_BUILD = (
    "node -e \"require('node:module').stripTypeScriptTypes("
    "require('node:fs').readFileSync('src/main.ts','utf8'))\""
)


def _check_py_defaults() -> dict[str, str]:
    namespace: dict[str, object] = {}
    source = (BP / "programs/check.py").read_text(encoding="utf-8")
    start = source.index("DEFAULTS = {")
    end = source.index("}\n", start) + 1
    exec(source[start:end], namespace)  # a literal dict of strings
    defaults = namespace["DEFAULTS"]
    assert isinstance(defaults, dict)
    return defaults


def test_the_default_build_and_run_commands_are_unchanged() -> None:
    defaults = _check_py_defaults()
    assert defaults["BUILD_COMMAND"] == DEFAULT_BUILD
    assert defaults["RUN_COMMAND"] == "node src/main.ts"


def test_the_example_suite_still_builds_the_old_way() -> None:
    settings = json.loads(
        (
            ROOT / "examples/typescript-dev-one-gate/files/settings/system.json"
        ).read_text(encoding="utf-8")
    )
    assert settings["BUILD_COMMAND"] == DEFAULT_BUILD


def test_no_stage_file_sets_a_build_command_so_the_default_stays_in_charge() -> None:
    for stage in (BP / "stages").glob("*.yaml"):
        assert "BUILD_COMMAND" not in stage.read_text(encoding="utf-8"), stage.name


def _typed() -> dict:
    return yaml.safe_load(
        (BP / "treatment-templates/model-typed/treatment.yaml").read_text(
            encoding="utf-8"
        )
    )


def test_the_typed_template_sets_one_command_for_both_stages_that_build() -> None:
    stages = _typed()["spec"]["stages"]
    assert set(stages) == {"agent", "smoke", "gate"}
    smoke = stages["smoke"]["run"]["env"]["BUILD_COMMAND"]
    assert smoke == stages["gate"]["run"]["env"]["BUILD_COMMAND"]
    for flag in (
        "--noEmit",
        "--strict",
        "--erasableSyntaxOnly",
        "--allowImportingTsExtensions",
    ):
        assert flag in smoke


def test_the_typed_template_keeps_the_settings_of_the_plain_one() -> None:
    plain = yaml.safe_load(
        (BP / "treatment-templates/model/treatment.yaml").read_text(encoding="utf-8")
    )
    typed = _typed()
    assert typed["spec"]["stages"]["agent"] == plain["spec"]["stages"]["agent"]
    assert typed["kind"] == plain["kind"] and typed["version"] == plain["version"]
    assert typed["name"] == "model-typed"
