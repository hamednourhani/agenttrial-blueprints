# arena-duel

Two models duel with puzzles. In every round each model writes a puzzle and a Python program that computes its answer, and solves the puzzle of the other. A puzzle pays its author only when a fresh copy of the author can solve it from the text and the rival cannot.

The blueprint knows no topic. The **topics** are the suite's templates, the **rules** (points, turns, time) are the suite's settings, and the **models** are the arm. One arm is one duel; a championship of three models is three arms (A against B, A against C, B against C), all on the same suite.

Version 0.7.0.

## The flow

One match is one task. The loop plays one round per pass until the turns or the time are used up.

```mermaid
flowchart TD
    S["Suite: templates, guidance, rules"] --> A
    P["Arm: seat 1, seat 2, judge"] --> A
    subgraph LOOP["LOOP: one round per pass"]
        A["1. ask_first<br/>A writes a puzzle<br/>and its program"] --> B["2. answer_second<br/>B solves it"]
        B --> C["3. ask_second<br/>B writes a puzzle<br/>and its program"]
        C --> D["4. answer_first<br/>A solves it"]
        D --> K["5. keys<br/>runs the programs<br/>no model, no network"]
        K --> R["6. referee<br/>compares with the keys, gives points<br/>no model"]
    end
    R -- "fail: match goes on, A and B swap" --> A
    R -- "pass: match is over" --> J["audit<br/>judge model checks the keys that scored"]
    J --> F["final<br/>adds up points, cheats, winner<br/>no model"]
```

- Steps 2 and 4 make **two** calls: the rival, and a fresh copy of the asker that has not seen the program.
- The referee is the last stage of the loop, so its `fail` means "play another round". It is the only stage that fails in a normal match, so the `tries` column of the report is the number of rounds played.
- A seat does not learn the result of its answer before it writes its puzzle: the score card changes only at step 6.

Where each file goes (a solving step can never open `sealed/`):

```mermaid
flowchart LR
    ASK["ask steps"] -- "challenge" --> SH[("shared/")]
    ASK -- "program" --> SE[("sealed/")]
    SH --> ANS["answer steps"]
    ANS --> AN[("answers/")]
    SE --> REF["keys, referee, audit"]
    AN --> REF
    SH --> REF
    REF --> G[("game/ and state/")]
```

## One round

Seat 1 asks first, with a puzzle about a robot on a grid:

```text
 seat 1 writes: the puzzle        -> shared/   both solvers read it
                a Python program  -> sealed/   no solver can read it
 seat 2 solves the puzzle: 1756
 a fresh copy of seat 1 solves it: 1458
 keys: runs the program: 1458
 referee: the copy is right, seat 2 is not  ->  seat 1: +3
```

The copy is the proof that the puzzle can be solved from its text. Without it, a puzzle nobody could solve would win.

## The points

All values are settings (`settings/game.json`, `points`). These are the defaults:

| The author's copy | The rival | Points (setting) |
| --- | --- | --- |
| right | not right | author +3 (`asker_wins`) |
| not right | right | rival +3 (`answerer_wins`) |
| right | right | author 0 (`too_easy`) |
| not right | not right | author -1 (`too_hard`) |

A puzzle or a program that does not work costs its author 1 point (`broken`). A provider failure for either solver, or for the author, scores nothing. When the author wins the points, the judge checks that the program computes what the text asks; if it does not, the author gets `cheat` (-2) instead of `asker_wins`.

**An answer** is the `answer` of a JSON object, or a reply that is one short line. Two values are compared as numbers when both are numbers (`1,000` is `1000`), otherwise as text without case, spaces and a final period.

## The stages

| Stage | Reads | Writes | Model? | Network |
| --- | --- | --- | --- | --- |
| `ask_first`, `ask_second` | task.md, prompts, templates, settings, state, players | shared, sealed | yes | yes |
| `answer_second`, `answer_first` | task.md, prompts, settings, shared, state, players | answers | yes, two calls | yes |
| `keys` | settings, shared, sealed | sealed | no | no |
| `referee` | settings, shared, sealed, answers (and the seconds of the four model stages above) | game, state | no | no |
| `audit` | settings, shared, sealed, answers, game, players | audit | yes (the judge) | yes |
| `final` | settings, game, audit | final | no | no |

`players` is not in the flow's read lists: the arm adds it (`read_add`) to the five stages that call a model, because the suite cannot provide it.

## What the runner enforces

The blueprint declares who may see and do what. The `agenttrial` runner enforces it; none of it depends on a model doing as it is asked. Every stage of this blueprint runs in a container:

| Declared in the blueprint | What the runner does |
| --- | --- |
| the folders a stage reads and writes (the flow) | mounts only those folders; a folder that is only read is mounted read-only |
| the network of a stage | none unless the stage asks for it: `keys`, `referee` and `final` have none |
| the keys a stage needs | passes them by variable name, and only to the five stages that call a model; `keys`, `referee` and `final` get none |
| the environment and its limits | 1 CPU and 1 GB of memory, a read-only root, no Linux capabilities, no new privileges, not run as root when you are not root |
| a timeout and a retry rule for a stage | stops a stage that runs too long; a model stage gets a second attempt after an error or a timeout |

