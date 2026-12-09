"""`roux run-workflow` (roux/workflow/phases.py): the static check of the phases on a toy repository."""

import json

import pytest
import yaml


def _nb(path, *sources, tags=None):
    """A notebook of code cells (`tags`: those of the first cell)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    cells = [
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {"tags": tags} if tags and i == 0 else {},
            "outputs": [],
            "source": s,
        }
        for i, s in enumerate(sources)
    ]
    path.write_text(
        json.dumps({"cells": cells, "metadata": {}, "nbformat": 4, "nbformat_minor": 5})
    )


def test_run_workflow_check(tmp_path, monkeypatch, capsys):
    from roux.workflow.phases import run_workflow

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ROUX_TAG", raising=False)
    (tmp_path / "workflow.yaml").write_text(
        "phases:\n- dir: nbs_01\n  needs: [nbs_00]\n- dir: nbs_00\n# - dir: nbs_02\n"
    )
    (tmp_path / "to_pub.cfg").write_text(yaml.safe_dump({"figs": {}}))
    _nb(tmp_path / "nbs_00/run.ipynb", "x = 1")
    _nb(
        tmp_path / "nbs_01/run.ipynb",
        "source_path = '.'",
        "run_tasks(f'{source_path}/010_step.ipynb', input_paths=[])\nrun_tasks('../../ext/x.ipynb')",
    )
    _nb(tmp_path / "nbs_01/010_step.ipynb", "## params\na = 1", tags=["parameters"])
    ## an error: a phase needs a later one; the step's run_tasks target and the external one listed
    with pytest.raises(SystemExit, match="Aborted: 1 error"):
        run_workflow([])
    out = capsys.readouterr().out
    assert "- nbs_02  [commented out: not ready]" in out
    assert "  nbs_01/010_step.ipynb" in out
    assert "../../ext/x.ipynb  [external, not checked]" in out
    assert "nbs_01: needs 'nbs_00', which comes later in workflow.yaml" in out
    ## fixed: the check passes; a missing step: an error
    (tmp_path / "workflow.yaml").write_text(
        "phases:\n- dir: nbs_00\n- dir: nbs_01\n  needs: [nbs_00]\n"
    )
    run_workflow([])
    assert "Check passed. Add --go" in capsys.readouterr().out
    (tmp_path / "nbs_01/010_step.ipynb").unlink()
    with pytest.raises(SystemExit):
        run_workflow(["--only", "nbs_01"])
    assert "run_tasks target missing: ./010_step.ipynb" in capsys.readouterr().out
