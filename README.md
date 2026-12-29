# agenttrial-blueprints

Ready-made blueprints for [agenttrial](https://github.com/hamednourhani/agenttrial). A blueprint is the machinery of one kind of experiment: the flow, the stage files, the environment files, the programs the stages run, and the Dockerfiles of their images. A suite holds only the content (tasks, hidden checks, brief) and names the blueprint it runs on.

## Layout

```
blueprints/
  <family>/                 what kind of experiment (for example longitudinal)
    <variant>/              one blueprint (for example python, go); any depth is allowed
      blueprint.yaml        its name and description; a folder with this file is a blueprint
      flows/  stages/  environments/
      programs/             the code the stages run
      images/<image>/       Dockerfile and tag
      treatment-templates/  starting points for arms
      README.md
tools/
  build.sh                  build the images of one blueprint
```

Tools find a blueprint by its `blueprint.yaml`, not by its path, so families and variants can nest as deep as they need. Names are unique across the repository.

**Each blueprint is self-contained.** It carries its own programs and images and depends on no other blueprint. Copying code between blueprints is accepted, to keep them independent.

## Use

```
tools/build.sh blueprints/longitudinal/python
```

Status: moved out of the agenttrial repository; the `blueprint.yaml` fields (what a blueprint needs from a suite) are still being designed.
