# Agent and Contributor Instructions (`agenttrial-blueprints`)

Blueprints for [agenttrial](https://github.com/hamednourhani/agenttrial), each with a small example suite and a free `stub` arm. `CLAUDE.md` is a symlink to this file. The README says what the repository is; this file says what to keep in step when you change it.

## When a PR adds a blueprint, update the list and the badge in the same PR

- **The list.** Add the blueprint to the table under "The blueprints" in the root `README.md`, with its family (coding, bench or arena) and a row that reads on its own (what it does, not "the same as the row above"). Also add it to the table in "Try any blueprint for free".
- **The badge.** The count badges at the top of the root `README.md` count the folders of one family (`blueprints/longitudinal`, `blueprints/bench`, `blueprints/arena`). A new blueprint in an existing family changes its count by itself, so check that the badge still points at the right folder. A new family folder needs a new badge in the same PR.
- Do not leave either for a follow-up PR: a blueprint that is merged but missing from the list looks as if it does not exist.

## The rest of a new blueprint

- The blueprint folder with a `VERSION` file at the repository version, a `README.md` (the flow, what each stage reads and writes, the settings), and `treatment-templates/model` for a real model.
- An example suite in `examples/<blueprint-name>/` with a free `stub` arm, and `scripts/check-containers.sh` updated if it needs its own checks.
- Tests in `tests/` for what is specific to the blueprint, registered in `tests/test_every_blueprint_is_covered.py`.
- A section in `CHANGELOG.md` for the release.
- Each blueprint is self-contained: it carries its own programs and images and imports nothing from another blueprint or from `agenttrial`.

## Checks before a PR

```bash
uv run --project ../agenttrial pytest tests
scripts/check-containers.sh        # needs Docker; or name one blueprint
```

## Rules

- ASCII only in tracked files, no long dashes. No local paths, keys or personal details in any tracked file; a key is passed by name (`AGENT_API_KEY`), never by value.
- Commit messages and PR descriptions are plain: no attribution trailers, and a PR description ends after the verification section.
- Do not weaken a test (`skip`, `xfail`, `noqa`) to make a check pass; fix the code.
