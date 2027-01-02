// Setup and referee of a chess duel. No model, no network.
//
//   node referee.mjs setup     puts the board up from the task file
//   node referee.mjs referee   judges the move of this try and decides whether the game is over
//
// The board lives in game/game.json (every attempt, verbatim) and is replayed from the start on
// every try. state/state.json is what the move stage reads. The referee reports `fail` while the
// game goes on and `pass` when it is over: the runner repeats the loop on a `fail`.

import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { Chess } from "chess.js";

const ws = process.env.AGENTTRIAL_WORKSPACE || "/workspace";
const resultDir = process.env.AGENTTRIAL_RESULT_DIR || "/result";
const COLORS = { w: "white", b: "black" };

const readJson = (path) => {
  try {
    return JSON.parse(readFileSync(join(ws, path), "utf8"));
  } catch {
    return null;
  }
};

const writeFile = (path, text) => {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, text, "utf8");
};
const writeJson = (path, value) => writeFile(join(ws, path), JSON.stringify(value, null, 2));

function writeResult(status, summary, details) {
  const doc = { status, summary: summary.slice(0, 1900) };
  if (details) doc.details = details;
  writeFile(join(resultDir, "result.json"), JSON.stringify(doc));
}

function positive(name, fallback) {
  const raw = (process.env[name] || "").trim() || String(fallback);
  if (!/^[0-9]+$/.test(raw) || Number(raw) < 1) throw new Error(`${name} must be a positive whole number, not '${raw}'`);
  return Number(raw);
}

function settings() {
  const claim = (process.env.CLAIM_DRAWS || "true").trim().toLowerCase();
  if (claim !== "true" && claim !== "false") throw new Error("CLAIM_DRAWS must be true or false");
  const tiebreak = (process.env.TIEBREAK ?? "material,illegal").split(",").map((s) => s.trim()).filter((s) => s && s !== "none");
  const unknown = tiebreak.filter((s) => s !== "material" && s !== "illegal");
  if (unknown.length) throw new Error(`TIEBREAK knows material, illegal or none, not '${unknown.join(",")}'`);
  const values = {};
  for (const part of (process.env.PIECE_VALUES || "p=1,n=3,b=3,r=5,q=9").split(",")) {
    const found = /^\s*([pnbrq])\s*=\s*([0-9]+(\.[0-9]+)?)\s*$/.exec(part);
    if (!found) throw new Error(`PIECE_VALUES must look like p=1,n=3,b=3,r=5,q=9, not '${part}'`);
    values[found[1]] = Number(found[2]);
  }
  const out = {
    maxPlies: positive("MAX_PLIES", 80),
    maxAttempts: positive("MAX_ATTEMPTS_PER_MOVE", 3),
    stopAfterErrors: positive("STOP_AFTER_PROVIDER_ERRORS", 3),
    ceiling: positive("LOOP_CEILING", 600),
    claimDraws: claim === "true",
    tiebreak,
    values,
  };
  if (out.maxPlies * out.maxAttempts > out.ceiling) {
    throw new Error(`MAX_PLIES ${out.maxPlies} times MAX_ATTEMPTS_PER_MOVE ${out.maxAttempts} is over LOOP_CEILING ${out.ceiling}`);
  }
  return out;
}

function readTask() {
  const text = readFileSync(join(ws, "task.md"), "utf8");
  const white = /^white:\s*seat_([12])\s*$/m.exec(text);
  if (!white) throw new Error("the task file needs a line 'white: seat_1' or 'white: seat_2'");
  const fen = /^fen:\s*(.+?)\s*$/m.exec(text);
  const chess = fen ? new Chess(fen[1]) : new Chess();
  const startFen = chess.fen();
  // moves already played before this game: it goes on from there, with that history
  const opening = (/^moves:\s*(.+?)\s*$/m.exec(text)?.[1] ?? "").split(/\s+/).filter(Boolean);
  for (const move of opening) {
    if (!uciMoves(chess).includes(move)) throw new Error(`the task's moves line has an illegal move: ${move}`);
    chess.move({ from: move.slice(0, 2), to: move.slice(2, 4), promotion: move[4] });
  }
  if (chess.isGameOver()) throw new Error("the start position is already over");
  return { whiteSeat: Number(white[1]), startFen, opening };
}

const seatOf = (game, color) => (color === "w" ? game.white_seat : 3 - game.white_seat);
const uciMoves = (chess) => chess.moves({ verbose: true }).map((m) => m.from + m.to + (m.promotion || ""));

function replay(game) {
  const chess = new Chess(game.start_fen);
  const played = game.attempts.filter((x) => x.verdict === "legal").map((x) => x.move);
  for (const move of [...(game.opening ?? []), ...played]) {
    chess.move({ from: move.slice(0, 2), to: move.slice(2, 4), promotion: move[4] });
  }
  return chess;
}

// The refused attempts since the last accepted move: they belong to the move being asked now.
function refusedNow(game) {
  const out = [];
  for (let i = game.attempts.length - 1; i >= 0; i -= 1) {
    const a = game.attempts[i];
    if (a.verdict === "legal") break;
    if (a.verdict !== "provider_error") out.unshift({ move: a.move, verdict: a.verdict });
  }
  return out;
}

function writeState(game, chess) {
  const color = chess.turn();
  writeJson("state/state.json", {
    fen: chess.fen(),
    board: chess.ascii(),
    color: COLORS[color],
    seat: seatOf(game, color),
    history: chess.history(),
    legal: uciMoves(chess),
    refused: refusedNow(game),
    over: game.result !== null,
  });
}

