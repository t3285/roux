"""
The workflow in DVC's format (`dvc.yaml`), read by `roux run-workflow` like `workflow.yaml`.

DVC reads pipelines only from files named `dvc.yaml` and rejects unknown top-level keys, so roux's settings go where
DVC allows free content:

- the global settings (`kernel`, `logs_dir`, `plots_path`, ...; the keys of `workflow.yaml` besides `phases`): the
  `roux` entry of the top-level `vars`;
- a phase: a stage (its name: the phase's `dir`, unless `meta.roux.dir` says otherwise), with the phase's keys of
  `workflow.yaml` (`run`, `needs`, `figs`, `skip`, `parallel`, `kernel`, `variants`) in the stage's `meta.roux`, and
  its params (scalars) in the `params` entry of the stage's `vars` (DVC puts them into the stage's `cmd`).

Example (`examples/inputs/synthesis/dvc.yaml`):

    vars:
      - roux: {kernel: python3, logs_dir: outputs/logs}
    stages:
      phase_ill1:
        vars:
          - params: {scale: 1.0}
        cmd: papermill --cwd phase_ill1 -k ${roux.kernel} -p scale ${params.scale} phase_ill1/run.ipynb ...
        deps: [phase_ill1]
        outs: [outputs/ill1]
        meta:
          roux: {figs: [1A]}
"""

from pathlib import Path

import yaml

DVC_FILE = "dvc.yaml"
## DVC loads it into the vars of every dvc.yaml, if it exists
DVC_PARAMS_FILE = "params.yaml"


def read_yaml(path: Path) -> dict:
    return yaml.safe_load(Path(path).read_text()) or {}


def is_roux_dvc(d: dict) -> bool:
    """A `dvc.yaml` (its content) that is a roux workflow: a `roux` entry in its `vars`, or a stage with
    `meta.roux`. Other `dvc.yaml`s (e.g. a data pipeline next to a `workflow.yaml`) are not roux's."""
    if any(isinstance(e, dict) and "roux" in e for e in d.get("vars") or []):
        return True
    return any(
        isinstance(s, dict) and "roux" in (s.get("meta") or {})
        for s in (d.get("stages") or {}).values()
    )


def read_vars(entries: list, base: Path) -> dict:
    """The `vars` entries merged, in order: dicts, and files (`path`, or `path:key1,key2`) relative to `base`."""
    merged = {}
    for e in entries or []:
        if isinstance(e, str):
            path, _, keys = e.partition(":")
            d = read_yaml(base / path)
            if keys:
                d = {k: d[k] for k in keys.split(",")}
        else:
            d = e
        merged.update(d)
    return merged


def read_dvc(path: Path) -> dict:
    """
    The workflow of a `dvc.yaml`, in the form of `read_workflow` (the global settings, `phases`).

    Each phase also gets `stage` (its stage's name, for `dvc repro`). DVC's `foreach`/`matrix` stages are not phases
    of roux: an error.
    """
    from roux.workflow.phases import get_phase_id

    path = Path(path)
    d = read_yaml(path)
    base = path.parent
    params_file = base / DVC_PARAMS_FILE
    context = {
        **(read_yaml(params_file) if params_file.exists() else {}),
        **read_vars(d.get("vars"), base),
    }
    cfg = dict(context.get("roux") or {})
    assert "phases" not in cfg, (
        f"{path}: the phases are the stages, not `phases` in vars.roux"
    )
    phases = []
    for name, stage in (d.get("stages") or {}).items():
        assert isinstance(stage, dict) and "cmd" in stage, (
            f"{path}: stage '{name}': a phase needs a `cmd` (foreach/matrix stages are not supported by roux)"
        )
        p = dict((stage.get("meta") or {}).get("roux") or {})
        params = (read_vars(stage.get("vars"), base).get("params")) or {}
        if params:
            p["params"] = {**params, **(p.get("params") or {})}
        p.setdefault("dir", name)
        p.setdefault("run", "run.ipynb")
        p["stage"] = name
        p["commented"] = False
        p["id"] = get_phase_id(p)
        phases.append(p)
    ids = [p["id"] for p in phases]
    dups = {i for i in ids if ids.count(i) > 1}
    assert not dups, f"{path}: duplicate phases: {sorted(dups)}"
    cfg["phases"] = phases
    return cfg
