# Minimal synthesis workflow (example)

A tiny workflow in the synthesis layout, used by roux's tests and as the reference of the workflow format (`dvc.yaml`).
It runs in about 20 s with no network.

- `dvc.yaml`: the workflow. Each phase is a stage; the phase's params are the stage's `vars`, as scalars.
- `phase_<illustration>/run.ipynb`: runs the phase's steps with roux `run_tasks`. The steps are in Python
  (`runner='py'`: `run(**params)`), bash (`bash step.sh <params yaml>`) or a notebook (papermill).
- `data/<illustration>/`: the inputs (tiny CSV files).
- `outputs/<illustration>/`: each step's chart (`.png`) and stats (`.stats.yaml`), written by the runs.

## Run (from this folder, in an environment with roux's `workflow` extra and the `python3` kernel)

```bash
dvc repro              # runs the changed stages only; a second run does nothing
dvc metrics show       # the steps' stats
dvc dag                # the phases
```

Edit a phase's params in `dvc.yaml` (e.g. `bins`) and `dvc repro` reruns only that phase.
