#!/usr/bin/env bash
# Runs the free `stub` arm of every blueprint's example suite in real containers and checks the
# result. Costs nothing (no model). Needs Docker and `agenttrial` on the PATH.
#
#   scripts/check-containers.sh              all four blueprints
#   scripts/check-containers.sh go java      only these
#   scripts/check-containers.sh python-dev-judge-gate   a blueprint by its full folder name
#   scripts/check-containers.sh bench-answer-score      the bench blueprint (blueprints/bench/)
#   scripts/check-containers.sh arena-duel              an arena blueprint (blueprints/arena/)
#   scripts/check-containers.sh chess-duel              the other arena blueprint
#
# Run it after any change to a blueprint, and before a release. The pytest suite in tests/ runs
# the programs on the host; this runs the real images and the real flow.
set -euo pipefail

cd "$(dirname "$0")/.."
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
languages=("$@")
[ ${#languages[@]} -gt 0 ] || languages=(python go typescript java python-dev-judge-gate bench-answer-score arena-duel chess-duel)
failed=0

for lang in "${languages[@]}"; do
  name="${lang}-dev-one-gate"
  [ -d "blueprints/longitudinal/$lang" ] && name="$lang"
  blueprint="blueprints/longitudinal/$name"
  [ -d "blueprints/bench/$lang" ] && { name="$lang"; blueprint="blueprints/bench/$name"; }
  [ -d "blueprints/arena/$lang" ] && { name="$lang"; blueprint="blueprints/arena/$name"; }
  suite="examples/$name"
  runs="$work/$lang"
  echo "== $lang"
  if ! agenttrial build --suite "$suite" --blueprint "$blueprint" --runs-root "$runs" \
      --experiment check >"$work/$lang.build" 2>&1; then
    echo "FAIL: build"; tail -15 "$work/$lang.build"; failed=1; continue
  fi
  if ! agenttrial run --runs-root "$runs" --experiment check --arm stub --yes \
      >"$work/$lang.out" 2>"$work/$lang.err"; then
    echo "FAIL: run"; tail -15 "$work/$lang.err"; failed=1; continue
  fi
  agenttrial report --runs-root "$runs" --experiment check >/dev/null
  report="$(find "$runs" -name REPORT.md | head -1)"
  version="$(cat "$blueprint/VERSION")"
  problems=""
  grep -q "^done: " "$work/$lang.out" || problems+=" no 'done' line;"
  grep -q "Stalled: False" "$report" || problems+=" the run stalled;"
  if [ "$lang" != bench-answer-score ] && [ "$lang" != arena-duel ] && [ "$lang" != chess-duel ]; then
    grep -q "| tries |" "$report" || problems+=" no tries column;"
    grep -q "truncated_responses" "$report" || problems+=" no truncated_responses column;"
  fi
  [ "$(cat "$(find "$runs" -path '*snapshot/blueprint/VERSION' | head -1)")" = "$version" ] \
    || problems+=" VERSION is not in the snapshot;"
  if grep -q " error " "$work/$lang.err"; then problems+=" a stage ended in error;"; fi
  # the structure numbers: every blueprint that has a parser must have used it
  case "$lang" in
    python|python-dev-judge-gate) ast_key=python_ast ;;
    go) ast_key=go_ast ;;
    java) ast_key=java_ast ;;
    typescript) ast_key=typescript_scan ;;
    *) ast_key="" ;;
  esac
  if [ -n "$ast_key" ]; then
    ast_problem="$(python3 - "$runs" "$ast_key" <<'PY'
import glob, json, sys
runs, key = sys.argv[1:3]
files = glob.glob(runs + "/**/tasks/*/metrics/attempt-*/result/result.json", recursive=True)
if not files:
    print("no metrics result found"); raise SystemExit
for f in files:
    ast = json.load(open(f))["details"].get(key)
    if not ast or not ast.get("available"):
        print(f"{key} not available: {(ast or {}).get('error')}"); raise SystemExit
    values = ast.get("values") or {}
    if not values.get("function_count"):
        print(f"{key} found no functions"); raise SystemExit
