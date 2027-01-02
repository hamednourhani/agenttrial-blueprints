# chess-duel

Two models play chess, one game per task. The models only name moves.
A referee that uses no model checks every move with [chess.js](https://github.com/jhlywa/chess.js) and keeps the board.

```mermaid
flowchart LR
    S["setup<br/>board up"] --> M
    subgraph LOOP["LOOP: one attempt per pass"]
        M["move<br/>side to move names a move"] --> R["referee<br/>checks and applies it"]
    end
    R -- "fail: game goes on" --> M
    R -- "pass: game over" --> F["final<br/>score and numbers"]
```

| Stage | Reads | Writes | Model | Network |
| --- | --- | --- | --- | --- |
| `setup` | task.md | state, game | no | no |
| `move` | task.md, state, players | answers | yes | yes |
| `referee` | state, game, answers | state, game | no | no |
| `final` | game | final | no | no |

The model gets its colour, the position (FEN and a text board), the moves so far, the attempts already
refused for this move and, only if `SHOW_LEGAL_MOVES` is `true`, the list of legal moves.
It answers `{"move": "e2e4"}` (UCI notation).

## How a game ends

- checkmate: the side that gave it wins
- a draw: stalemate, not enough material, and (with `CLAIM_DRAWS`) repetition or the fifty-move rule
- forfeit: a side used all its attempts for one move
- the move limit (`MAX_PLIES`): the tie-break decides, and the report says so
- a dead provider: no result and no points

## Play with your own models

1. Copy `treatment-templates/duel`, rename the folder and set `name` in `treatment.yaml` to the same.
2. Put your two models, their base URLs and prices in `players/players.json`.
3. `export AGENT_API_KEY_1=...` and `AGENT_API_KEY_2=...` (the keys of seat 1 and seat 2).
4. Build once, then run one arm per pair:

```bash
agenttrial build --suite <suite> --blueprint blueprints/arena/chess-duel --runs-root <runs> --experiment with-guide
agenttrial run --runs-root <runs> --experiment with-guide --arm a-vs-b --treatment <your arm folder>
```

Try it free first with the `stub` arm of [the example suite](../../../examples/chess-duel).

## Settings

Change one in the arm, under `stages.<stage>.run.env`, as text. No code changes.
The value is frozen with the arm, so a new value is a new arm.

| Variable | Stage | Default | Meaning |
| --- | --- | --- | --- |
| `SHOW_LEGAL_MOVES` | `move` | `false` | give the model the list of legal moves |
| `REQUEST_TIMEOUT` | `move` | `300` | seconds for one model call |
| `PROVIDER_RETRIES` | `move` | `3` | retries after a provider error |
| `MAX_RESPONSE_TOKENS` | `move` | `16000` | most output tokens for one answer (a player may set its own in `players.json`) |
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

## Task files

```text
white: seat_1
fen: 7k/8/5K2/8/8/8/8/6Q1 w - - 0 1     (optional start position)
```

## Numbers

Each game writes `final/<task>/summary.md`, `score.json` and `game.pgn`: per seat the legal, illegal and
unreadable attempts, legal on the first try, model calls, tokens in and out, thinking tokens,
model seconds and cost; per game the moves, the time and the winner.

For a whole tournament (one experiment, one arm per pair), and two tournaments side by side:

```bash
python3 scripts/chess-standings.py "With the guide=<runs>/with-guide" "Without=<runs>/without-guide"
```

## Limits

- A few games do not rank models. This is a game to try the design on.
- A stage that crashes or times out twice stalls the game; run the same command again to restart it.
- `cost` is `unknown` when a player has no prices. It is computed from the prices you give.
