"""
The workflow in DVC's format (`dvc.yaml`), read by `roux run-workflow` like `workflow.yaml`.

DVC is meant to become roux's primary engine, so the workflow file follows DVC's format and terms. DVC reads pipelines
only from files named `dvc.yaml` and rejects unknown top-level keys, so roux's own settings go where DVC allows free
content:

- the global settings (`kernel`, `logs_dir`, `plots_path`, ...; the keys of `workflow.yaml` besides `phases`): the
  `roux` entry of the top-level `vars`;
- a phase is a stage, named after its folder; the keys without a DVC equivalent (`run`, `figs`, `parallel`, `kernel`,
  `variants`) in the stage's `meta.roux`; its params (scalars) in DVC's params file, `params.yaml`, keyed by stage,
  declared in the stage's `params` and passed by its cmd (`roux run-stage <stage> ${<stage>}`: DVC turns them into
  `--<param> <value>`). `dvc exp run -S <stage>.<param>=<value>` tries a value (an experiment).

Example (`examples/inputs/synthesis/dvc.yaml`):

    vars:
      - roux: {kernel: python3, logs_dir: outputs/logs}
    stages:
      phase_ill1:
        cmd: roux run-stage phase_ill1 ${phase_ill1}
        params: [phase_ill1]          # params.yaml: `phase_ill1: {scale: 1.0}`
        deps: [phase_ill1, data/ill1]
        outs: [outputs/ill1]
        meta:
          roux: {figs: [1A]}

The equivalents of roux's own engine (engine=None, `workflow.yaml`) in DVC (the audit of ROUX-8):

- `phases` (list) -> `stages` (mapping): a phase is a stage; its `dir` is the stage's name (`meta.roux.dir` when they
  differ). Commented-out phases (not ready): not in `dvc.yaml` (DVC has no such state).
- `needs: [phase]` -> `deps` on the needed stage's `outs`: DVC orders the stages by them and reruns the downstream ones;
  roux derives the order and its check from the same `deps`. `needs` still works: DeprecationWarning.
- `skip: true` -> `frozen: true` (DVC neither runs nor checks a frozen stage). `skip` still works: DeprecationWarning.
- `params` (a phase's) -> `params.yaml` keyed by stage (scalars), the stage's `params` dependency and its cmd's
  `${<stage>}`; a changed value reruns only that stage (`dvc params diff`). Params in a stage's `vars` (unpacked by its
  cmd) are read too, but `dvc exp run -S` cannot set them.
- `run` (another notebook than `run.ipynb`), `figs`, `parallel`, `kernel` -> `meta.roux` (roux-only; DVC ignores
  `meta`). `parallel` sizes a phase's tasks to the machine: with plain `dvc repro` the notebook's defaults apply.
- `variants`, `--variants` (step run variants) -> DVC `matrix` stages, for variants kept side by side: a stage per
  combination (`<stage>@<values>`), cmd `roux run-stage <phase> ${<phase>} --variant ${item}` (`run_variant_label`,
  e.g. `_bins_3`: the suffix of its outputs' folders), run by `dvc repro` and both engines, compared with
  `dvc metrics show` and `dvc plots show`; the converter turns `variants` into one when they form a matrix. For trials:
  DVC experiments (`dvc exp run -S <stage>.<param>=<value>`, `--queue` and `dvc queue start`, `dvc exp show`). roux's own variants:
  engine=None only, DeprecationWarning.
- versions: `processed/${tag}/...` folders -> fixed `{dir}/latest` folders (`outputs/latest`, ...); a version is a git
  tag and the committed `dvc.lock`, restored with `dvc checkout`, compared with `dvc metrics diff`. The review copies
  (`results/<tag>/`, roux `to_review`) stay versioned folders, outside DVC.
- `plots_path` (plots.yaml: which phase made which plot) -> stays roux's (figure panels); the charts are also DVC
  `plots` (top level: `dvc plots show`, an html page of the images; `dvc plots diff` across revisions).
- the steps' stats (`*.stats.yaml`) -> DVC `metrics` (top level: `dvc metrics show/diff`).
- `logs_dir` (executed notebooks), `runs_log_path` (git state per run) -> roux-only, not declared to DVC (shared by the
  stages); DVC's own record of a run: `dvc.lock`.
- `run-workflow` commands mirror DVC's (`roux run-workflow repro|status|dag|exp|queue|metrics|plots|params ...` =
  `dvc ...`; roux's own: `run`, `review`, `figs`, `stats`, ...; phases.DVC_COMMANDS, ROUX_COMMANDS). The older
  options (deprecated) map to DVC: `--go` -> `dvc repro`; `--only X` -> `dvc repro --single-item X`; `--from X` -> `dvc repro
  --downstream X`; the check (no `--go`) -> roux's static check, plus `dvc status` and `dvc dag`; `--skip` -> `frozen`;
  `--test-phase` -> `dvc exp run -S` with the test params; `--backup` -> DVC's cache (`dvc gc` to prune).
  roux-only: `--panels`, `--results`, `--figs`, `--stats`, `--index`, `--check-params`, `--check-panels`.
- `ROUX_SKIP_TASKS`/`ROUX_ONLY_TASKS` (steps inside a phase) -> roux-only (DVC sees stages, not steps).
"""

