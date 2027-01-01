# Changelog

Release versions of the blueprints in this repository. Each blueprint folder has a `VERSION` file with the version it was released at; the file is copied into every experiment with the rest of the blueprint, so a run records which version it ran on (the hash of the blueprint is in the run's `provenance.yaml`). The four `*-dev-one-gate` blueprints share one version. `python-dev-judge-gate` (new in 0.5.0) is a variant of the Python one and carries the repository's version from 0.5.0; the four others stay at 0.4.0 until they change.

An experiment keeps a frozen copy of its blueprint: a newer version here never changes a run that already exists.

## [0.7.0]

### Added

- **`arena-duel`, a new blueprint in a new family folder `blueprints/arena/`.** Two models quiz each other. In every round both seats write one multiple-choice question with a hidden key (`ask_first`, `ask_second`) and answer the other's question (`answer_second`, `answer_first`); a referee that uses no model scores the round and decides whether the match goes on (`referee`, the last stage of the loop: `fail` means go on, `pass` means over). After the loop a judge model checks the key of every question that beat the other side (`audit`) and a last program adds up the match (`final`). The keys live in a folder that no answering stage can read.
- The blueprint knows no topic: the templates, the guidance and the rules (`settings/game.json`: points, turns, time, options) are the suite's, the models are the arm's (`players/players.json`, keys by name in `AGENT_API_KEY_1`, `AGENT_API_KEY_2`, `AGENT_API_KEY_JUDGE`). One arm per duel; a championship is one arm per pair.
- **The match ends by time:** `time_limit_seconds` of model time, checked at the end of each round. A cap on the rounds (`max_turns`) is optional. The loop has 100 tries; a match that reaches them is ended calmly by the referee instead of stalling, and the report says how it ended (`ended_by_time`, `ended_by_turns`, `ended_by_provider_errors`, `ended_by_ceiling`). A provider that is down or a wrong key (no question for 3 rounds in a row) ends the match early instead of running to the ceiling.
- An answer scores only when it is exactly one option letter; anything else, or no answer, is -1. A question that is not valid is -1 for its asker. A key the judge finds wrong gives the asker the cheat points instead of the right-question points and gives the answerer its points back. Points: right answer +2, wrong -1, right question +1, and +1 more for the asker when the other gives a valid answer that is wrong (`asker_bonus`). The main request of the suite comes first in a question prompt, the score card tells each seat where it stands and how its questions have done (a new `record` in the state), and a player may set `request_extra` (a provider's thinking flag, merged into the request). A new setting `answer_mode: program`: the asker writes a puzzle and a program that prints the key, the other seat and a fresh copy of the asker solve the same text, and only a puzzle one of them solves pays; a new `keys` stage without network or API key runs the programs. The question prompt of a sets match asks the model to put the right options in different places. A puzzle may be 6000 characters long (`max_question_chars`), and the asker of a program puzzle is told the limit. A setting `shuffle_options` shows the answerer the options in a fixed random order and maps its letters back (keys lean on the first letters when it is off). A new setting `answer_mode: many` makes a question a set of 1 to 4 right options out of 5, and the answer must be exactly that set (`correct` sets the range). A provider failure is recorded in its own column. Rounds one seat did not complete are dropped from the count and shown (`dropped_turns`).
- `examples/arena-duel`, a three-round match with a free `stub` arm that walks through every way a question can score; `scripts/check-containers.sh arena-duel` runs it in the real image and checks the points (seat 1: -5, seat 2: 4). The README of the blueprint has the flow, the folders, the rules and the report columns.

### Notes

- Existing blueprints are unchanged. The arena blueprint versions with the repository: its `VERSION` is `0.7.0`.

## [0.6.0]

### Added

- **`bench-answer-score`, a new kind of blueprint in a new family folder `blueprints/bench/`.** Not a coding run: a fixed set of cases, one model answer per case (`answer` stage), and a scorer that uses no model and compares the answer with a hidden key (`score` stage). No coding agent, no loop, no gate. One arm per model, the same cases for every arm. The blueprint knows no use case: the question is the suite's prompt, the right answer is the suite's key, and the key names the matching rule (`location`, `contains`, `choice`; a key with no targets is a clean case, to count false alarms). Counts are reported per tag as well as in total.
- `examples/bench-answer-score`, three tiny cases with a free `stub` arm; `scripts/check-containers.sh bench-answer-score` runs it in the real image and checks that the three cases score as their keys say.

### Notes

- Existing blueprints are unchanged. The bench versions with the repository: its `VERSION` is `0.6.0`.

## [0.5.0]

### Added

- **`python-dev-judge-gate`, a new blueprint.** The same flow as `python-dev-one-gate` with one more stage, `judge`, between the build check and the gate. A second model reads the task text, the ids of the scenarios the gate will run (names only, from the suite's `expected` folder) and the code, and records which listed scenarios it thinks fail and what else it finds. It only records: it never gates, and the agent never reads its output, so it can be compared with the gate afterwards. Its numbers are their own report columns (`judge_calls`, `judge_problems`, `judge_unparsed`, `judge_unavailable`, `judge_tokens_in`, `judge_tokens_out`, `judge_reasoning_tokens`, `judge_cost`); the `cost` column stays the agent's alone.
- `scripts/judge-report.py <runs folder>` joins judge and gate by task and try and counts caught, missed, false alarms and findings off the list. It does not decide which findings are real.
- `examples/python-dev-judge-gate` (with a free `stub` arm: no judge model is set, so the judge records `available: false`), and `scripts/check-containers.sh` runs it too.

### Notes

- The four existing blueprints are unchanged, byte for byte. A test keeps the judge blueprint equal to `python-dev-one-gate` except for the judge.
- A real run with a reasoning model needs room for the judge's thinking: the stage default is `MAX_RESPONSE_TOKENS: "32000"`. A reply cut at the limit is recorded as unreadable, never guessed.

## [0.4.0]

### Added

- **An opt-in TypeScript type check.** The TypeScript checks image now has the TypeScript compiler (5.9.3) and `@types/node` (24.19.5), pinned. The new treatment template `treatment-templates/model-typed` sets `BUILD_COMMAND` of the smoke check and the gate to a strict `tsc --noEmit` (with `--erasableSyntaxOnly`, so syntax that Node cannot strip fails too). A type error fails the smoke check with the compiler's message and loop B retries.
- `scripts/check-containers.sh` runs the type check in the real image on three fixtures (a good program, a type error, an enum) and fails if it accepts a bad one or rejects the good one.

### Notes

- **The default did not change.** Without the template the TypeScript blueprint builds exactly as in 0.1.0 to 0.3.0 (types stripped, `src/main.ts` only), a test pins that command, and the Go, Java and Python blueprints are untouched. Earlier TypeScript runs stay comparable with new runs that do not use the template.
- An arm with the type check is a different experiment from one without it: do not compare their tries or costs.
- The final code of both arms of exp06 passes the strict check with 0 errors, so the check would not have changed those results; the intermediate tries were not checked.
- The checks image is bigger (the compiler) and has to be rebuilt once.

## [0.3.0]

### Added

- **Structure metrics for Go, Java and TypeScript.** The `metrics` stage of these blueprints now also records module sizes, function sizes and complexity, with the names the Python blueprint uses (`module_count`, `total_loc`, `max_module_loc`, `function_count`, `max_function_loc`, `max_cc`, `avg_cc`, ...). Go and Java read the code with the toolchain's own parser (`go/parser`, the JDK's `com.sun.source`), which is already in the image. TypeScript has no parser in its image, so it scans the text and says so (`typescript_scan`, `approximate: true`). The stage still never gates and passes when a parser cannot run (`available: false` and the reason). The old keys (`total_files`, `total_lines`, `files_by_extension`) are unchanged.
- `scripts/check-containers.sh` also checks that the structure numbers were recorded in real containers.

### Notes

- Nothing the model sees changes: the agent, the smoke check and the gate are the same as in 0.2.0, so tries and costs stay comparable with 0.2.0 runs.
- The numbers are in each task's metrics `result.json` and in `results/record.jsonl`, not in `REPORT.md` (the report adds up `usage` keys, and a maximum cannot be added up).
- The Go helper is compiled at each task: about 13 seconds more per task.
- On the code of exp05 to exp07 the numbers agree with an independent file count (largest file share: Go 42%, TypeScript 66%, Java 90% of the lines, unguided arms).

## [0.2.0]

### Changed

- **A reply cut at the output limit is a failed turn.** When the model's last reply of a turn ends with `finish_reason: length` and asks for no tool, the agent stage reports `fail` ("the reply was cut at the output limit") instead of `pass: turn completed`. Loop B starts the agent again with the saved conversation and the gate does not run on unchanged code. Before, such a turn passed, the gate failed again on the same code, and one of the 10 tries of the task was lost. In the six Go, TypeScript and Java runs of 2026-12-30 three turns were lost this way. A cut reply that still asks for a tool is not a failed turn.
- **The report shows cached tokens, reasoning tokens and cut replies.** The agent stage now reports `cached_tokens`, `reasoning_tokens` and `truncated_responses` in `usage` (they were only in `details`, which the report never reads), so `REPORT.md` gets a column for each.

### Removed

- `lookup_pricing` in `lpy/direct_api.py` (unused; prices come from the `PRICE_*` settings).

Runs made with 0.1.0 and runs made with 0.2.0 differ in these two points: do not compare their tries without saying so.

## [0.1.0]

The first release: the four `*-dev-one-gate` blueprints (Python, Go, Java, TypeScript) with their example suites, as used by the Go, TypeScript and Java runs `exp05` to `exp07` of 2026-12-30. Tagged after the fact on the commit those runs used.
