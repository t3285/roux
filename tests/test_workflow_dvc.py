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
    assert [p["id"] for p in cfg["phases"]] == [
        "phase_ill1",
        "phase_ill2",
        "phase_ill2_bins_3",
        "phase_ill2_bins_8",
    ]
    p1, p2, v3, _ = cfg["phases"]
    ## a matrix stage's combination: a run variant of its phase
    assert v3["dir"] == "phase_ill2" and v3["stage"] == "phase_ill2_variants@3"
    assert v3["params"] == {"bins": 3, "run_variant_label": "_bins_3"}
    assert v3["group"] == "phase_ill2_variants"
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
    with pytest.raises(AssertionError, match="foreach stages are not supported"):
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
  variants: [{bins: 3}, {bins: 8}]
# - dir: phase_ill3
"""


def to_workflow_yaml(path: Path) -> Path:
    """A copy of the example in the format of roux's own engine (workflow.yaml)."""
    copy_example(path)
    (path / "dvc.yaml").unlink()
    (path / "params.yaml").unlink()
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
        remove=True,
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
    assert read_yaml(tmp_path / "params.yaml") == read_yaml(EXAMPLE / "params.yaml")
    ## no outputs yet: the outs folders as metrics
    assert d["metrics"] == [
        "outputs/ill1",
        "outputs/ill2",
        "outputs/ill2_bins_3",
        "outputs/ill2_bins_8",
    ]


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


## the three modes on the example: plain `dvc repro`, roux with --engine dvc and roux's own engine (engine=None)
def dvc(*args, cwd):
    """Run the dvc CLI of this environment (analytics off); returns its output."""
    import os
    import subprocess
    import sys

    bin_dir = str(Path(sys.executable).parent)
    env = {
        **os.environ,
        "DVC_NO_ANALYTICS": "1",
        "PATH": bin_dir + os.pathsep + os.environ.get("PATH", ""),
    }
    r = subprocess.run(
        [f"{bin_dir}/dvc", *args], cwd=cwd, env=env, capture_output=True, text=True
    )
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout + r.stderr


def read_stats(root: Path) -> dict:
    return {
        f.relative_to(root).as_posix(): f.read_text()
        for f in sorted((root / "outputs").glob("*/*.stats.yaml"))
    }


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """The example run in each mode (once for the module's tests)."""
    import os
    import sys

    from roux.workflow.phases import run_workflow

    os.environ["PATH"] = (
        str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
    )
    os.environ.pop("ROUX_TAG", None)
    cwd = Path.cwd()
    out = {}
    try:
        out["dvc"] = copy_example(tmp_path_factory.mktemp("dvc"))
        dvc("repro", cwd=out["dvc"])
        for mode, argv in [
            ("engine_dvc", ["run", "--engine", "dvc"]),
            ("engine_none", ["run", "--engine", "None"]),
        ]:
            out[mode] = copy_example(tmp_path_factory.mktemp(mode))
            os.chdir(out[mode])
            run_workflow(argv)
    finally:
        os.chdir(cwd)
    return out


def test_modes_same_outputs(runs):
    """The three modes give the same stats, matrix variants included."""
    stats = {mode: read_stats(root) for mode, root in runs.items()}
    assert "outputs/ill2_bins_3/hist.stats.yaml" in stats["dvc"]
    assert (
        len(stats["dvc"]) == 8
    )  ## 2 + 2 steps, and the 2 steps of each of the 2 variants
    assert stats["dvc"] == stats["engine_dvc"] == stats["engine_none"]


def test_dvc_reruns(runs, monkeypatch, capsys):
    """A second run does nothing; editing one stage's param reruns only that stage; metrics, plots and dag."""
    from roux.workflow.phases import run_workflow

    root = runs["engine_dvc"]
    monkeypatch.chdir(root)
    monkeypatch.delenv("ROUX_TAG", raising=False)
    run_workflow(["--go", "--engine", "dvc"])
    assert dvc("status", cwd=root).strip() == "Data and pipelines are up to date."
    (root / "params.yaml").write_text(
        (root / "params.yaml").read_text().replace("scale: 1.0", "scale: 2.0")
    )
    status = dvc("status", cwd=root)
    assert "phase_ill1:" in status and "phase_ill2" not in status
    out = dvc("repro", cwd=root)
    assert (
        "Running stage 'phase_ill1'" in out and "Running stage 'phase_ill2" not in out
    )
    assert "slope: 6.014" in (root / "outputs/ill1/scatter.stats.yaml").read_text()
    assert "ill2_bins_8/hist.stats.yaml" in dvc("metrics", "show", cwd=root)
    dvc("plots", "show", "--out", "dvc_plots", cwd=root)
    assert (root / "dvc_plots/index.html").exists()
    assert "phase_ill2_variants@3" in dvc("dag", cwd=root)