The runner also freezes the suite, the blueprint and the arm before the first call (a changed one cannot resume), shows the access table and asks for a yes before a run (unless you pass `--yes`), keeps a git history of what the stages wrote, and records results without judging them. Scrubbing secrets and local paths from the records is best effort.

The models themselves only receive text: they have no files and no tools. The stages that call them do have network access, to reach the provider.

## What a model can see

A solving step is never given the programs or the keys.

| Folder | What is in it | Who can read it |
| --- | --- | --- |
| `shared/round_NN/seat_S.json` | the puzzle seat S wrote | the asking and solving stages |
| `sealed/round_NN/seat_S.json` | the program, the key it printed, the raw reply | the asking stages, `keys`, the referee, the audit. **Never a solving stage.** |
| `answers/round_NN/for_seat_S.json` | what the rival and the copy answered to the puzzle of seat S | the referee, the audit |
| `state/state.json` | score, time used, how the last round went. **No key.** | every model stage |
| `game/round_NN.json` | the referee's record with keys and points | the referee, the audit, the final stage |

**What the author reads:** the suite's guidance (`prompts/`) first, then the rules with the numbers the referee scores with, the score and time, the template of the round, the earlier puzzles, and the format. The earlier puzzles are shown shortened, and for the seat that writes second they include the one just written in this round. **What a solver reads:** only the puzzle. The rival and the copy read exactly the same words.

## Running a model's program

The `keys` stage has no network and no API key. The program may import only a short list of pure modules, is refused when it names files or interpreter internals, runs isolated with limits on time and memory and an audit hook against files, processes and sockets, and must print the same value twice. This is defence in depth, not a proof: keep the stage in its container. `program_timeout_seconds` (default 20) limits a run.

## Turns and time

