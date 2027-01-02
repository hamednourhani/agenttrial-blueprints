# Design: chess-duel blueprint

Status: proposal. Nothing here is built or run.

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
- optionally the list of legal moves (see the arm settings)

It answers with one move as JSON, for example `{"move": "e2e4"}` (UCI notation).
The rules of chess are not explained.

## Rules of a game (`settings/game.json`, in the suite)

| Name | Proposed default | Meaning |
| --- | --- | --- |
| `max_attempts_per_move` | 3 | after this many refused attempts the side forfeits |
| `max_plies` | 200 | the game is then stopped as unfinished |
| `claim_draws` | true | threefold repetition and the fifty-move rule end the game |
| `stop_after_provider_errors` | 3 | the game ends with no result; this is not a forfeit |

The loop `max_tries` must be at least `max_plies` times `max_attempts_per_move`,
so that the referee ends the game and the loop never stalls.

## The arm

One arm is one pair of models with one way of asking.
`players/players.json` holds `seat_1`, `seat_2` and `show_legal_moves` (false by default).
Keys are passed by name, as in `arena-duel`.

Compare two arms that differ only in `show_legal_moves`.

## The suite

One task per game. The task says which seat plays white and may give a start position (FEN).
Give each seat white equally often.

## The report

Per game and per seat:

- result, winner and how it ended (checkmate, draw rule, forfeit, ply limit, provider errors)
- moves played, attempts, illegal attempts, unreadable answers, first-try legal share
- the ply of every refused attempt
- model seconds per accepted move, tokens and cost

The game is also saved as PGN in `final/`.

## Build notes

- Use the `chess` package on PyPI (the python-chess library). Do not write the rules by hand.
- It is licensed GPL-3.0+. Decide whether that fits this repository before adding it to the image.
- Check how `state/` behaves between two tasks of one run, so that a game never starts on the previous board.

## Steps

1. Blueprint with an example suite and a free `stub` arm: a short game that has one illegal move,
   one forfeit and one checkmate, plus tests. Update the README table and `CHANGELOG.md`.
2. One cheap real game, to see the length and the cost.
3. Fix the number of games, then run both arms.

## Limits

- A few games do not rank models.
- Games between language models may often reach the ply limit without a winner.

## Later, not in the first version

- A seat that plays random legal moves, as a free baseline.
- A weak engine such as Stockfish, to measure how good the moves are.

## Open choices

- Which two models.
- How many games per arm.
- Whether three attempts and 200 plies are right.
