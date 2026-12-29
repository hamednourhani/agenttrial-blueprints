# agenttrial-blueprints

Ready-made blueprints for [agenttrial](https://github.com/hamednourhani/agenttrial). A blueprint is the machinery of one kind of experiment: the flow, the stage files, the environment files, the programs the stages run and the Dockerfiles of their images. A suite holds only the content (tasks, hidden checks, brief) and names the blueprint it runs on.

## The blueprints

| Blueprint | What it does |
| --- | --- |
| `longitudinal/python-dev-one-gate` | A model builds a Python package task by task; one gate re-runs the hidden scenarios of every task so far. |
| `longitudinal/go-dev-one-gate` | The same for a Go program. |
| `longitudinal/java-dev-one-gate` | The same for a Java (Gradle) program. |
| `longitudinal/typescript-dev-one-gate` | The same for a TypeScript program. |

Each folder has its own README with the flow diagram, the stages and how to extend it.

## Use one

```
agenttrial build --suite examples/python-dev-one-gate \
    --blueprint blueprints/longitudinal/python-dev-one-gate \
    --runs-root <runs folder> --experiment try-01
agenttrial run --runs-root <runs folder> --experiment try-01 --arm stub --yes
```

`build` takes the root folder of one blueprint (yours or one from here), checks your suite against it, freezes a snapshot of both, builds the images of every stage and checks your machine; it is done once per experiment. `run` then runs an arm (the first run of an arm freezes its folder). The `stub` arm of an example suite is free: no model, no key.

Example suites for each blueprint are in `examples/`. Real suites are in the agenttrial-suites repository.

## Layout

```
blueprints/
  <family>/                  what kind of experiment (for example longitudinal)
    <blueprint-name>/        one blueprint; its folder holds a blueprint.yaml (any depth is allowed)
      blueprint.yaml  flows/  stages/  environments/  programs/  images/
      treatment-templates/  README.md
examples/
  <blueprint-name>/          a small suite to try that blueprint
```

Tools find a blueprint by its `blueprint.yaml`, so families and variants can nest as deep as they need. Names are unique across the repository, and they say what the blueprint does (not only the language).

**Each blueprint is self-contained.** It carries its own programs and images and depends on no other blueprint. Copying code between blueprints is accepted, to keep them independent.

## Tests

```
uv run --project <agenttrial checkout> pytest tests
```

They run the stage programs the way an image runs them (no Docker) and check that each example suite validates against its blueprint.
