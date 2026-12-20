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