def test_to_options():
    """roux's commands -> the older options; an older option alone warns, naming its command."""
    import warnings

    from roux.workflow.phases import to_options

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert to_options([]) == []
        assert to_options(["check", "--only", "a"]) == ["--only", "a"]
        assert to_options(["run", "--figs", "1"]) == ["--go", "--figs", "1"]
        assert to_options(["review", "--test"]) == ["--results", "--test"]
        assert to_options(["check-panels", "v1"]) == ["--check-panels", "v1"]
        assert to_options(["to-dvc", "--dry"]) == ["--to-dvc", "--dry"]
        assert to_options(["--only", "a"]) == ["--only", "a"]  ## not deprecated
    for old, new in [("--go", "run"), ("--results", "review"), ("--to-dvc", "to-dvc")]:
        with pytest.warns(DeprecationWarning, match=f"use `roux run-workflow {new}`"):
            assert to_options(["--only", "a", old]) == ["--only", "a", old]


def test_dvc_commands(runs, monkeypatch, capfd):
    """`roux run-workflow <dvc command>` = `dvc <command>`; after `repro`, roux's review files (not with --dry,
    --no-results); a DVC command needs dvc.yaml."""
    from roux.workflow import phases

    root = runs["dvc"]
    monkeypatch.chdir(root)
    monkeypatch.delenv("ROUX_TAG", raising=False)
    for argv, out in [
        (["status"], "Data and pipelines are up to date."),
        (["dag"], "phase_ill2_variants@8"),
        (["exp", "--help"], "usage: dvc experiments"),
        (["metrics", "show"], "ill2_bins_3/hist.stats.yaml"),
    ]:
        with pytest.raises(SystemExit) as e:
            phases.run_workflow(argv)
        assert e.value.code == 0
        assert out in capfd.readouterr().out
    (root / "to_pub.cfg").write_text("figs: {}\n")
    calls = []
    monkeypatch.setattr(
        phases, "review", lambda path, tag: calls.append(path.name) or root
    )
    for argv in (["repro", "--dry"], ["repro", "--no-results"], ["repro"]):
        with pytest.raises(SystemExit) as e:
            phases.run_workflow(argv)
        assert e.value.code == 0
    assert calls == ["to_pub.cfg"]  ## once: after the plain repro
    (root / "to_pub.cfg").unlink()
    with pytest.raises(SystemExit) as e:
        phases.run_workflow(["status", "--no-such-option"])
    assert e.value.code != 0  ## dvc's exit code


def test_dvc_command_needs_dvc_yaml(tmp_path, monkeypatch):
    from roux.workflow.phases import run_workflow

    to_workflow_yaml(tmp_path)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match="is a DVC command: it needs dvc.yaml"):
        run_workflow(["repro"])


def test_engine_dvc_review(tmp_path, monkeypatch):
    """--engine dvc: the same steps after the run as engine=None (the review files, --figs), only the run differs."""
    from roux.workflow import phases

    copy_example(tmp_path)
    (tmp_path / "to_pub.cfg").write_text("figs: {}\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ROUX_TAG", raising=False)
    calls = []
    monkeypatch.setattr(phases, "run_dvc", lambda sel: calls.append(("dvc", len(sel))))
    monkeypatch.setattr(
        phases, "run", lambda cfg, sel, tag: calls.append(("none", len(sel)))
    )
    monkeypatch.setattr(
        phases, "review", lambda path, tag: calls.append("review") or Path.cwd()
    )
    for engine in ("dvc", "None"):
        phases.run_workflow(["run", "--engine", engine])
    assert calls == [("dvc", 4), "review", ("none", 4), "review"]
    ## the default engine: dvc for dvc.yaml, roux's own for workflow.yaml
    calls.clear()
    phases.run_workflow(["run"])
    assert calls == [("dvc", 4), "review"]
    to_workflow_yaml(tmp_path / "old")
    (tmp_path / "old/to_pub.cfg").write_text("figs: {}\n")
    monkeypatch.chdir(tmp_path / "old")
    calls.clear()
    phases.run_workflow(["run"])
    assert calls[0][0] == "none" and calls[-1] == "review"
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match="--variants run with --engine None only"):
        phases.run_workflow(["--go", "--engine", "dvc", "--variants", "x"])


def test_to_dvc_metrics_plots(tmp_path):
    """The existing stats files and charts in the outs: DVC metrics and plots (the logs' files left out)."""
    from roux.workflow.dvc import to_dvc

    (tmp_path / "workflow.yaml").write_text("phases:\n- dir: phase_a\n")
    for f in [
        "outputs/a/x.stats.yaml",
        "outputs/a/x.png",
        "outputs/a/x.stats_logs/y.png",
    ]:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("")
    import yaml

    d = yaml.safe_load(
        to_dvc(tmp_path / "workflow.yaml", outs=["outputs/{name}"], dry=True)
    )
    assert d["metrics"] == ["outputs/a/x.stats.yaml"] and d["plots"] == [
        "outputs/a/x.png"
    ]


def test_to_dvc_asks_removal(tmp_path, monkeypatch):
    """workflow.yaml is removed only with approval (y/N); kept by default."""
    from roux.workflow.dvc import to_dvc

    for answer, kept in [("", True), ("y", False)]:
        (tmp_path / "workflow.yaml").write_text("phases:\n- dir: a\n")
        for f in ["dvc.yaml", "params.yaml"]:
            if (tmp_path / f).exists():
                (tmp_path / f).unlink()
        monkeypatch.setattr("builtins.input", lambda prompt: answer)
        to_dvc(tmp_path / "workflow.yaml")
        assert (tmp_path / "workflow.yaml").exists() == kept
