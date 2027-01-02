# agenttrial-blueprints

[![Last commit](https://img.shields.io/github/last-commit/hamednourhani/agenttrial-blueprints)](https://github.com/hamednourhani/agenttrial-blueprints/commits/main)
[![agenttrial 1.0.x](https://img.shields.io/badge/agenttrial-1.0.x-blue)](https://github.com/hamednourhani/agenttrial)
[![Coding blueprints](https://img.shields.io/github/directory-file-count/hamednourhani/agenttrial-blueprints/blueprints/longitudinal?type=dir&label=coding%20blueprints)](https://github.com/hamednourhani/agenttrial-blueprints/tree/main/blueprints/longitudinal)
[![Bench blueprints](https://img.shields.io/github/directory-file-count/hamednourhani/agenttrial-blueprints/blueprints/bench?type=dir&label=bench%20blueprints)](https://github.com/hamednourhani/agenttrial-blueprints/tree/main/blueprints/bench)
[![Arena blueprints](https://img.shields.io/github/directory-file-count/hamednourhani/agenttrial-blueprints/blueprints/arena?type=dir&label=arena%20blueprints)](https://github.com/hamednourhani/agenttrial-blueprints/tree/main/blueprints/arena)
[![Docker needed](https://img.shields.io/badge/Docker-needed-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/get-docker/)
[![Docs](https://img.shields.io/badge/docs-read-blue)](https://github.com/hamednourhani/agenttrial/blob/main/docs/README.md)

Ready-made blueprints for [agenttrial](https://github.com/hamednourhani/agenttrial), each with a small example suite and a free arm, so you can run a real experiment without writing a flow.

A **blueprint** is the machinery of one kind of experiment: the flow (which stages run, in what order, with which loops), the stage files, where each stage runs, the programs the stages run and the Dockerfiles of their images. A **suite** holds only the content (tasks, hidden checks, brief) and names the blueprint it runs on. The `agenttrial` tool knows no stage by name: everything in this repository is data and programs you can read, copy and change.

## The blueprints

| Family | Blueprint | What it does |
| --- | --- | --- |
| coding | [`longitudinal/python-dev-one-gate`](blueprints/longitudinal/python-dev-one-gate/) | A model builds a Python package task by task; one gate re-runs the hidden scenarios of every task so far. |
| coding | [`longitudinal/python-dev-judge-gate`](blueprints/longitudinal/python-dev-judge-gate/) | `python-dev-one-gate` plus an LLM judge before the gate. The judge only records; compare it with the gate afterwards. |
| coding | [`longitudinal/go-dev-one-gate`](blueprints/longitudinal/go-dev-one-gate/) | A model builds a Go program task by task; one gate re-runs the hidden scenarios of every task so far. |
| coding | [`longitudinal/java-dev-one-gate`](blueprints/longitudinal/java-dev-one-gate/) | A model builds a Java (Gradle) program task by task; one gate re-runs the hidden scenarios of every task so far. |
| coding | [`longitudinal/typescript-dev-one-gate`](blueprints/longitudinal/typescript-dev-one-gate/) | A model builds a TypeScript program task by task; one gate re-runs the hidden scenarios of every task so far. |
| bench | [`bench/bench-answer-score`](blueprints/bench/bench-answer-score/) | One model answer per case, scored against a hidden key (`location`, `contains`, `choice`). One arm per model. The use case (bugs, security, triage) is the suite. Suites and example runs are listed in its README. |
| arena | [`arena/arena-duel`](blueprints/arena/arena-duel/) | Two models duel with puzzles: each writes a puzzle and a program that computes its answer, and solves the other's. A referee that uses no model scores every round and a judge checks the programs at the end. Points, turns, time and the topics are settings of the suite; one arm per duel, so a championship is one arm per pair. [Flow diagram](blueprints/arena/arena-duel/README.md#the-flow). [Suite](https://github.com/hamednourhani/agenttrial-suites/tree/main/arena-duel-quiz-mixed-v1), [example run](https://github.com/hamednourhani/agenttrial-runs/tree/main/experiments/exp22-arena-duel-mixed). |
| arena | [`arena/chess-duel`](blueprints/arena/chess-duel/) | Two models play chess, one game per task. A referee that uses no model checks every move with a chess library. Forfeit, move limit, tie-break and points are settings, and so is whether a model is shown the legal moves. One arm per pair. [Flow diagram](blueprints/arena/chess-duel/README.md). |

**Coding blueprints** (`blueprints/longitudinal/`) build a program task by task, with a hidden gate after each task. **Bench blueprints** (`blueprints/bench/`) are not coding runs: a model answers fixed cases and a scorer compares the answers with a hidden key. **Arena blueprints** (`blueprints/arena/`) put models against each other, with a referee that uses no model: they set each other puzzles, or they play chess. All three families run on the same tool; only the stages differ.

The `*-dev-one-gate` blueprints, one per language, share one flow (the judge blueprint adds one stage before the gate): the agent and a build check ("smoke") repeat on their own up to 4 times, then the gate runs, and the whole group repeats up to 10 times until the gate passes. Metrics run once per task.

```text
for each task:
  loop A, up to 10 tries, ends when the gate passes
    loop B, up to 4 tries, ends when the build check passes
      agent -> smoke
    gate                  (hidden checks of every task so far)
  metrics                 (once, after the loops)
```

The report adds up the numbers the stages report, one column per name: `tries`, `smoke_checks`, `regressions` (earlier checks that broke again), `steps`, `tokens_in`, `tokens_out`, `cached_tokens`, `reasoning_tokens`, `truncated_responses` and `cost`. Each blueprint's own README has the flow picture, the stage table, the settings an arm can change, and how to extend it.

## Checking a change

Two checks, both free (no model is called):

```bash
uv run --project ../agenttrial pytest tests
scripts/check-containers.sh
```

The tests run the stage programs on the host against a fake model endpoint. `scripts/check-containers.sh` builds the images of each blueprint and runs the `stub` arm of its example suite through real containers (needs Docker and `agenttrial` on the PATH). It fails when a build or a run fails, a stage ends in error, the run stalls, the report loses its `tries` or `truncated_responses` column, or the blueprint's `VERSION` is missing from the snapshot. Pass language names to check only some: `scripts/check-containers.sh go java`. Run both after any change to a blueprint and before a release.

## Versions

All blueprints share one release version (the `VERSION` file in each folder, the tag of this repository, and [CHANGELOG.md](CHANGELOG.md)). An experiment copies its blueprint when it is built and never reads this repository again, so a new version never changes an existing run. To run on a version, check out its tag.

## Use one

You need [agenttrial installed](https://github.com/hamednourhani/agenttrial/blob/main/docs/start/install.md) and Docker running. Clone this repository, then, from its root:

```bash
agenttrial validate examples/python-dev-one-gate \
  --blueprint blueprints/longitudinal/python-dev-one-gate
agenttrial build \
  --suite examples/python-dev-one-gate \
  --blueprint blueprints/longitudinal/python-dev-one-gate \
  --runs-root ~/runs \
  --experiment try-01
agenttrial run \
  --runs-root ~/runs \
  --experiment try-01 \
  --arm stub \
  --yes
agenttrial report \
  --runs-root ~/runs \
  --experiment try-01
```

`build` checks the suite against the blueprint, builds the images of every stage (the first time takes a few minutes) and freezes both. It is done once per experiment. The `stub` arm of an example suite is free: a fake agent replays fixed answers, with no model and no key. If it ends with `done`, your machine, the images and the hidden checks all work.

## Try any blueprint for free

Every blueprint has an example suite in `examples/` with a free `stub` arm: no model, no key, no cost. It only proves that the blueprint builds and runs. The commands are the same for all of them; replace `<family>` and `<name>`:

```bash
agenttrial build --suite examples/<name> --blueprint blueprints/<family>/<name> \
  --runs-root ~/runs --experiment try-01
agenttrial run --runs-root ~/runs --experiment try-01 --arm stub --yes
```

| `<family>` | `<name>` | What the stub run shows |
| --- | --- | --- |
| `longitudinal` | `python-dev-one-gate`, `go-dev-one-gate`, `typescript-dev-one-gate`, `java-dev-one-gate` | tasks built one after another, the gate passing, the report columns |
| `longitudinal` | `python-dev-judge-gate` | the same, plus the judge stage (it records `available: false` without a model) |
| `bench` | `bench-answer-score` | three cases scored as caught, false alarm and correct |
| `arena` | `arena-duel` | a three-round match that shows every way a puzzle can score, ends with a winner and a cheat found by the audit |
| `arena` | `chess-duel` | three tiny games: a checkmate, a forfeit and a move limit decided by the tie-break |

`scripts/check-containers.sh` does this for all of them in real containers and checks the reports; `scripts/check-containers.sh arena-duel` does it for one.

### With a model

An **arm** is a folder saying what differs in one setup. Each blueprint has a template for a model arm:

```bash
# set name: control, MODEL and BASE_URL
cp -r \
  blueprints/longitudinal/python-dev-one-gate/treatment-templates/model \
  arms/control
export AGENT_API_KEY="$YOUR_KEY_VARIABLE"  # the value stays in your shell
agenttrial run \
  --runs-root ~/runs \
  --experiment try-01 \
  --arm control \
  --treatment arms/control \
  --tasks task_01..task_01 \
  --yes
```

`--tasks task_01..task_01` runs one task, a cheap first look. Prices (`PRICE_*` settings in the arm) make the report show a `cost` column. Run the same command without `--tasks` to finish the experiment, and add more arms to compare setups. Step by step: [run an experiment](https://github.com/hamednourhani/agenttrial/blob/main/docs/how-to/run-an-experiment.md), [compare two setups](https://github.com/hamednourhani/agenttrial/blob/main/docs/how-to/compare-setups.md).

`chess-duel` has its own template `treatment-templates/duel` too, with two players and no judge. The `arena-duel` blueprint is different: its arm is a duel (two models and a judge in `players/players.json`, keys in `AGENT_API_KEY_1`, `AGENT_API_KEY_2` and `AGENT_API_KEY_JUDGE`), and its template is `treatment-templates/duel`. See its README.

For real suites to run, see [agenttrial-suites](https://github.com/hamednourhani/agenttrial-suites).

## Change or make a blueprint

Copy the closest one, give it a new `name` in its `blueprint.yaml`, and change what differs: another stage, another flow shape, another language. Nothing in the tool changes. Guide: [make a blueprint](https://github.com/hamednourhani/agenttrial/blob/main/docs/how-to/make-a-blueprint.md). Every file format, with examples: [files reference](https://github.com/hamednourhani/agenttrial/blob/main/docs/reference/files.md).

## Layout

```text
blueprints/
  <family>/                  what kind of experiment (longitudinal, bench or arena)
    <blueprint-name>/        one blueprint; its folder holds a blueprint.yaml (any depth is allowed)
      blueprint.yaml  flows/  stages/  environments/  programs/  images/
      treatment-templates/  README.md
examples/
  <blueprint-name>/          a small suite to try that blueprint, with a free stub arm
tests/                       run the stage programs without Docker; check every example validates
```

Tools find a blueprint by its `blueprint.yaml`, so families and variants can nest as deep as they need. Names are unique across the repository, and they say what the blueprint does (not only the language).

**Each blueprint is self-contained.** It carries its own programs and images and depends on no other blueprint. Copying code between blueprints is accepted, to keep them independent.

## Tests

```bash
uv run --project <agenttrial checkout> pytest tests
```

They run the stage programs the way an image runs them (no Docker) and check that each example suite validates against its blueprint and that every blueprint follows the same flow pattern.

## Related repositories

- **The tool:** [`agenttrial`](https://github.com/hamednourhani/agenttrial) (docs, install, how-to guides)
- **Real suites:** [`agenttrial-suites`](https://github.com/hamednourhani/agenttrial-suites)
- **Published runs and reports:** [`agenttrial-runs`](https://github.com/hamednourhani/agenttrial-runs) (for example [`exp11-judge-gate-py`](https://github.com/hamednourhani/agenttrial-runs/tree/main/experiments/exp11-judge-gate-py) for the judge blueprint and [`exp08-bench-puzzle-mix`](https://github.com/hamednourhani/agenttrial-runs/tree/main/experiments/exp08-bench-puzzle-mix) for the bench blueprint)