import json
import warnings
from pathlib import Path

import yaml

DVC_FILE = "dvc.yaml"
## DVC loads it into the vars of every dvc.yaml, if it exists
DVC_PARAMS_FILE = "params.yaml"
## roux's keys of a phase replaced by DVC's (the old key: the DVC key)
DEPRECATED_KEYS = {
    "needs": "`deps` on the needed stage's `outs`",
    "skip": "`frozen: true`",
    "variants": "`matrix` stages (variants kept side by side) or experiments (`dvc exp run -S`, trials)",
}


def warn_deprecated(phase: dict, where: str) -> None:
    """A DeprecationWarning for each of roux's keys of a phase that DVC's terms replace (`DEPRECATED_KEYS`)."""
    for k, dvc_key in DEPRECATED_KEYS.items():
        if k in phase:
            warnings.warn(
                f"{where}: '{k}' of phase '{phase.get('dir')}' is deprecated: use DVC's {dvc_key} "
                "(roux.workflow.dvc).",
                DeprecationWarning,
                stacklevel=3,
            )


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


def get_paths(entries: list) -> list:
    """The paths of `deps`/`outs` entries (a path, or `{path: {options}}`), without a trailing `/`."""
    return [
        (e if isinstance(e, str) else next(iter(e))).rstrip("/") for e in entries or []
    ]


def is_within(path: str, other: str) -> bool:
    """`path` is `other` or inside it, or contains it (both relative to the repository root)."""
    a, b = Path(path).parts, Path(other).parts
    n = min(len(a), len(b))
    return a[:n] == b[:n]


def order_stages(phases: list) -> list:
    """The phases in the order of their `needs` (from DVC's `deps`), keeping the file's order otherwise (stable);
    a cycle: an error."""
    ids = [p["id"] for p in phases]
    done, out = set(), []
    pending = list(phases)
    while pending:
        ready = [
            p
            for p in pending
            if all(n in done or n not in ids for n in p.get("needs") or [])
        ]
        assert ready, f"a cycle in the deps of the stages: {[p['id'] for p in pending]}"
        p = ready[0]
        out.append(p)
        done.add(p["id"])
        pending.remove(p)
    return out