function writeGame(game, chess) {
  writeJson("game/game.json", game);
  chess.header("White", `seat_${game.white_seat}`, "Black", `seat_${3 - game.white_seat}`);
  writeFile(join(ws, "game/game.pgn"), `${chess.pgn()}\n`);
}

// The seat that wins on the tie-break, or 0 when every rule of it is equal.
function tiebreak(game, chess, rules) {
  const material = { w: 0, b: 0 };
  for (const piece of chess.board().flat()) {
    if (piece && piece.type !== "k") material[piece.color] += rules.values[piece.type] || 0;
  }
  const refused = { 1: 0, 2: 0 };
  for (const a of game.attempts) {
    if (a.verdict === "illegal" || a.verdict === "unreadable") refused[a.seat] += 1;
  }
  for (const rule of rules.tiebreak) {
    if (rule === "material" && material.w !== material.b) {
      return { winner: seatOf(game, material.w > material.b ? "w" : "b"), by: rule };
    }
    if (rule === "illegal" && refused[1] !== refused[2]) return { winner: refused[1] < refused[2] ? 1 : 2, by: rule };
  }
  return { winner: 0, by: "" };
}

function drawRule(chess, rules) {
  if (chess.isStalemate()) return "stalemate";
  if (chess.isInsufficientMaterial()) return "insufficient_material";
  if (rules.claimDraws && chess.isThreefoldRepetition()) return "repetition";
  if (rules.claimDraws && chess.isDrawByFiftyMoves()) return "fifty_moves";
  return "";
}

// The result after the attempt that was just recorded, or null while the game goes on.
function judge(game, chess, attempt, rules, tries) {
  if (attempt.verdict === "legal") {
    if (chess.isCheckmate()) return { winner: attempt.seat, ended_by: "checkmate" };
    const rule = drawRule(chess, rules);
    if (rule) return { winner: 0, ended_by: "draw_rule", rule };
  } else if (attempt.verdict === "provider_error") {
    const recent = game.attempts.slice(-rules.stopAfterErrors);
    if (recent.length === rules.stopAfterErrors && recent.every((a) => a.verdict === "provider_error")) {
      return { winner: null, ended_by: "provider_errors" };
    }
  } else if (refusedNow(game).length >= rules.maxAttempts) {
    return { winner: 3 - attempt.seat, ended_by: "forfeit" };
  }
  const plies = game.attempts.filter((a) => a.verdict === "legal").length;
  const limit = plies >= rules.maxPlies ? "ply_limit" : tries >= rules.ceiling ? "ceiling" : "";
  if (!limit) return null;
  const decided = tiebreak(game, chess, rules);
  return { winner: decided.winner, ended_by: limit, tiebreak: decided.by };
}

function setup() {
  const task = readTask();
  const game = { white_seat: task.whiteSeat, start_fen: task.startFen, opening: task.opening, started: Date.now() / 1000, attempts: [], result: null };
  const chess = replay(game);
  writeGame(game, chess);
  writeState(game, chess);
  writeResult("pass", `the board is up; seat ${task.whiteSeat} has white`);
}

function referee() {
  const rules = settings();
  const tries = Number(process.env.AGENTTRIAL_TRY);
  const game = readJson("game/game.json");
  const answer = readJson("answers/move.json");
  if (!game) throw new Error("there is no game: did setup run?");
  if (!answer || answer.try !== tries) throw new Error("there is no answer for this try");
  const chess = replay(game);
  const color = chess.turn();
  const attempt = {
    try: tries,
    ply: game.attempts.filter((a) => a.verdict === "legal").length + 1,
    seat: seatOf(game, color),
    color: COLORS[color],
    move: answer.move,
    seconds: answer.seconds,
    usage: answer.usage || {},
    at: Date.now() / 1000,
    fen: chess.fen(), // the position the model was asked about
    reply: answer.reply ?? "",
    finish_reason: answer.finish_reason ?? null,
    served_model: answer.served_model ?? null,
    verdict: "",
  };
  if (answer.status === "provider_error") attempt.verdict = "provider_error";
  else if (!/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(answer.move || "")) attempt.verdict = "unreadable";
  else if (!uciMoves(chess).includes(answer.move)) attempt.verdict = "illegal";
  else {
    attempt.verdict = "legal";
    chess.move({ from: answer.move.slice(0, 2), to: answer.move.slice(2, 4), promotion: answer.move[4] });
  }
  game.attempts.push(attempt);
  game.result = judge(game, chess, attempt, rules, tries);
  writeGame(game, chess);
  writeState(game, chess);
  const over = game.result !== null;
  writeResult(
    over ? "pass" : "fail",
    `move ${attempt.ply}, seat ${attempt.seat} (${attempt.color}): ${attempt.move ?? "no move"} is ${attempt.verdict}; ` +
      (over ? `the game is over (${game.result.ended_by})` : "the game goes on"),
    { ...attempt, ...(over ? { result: game.result } : {}) },
  );
}

try {
  const mode = process.argv[2];
  if (mode === "setup") setup();
  else if (mode === "referee") referee();
  else throw new Error(`unknown mode '${mode}'`);
} catch (err) {
  writeResult("error", `cannot judge: ${String(err.message || err).slice(0, 300)}`);
}
