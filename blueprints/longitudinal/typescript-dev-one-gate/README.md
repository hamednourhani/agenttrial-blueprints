# typescript-dev-one-gate

A model builds a TypeScript command-line program (JSON request per line in, JSON response per line out) **task by task**, and after every task the same hidden scenarios are re-run on the whole program, so you see what each new task breaks. Language: TypeScript. One gate: a single black-box check decides when a task is done.

Toolchain in the checks image: Node.js 24 (types are stripped, so no build step; the build command only checks that the file parses). Base image `node:24-slim` plus Python 3, which runs the stage programs.

## The flow

This is the 0.7.0 behavior as two loops: a small one for the smoke check inside the per-task loop.

```
for each task:

  loop A: up to 10 tries, ends when the gate passes
  |
  |   loop B: up to 4 tries (the first turn and 3 retries), ends when smoke passes
  |   |   agent -----> smoke (does it build?)
  |   |     ^             |
  |   |     +-------------+  smoke fails: its message goes back to the agent
  |   |
  |   gate (hidden scenarios, all tasks so far)
  |      |
  |      +--> gate fails: its feedback goes to the agent in the next try of A
  |
  v  gate passes
  metrics   (file and line counts, function sizes and complexity; they never decide anything)
```

- **Smoke fails:** the agent fixes it with the smoke message, up to 3 more times, and the gate does not run yet. These fixes do not use a try of loop A.
- **Smoke still fails after 4 tries:** loop B has run out, so it counts as one failed try of loop A. Loop A starts its next try from the agent, and loop B starts again from try 1. The gate does not run in that try.
- **The model's reply is cut at the output limit** (`MAX_RESPONSE_TOKENS`; from 0.2.0): the agent stage reports `fail` ("the reply was cut at the output limit") instead of `pass`, so loop B starts the agent again with the saved conversation, and the gate does not run on code nobody changed. Such a turn uses one of the 4 tries of loop B. A reply that was cut but still asked for a tool is not a failed turn; it is only counted in `truncated_responses`.
- **Gate fails:** loop A starts its next try. The agent reads the gate's feedback, and loop B starts again from try 1.
- **Gate passes:** the task is done, its code is saved, and the next task starts with fresh tries.
- **Loop A runs out of tries:** the task stalls and the run stops (exit 6). Run the same command to resume.

One difference from 0.7.0: there the gate still ran after the 3 smoke retries had failed. Here it does not run in that try. The general rules, with more diagrams, are in the tool's [loops guide](https://github.com/hamednourhani/agenttrial/blob/main/docs/concepts/loops.md).

## What the report shows

The tool's report knows no stage by name. It adds up the numbers the stages report about themselves, one column per name:

| Column | Reported by | Meaning |
| --- | --- | --- |
| `smoke_checks` | `smoke` | how many times smoke ran for the task (1 means it passed at once; 3 means two retries) |
| `regressions` | `gate` | scenarios of earlier tasks that failed, added up over the task's gate runs |
| `steps`, `tokens_in`, `tokens_out`, `cost` | `agent` | what the model used, added up over every agent turn (a smoke retry is a turn) |
| `cached_tokens`, `reasoning_tokens`, `truncated_responses` | `agent` | how many input tokens came from the provider's cache, how many output tokens were reasoning, and how many replies the model cut off at `MAX_RESPONSE_TOKENS` (from 0.2.0; earlier runs kept these only in the stage result's `details`) |