def expand_stages(stages: dict) -> dict:
    """
    The stages, with DVC's `matrix` stages expanded as DVC does: `<name>@<key>` per combination of the values
    (`<key>`: the values joined by `-`), each with `item` (its values; `${item.<k>}` filled in its `deps`/`outs`) and
    `group` (the matrix stage's name). `foreach` stages: an error (not supported by roux).
    """
    from itertools import product

    out = {}
    for name, stage in stages.items():
        assert isinstance(stage, dict) and "foreach" not in stage, (
            f"stage '{name}': foreach stages are not supported by roux (use matrix)"
        )
        if "matrix" not in stage:
            assert "cmd" in stage, f"stage '{name}': a phase needs a `cmd`"
            out[name] = {**stage, "item": None, "group": None}
            continue
        matrix = stage["matrix"]
        for values in product(*matrix.values()):
            item = dict(zip(matrix, values))
            key = "-".join(
                str(v).lower() if isinstance(v, bool) else str(v) for v in values
            )

            def sub(x, item=item):
                for k, v in item.items():
                    x = x.replace("${item." + k + "}", str(v))
                return x

            out[f"{name}@{key}"] = {
                **{k: v for k, v in stage.items() if k != "matrix"},
                "deps": [sub(x) for x in get_paths(stage.get("deps"))],
                "outs": [sub(x) for x in get_paths(stage.get("outs"))],
                "item": item,
                "group": name,
            }
    return out


def get_cmd_params(cmd: str, context: dict) -> dict:
    """A stage's params: the dicts that its `cmd` unpacks whole (`${key}`, DVC's dict unpacking into `--<param>
    <value>`), merged in order, from DVC's context (`params.yaml`, `vars`, the stage's own `vars`). The convention:
    `params.yaml` keyed by stage, `cmd: roux run-stage <stage> ${<stage>}`."""
    import re

    out = {}
    for key in re.findall(r"\$\{\s*([\w-]+)\s*\}", cmd):
        if isinstance(context.get(key), dict) and key != "roux":
            out.update(context[key])
    return out


def read_dvc(path: Path) -> dict:
    """
    The workflow of a `dvc.yaml`, in the form of `read_workflow` (the global settings, `phases`).

    Each phase also gets `stage` (its stage's name, for `dvc repro`), `needs` (the stages whose `outs` its `deps`
    use) and `skip` (`frozen`); the phases are in the order of their deps. A `matrix` stage (run variants kept side
    by side): a phase per combination (`expand_stages`), of the phase of `meta.roux.dir` (its notebook), with the
    matrix stage's own params and the combination's values as params and `run_variant_label` (e.g. `_bins_3`: the notebook
    writes the outputs of the steps that vary into folders suffixed with it); id: `<dir><label>`, `group`: the matrix
    stage's name.
    """
    from roux.workflow.phases import get_phase_id, get_variant_label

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
    stages = expand_stages(d.get("stages") or {})
    outs = {name: get_paths(s.get("outs")) for name, s in stages.items()}
    own_params = {
        name: get_cmd_params(s["cmd"], {**context, **read_vars(s.get("vars"), base)})
        for name, s in stages.items()
    }
    phases = []
    for name, stage in stages.items():
        p = dict((stage.get("meta") or {}).get("roux") or {})
        p.setdefault("dir", stage["group"] or name)
        warn_deprecated(p, f"{path.name} (meta.roux)")
        params = own_params[name]
        if stage["item"] is not None:
            ## a variant: the matrix stage's own params (all visible to DVC in its cmd), then the combination's
            label = get_variant_label(stage["item"])
            params = {**params, **stage["item"], "run_variant_label": label}
            p["variant"], p["group"] = label, stage["group"]
        if params:
            p["params"] = {**params, **(p.get("params") or {})}
        p.setdefault("run", "run.ipynb")
        ## DVC's terms -> roux's internal keys
        needs = [
            other
            for other, paths in outs.items()
            if other != name
            and any(
                is_within(dep, o) for dep in get_paths(stage.get("deps")) for o in paths
            )
        ]
        p["needs"] = list(dict.fromkeys((p.get("needs") or []) + needs))
        if stage.get("frozen"):
            p["skip"] = True
        p["stage"] = name
        p["commented"] = False
        p["id"] = get_phase_id(p) + p.get("variant", "")
        phases.append(p)
    ids = [p["id"] for p in phases]
    dups = {i for i in ids if ids.count(i) > 1}
    assert not dups, f"{path}: duplicate phases: {sorted(dups)}"
    ## `needs` hold stage names: as phase ids
    to_id = {p["stage"]: p["id"] for p in phases}
    for p in phases:
        p["needs"] = [to_id.get(n, n) for n in p["needs"]]
    cfg["phases"] = order_stages(phases)
    return cfg