PY
)"
    [ -z "$ast_problem" ] || problems+=" $ast_problem;"
  fi
  # TypeScript only: the opt-in type check (treatment-templates/model-typed) in the real image,
  # on one program that is fine, one with a type error and one with syntax Node cannot strip
  if [ "$lang" = typescript ]; then
    template="$blueprint/treatment-templates/model-typed/treatment.yaml"
    command="$(grep -m1 'BUILD_COMMAND:' "$template" | sed -e 's/^[^"]*"//' -e 's/"$//' -e 's/\\"/"/g')"
    image="$(grep -m1 '^  image:' "$blueprint/environments/checks-image.yaml" | sed 's/^  image: *//')"
    fixtures="$PWD/tests/fixtures/typescript-typecheck"
    run_typed() { docker run --rm -v "$fixtures/$1:/w:ro" -w /w "$image" sh -c "$command" 2>&1; }
    run_typed ok >/dev/null 2>&1 || problems+=" the type check rejects a correct program;"
    for bad in typeerr enum; do
      if out="$(run_typed "$bad")"; then problems+=" the type check accepts the $bad program;"
      elif ! grep -q "error TS" <<<"$out"; then problems+=" the $bad failure has no 'error TS' line;"; fi
    done
  fi
  # the judge blueprint: the judge ran in every try, took no key, and said it had no model
  if [ "$lang" = python-dev-judge-gate ]; then
    grep -q "judge_unavailable" "$report" || problems+=" no judge_unavailable column;"
    n="$(find "$runs" -path '*/judge/try-*/attempt-*/result/result.json' | wc -l)"
    [ "$n" -ge 2 ] || problems+=" the judge did not run in every task;"
  fi
  # the bench blueprint: the stub's three cases must score as the example's keys say
  if [ "$lang" = bench-answer-score ]; then
    for want in caught correct false_alarms; do
      grep -q "| $want " "$report" || problems+=" no $want column;"
    done
    python3 - "$runs" <<'PY' || problems+=" a bench case scored wrongly;"
import glob, json, sys
want = {"case_01": "caught", "case_02": "false_alarm", "case_03": "correct"}
got = {}
for f in glob.glob(sys.argv[1] + "/**/tasks/*/score/attempt-*/result/result.json", recursive=True):
    d = json.load(open(f))["details"]
    got[d["case"]] = d["outcome"]
if got != want:
    print(got); raise SystemExit(1)
PY
  fi
  # the arena blueprint: the stub match must end as the example's script says (see its README)
  if [ "$lang" = arena-duel ]; then
    python3 - "$report" <<'PY' || problems+=" the arena stub match scored wrongly;"
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
totals = dict(re.findall(r"([a-z_0-9]+) (-?[0-9.]+)(?:,|$)", next(l for l in text.splitlines() if l.startswith("Totals:"))))
want = {"points_seat_1": "3", "points_seat_2": "-2", "winner": "1", "margin": "5", "cheats_seat_1": "1",
        "counted_rounds": "3", "dropped_turns": "0", "audits": "2"}
bad = {k: totals.get(k) for k, v in want.items() if totals.get(k) != v}
if bad:
    print(bad); raise SystemExit(1)
PY
  fi
  # the chess blueprint: three stub games, a checkmate, a forfeit and a tie-break
  if [ "$lang" = chess-duel ]; then
    python3 - "$report" <<'PY' || problems+=" the chess stub games scored wrongly;"
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
totals = dict(re.findall(r"([a-z_0-9]+) (-?[0-9.]+)(?:,|$)", next(l for l in text.splitlines() if l.startswith("Totals:"))))
want = {"games": "3", "points_seat_1": "1", "points_seat_2": "2", "ended_by_checkmate": "1",
        "ended_by_forfeit": "1", "ended_by_ply_limit": "1", "illegal_seat_1": "3"}
bad = {k: totals.get(k) for k, v in want.items() if totals.get(k) != v}
if bad:
    print(bad); raise SystemExit(1)
PY
  fi
  if [ -n "$problems" ]; then
    echo "FAIL:$problems"; failed=1
  else
    echo "ok: $(grep '^done: ' "$work/$lang.out") (blueprint $version)"
  fi
done

[ "$failed" -eq 0 ] && echo "all blueprints ok" || { echo "some blueprints failed"; exit 1; }
