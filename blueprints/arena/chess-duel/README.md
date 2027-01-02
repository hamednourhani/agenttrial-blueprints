# chess-duel

Two models play chess, one game per task. The models only **name moves**.
A referee that uses **no model** checks every move, keeps the board and decides when the game is over.

- [The big picture](#the-big-picture)
- [The stages](#the-stages)
- [One move, step by step](#one-move-step-by-step)
- [What a model is told](#what-a-model-is-told)
- [The rules](#the-rules)
- [How it is wired](#how-it-is-wired)
- [Arms: who plays](#arms-who-plays)
- [Settings](#settings)
- [Full game or fast game](#full-game-or-fast-game)
- [Run it](#run-it)
- [The numbers you get](#the-numbers-you-get)
- [When something goes wrong](#when-something-goes-wrong)
- [Design choices and limits](#design-choices-and-limits)

## The big picture

Three things come together. Each can change without the others.

```mermaid
flowchart LR
    B["BLUEPRINT (this folder)<br/>how a game is played"] --> E
    S["SUITE<br/>which games: who has white"] --> E
    A["ARM<br/>which two models, which settings"] --> E
    E["agenttrial run<br/>plays the games in containers"] --> O["results<br/>winner, moves, tokens, cost"]
```

| Word | Meaning here |
| --- | --- |
| seat | one of the two players, `seat_1` or `seat_2`. A seat keeps its model for the whole arm. |
| task | one game |
| try | one attempt at naming one move |
| ply | one move by one side. 80 plies are 40 moves each. |
| arm | one pair of models with one set of settings, frozen when it first runs |
| experiment | the arms you compare, for example one tournament |

## The stages

```mermaid
flowchart TD
    T["task.md<br/>white: seat_1"] --> S["setup<br/>puts the board up"]
    S --> M
    subgraph LOOP["LOOP: one pass is one attempt at one move"]
        M["move<br/>the model of the side to move answers"] --> R["referee<br/>checks the move and applies it"]
    end
    R -- "fail = the game goes on" --> M
    R -- "pass = the game is over" --> F["final<br/>score, numbers, PGN"]
```

| Stage | Program | What it does | Model | Network |
| --- | --- | --- | --- | --- |
| `setup` | `referee.mjs setup` | reads the task, puts the board up | no | no |
| `move` | `move.py` | asks the model of the side to move | yes | yes |
| `referee` | `referee.mjs referee` | legal or not, new board, game over or not | no | no |
| `final` | `final.py` | counts the game | no | no |

`fail` and `pass` are not about good or bad play. The runner repeats a loop while a stage says `fail`
and leaves it on `pass`, so the referee uses them to say "go on" and "stop".

## One move, step by step

```mermaid
sequenceDiagram
    participant St as state/state.json
    participant Mv as move
    participant Md as model
    participant Rf as referee
    participant G as game/game.json
    St->>Mv: position, moves so far, refused attempts
    Mv->>Md: the prompt
    Md-->>Mv: {"move": "g1f3"}
    Mv->>Rf: answers/move.json
    Rf->>Rf: is it in the list of legal moves?
    Rf->>G: record the attempt, legal or not
    Rf->>St: new position (unchanged if refused)
```

A refused move does not pass the turn. The same side is asked again and is told what was refused.

## What a model is told

The system message:

```text
You are playing a game of chess. Answer with one JSON object and nothing else:
{"move": "<your move in UCI notation>"}. UCI notation is the start square then the end square,
for example e2e4 or g1f3; for a promotion add the piece letter, for example e7e8q.
```

When a limit is set (and `SHOW_LIMITS` is on), the position is preceded by it:

```text
Limits for this answer: at most 64,000 output tokens, your thinking included and 600 seconds.
If you go over, no move is received and the attempt is lost. Plan your thinking so that you answer
well within this.
```

Then the position. The last two lines appear **only with `SHOW_LEGAL_MOVES`** (the list is cut short here):

```text
You play white. It is your move.

Position (FEN): rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2

Board (capital letters are white):
  +------------------------+
8 | r  n  b  q  k  b  n  r |
7 | p  p  p  p  .  p  p  p |
6 | .  .  .  .  .  .  .  . |
5 | .  .  .  .  p  .  .  . |
4 | .  .  .  .  P  .  .  . |
3 | .  .  .  .  .  .  .  . |
2 | P  P  P  P  .  P  P  P |
1 | R  N  B  Q  K  B  N  R |
  +------------------------+
    a  b  c  d  e  f  g  h

Moves so far: 1. e4 e5

Already refused for this move: e4e5 (illegal). Answer with a different, legal move.

The legal moves are: d1e2, g1f3, f1c4, d2d4
Pick one of them.
```

The rules of chess are not explained. There are no tools: one question, one answer.
Each call stands alone, so a model has no memory beyond what the prompt says.

## The rules

### Is the answer a move?

| The answer | Verdict | Counts as an attempt |
| --- | --- | --- |
| a legal move in UCI, such as `e2e4`, `e1g1` (castling), `e7e8q` | `legal` | the move is played |
| UCI, but not allowed here, such as `e4e5` onto a blocked square, or `e7e8` without the piece letter | `illegal` | yes |
| not UCI (`Nf3`), no JSON, or an empty reply (for example cut at the token limit) | `unreadable` | yes |
| the provider could not be reached | `provider_error` | no |

### When is the game over?

Checked after every attempt, in this order.

```mermaid
flowchart TD
    A["attempt judged"] --> L{"legal?"}
    L -- yes --> C{"checkmate?"}
    C -- yes --> W["the mover wins"]
    C -- no --> D{"stalemate, too little material,<br/>repetition or fifty moves?"}
    D -- yes --> DR["draw"]
    D -- no --> P
    L -- "illegal or unreadable" --> Q{"all attempts for<br/>this move used?"}
    Q -- yes --> FF["the other side wins: forfeit"]
    Q -- no --> P
    L -- "provider error" --> X{"too many in a row?"}
    X -- yes --> NR["no result, no points"]
    X -- no --> P
    P{"move limit reached?"}
    P -- yes --> TB["tie-break decides"]
    P -- no --> GO["the game goes on"]
```

Repetition and the fifty-move rule end a game only with `CLAIM_DRAWS`.

### Tie-break at the move limit

`TIEBREAK` lists the rules, checked in order. The default is `material,illegal`.

1. `material`: add up the pieces left (pawn 1, knight 3, bishop 3, rook 5, queen 9). More wins.
2. `illegal`: fewer illegal and unreadable attempts wins.
3. All equal: a draw.

Example: at move 80 white has a rook and two pawns (7), black has a bishop and three pawns (6).
White wins on material. The report says the tie-break decided it.

### Points

A win is 1, a draw 0.5, a loss 0. In a tournament, equal points are ordered by fewer refused attempts.

## How it is wired

A stage sees only the folders the flow lists for it. This is enforced by the containers, not by the prompt.

```mermaid
flowchart LR
    setup -->|writes| state[("state/")]
    setup -->|writes| game[("game/")]
    state --> move
    players[("players/<br/>from the arm")] --> move
    move -->|writes| answers[("answers/")]
    answers --> referee
    referee <--> game
    referee -->|writes| state
    game --> final
    final -->|writes| out[("final/")]
```

| Stage | Reads | Writes |
| --- | --- | --- |
| `setup` | `task.md` | `state/`, `game/` |
| `move` | `task.md`, `state/`, `players/` | `answers/` |
| `referee` | `state/`, `game/`, `answers/` | `state/`, `game/` |
| `final` | `game/` | `final/` |

So a model's side can never change the board: only the referee writes it.

| File | Holds |
| --- | --- |
| `state/state.json` | what the next move needs: FEN, text board, side and seat to move, moves so far, legal moves, refused attempts |
| `answers/move.json` | the last answer: the move, the raw reply, seconds, tokens |
| `answers/thinking/<task>/` | the thinking text of each try (`SAVE_THINKING`) |
| `game/game.json` | the whole record: every attempt with its position, reply, verdict, time and tokens, and the result |
| `game/game.pgn` | the game for any chess viewer |
| `final/<task>/` | `summary.md`, `score.json`, `game.pgn` of each game |

The board is replayed from `game.json` on every attempt, so the record is the only source of truth.

### What is in this folder

```text
chess-duel/
  blueprint.yaml          name and description
  VERSION                 the release this came from
  flows/default.yaml      the order of the stages, the loop, who reads and writes what
  stages/*.yaml           each stage: program, settings, timeout, network, key names
  environments/           the container image and its limits (1 CPU, 512 MB)
  images/chess/Dockerfile Python, Node and chess.js
  programs/
    referee.mjs           setup and referee
    move.py               the prompt and reading the answer
    model.py              the call to an OpenAI-compatible endpoint, tokens and cost
    final.py              counting
    common.py             small shared helpers
  treatment-templates/    the arm to copy
```

## Arms: who plays

An arm is a folder with two files.

```text
a-vs-b/
  treatment.yaml          which settings differ from the defaults
  players/players.json    the two models
```

```json
{
  "seat_1": {"model": "<model id>", "base_url": "https://<provider>/v1", "temperature": "none",
             "price_input_uncached": 0.0, "price_input_cached": 0.0, "price_output": 0.0},
  "seat_2": {"model": "<model id>", "base_url": "https://<provider>/v1"}
}
```

| Field | Meaning |
| --- | --- |
| `model`, `base_url` | required. Any OpenAI-compatible endpoint. |
| `temperature` | optional. `none` sends no temperature. |
| `max_response_tokens` | optional, overrides `MAX_RESPONSE_TOKENS` for this seat |
| `request_extra` | optional extra request fields for a provider, such as a thinking flag |
| `price_*` | per million tokens. Without all three, cost is `unknown`. |

Keys are never in a file. Seat 1 reads `AGENT_API_KEY_1`, seat 2 reads `AGENT_API_KEY_2`, from your shell.

```yaml
kind: Treatment
version: v6
name: a-vs-b                 # the same as the folder name
spec:
  stages:
    move:
      read_add: [players]
      run:
        env:
          SHOW_LEGAL_MOVES: "true"
  files:
    - {from: players, to: players}
```

## Settings

Change one in the arm, under `stages.<stage>.run.env`, as text. No code changes.
The value is frozen with the arm, so a new value is a new arm.

| Variable | Stage | Default | Meaning |
| --- | --- | --- | --- |
| `SHOW_LEGAL_MOVES` | `move` | `false` | give the model the list of legal moves |
| `SHOW_LIMITS` | `move` | `true` | tell the model its token and time limit, on top of the prompt |
| `SAVE_THINKING` | `move` | `true` | keep the model's thinking text, where the provider returns it |
| `REQUEST_TIMEOUT` | `move` | `300` | seconds for one model call, or `none` |
| `PROVIDER_RETRIES` | `move` | `3` | retries after a provider error |
| `MAX_RESPONSE_TOKENS` | `move` | `16000` | most output tokens for one answer, or `none` to send no limit (the provider's own default then applies) |
| `MAX_PLIES` | `referee` | `80` | moves of both sides together, so 40 each |
| `MAX_ATTEMPTS_PER_MOVE` | `referee` | `3` | refused attempts before the side forfeits |
| `TIEBREAK` | `referee` | `material,illegal` | checked in this order; `none` makes every limit game a draw |
| `PIECE_VALUES` | `referee` | `p=1,n=3,b=3,r=5,q=9` | piece points for `material` |
| `CLAIM_DRAWS` | `referee` | `true` | repetition and the fifty-move rule end the game |
| `STOP_AFTER_PROVIDER_ERRORS` | `referee` | `3` | provider errors in a row that end the game |
| `LOOP_CEILING` | `referee` | `600` | the most attempts in a game |
| `WIN_POINTS`, `DRAW_POINTS`, `LOSS_POINTS` | `final` | `1`, `0.5`, `0` | points |

`MAX_PLIES` times `MAX_ATTEMPTS_PER_MOVE` may not be over `LOOP_CEILING`. To go over 600, raise
`LOOP_CEILING` and pass the same number to `agenttrial run --max-tries`.
A bad value stops the game with an error at the first referee step.

## Full game or fast game

Models that think a lot play slowly, and a reply cut off at the token limit holds no move.
The [suite guide](https://github.com/hamednourhani/agenttrial-suites/tree/main/chess-duel-v1#full-game-or-fast-game)
has a recipe for each. In short: for speed lower the thinking in `players.json` and `MAX_PLIES`, not the token limit.
For long thinking raise `MAX_RESPONSE_TOKENS` together with `REQUEST_TIMEOUT`, keeping
`REQUEST_TIMEOUT` times (`PROVIDER_RETRIES` + 1) under the move stage's 14400 seconds (4 hours).
For a long game with no limits set both to `none`; the 4 hours still apply.

## Run it

1. Copy `treatment-templates/duel`, rename the folder and set `name` in `treatment.yaml` to the same.
2. Fill in `players/players.json`.
3. `export AGENT_API_KEY_1=...` and `AGENT_API_KEY_2=...`.
4. Build once, then run one arm per pair:

```bash
agenttrial build --suite <suite> --blueprint blueprints/arena/chess-duel --runs-root <runs> --experiment with-guide
agenttrial run --runs-root <runs> --experiment with-guide --arm a-vs-b --treatment <your arm folder>
```

Free first try, with canned moves and no model: build [the example suite](../../../examples/chess-duel)
and run `--arm stub`, or run `scripts/check-containers.sh chess-duel`.

A ready two-tournament setup with an arm maker is the
[`chess-duel-v1` suite](https://github.com/hamednourhani/agenttrial-suites/tree/main/chess-duel-v1).

### Task files

```text
white: seat_1
fen: 7k/8/5K2/8/8/8/8/6Q1 w - - 0 1     (optional start position)
moves: e2e4 e7e5 g1f3                     (optional, played before the game starts, in UCI)
```

## The numbers you get

| Level | Numbers |
| --- | --- |
| per seat, per game | legal, illegal and unreadable attempts, legal on the first try, provider errors, model calls, tokens in and out, thinking tokens, model seconds, cost, points |
| per game | winner, how it ended, moves, game time |
| per tournament | standings with a winner, every game, totals of tokens, time and cost, unfinished games |
| two tournaments | the same totals side by side |

Per game they are in `<runs>/<experiment>/workspaces/<arm>/run-01/final/<task>/`.
Each stage also records its result under `<runs>/<experiment>/runs/<arm>/run-01/results/`.

```bash
python3 scripts/chess-standings.py "With the guide=<runs>/with-guide" "Without=<runs>/without-guide"
```

Two kinds of time: **model time** is the time spent waiting for answers, **game time** is from the board
going up to the last move, containers starting included.

### Pages to read the games

```bash
python3 scripts/chess-games.py <out folder> "with-guide=<runs>/with-guide" "without-guide=<runs>/without-guide"
```

One page per game: every attempt (refused ones too) with time and thinking tokens, a replay link to
Lichess, and a `.pgn` file for any chess viewer. `README.md` in the out folder lists all games.

## When something goes wrong

| What | What happens |
| --- | --- |
| a model names a bad move | recorded, asked again, then forfeit. This is part of the game. |
| the provider fails | retried; after `STOP_AFTER_PROVIDER_ERRORS` in a row the game ends with no result |
| a bad setting or task file | the stage ends in error and says why |
| a stage crashes or times out | the run stops. Running the same command again starts that game again from the first move, which costs tokens again. |
| a finished game | never played again |

## Design choices and limits

- **The referee uses no model**, so the same moves always give the same result.
- **`chess.js` for the rules** (BSD-2-Clause, no dependencies). The common Python and other libraries are
  GPL or AGPL, and this repository has no license file. Its license file stays in the image.

| Library | License (package registry, checked 2027-01-02) |
| --- | --- |
| `chess.js` (npm), used | BSD-2-Clause |
| `chess`, known as python-chess (PyPI) | GPL-3.0-or-later |
| `bulletchess` (PyPI) | GPL-3.0-or-later |
| `chessmaker` (PyPI) | AGPL-3.0-or-later |

- A few games do not rank models. This is a game to try the design on, and to have fun.
- Games between language models may often end at the move limit, so the tie-break may decide many.