## the converter: workflow.yaml (engine=None) -> dvc.yaml
## the keys of a phase of workflow.yaml that go to meta.roux as they are (no DVC equivalent)
META_KEYS = ("run", "figs", "parallel", "kernel", "variants")
## the version in roux's paths (`with_tag`): fixed `latest` folders in dvc.yaml (versions: git tags + dvc.lock)
TAG = "${tag}"
DVCIGNORE = """## not inputs of the stages: caches and logs that the runs leave in the phase folders (no false "changed")
__pycache__/
*.pyc
.ipynb_checkpoints/
*_logs/
"""


def to_latest(value):
    """roux's `${tag}` (the version in paths) -> `latest`, in a value or the values of a list/dict."""
    if isinstance(value, str):
        return value.replace(TAG, "latest")
    if isinstance(value, list):
        return [to_latest(v) for v in value]
    if isinstance(value, dict):
        return {k: to_latest(v) for k, v in value.items()}
    return value


def get_stage_name(phase: dict) -> str:
    """The stage of a phase: its folder (`/` -> `-`), with the notebook's stem when it is not `run.ipynb`."""
    name = phase["dir"].strip("/").replace("/", "-")
    run = phase.get("run", "run.ipynb")
    return name if run == "run.ipynb" else f"{name}-{Path(run).stem}"


def fill(templates: list, phase: dict) -> list:
    """Path templates of a phase: `{dir}` (its folder) and `{name}` (the folder without a `phase_`/`nbs_` prefix)."""
    name = Path(phase["dir"]).name
    for prefix in ("phase_", "nbs_"):
        name = name.removeprefix(prefix)
    return [
        (to_latest(t).format(dir=phase["dir"].rstrip("/"), name=name))
        for t in templates or []
    ]


def to_matrix(variants: list) -> dict | None:
    """roux's `variants` of a phase (a list of params) as a DVC `matrix` (`{param: [values]}`), when their
    combinations are exactly the matrix's (e.g. one param); else None (kept in `meta.roux`, roux's own variants)."""
    from itertools import product

    if not variants or not all(isinstance(v, dict) for v in variants):
        return None
    keys = list(variants[0])
    if any(list(v) != keys for v in variants):
        return None
    matrix = {k: list(dict.fromkeys(v[k] for v in variants)) for k in keys}
    combos = {tuple(c) for c in product(*matrix.values())}
    return matrix if combos == {tuple(v[k] for k in keys) for v in variants} else None


