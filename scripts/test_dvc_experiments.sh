#!/usr/bin/env bash
## Tests what the session's sandbox cannot (it refuses git commits): DVC experiments, the queue and `dvc plots diff`
## on a copy of examples/inputs/synthesis, in a throwaway git repository: a new temporary folder (mktemp; printed,
## never deleted by the script: the system's temporary files are cleared by the OS).
## Run from anywhere, in roux's dev environment (.venv, with the `workflow` extra and the `python3` kernel):
##     bash scripts/test_dvc_experiments.sh
## One log, not tracked by git: .tmp/test_dvc_experiments.log (overwritten at each run). Exit code: the number
## of failed checks. The script deletes nothing.
set -uo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
log="$root/.tmp/test_dvc_experiments.log"
mkdir -p "$root/.tmp"
## .tmp/ is a temporary folder: the last run's log is overwritten without asking
exec > >(tee "$log") 2>&1
export PATH="$root/.venv/bin:$PATH" DVC_NO_ANALYTICS=1
work=$(mktemp -d)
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
## only the example's own files (not what a run in place may have left: outputs/, dvc.lock; nothing is deleted)
src="$root/examples/inputs/synthesis"
for f in .dvc .dvcignore .gitignore README.md data dvc.yaml params.yaml phase_ill1 phase_ill2; do
    cp -r "$src/$f" "$repo/"
done
echo "temporary repository: $repo"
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

step "an experiment through roux: roux run-workflow exp run -S phase_ill2.bins=4 (= dvc exp run ...)"
## the executed notebooks (roux's logs, one per run of a phase): phase_ill1 must not run again
n_ill1=$(ls outputs/logs/*_phase_ill1.ipynb | wc -l)
roux run-workflow exp run -q -n bins4 -S phase_ill2.bins=4
check "the experiment's stats (bins: 4)" grep -q "bins: 4" outputs/ill2/hist.stats.yaml
check "only phase_ill2 and its variants reran (phase_ill1 not)" \
    test "$(ls outputs/logs/*_phase_ill1.ipynb | wc -l)" -eq "$n_ill1"

step "queued experiments, run 2 at a time: dvc exp run --queue, dvc queue start -j 2"
dvc exp run --queue -n bins6 -S phase_ill2.bins=6
dvc exp run --queue -n scale2 -S phase_ill1.scale=2.0
dvc queue start -j 2
## wait until no experiment is queued or running, up to 10 min. A poll counts only when dvc answers (while an
## experiment runs, a busy lock can make dvc fail with empty output, which looked like "done"), and two clean polls
## in a row are needed.
queue_busy() {
    local out
    out=$(dvc queue status 2> /dev/null) || return 0
    grep -qE "Queued|Running" <<< "$out" && return 0
    out=$(dvc exp show --csv 2> /dev/null) || return 0
    grep -qE "Queued|Running" <<< "$out"
}
sleep 10
clean=0
for _ in $(seq 1 120); do
    if queue_busy; then clean=0; else clean=$((clean + 1)); fi
    [ "$clean" -ge 2 ] && break
    sleep 5
done
dvc queue status
check "the queued experiments finished (none queued or running)" test "$clean" -ge 2
check "the queue finished without failures" bash -c '! dvc queue status | grep -q Failed'

step "roux run-workflow exp show (= dvc exp show: params and metrics of the experiments)"
roux run-workflow exp show --md
check "the 3 experiments are listed" bash -c \
    'out=$(dvc exp show --csv); for e in bins4 bins6 scale2; do grep -q "$e" <<< "$out" || exit 1; done'

step "dvc exp diff bins4 bins6, dvc plots diff (an html page of the charts)"
dvc exp diff bins4 bins6
dvc plots diff bins4 bins6 --out "$work/plots_diff" > /dev/null
check "the plots diff page" test -f "$work/plots_diff/index.html"

step "dvc exp apply bins6, then roux run-workflow run --engine dvc: nothing to rerun"
dvc exp apply bins6
check "params.yaml has the experiment's value" grep -q "bins: 6" params.yaml
roux run-workflow run --engine dvc --no-results
check "dvc status after roux: up to date" bash -c 'roux run-workflow status | grep -q "up to date"'

step "summary"
echo "failed checks: $fails (log: $log)"
exit "$fails"
