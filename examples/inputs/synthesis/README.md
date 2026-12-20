# Minimal synthesis workflow (example)

A tiny workflow in the synthesis layout, used by roux's tests and as the reference of the workflow format (`dvc.yaml`).
It runs in about 20 s with no network.

- `dvc.yaml`: the workflow. Each phase is a stage (`roux run-stage <stage> ${<stage>}`); roux's settings are in
  `vars` (`roux:`) and in the stages' `meta.roux`.
- `params.yaml`: the stages' params (scalars), keyed by stage name (DVC's convention).
- `phase_<illustration>/run.ipynb`: runs the phase's steps with roux `run_tasks`. The steps are in Python
  (`runner='py'`: `run(**params)`), bash (`bash step.sh <params yaml>`) or a notebook (papermill).
- `data/<illustration>/`: the inputs (tiny CSV files).
- `outputs/<illustration>/`: each step's chart (`.png`) and stats (`.stats.yaml`), written by the runs; declared as
  DVC metrics and plots.

## Run (from this folder, in an environment with roux's `workflow` extra and the `python3` kernel)

```bash
dvc repro              # runs the changed stages only; a second run does nothing
dvc metrics show       # the steps' stats
dvc dag                # the phases
roux run-workflow repro                # the same through roux (= dvc repro, then roux's review files)
roux run-workflow exp show             # any dvc command, after `roux run-workflow`
```

Edit a phase's params in `params.yaml` (e.g. `phase_ill2.bins`) and `dvc repro` reruns only that phase.

## Run variants

- Matrix stage, for variants kept side by side: `phase_ill2_variants` runs `phase_ill2` with `bins` 3 and 8, each
  into its own folder (`outputs/ill2_bins_3/`, `outputs/ill2_bins_8/`). Use it when the variants are part of the
  results (e.g. a sensitivity panel).
- Experiments, for trying params without changing the workflow (needs a git repository with a commit):
  ```bash
  dvc exp run -n bins4 -S phase_ill2.bins=4          # one experiment
  dvc exp run --queue -n bins6 -S phase_ill2.bins=6  # queued ...
  dvc queue start -j 2                               # ... and run in parallel
  dvc exp show                                       # params and metrics of all experiments
  dvc exp diff bins4 bins6                           # what changed between two
  dvc plots diff bins4 bins6                         # their charts, side by side (an offline html page)
  dvc exp apply bins6                                # keep one: its params and outputs into the workspace
  ```
  Use them to explore; keep a chosen one with `dvc exp apply` (or `dvc exp branch`) and commit.
- `bash scripts/test_dvc_experiments.sh` (from roux's root) runs these steps on a copy of this example and checks them.