def to_dvc_dict(
    cfg: dict, deps: list = None, outs: list = None, root: Path = None
) -> dict:
    """
    The content of `dvc.yaml` from a workflow of `read_workflow` (`workflow.yaml`).

    Parameters:
        cfg (dict): the workflow.
        deps (list): path templates of each stage's `deps` (default `["{dir}"]`), besides the phase's own `deps`.
        outs (list): path templates of each stage's `outs` (default none), besides the phase's own `outs`.
        root (Path): the repository root, to list the stats files (`*.stats.yaml`) in the outs as `metrics`.

    Returns:
        dict: `vars` (`roux`: the global settings), `stages`, `metrics` (the stats in the stages' outs, for `dvc
        metrics show`), `plots` (their charts), and `params.yaml` (the stages' params keyed by stage: the content of
        DVC's params file, not of dvc.yaml).
    """
    phases = [p for p in cfg["phases"] if not p.get("commented")]
    stages, names, params_file = {}, {}, {}
    for p in phases:
        name = get_stage_name(p)
        names[p["id"]] = name
        params = p.get("params") or {}
        nonscalar = {k: v for k, v in params.items() if isinstance(v, (list, dict))}
        assert not nonscalar, (
            f"phase '{p['id']}': params must be scalars (DVC passes them in the stage's cmd); "
            f"move these to an input file: {sorted(nonscalar)}"
        )
        stage = {}
        if params:
            params_file[name] = to_latest(params)
        stage["cmd"] = f"roux run-stage {name}" + (f" ${{{name}}}" if params else "")
        if params:
            stage["params"] = [name]
        stage["deps"] = list(
            dict.fromkeys(fill(deps or ["{dir}"], p) + to_latest(p.get("deps") or []))
        )
        stage_outs = list(dict.fromkeys(fill(outs, p) + to_latest(p.get("outs") or [])))
        if stage_outs:
            stage["outs"] = stage_outs
        if p.get("skip"):
            stage["frozen"] = True
        meta = {
            k: p[k]
            for k in META_KEYS
            if k in p and not (k == "run" and p[k] == "run.ipynb")
        }
        if name != p["dir"]:
            meta["dir"] = p["dir"]
        matrix = to_matrix(p.get("variants"))
        if matrix:
            meta.pop("variants")
        if meta:
            stage["meta"] = {"roux": to_latest(meta)}
        stages[name] = stage
        if matrix:
            ## roux's variants -> a matrix stage: a stage per combination, its outs suffixed with the run variant label
            label = "".join(f"_{k}_${{item.{k}}}" for k in matrix)
            ## the phase's params copied: the variants' cmd carries all of them (DVC reruns them on a change)
            stages[f"{name}_variants"] = {
                "matrix": matrix,
                "cmd": f"roux run-stage {name}"
                + (f" ${{{name}}}" if params else "")
                + " --variant ${item}",
                **({"params": [name]} if params else {}),
                "deps": stage["deps"],
                **({"outs": [o + label for o in stage_outs]} if stage_outs else {}),
                "meta": {
                    "roux": {
                        "dir": p["dir"],
                        **(
                            {"run": p["run"]}
                            if p.get("run", "run.ipynb") != "run.ipynb"
                            else {}
                        ),
                    }
                },
            }
    ## needs -> deps on the needed stages' outs
    for p in phases:
        for n in p.get("needs") or []:
            needed = stages.get(names.get(n, n), {})
            assert needed.get("outs"), (
                f"phase '{p['id']}' needs '{n}', which has no outs: give the phases their outs (--outs, or `outs` of a phase)"
            )
            s = stages[names[p["id"]]]
            s["deps"] = list(dict.fromkeys(s["deps"] + needed["outs"]))
    globals_ = {k: to_latest(v) for k, v in cfg.items() if k != "phases"}
    d = {"vars": [{"roux": globals_}], "stages": stages}
    if params_file:
        d[DVC_PARAMS_FILE] = (
            params_file  ## not dvc.yaml's: written to params.yaml by `to_dvc`
        )
    ## the stats files in the outs (those that exist; else the outs folders: DVC then reads every yaml/json in them)
    metrics = []
    all_outs = [o for s in expand_stages(stages).values() for o in s.get("outs") or []]
    for o in all_outs:
        found = (
            sorted(
                f.relative_to(root).as_posix()
                for f in (root / o).glob("**/*.stats.yaml")
            )
            if root is not None
            else []
        )
        metrics += found or [o]
    if metrics:
        d["metrics"] = metrics
    ## the charts (pngs) that exist in the outs, as DVC plots (`dvc plots show/diff`)
    plots = sorted(
        f.relative_to(root).as_posix()
        for o in all_outs
        for f in ((root / o).glob("**/*.png") if root is not None else [])
        if not any(part.endswith("_logs") for part in f.parts)
    )
    if plots:
        d["plots"] = plots
    return d


