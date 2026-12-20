"""The workflow in DVC's format (`dvc.yaml`; roux/workflow/dvc.py), on the example `examples/inputs/synthesis`."""

import shutil
from pathlib import Path

import pytest

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/inputs/synthesis"


def copy_example(dest: Path) -> Path:
    """The example, without what its runs make (and the sandbox's placeholders)."""
    shutil.copytree(
        EXAMPLE,
        dest,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(
            ".claude", "outputs", "dvc.lock", ".dvc/tmp", ".dvc/cache"
        ),
    )
    return dest


def test_read_dvc():
    from roux.workflow.dvc import read_dvc

    cfg = read_dvc(EXAMPLE / "dvc.yaml")
    assert cfg["kernel"] == "python3" and cfg["logs_dir"] == "outputs/logs"
    assert [p["id"] for p in cfg["phases"]] == ["phase_ill1", "phase_ill2"]
    p1, p2 = cfg["phases"]
    assert p1["params"] == {"scale": 1.0, "threshold": 20} and p2["params"] == {
        "bins": 5
    }
    assert (
        p1["run"] == "run.ipynb" and p1["stage"] == "phase_ill1" and not p1["commented"]
    )


def test_read_dvc_meta(tmp_path):
    """meta.roux: the phase's keys (another notebook, figs); a foreach stage: an error."""
    from roux.workflow.dvc import read_dvc

    (tmp_path / "dvc.yaml").write_text(
        "vars:\n- roux: {kernel: k}\n"
        "stages:\n  s1:\n    cmd: x\n    meta:\n      roux: {dir: nbs, run: other.ipynb, figs: [1A]}\n"
    )
    (p,) = read_dvc(tmp_path / "dvc.yaml")["phases"]
    assert p["id"] == "nbs/other" and p["figs"] == ["1A"] and p["stage"] == "s1"
    (tmp_path / "dvc.yaml").write_text(
        "stages:\n  s1:\n    foreach: [a]\n    do: {cmd: x}\n"
    )
    with pytest.raises(AssertionError, match="foreach/matrix"):
        read_dvc(tmp_path / "dvc.yaml")


def test_get_workflow_path(tmp_path, monkeypatch):
    from roux.workflow import phases

    monkeypatch.setattr(phases, "ROOT", tmp_path)
    (tmp_path / "workflow.yaml").write_text("phases:\n- dir: nbs_00\n")
    assert phases.get_workflow_path().name == "workflow.yaml"
    ## a dvc.yaml that is not roux's (e.g. a data pipeline): workflow.yaml stays the workflow
    (tmp_path / "dvc.yaml").write_text("stages:\n  data:\n    cmd: x\n")
    assert phases.get_workflow_path().name == "workflow.yaml"
    ## a roux dvc.yaml and a workflow.yaml: one workflow file only
    (tmp_path / "dvc.yaml").write_text(
        "vars:\n- roux: {}\nstages:\n  data:\n    cmd: x\n"
    )
    with pytest.raises(SystemExit, match="keep one workflow file"):
        phases.get_workflow_path()
    (tmp_path / "workflow.yaml").unlink()
    assert phases.get_workflow_path().name == "dvc.yaml"
    assert phases.get_workflow_path("other.yaml").name == "other.yaml"


