# Design: chess-duel blueprint

Status: built, not run with real models. The [blueprint README](../../blueprints/arena/chess-duel/README.md) is what counts where the two differ.

Two models play chess. The blueprint runs the game and judges every move. The models only choose moves.

## Questions and assumption

Confirm or change these before the first run.

1. How often does a model name an illegal move when it is not given the list of legal moves?
2. How much does giving the list change that?
3. Who wins, and how long and how much does a move take?

Assumption (proposed): without the list, the share of illegal attempts grows as the game goes on.

## Why a new blueprint

`arena-duel` is the closest one: two seats, a referee with no model, and a loop that the referee ends.
Its stages are about writing and solving puzzles, so they cannot play a board game.
Copy its shape and its model-call code into `blueprints/arena/chess-duel/`, as each blueprint is self-contained.

## The flow

One task is one game. One try of the loop is one model call.

```mermaid
flowchart TD
    subgraph LOOP["LOOP: one attempt per pass"]
        M["move<br/>the model of the side to move answers with one move"] --> R["referee<br/>checks it with the chess library<br/>no model, no network"]
    end
    R -- "fail: game goes on" --> M
    R -- "pass: game is over" --> F["final<br/>result and counts<br/>no model, no network"]
```

| Stage | Reads | Writes | Model | Network |
| --- | --- | --- | --- | --- |
| `move` | task.md, settings, state, players | answers | yes | yes |
| `referee` | settings, state, answers, results of `move` | game, state | no | no |
| `final` | settings, game | final | no | no |

The referee owns the board. The move stage only reads it.

## What the model gets

Plain text, no tools and no MCP:

- its colour
- the position as FEN and as a small text board
- the moves played so far
- if the last attempt was refused: the move it named and that it was illegal or unreadable
- the list of legal moves, if `SHOW_LEGAL_MOVES` is true

It answers with one move as JSON, for example `{"move": "e2e4"}` (UCI notation).
The rules of chess are not explained.

## Settings

Every limit and rule number is an environment variable with a default in its stage file.
An arm changes one in its `treatment.yaml`, so no code changes.
The value is frozen and recorded with the arm; a new value is a new arm.

| Variable | Stage | Default | Meaning |
| --- | --- | --- | --- |
| `MAX_PLIES` | `referee` | 80 (40 moves each) | the game then stops and the tie-break decides |
| `MAX_ATTEMPTS_PER_MOVE` | `referee` | 3 | after this many refused attempts the side forfeits |
| `TIEBREAK` | `referee` | `material,illegal` | checked in this order; a draw if all are equal |
| `CLAIM_DRAWS` | `referee` | true | threefold repetition and the fifty-move rule end the game |
| `STOP_AFTER_PROVIDER_ERRORS` | `referee` | 3 | the game ends with no result; this is not a forfeit |
| `SHOW_LEGAL_MOVES` | `move` | false | the model gets the list of legal moves |
| `LOOP_CEILING` | `referee` | 600 | the same number as the loop limit |
| `PIECE_VALUES` | `referee` | `p=1,n=3,b=3,r=5,q=9` | piece points for the `material` tie-break |
| `REQUEST_TIMEOUT` | `move` | 300 | seconds for one model call |
| `PROVIDER_RETRIES` | `move` | 3 | retries after a provider error |
| `MAX_RESPONSE_TOKENS` | `move` | 16000 | most output tokens for one answer |
| `WIN_POINTS`, `DRAW_POINTS`, `LOSS_POINTS` | `final` | 1, 0.5, 0 | points for the standings |

Override example, in an arm:

```yaml
spec:
  stages:
    referee:
      run:
        env:
          MAX_PLIES: "200"
```

The tie-break is used only when a game reaches `MAX_PLIES`:

1. `material`: the side with more piece points wins (pawn 1, knight 3, bishop 3, rook 5, queen 9).
2. `illegal`: the side with fewer refused attempts wins.

The report says when a winner came from the tie-break.

The loop limit is not a variable: it is `max_tries` in the flow, and `agenttrial run --max-tries` replaces it.
Pass the same number as `LOOP_CEILING`.
The stage `timeout_seconds` is also fixed in the stage file, so it is set generously.
The referee stops with an error at the start if `MAX_PLIES` times `MAX_ATTEMPTS_PER_MOVE`
is over `LOOP_CEILING`, and a test checks that the default `LOOP_CEILING` equals `max_tries`.
The defaults need at most 240 model calls per game; 200 plies need at most 600.

## The arm

One arm is one pair of models with one way of asking.
`players/players.json` holds `seat_1` and `seat_2`.
Keys are passed by name, as in `arena-duel`.

The guide is the setting `SHOW_LEGAL_MOVES`, off by default.

## The suite

One task per game. The task says which seat plays white and may give a start position (FEN).
Give each seat white equally often.

## The two tournaments

Four models, each playing each other: 6 pairs.
Each pair plays 2 games, one with each model as white: 12 games per tournament, 24 in total.

| Tournament | `SHOW_LEGAL_MOVES` | What the model gets |
| --- | --- | --- |
| A: with the guide | true | the position and the list of legal moves |
| B: without the guide | false | the position only |

Each tournament is its own experiment, with one arm per pair.
The two use the same four models, suite and settings; only `SHOW_LEGAL_MOVES` differs.

Standings per tournament: total points, then fewer illegal attempts. Every table ends with a total and a winner.

## The report

Per game and per seat:

- result, winner and how it ended (checkmate, draw rule, forfeit, ply limit, provider errors)
- moves played, attempts, illegal attempts, unreadable answers, first-try legal share
- the ply of every refused attempt
- model seconds per accepted move, tokens and cost

The game is also saved as PGN in `final/`.

## Chess library and license

Decision: use `chess.js` (BSD-2-Clause, no dependencies). Do not write the rules by hand.
The setup and referee stages are then JavaScript, and the image needs Node.
This repository has no license file, so a copyleft library is avoided.

| Library | License (package registry, checked 2027-01-02) | Use |
| --- | --- | --- |
| `chess.js` (npm) | BSD-2-Clause | chosen |
| `chess`, known as python-chess (PyPI) | GPL-3.0-or-later | no |
| `bulletchess` (PyPI) | GPL-3.0-or-later | no |
| `chessmaker` (PyPI) | AGPL-3.0-or-later | no |

Keep the copyright notice of `chess.js` in the image, and pin its version.

## Build notes

- Check how `state/` behaves between two tasks of one run, so that a game never starts on the previous board.

## Steps

1. Blueprint with an example suite and a free `stub` arm: a short game that has one illegal move,
   one forfeit and one checkmate, plus tests. Update the README table and `CHANGELOG.md`.
2. One cheap real game, to see the length and the cost.
3. Show the prices and the cost estimate, then run tournament A and tournament B.
4. Publish both runs and write a daily post.

## The post

- The design of the game, with the flow diagram.
- Links to the blueprint, the suite and both runs.
- The winners and the top N of each tournament.
- With and without the guide, side by side: illegal attempts, forfeits, draws, game length,
  who won, time and cost.
- A note that this is a game to try the design on, not a ranking of models.

## Limits

- A few games do not rank models.
- Games between language models may often reach the ply limit, so the tie-break may decide many.

## Later, not in the first version

- A seat that plays random legal moves, as a free baseline.
- A weak engine such as Stockfish, to measure how good the moves are.

## Open choices

- Which four models.
- Whether 2 games per pair is right.
- Whether three attempts and 80 plies are right.
