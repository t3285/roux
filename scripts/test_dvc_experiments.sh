#!/usr/bin/env bash
## Tests what the session's sandbox cannot (it refuses git commits): DVC experiments, the queue and `dvc plots diff`
## on a copy of examples/inputs/synthesis, in a throwaway git repository (a temporary folder, removed at the end).
## Run from anywhere, in roux's dev environment (.venv, with the `workflow` extra and the `python3` kernel):
##     bash scripts/test_dvc_experiments.sh
## One log, not tracked by git (overwritten): .tmp/test_dvc_experiments.log. Exit code: the number of failed checks.
set -uo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
log="$root/.tmp/test_dvc_experiments.log"
mkdir -p "$root/.tmp"
exec > >(tee "$log") 2>&1
export PATH="$root/.venv/bin:$PATH" DVC_NO_ANALYTICS=1
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fails=0

step() { printf '\n## %s\n' "$*"; }
check() {
    local what="$1"
    shift
    if "$@"; then echo "PASS $what"; else echo "FAIL $what"; fails=$((fails + 1)); fi
}

step "setup: $(date -Iseconds), roux $(python -c 'import roux; print(roux.__version__)'), $(dvc --version | head -1)"
repo="$work/repo"
mkdir -p "$repo"
cp -r "$root/examples/inputs/synthesis/." "$repo/"
rm -rf "$repo/.claude" "$repo/outputs" "$repo/dvc.lock"
cd "$repo" || exit 1
## a git repository: DVC with git (the example's config is for no git)
printf '[core]\n    analytics = false\n' > .dvc/config
git init -q
git config user.email test@example.invalid
git config user.name test
git add -A && git commit -qm "the example"

step "dvc repro, then commit dvc.lock (the baseline)"
dvc repro -q
check "repro made the stats" test -f outputs/ill2/hist.stats.yaml
git add -A && git commit -qm "baseline run"
check "a second repro does nothing" bash -c 'dvc status | grep -q "up to date"'

step "an experiment: dvc exp run -S phase_ill2.bins=4"
## the executed notebooks (roux's logs, one per run of a phase): phase_ill1 must not run again
n_ill1=$(ls outputs/logs/*_phase_ill1.ipynb | wc -l)
dvc exp run -q -n bins4 -S phase_ill2.bins=4
check "the experiment's stats (bins: 4)" grep -q "bins: 4" outputs/ill2/hist.stats.yaml
check "only phase_ill2 and its variants reran (phase_ill1 not)" \
    test "$(ls outputs/logs/*_phase_ill1.ipynb | wc -l)" -eq "$n_ill1"

step "queued experiments, run 2 at a time: dvc exp run --queue, dvc queue start -j 2"
dvc exp run --queue -n bins6 -S phase_ill2.bins=6
dvc exp run --queue -n scale2 -S phase_ill1.scale=2.0
dvc queue start -j 2
for _ in $(seq 1 120); do
    dvc queue status | grep -qE "Queued|Running" || break
    sleep 5
done
dvc queue status
check "the queue finished without failures" bash -c '! dvc queue status | grep -q Failed'

step "dvc exp show (params and metrics of the experiments)"
dvc exp show --md
check "the 3 experiments are listed" bash -c \
    'out=$(dvc exp show --csv); for e in bins4 bins6 scale2; do grep -q "$e" <<< "$out" || exit 1; done'

step "dvc exp diff bins4 bins6, dvc plots diff (an html page of the charts)"
dvc exp diff bins4 bins6
dvc plots diff bins4 bins6 --out "$work/plots_diff" > /dev/null
check "the plots diff page" test -f "$work/plots_diff/index.html"

step "dvc exp apply bins6, then roux run-workflow --go --engine dvc: nothing to rerun"
dvc exp apply bins6
check "params.yaml has the experiment's value" grep -q "bins: 6" params.yaml
roux run-workflow --go --engine dvc --no-results
check "dvc status after roux: up to date" bash -c 'dvc status | grep -q "up to date"'

step "summary"
echo "failed checks: $fails (log: $log)"
exit "$fails"
