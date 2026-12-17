#!/usr/bin/env bash
## Release a new version of roux: bump the version, check, commit, tag and push.
## Pushing the `v<version>` tag triggers .github/workflows/python-publish.yml, which builds and uploads to PyPI.
##
## Usage (from anywhere in the repository):
##   scripts/release.sh patch|minor|major|X.Y.Z [--dry-run] [--no-tests] [--no-push]
##
##   --dry-run   only print the new version and the steps; change nothing
##   --no-tests  skip the offline test run (`pytest -m 'not network'`)
##   --no-push   commit and tag locally, push later with the printed command
set -euo pipefail

usage() { sed -n '2,10p' "$0" | sed 's/^## \{0,1\}//'; exit "${1:-0}"; }

bump=""; dry_run=0; run_tests=1; push=1
for arg in "$@"; do
    case "$arg" in
        -h|--help) usage ;;
        --dry-run) dry_run=1 ;;
        --no-tests) run_tests=0 ;;
        --no-push) push=0 ;;
        -*) echo "unknown option: $arg" >&2; usage 1 ;;
        *) [[ -z "$bump" ]] || { echo "one version only" >&2; usage 1; }; bump="$arg" ;;
    esac
done
[[ -n "$bump" ]] || usage 1

root=$(git rev-parse --show-toplevel)
cd "$root"
branch_main=master

## the current and new versions (X.Y.Z only)
current=$(sed -nE 's/^version = "([^"]+)"/\1/p' pyproject.toml | head -1)
[[ "$current" =~ ^([0-9]+)\.([0-9]+)\.([0-9]+)$ ]] || { echo "unexpected version in pyproject.toml: $current" >&2; exit 1; }
major=${BASH_REMATCH[1]}; minor=${BASH_REMATCH[2]}; patch=${BASH_REMATCH[3]}
case "$bump" in
    patch) new="$major.$minor.$((patch + 1))" ;;
    minor) new="$major.$((minor + 1)).0" ;;
    major) new="$((major + 1)).0.0" ;;
    *)
        [[ "$bump" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "not X.Y.Z or patch|minor|major: $bump" >&2; exit 1; }
        new="$bump" ;;
esac
## the new version must be higher
[[ "$(printf '%s\n%s\n' "$current" "$new" | sort -V | tail -1)" == "$new" && "$new" != "$current" ]] \
    || { echo "new version $new is not above $current" >&2; exit 1; }
tag="v$new"
echo "release: $current -> $new (tag $tag)"

## checks: on the main branch, clean, in step with the remote, tag unused
[[ "$(git branch --show-current)" == "$branch_main" ]] || { echo "not on $branch_main" >&2; exit 1; }
[[ -z "$(git status --porcelain)" ]] || { echo "uncommitted changes:" >&2; git status --short >&2; exit 1; }
if git rev-parse -q --verify "refs/tags/$tag" >/dev/null; then echo "tag $tag exists" >&2; exit 1; fi

if (( dry_run )); then
    echo "dry run; would: fetch + check origin/$branch_main, set $new in pyproject.toml and uv.lock;" \
        "$( ((run_tests)) && echo 'run the offline tests;' ) uv build + twine check;" \
        "commit, tag $tag$( ((push)) && echo ', push' )"
    exit 0
fi

git fetch --quiet origin "$branch_main" --tags
if git ls-remote --exit-code --tags origin "refs/tags/$tag" >/dev/null 2>&1; then echo "tag $tag exists on origin" >&2; exit 1; fi
[[ "$(git rev-parse HEAD)" == "$(git rev-parse "origin/$branch_main")" ]] \
    || { echo "HEAD differs from origin/$branch_main: pull or push first" >&2; exit 1; }

## on failure after here: the version edits are left in the working tree; undo them with
##   git checkout -- pyproject.toml uv.lock
trap 'echo "failed; undo the version edits with: git checkout -- pyproject.toml uv.lock" >&2' ERR

## bump: pyproject.toml + uv.lock (the citation files, CITATION.cff and README.md, are left as they are)
uv version --no-sync "$new" >/dev/null
git --no-pager diff --stat

## checks: offline tests, package build + metadata
if (( run_tests )); then
    uv run --all-extras pytest -q -m 'not network'
fi
rm -rfI dist/
uv build --quiet
uvx twine check dist/*

## commit, tag, push
git add pyproject.toml uv.lock
git commit -m "release $tag"
git tag -a "$tag" -m "roux $new"
trap - ERR
if (( push )); then
    read -r -p "push $branch_main and $tag to origin (publishes to PyPI)? [y/N] " ok
    if [[ "$ok" == [yY] ]]; then
        git push --atomic origin "$branch_main" "$tag"
        echo "pushed; the release workflow publishes $tag to PyPI"
        exit 0
    fi
fi
echo "not pushed; to publish: git push --atomic origin $branch_main $tag"