def test_check_example(tmp_path, monkeypatch, capsys):
    """The static check of roux run-workflow on the example (dvc.yaml), as on a workflow.yaml repository."""
    from roux.workflow.phases import run_workflow

    copy_example(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ROUX_TAG", raising=False)
    run_workflow([])
    out = capsys.readouterr().out
    assert (
        "- phase_ill1" in out
        and "step_summary.sh" in out
        and "phase_ill2/step_hist.ipynb" in out
    )
    assert "Check passed. Add --go" in out


def test_dvc_terms(tmp_path):
    """DVC's terms: the order and the needed stages from `deps` on other stages' `outs`, `frozen` for skip; roux's
    `needs`/`skip` still work, with a DeprecationWarning (also in workflow.yaml)."""
    from roux.workflow.dvc import read_dvc
    from roux.workflow.phases import read_workflow

    (tmp_path / "dvc.yaml").write_text(
        "stages:\n"
        "  b:\n    cmd: x\n    deps: [b, out/a/table.csv]\n    outs: [out/b]\n"
        "  a:\n    cmd: x\n    deps: [a]\n    outs: [{out/a: {cache: true}}]\n"
        "  c:\n    cmd: x\n    frozen: true\n    meta:\n      roux: {figs: [1A]}\n"
    )
    phases = read_dvc(tmp_path / "dvc.yaml")["phases"]
    ## a first: b uses its outs
    assert [p["id"] for p in phases] == ["a", "b", "c"]
    assert phases[1]["needs"] == ["a"] and phases[0]["needs"] == []
    assert phases[2]["skip"] and not phases[0].get("skip")
    ## roux's keys in meta.roux: deprecated
    (tmp_path / "dvc.yaml").write_text(
        "stages:\n  a:\n    cmd: x\n  b:\n    cmd: x\n    meta:\n      roux: {needs: [a], skip: true}\n"
    )
    with pytest.warns(DeprecationWarning, match="'needs' of phase 'b' is deprecated"):
        phases = read_dvc(tmp_path / "dvc.yaml")["phases"]
    assert phases[1]["needs"] == ["a"] and phases[1]["skip"]
    ## and in workflow.yaml
    (tmp_path / "workflow.yaml").write_text(
        "phases:\n- dir: a\n- dir: b\n  needs: [a]\n"
    )
    with pytest.warns(DeprecationWarning, match="use DVC's `deps`"):
        read_workflow(tmp_path / "workflow.yaml")
    ## a cycle: an error
    (tmp_path / "dvc.yaml").write_text(
        "stages:\n  a:\n    cmd: x\n    deps: [out/b]\n    outs: [out/a]\n"
        "  b:\n    cmd: x\n    deps: [out/a]\n    outs: [out/b]\n"
    )
    with pytest.raises(AssertionError, match="cycle"):
        read_dvc(tmp_path / "dvc.yaml")


def test_select_stage_names(tmp_path):
    """--only/--from/--to take a stage's name, also when its phase's id differs (another notebook)."""
    from argparse import Namespace

    from roux.workflow.dvc import read_dvc
    from roux.workflow.phases import select

    (tmp_path / "dvc.yaml").write_text(
        "stages:\n  s1:\n    cmd: x\n"
        "  s2:\n    cmd: x\n    meta:\n      roux: {dir: nbs, run: other.ipynb}\n"
    )
    phases = read_dvc(tmp_path / "dvc.yaml")["phases"]
    args = Namespace(only=["s2"], skip=None, start=None, stop=None, panels=None)
    assert [p["id"] for p in select(phases, args)] == ["nbs/other"]
    args = Namespace(only=None, skip=None, start="s2", stop=None, panels=None)
    assert [p["id"] for p in select(phases, args)] == ["nbs/other"]


WORKFLOW_YAML = """kernel: python3
logs_dir: outputs/logs
plots_path: outputs/plots.yaml
plots_roots: [outputs]
phases:
- dir: phase_ill1
  params: {scale: 1.0, threshold: 20}
- dir: phase_ill2
  params: {bins: 5}
# - dir: phase_ill3
"""


def to_workflow_yaml(path: Path) -> Path:
    """A copy of the example in the format of roux's own engine (workflow.yaml)."""
    copy_example(path)
    (path / "dvc.yaml").unlink()
    shutil.rmtree(path / ".dvc")
    (path / ".dvcignore").unlink()
    (path / "workflow.yaml").write_text(WORKFLOW_YAML)
    return path


def test_to_dvc_example(tmp_path, capsys):
    """The converter gives the example's dvc.yaml (the format reference) from its workflow.yaml."""
    from roux.workflow.dvc import read_yaml, to_dvc

    to_workflow_yaml(tmp_path)
    out = to_dvc(
        tmp_path / "workflow.yaml",
        deps=["{dir}", "data/{name}"],
        outs=["outputs/{name}"],
    )
    assert (
        "dropped (commented out in workflow.yaml): phase_ill3"
        in capsys.readouterr().out
    )
    assert not (tmp_path / "workflow.yaml").exists()
    assert (tmp_path / ".dvcignore").exists() and "no_scm = True" in (
        tmp_path / ".dvc/config"
    ).read_text()
    d, ref = read_yaml(out), read_yaml(EXAMPLE / "dvc.yaml")
    assert d["vars"] == ref["vars"] and d["stages"] == ref["stages"]
    ## no outputs yet: the outs folders as metrics
    assert d["metrics"] == ["outputs/ill1", "outputs/ill2"]


def test_to_dvc_keys(tmp_path):
    """needs -> deps on the needed stage's outs, skip -> frozen, another notebook (meta.roux), ${tag} -> latest,
    non-scalar params: an error."""
    from roux.workflow.dvc import read_dvc, to_dvc

    (tmp_path / "workflow.yaml").write_text(
        "plots_path: processed/${tag}/plots.yaml\n"
        "phases:\n- dir: nbs_01\n  figs: [1A]\n"
        "- dir: nbs_02\n  run: other.ipynb\n  needs: [nbs_01]\n  skip: true\n"
    )
    with pytest.warns(DeprecationWarning):
        text = to_dvc(
            tmp_path / "workflow.yaml", outs=["processed/${tag}/{name}"], dry=True
        )
    assert "processed/latest/plots.yaml" in text and "${tag}" not in text
    import yaml

    d = yaml.safe_load(text)
    s1, s2 = d["stages"]["nbs_01"], d["stages"]["nbs_02-other"]
    assert s1["cmd"] == "roux run-stage nbs_01" and s1["meta"] == {
        "roux": {"figs": ["1A"]}
    }
    assert s2["deps"] == ["nbs_02", "processed/latest/01"] and s2["frozen"]
    assert s2["meta"]["roux"] == {"run": "other.ipynb", "dir": "nbs_02"}
    ## read back: the same phases
    (tmp_path / "dvc.yaml").write_text(text)
    phases = read_dvc(tmp_path / "dvc.yaml")["phases"]
    assert [p["id"] for p in phases] == ["nbs_01", "nbs_02/other"]
    assert phases[1]["needs"] == ["nbs_01"] and phases[1]["skip"]
    (tmp_path / "workflow.yaml").write_text(
        "phases:\n- dir: a\n  params: {xs: [1, 2]}\n"
    )
    with pytest.raises(AssertionError, match="params must be scalars"):
        to_dvc(tmp_path / "workflow.yaml", dry=True)
