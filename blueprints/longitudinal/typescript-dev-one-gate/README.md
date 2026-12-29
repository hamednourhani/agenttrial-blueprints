# typescript-dev-one-gate

A model builds a TypeScript command-line program (JSON request per line in, JSON response per line out) **task by task**, and after every task the same hidden scenarios are re-run on the whole program, so you see what each new task breaks. Language: TypeScript. One gate: a single black-box check decides when a task is done.

Toolchain in the checks image: Node.js 24 (types are stripped, so no build step; the build command only checks that the file parses). Base image `node:24-slim` plus Python 3, which runs the stage programs.

## The flow

```
for each task:                                   (per task, then once at the end)

  +--------------------- loop: up to 10 tries, ends when all of them pass ------------+
  |                                                                                     |
  |   agent -----> smoke -----> gate -----+                                             |
  |     ^         (does it build?)  (hidden scenarios, all tasks so far)                |
  |     |                                 | fail: the gate's feedback goes to the agent |
  |     +---------------------------------+  in the next try                          |
  +-------------------------------------------------------------------------------------+
        |
        v
     metrics   (file and line counts; they never decide anything)
```

A stage that does not pass sends the loop back to the agent at once: a failing smoke check means the gate does not run in that try. Every try, passed or not, uses one of the loop's tries. The general rules, with diagrams, are in the tool's loops guide (`docs/guides/loops.md`).

## The stages

| Stage | Environment | Reads | Writes | What it does |
| --- | --- | --- | --- | --- |
| `agent` | `agent-image` (network on) | the task, the brief, the gate's feedback | `code`, `agent-state` | A model edits the code with six file tools. Needs the host variable `AGENT_API_KEY`; the free `stub` arm of an example suite replays a fixed answer instead. |
| `smoke` | `checks-image` (no network) | `code` | `feedback/smoke` | Does the program build and start? |
| `gate` | `checks-image` (no network) | `code`, `checks` | `feedback/gate` | Runs the hidden scenarios of every task so far. If it does not pass, the loop starts its next try. |
| `metrics` | `checks-image` (no network) | `code` | nothing | Counts files and lines. Never gates. |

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
agenttrial build --suite examples/typescript-dev-one-gate --blueprint blueprints/longitudinal/typescript-dev-one-gate \
    --runs-root <runs folder> --experiment try-01
agenttrial run   --runs-root <runs folder> --experiment try-01 --arm stub --yes
```

`build` checks the suite against `needs`, freezes a snapshot of both, builds the images of every stage and checks your machine; it is done once per experiment. `run` then runs an arm, and the first run of an arm freezes its folder. For a real model: copy `treatment-templates/model` to an arm folder, export `AGENT_API_KEY`, and run it with `--arm <name> --treatment <folder>`.

How to build and start the program the agent writes (`BUILD_COMMAND`, `RUN_COMMAND`) belongs to the suite: it supplies them in `settings/system.json` (mapped with `files`, see `needs`), and only the smoke check and the gate read that folder. Missing values fall back to this blueprint's defaults. `TIMEOUT_SECONDS` and `STEP_TIMEOUT_SECONDS` are stage settings. A treatment changes any stage setting for one arm under `stages.<stage>.run.env`.

## Extend it

- **Add a stage** (a judge, a linter, a report): add `stages/<name>.yaml`, list it in `flows/default.yaml` with the folders it may read and write, and say which environment it runs in. An arm can also add or turn off a stage by itself.
- **Change a setting** for one arm without touching the blueprint: use a treatment.
- **Make a variant:** copy this folder under a new name (and a new `name` in `blueprint.yaml`), change the files, and `agenttrial build` it. The tool never learns your stage names.
