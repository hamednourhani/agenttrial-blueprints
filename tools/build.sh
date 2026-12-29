#!/usr/bin/env bash
# Build the stage images of one blueprint and print their ids.
# Usage: tools/build.sh <blueprint-folder>     e.g. tools/build.sh blueprints/longitudinal/go
# A blueprint lists its images as images/<image>/{Dockerfile,tag}. The build context is a
# temporary folder holding the blueprint's programs/ and requirements-*.txt.
set -euo pipefail
dir="$(cd "${1:?usage: tools/build.sh <blueprint-folder>}" && pwd)"
[ -f "$dir/blueprint.yaml" ] || { echo "no blueprint.yaml in $dir" >&2; exit 2; }
[ -d "$dir/images" ] || { echo "no images/ folder in $dir" >&2; exit 2; }
ctx="$(mktemp -d)"
trap 'rm -rf "$ctx"' EXIT
cp -r "$dir/programs" "$ctx/programs"
cp "$dir"/requirements-*.txt "$ctx/" 2>/dev/null || true
for image in "$dir"/images/*/; do
  tag="$(tr -d '[:space:]' < "$image/tag")"
  docker build -q -f "$image/Dockerfile" -t "$tag" "$ctx" >/dev/null
  printf '%s %s\n' "$tag" "$(docker image inspect --format '{{.Id}}' "$tag")"
done