def to_dvc(
    workflow_path: Path,
    deps: list = None,
    outs: list = None,
    dry: bool = False,
    remove: bool | None = None,
) -> Path | str:
    """
    Convert `workflow.yaml` (engine=None) into `dvc.yaml` and `params.yaml` (the phases' params, keyed by stage;
    merged into an existing one) next to it (`roux run-workflow to-dvc`), then remove
    `workflow.yaml` (one workflow file per repository; it stays in git's history). Also writes `.dvcignore` and, if
    `.dvc/` is missing, its static config (analytics off; `no_scm` outside a git repository), so that no `dvc init`
    is needed. Commented-out phases are dropped (listed).

    Parameters:
        workflow_path (Path): the `workflow.yaml`.
        deps, outs (list): path templates of the stages (`to_dvc_dict`).
        dry (bool): only return the content of `dvc.yaml` (and of `params.yaml`); nothing written.
        remove (bool): remove `workflow.yaml` afterwards; None: ask (y/N; a file of the repository is removed only
            with approval). Kept: `roux run-workflow` stops until one of the two files is removed.

    Returns:
        the path of `dvc.yaml` (the content with `dry`).
    """
    import subprocess

    from roux.workflow.phases import read_workflow

    workflow_path = Path(workflow_path)
    root = workflow_path.parent
    cfg = read_workflow(workflow_path)
    dropped = [p["id"] for p in cfg["phases"] if p.get("commented")]
    d = to_dvc_dict(cfg, deps=deps, outs=outs, root=root)
    params = d.pop(DVC_PARAMS_FILE, {})
    text = (
        "## The workflow, in DVC's format: `dvc repro` runs it, and so does `roux run-workflow` (either engine).\n"
        "## Converted from workflow.yaml by `roux run-workflow to-dvc` (roux.workflow.dvc).\n"
        + yaml.safe_dump(json.loads(json.dumps(d)), sort_keys=False)  ## no yaml anchors for shared lists
    )
    params_path = root / DVC_PARAMS_FILE
    if params_path.exists():
        existing = read_yaml(params_path)
        clash = sorted(set(existing) & set(params))
        assert not clash, f"{params_path}: keys of the stages there already: {clash}"
        params = {**existing, **params}
    params_text = (
        "## The params of the stages (DVC's params file), keyed by stage: try values with `dvc exp run -S "
        "<stage>.<param>=<value>`.\n" + yaml.safe_dump(params, sort_keys=False)
        if params
        else None
    )
    if dry:
        return text + (f"\n## {DVC_PARAMS_FILE}\n{params_text}" if params_text else "")
    out = root / DVC_FILE
    assert not out.exists(), f"{out} exists already"
    out.write_text(text)
    if params_text:
        params_path.write_text(params_text)
    if not (root / ".dvcignore").exists():
        (root / ".dvcignore").write_text(DVCIGNORE)
    if not (root / ".dvc").exists():
        in_git = (
            subprocess.run(
                ["git", "-C", str(root), "rev-parse"], capture_output=True
            ).returncode
            == 0
        )
        (root / ".dvc").mkdir()
        (root / ".dvc/config").write_text(
            "[core]\n"
            + ("" if in_git else "    no_scm = True\n")
            + "    analytics = false\n"
        )
        (root / ".dvc/.gitignore").write_text("/config.local\n/tmp\n/cache\n")
    if remove is None:
        remove = (
            input(
                f"remove {workflow_path.name} (now dvc.yaml; it stays in git's history)? [y/N] "
            )
            .strip()
            .lower()
            == "y"
        )
    if remove:
        workflow_path.unlink()
    else:
        print(
            f"kept: {workflow_path.name}; remove it before running the workflow (one workflow file per repository)"
        )
    if dropped:
        print(f"dropped (commented out in workflow.yaml): {', '.join(dropped)}")
    return out
