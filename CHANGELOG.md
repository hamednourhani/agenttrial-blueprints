# Changelog

Release versions of the blueprints in this repository. Each blueprint folder has a `VERSION` file with the version it was released at; the file is copied into every experiment with the rest of the blueprint, so a run records which version it ran on (the hash of the blueprint is in the run's `provenance.yaml`). All four blueprints share one version and one tag.

An experiment keeps a frozen copy of its blueprint: a newer version here never changes a run that already exists.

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