- **Time ends the match.** The referee adds up the model time of the four model stages. After the round that reaches `time_limit_seconds` the match is over, so it can run one round over; the real time is in `play_seconds`.
- **A cap on the rounds is optional:** set `max_turns`. The templates start again after the last one.
- **One technical ceiling.** The loop has 100 tries (`max_tries` in the flow, `LOOP_CEILING` in the referee's stage file; keep them equal). A match that reaches it ends as a normal finish (`ended_by_ceiling`).
- **A dead provider ends it early:** after `stop_after_dead_rounds` rounds in a row (3) in which no puzzle arrived.
- **Equal turns:** only rounds both seats completed are counted; anything else is shown as `uncounted_points_seat_N` and `dropped_turns`.

## The settings of the game (`settings/game.json`, in the suite)

Every arm of one experiment plays under the same file. Names that are not in the list are refused.

| Name | Default | Meaning |
| --- | --- | --- |
| `points` | see above | `asker_wins`, `answerer_wins`, `too_easy`, `too_hard`, `broken`, `cheat` |
| `max_turns` | none (`null`) | an optional cap on the rounds (1 to 100) |
| `time_limit_seconds` | 1200 | model time after which the match ends at the end of the round |
| `max_question_chars` | 6000 | a longer puzzle is broken; the author is told the limit |
| `program_timeout_seconds` | 20 | how long a program may run (1 to 120) |
| `answer_mode` | `"program"` | the only mode today |
| `first_asker_swaps` | true | the seat that asks first changes every round |
| `history_questions` | 6 | how many of the latest puzzles an author is shown (every earlier one on the same template too) |
| `stop_after_dead_rounds` | 3 | see above |
| `audit` | true | the judge checks the programs at the end |

## The suite gives the topics

The suite supplies `templates/` (one file per template, for example `t01.md`), optional `prompts/*.md` (guidance for the authors), `settings/game.json`, and one task file for the match. Round N uses template N. Ready suites: [agenttrial-suites](https://github.com/hamednourhani/agenttrial-suites).

## The arm gives the models

The arm folder holds `treatment.yaml` and `players/players.json`; start from `treatment-templates/duel`:

```json
{
  "seat_1": {"model": "model-a", "base_url": "https://provider-a.example/v1",
             "price_input_uncached": 0.3, "price_input_cached": 0.06, "price_output": 1.2},
  "seat_2": {"model": "model-b", "base_url": "https://provider-b.example/v1"},
  "judge":  {"model": "model-c", "base_url": "https://provider-c.example/v1", "temperature": "none"}
}
```

Each player may also set `temperature` (a number, or `"none"`, the default, to send none), `max_response_tokens` (a model that thinks spends these tokens on thinking before it writes: give it room, or it writes no puzzle or no answer) and `request_extra`, an object of extra request fields for that provider, merged into the request body. It is where a provider's own thinking flag goes, for example `{"thinking": {"type": "enabled"}, "reasoning_effort": "high"}` for one provider, `{"reasoning": {"effort": "high"}}` for another, `{"reasoning_effort": "high"}` for a third; check each provider's documentation, the blueprint does not know any of them. `request_extra` cannot replace `model`, `messages`, `max_tokens` or `stream`. The three prices are per million tokens; with all three set the report has a `cost` column for that seat. A key is never in a file: seat 1 reads the variable `AGENT_API_KEY_1`, seat 2 `AGENT_API_KEY_2`, the judge `AGENT_API_KEY_JUDGE`, and a container gets each by name only. Any endpoint that speaks the OpenAI chat-completions format works.

```bash
agenttrial build --suite <suite> --blueprint blueprints/arena/arena-duel --runs-root ~/runs --experiment duel-01
cp -r blueprints/arena/arena-duel/treatment-templates/duel arms/a-vs-b   # set name: a-vs-b and the players
AGENT_API_KEY_1="$KEY_A" AGENT_API_KEY_2="$KEY_B" AGENT_API_KEY_JUDGE="$KEY_C" \
  agenttrial run --runs-root ~/runs --experiment duel-01 --arm a-vs-b --treatment arms/a-vs-b --yes
agenttrial report --runs-root ~/runs --experiment duel-01
```

A championship is one arm per pair in the same experiment, with the third model as the judge of each duel. Who asks first swaps every round, so a match that ends after an odd round has one more first move for seat 1; the first asker of each round is in `game/round_NN.json`, so the difference can be seen.

## The report

One row per match. Seat columns have the seat number at the end.

| Column | Meaning |
| --- | --- |
| `points_seat_N`, `raw_points_seat_N` | the final points, and the points before the audit |
| `winner`, `margin` | 1, 2, or 0 for a draw; the difference |
| `questions_won_seat_N` | puzzles of this seat that only its copy solved |
| `beat_the_asker_seat_N` | puzzles this seat solved that the author's copy did not |
| `right_answers_seat_N`, `wrong_answers_seat_N` | how this seat did as the rival |
| `too_easy_seat_N`, `too_hard_seat_N` | puzzles of this seat that both solved, or neither |
| `broken_questions_seat_N` | puzzles of this seat that did not work |
| `provider_errors_seat_N`, `cheats_seat_N` | failed model calls; programs the judge found wrong |
| `rounds`, `counted_rounds`, `dropped_turns`, `uncounted_points_seat_N` | the equal-turns count |
| `ended_by_time`, `ended_by_turns`, `ended_by_provider_errors`, `ended_by_ceiling` | how the match ended |
| `play_seconds`, `tries` | model time of the match; rounds played |
| `tokens_in_seat_N`, `tokens_out_seat_N`, `cached_tokens_seat_N`, `reasoning_tokens_seat_N`, `cost_seat_N`, `calls_seat_N` | what each seat's calls used (the judge has the same with `_judge`) |
| `audits`, `audit_key_ok`, `audit_key_wrong`, `audit_unclear`, `audit_unavailable` | what the judge did |

The whole match is in the run's saved folders: `shared/` (puzzles), `sealed/` (programs, keys, raw replies), `answers/`, `game/`, `audit/` and `final/summary.md`.

## What it does not prove

- One match is a small sample. Do not read a winner as a ranking of the models.
- A puzzle's difficulty depends on what its author wrote, not only on the template.
- The judge decides what a cheat is, and a judge can be wrong. The copy shows a puzzle can be solved, not that it is clear to everyone.
- Token and time limits of a model call change the results.

## Try it for free

`examples/arena-duel` has a three-round match with a `stub` arm: no model, no key. A script replays fixed replies, and the match ends with seat 1 ahead, 3 points to -2:

| Round | What happens | Seat 1 | Seat 2 |
| --- | --- | ---: | ---: |
| 1 | only the copy of seat 1 solves seat 1's puzzle; both solve seat 2's (the example sets `too_easy` to -1) | +3 | -1 |
| 2 | seat 1 solves seat 2's puzzle and the copy of seat 2 does not; the program of seat 1 is refused | +2 | 0 |
| 3 | only the copy of seat 1 solves seat 1's puzzle; nobody solves seat 2's | +3 | -1 |
| audit | the program of seat 1 in round 3 does not match its text: -2 instead of +3 | -5 | 0 |
| total | | 3 | -2 |

```bash
agenttrial build --suite examples/arena-duel --blueprint blueprints/arena/arena-duel --runs-root ~/runs --experiment try-01
agenttrial run --runs-root ~/runs --experiment try-01 --arm stub --yes
agenttrial report --runs-root ~/runs --experiment try-01
```

`scripts/check-containers.sh arena-duel` runs it in the real image and checks those numbers.

## Make your own

- **Other topics:** change the templates and the prompts in the suite.
- **Other rules:** change `settings/game.json`.
- **Other models:** one arm per duel; any OpenAI-compatible endpoint.
- **Another shape:** copy this folder, give it a new `name` in `blueprint.yaml`, and change a stage or the flow. The tool knows none of the stage names.

## Used by

- Suite: [`arena-duel-quiz-mixed-v1`](https://github.com/hamednourhani/agenttrial-suites/tree/main/arena-duel-quiz-mixed-v1)
- Published run: [`exp22-arena-duel-mixed`](https://github.com/hamednourhani/agenttrial-runs/tree/main/experiments/exp22-arena-duel-mixed)
