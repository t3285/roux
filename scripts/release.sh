#!/usr/bin/env bash
## Release roux: set VERSION, then run `scripts/release.sh`.
## Pushing the tag starts .github/workflows/python-publish.yml, which uploads to PyPI.
set -euo pipefail

VERSION=0.1.5

cd "$(git rev-parse --show-toplevel)"
uv version --no-sync "$VERSION"          # pyproject.toml + uv.lock
git add pyproject.toml uv.lock
git commit -m "release v$VERSION"
git push origin master
git tag -a "v$VERSION" -m "roux $VERSION"
git push origin "v$VERSION"