`tries` counts the tries of loop A (the gate's tries). Everything else, stage by stage, is in `results/record.jsonl`.

## The stages

| Stage | Environment | Reads | Writes | What it does |
| --- | --- | --- | --- | --- |
| `agent` | `agent-image` (network on) | the task, the brief (`prompts`), and the feedback of the smoke check and the gate | `code`, `agent-state` | A model edits the code with six file tools. Needs the host variable `AGENT_API_KEY`; the free `stub` arm of an example suite replays a fixed answer instead. |
| `smoke` | `checks-image` (no network) | `code`, `settings` | `feedback/smoke` | Does the program build? It runs `BUILD_COMMAND` and nothing else; it does not start the program. |
| `gate` | `checks-image` (no network) | `code`, `checks`, `settings` | `feedback/gate` | Runs the hidden scenarios of every task so far. If it does not pass, the loop starts its next try. |
| `metrics` | `checks-image` (no network) | `code` | nothing | Counts files, lines and files per extension, and scans the `.ts` files as text (`tsscan.py`) for module sizes, function sizes and complexity, under `typescript_scan`. This is an approximation, not a parser (the image has none), and the result says so (`approximate: true`). Never gates. Its numbers are in the stage's `result.json` and `results/record.jsonl`, not in `REPORT.md` (the report only adds up `usage`). They are `module_count`, `total_loc`, `max_module_loc`, `function_count`, `max_function_loc`, `max_cc`, `avg_cc` and a few more, with the names of the Python blueprint. |

## What is in this folder

```
blueprint.yaml        name, what it does, and what a suite must supply (`needs`: prompts, checks)
flows/default.yaml    the order shown above
stages/               one file per stage: command, settings, timeout
environments/         where stages run, and how to build their images (`build:`)
programs/             the code the stages run (it does not import agenttrial)
images/               the Dockerfiles of the images
treatment-templates/  a treatment to copy for a model arm
```

Each blueprint is self-contained. Its images are built from this folder by `agenttrial build`.

## Use it with the tool and a suite

A suite holds only the content (tasks, hidden scenarios, brief); this blueprint holds how it runs. There is an example suite in `examples/typescript-dev-one-gate` of this repository.

```
agenttrial build \
  --suite examples/typescript-dev-one-gate \
  --blueprint blueprints/longitudinal/typescript-dev-one-gate \
  --runs-root <runs folder> \
  --experiment try-01
agenttrial run \
  --runs-root <runs folder> \
  --experiment try-01 \
  --arm stub \
  --yes
```

`build` checks the suite against `needs`, freezes a snapshot of both, builds the images of every stage and checks your machine; it is done once per experiment. `run` then runs an arm, and the first run of an arm freezes its folder. For a real model: copy `treatment-templates/model` to an arm folder, export `AGENT_API_KEY`, and run it with `--arm <name> --treatment <folder>`.

## Settings

How to build and start the program the agent writes belongs to the suite: it supplies `BUILD_COMMAND` and `RUN_COMMAND` in `settings/system.json` (mapped with `files`, see `needs`), and only the smoke check and the gate read that folder. A value from the stage file or the arm wins over `settings/system.json`, which wins over this blueprint's default. A treatment changes any stage setting for one arm under `stages.<stage>.run.env`. Names are exact.

| Stage | Setting | Default | Meaning |
| --- | --- | --- | --- |
| `smoke`, `gate` | `BUILD_COMMAND` | `node -e "require('node:module').stripTypeScriptTypes(require('node:fs').readFileSync('src/main.ts','utf8'))"` | builds the program in a writable copy of the code; `$OUT` is a fresh folder for build outputs |
| `gate` | `RUN_COMMAND` | `node src/main.ts` | starts the built program, once per scenario |
| `smoke`, `gate` | `TIMEOUT_SECONDS` | `120` | time limit for the whole check |
| `gate` | `STEP_TIMEOUT_SECONDS` | `10` | time limit for one reply of the program |
| `agent` | `AGENT`, `MODEL`, `BASE_URL`, `STUB_SCRIPT`, `AGENT_API_KEY` | | as in the [Python blueprint](../python-dev-one-gate/README.md#the-settings-of-each-stage) |
| `agent` | `TEMPERATURE` | `0.0` | a number, or `none` to send no temperature (reasoning models); empty is an error |
| `agent` | `PRICE_INPUT_UNCACHED`, `PRICE_INPUT_CACHED`, `PRICE_OUTPUT` | none | USD per 1M tokens; give all three or there is no `cost` column; a flat price only |
| `agent` | `MAX_RESPONSE_TOKENS`, `STEP_CAP`, `REQUEST_TIMEOUT`, `PROVIDER_RETRIES`, `MAX_TASK_TOKENS` | `16384`, `150`, `240`, `5`, `20000000` | per-turn and per-task limits |

Stage time limits (`timeout_seconds` in the stage files): `agent` 3600, `smoke` 900, `gate` 900, `metrics` 600.

**Numbers in the program's output.** The gate compares JSON strictly: `1` is not `1.0`. In JavaScript and TypeScript a whole number prints without a decimal point and `JSON.parse` cannot tell `100` from `100.0`; in Go, decoding into `any` gives `float64`. Write whole numbers as integers, and list a field in `expect_strict_int_fields` in a scenario when the difference matters.

`INVARIANT_HOOK` and `run_hook` work in the Python blueprint only; this gate ignores them.

**Limits of the TypeScript default:** it strips the types of `src/main.ts` only. It does not follow imports, check types or run anything. This default has not changed since 0.1.0, so earlier runs stay comparable.

**The opt-in type check (0.4.0).** The checks image also has the TypeScript compiler (5.9.3) and the Node types, pinned. To make the smoke check and the gate type-check the code, start the arm from `treatment-templates/model-typed` instead of `model`: it sets `BUILD_COMMAND` for both stages to `tsc --noEmit --strict ... --erasableSyntaxOnly` over every `.ts` file under `src/`. A type error fails the smoke check with the compiler's message (`src/main.ts(12,5): error TS2322: ...`), and so does syntax that Node cannot strip (enums, constructor parameter properties), which would otherwise crash when the program starts. Nothing changes for an arm that does not use the template. An arm with the type check is a different experiment from one without it: do not compare their tries.

## Extend it

- **Add a stage** (a judge, a linter, a report): add `stages/<name>.yaml`, list it in `flows/default.yaml` with the folders it may read and write, and say which environment it runs in. An arm cannot add a stage; it can only turn one off (`enabled: false`), so a new stage goes in the flow first.
- **Change a setting** for one arm without touching the blueprint: use a treatment.
- **Make a variant:** copy this folder under a new name (and a new `name` in `blueprint.yaml`), change the files, and `agenttrial build` it. The tool never learns your stage names.
