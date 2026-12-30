#!/usr/bin/env bash
# Runs the free `stub` arm of every blueprint's example suite in real containers and checks the
# result. Costs nothing (no model). Needs Docker and `agenttrial` on the PATH.
#
#   scripts/check-containers.sh              all four blueprints
#   scripts/check-containers.sh go java      only these
#
# Run it after any change to a blueprint, and before a release. The pytest suite in tests/ runs
# the programs on the host; this runs the real images and the real flow.
set -euo pipefail

cd "$(dirname "$0")/.."
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
languages=("$@")
[ ${#languages[@]} -gt 0 ] || languages=(python go typescript java)
failed=0

for lang in "${languages[@]}"; do
  suite="examples/${lang}-dev-one-gate"
  blueprint="blueprints/longitudinal/${lang}-dev-one-gate"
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
  grep -q "| tries |" "$report" || problems+=" no tries column;"
  grep -q "truncated_responses" "$report" || problems+=" no truncated_responses column;"
  [ "$(cat "$(find "$runs" -path '*snapshot/blueprint/VERSION' | head -1)")" = "$version" ] \
    || problems+=" VERSION is not in the snapshot;"
  if grep -q " error " "$work/$lang.err"; then problems+=" a stage ended in error;"; fi
  # the structure numbers: every blueprint that has a parser must have used it
  case "$lang" in
    python) ast_key=python_ast ;;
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
  if [ -n "$problems" ]; then
    echo "FAIL:$problems"; failed=1
  else
    echo "ok: $(grep '^done: ' "$work/$lang.out") (blueprint $version)"
  fi
done

[ "$failed" -eq 0 ] && echo "all blueprints ok" || { echo "some blueprints failed"; exit 1; }
