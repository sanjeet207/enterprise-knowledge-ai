#!/usr/bin/env bash
# Prints the exact lines to paste so base images and GitHub Actions cannot change underneath you.
# Needs Docker running and the gh CLI signed in. Read-only: it changes no file.
set -euo pipefail
echo "== Base images (put the digest after the tag in the Dockerfile FROM lines)"
for img in node:22-slim python:3.12-slim; do
  docker pull -q "$img" >/dev/null
  echo "$img -> $(docker inspect --format '{{index .RepoDigests 0}}' "$img")"
done
echo
echo "== GitHub Actions (replace @vN with @<sha> and keep '# vN' as a comment)"
for a in actions/checkout@v4 actions/setup-python@v5 actions/setup-node@v4 actions/cache@v4 actions/upload-artifact@v4 docker/setup-buildx-action@v3 docker/build-push-action@v6; do
  repo=${a%@*}; tag=${a#*@}
  sha=$(gh api "repos/$repo/commits/$tag" --jq .sha)
  echo "$repo@$sha # $tag"
done
