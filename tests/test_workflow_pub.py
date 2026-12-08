"""`to_pub` (roux/workflow/pub.py): the figures, the analyses and the plan (dry run) on a toy repository."""

import subprocess
from pathlib import Path

import pytest

FIGS = {
    1: {
        "C": {"script": "a", "plots": ["outputs/v1/c.pdf"]},
        "D": {
            "script": "b",
            "plots": ["outputs/v1/d1.pdf", "outputs/v1/d2.pdf"],
        },
    },
    2: {"A": {"plots": ["outputs/v1/q.pdf"]}},
    ## a figure without panels
    "S2": {
        "script": "s",
        "plots": ["outputs/v1/s1.pdf", "outputs/v1/s2.pdf"],
    },
}


def _touch_plots(root, tag="v2"):
    for name in ["c", "d1", "d2", "q", "s1", "s2"]:
        d = root / "outputs" / tag / name
        d.mkdir(parents=True)
        d.with_suffix(".pdf").write_text("")


def test_read_figs(tmp_path):
    from roux.workflow.pub import read_figs

    _touch_plots(tmp_path)
    df = read_figs(
        FIGS,
        tag="v2",
        tag_pattern=r"(?<=outputs/)v\d+(?=/)",
        input_path=str(tmp_path),
    )
    assert df["fig"].tolist() == ["1C", "1D1", "1D2", "2", "S21", "S22"]
    assert df["script label"].tolist() == ["a", "b_1", "b_2", "q", "s_1", "s_2"]
    assert df["plot label"].tolist() == [
        "FIG1C",
        "FIG1D plot1",
        "FIG1D plot2",
        "FIG2",
        "FIGS2 plot1",
        "FIGS2 plot2",
    ]
    ## the version: `tag`
    assert df["input path"].tolist()[0] == f"{tmp_path}/outputs/v2/c"
    assert df["exists"].all()


def test_read_figs_checks(tmp_path):
    from roux.workflow.pub import read_figs

    ## missing plots
    with pytest.raises(ValueError, match="not found: 1C"):
        read_figs(FIGS, input_path=str(tmp_path))
    assert not read_figs(FIGS, input_path=str(tmp_path), check=False)["exists"].any()
    ## the script names are the file names of the paper repository: unique
    with pytest.raises(ValueError, match=r"not unique.*\['a'\]"):
        read_figs(
            {
                1: {
                    "A": {"script": "a", "plots": ["x"]},
                    "B": {"script": "a", "plots": ["y"]},
                }
            },
            check=False,
        )
    ## the short forms (a path or a list instead of {script, plots})
    with pytest.raises(AssertionError, match="expected"):
        read_figs({1: {"A": ["x"]}}, check=False)
    with pytest.raises(AssertionError, match="2 scripts for 1 plots"):
        read_figs({1: {"A": {"script": ["a", "b"], "plots": ["x"]}}}, check=False)


def test_get_analyses():
    from roux.workflow.pub import _get_analyses

    assert _get_analyses({"A": [1], "B": [], "C": [2, 3]}) == {
        "1": "A",
        "S1": "A",
        "2": "B",
        "3": "C",
        "S2": "C",
        "S3": "C",
    }
    with pytest.raises(AssertionError, match="S1 in two analyses"):
        _get_analyses({"A": [1], "B": [1]})
    ## other figure ids as strings e.g. of a response letter
    assert _get_analyses({"A": [1, "R2"], "B": ["R3"]}) == {
        "1": "A",
        "S1": "A",
        "R2": "A",
        "2": "B",
        "R3": "B",
    }
    with pytest.raises(AssertionError, match="R2 in two analyses"):
        _get_analyses({"A": ["R2"], "B": ["R2"]})


def test_pub_plan_other_figure_ids(tmp_path):
    ## a response letter's figure: the same files as an SI figure of its analysis
    from roux.workflow.pub import _pub_plan, read_figs

    figs = {
        1: {"C": {"script": "a", "plots": ["outputs/v1/c.pdf"]}},
        "S1": {"script": "s", "plots": ["outputs/v1/s.pdf"]},
        "R2": {"script": "r", "plots": ["outputs/v1/r.pdf"]},
    }
    df = _pub_plan(
        read_figs(figs, input_path=str(tmp_path), check=False),
        ana_to_sis={"Analysis A": [1, "R2"]},
        review_path="results/latest",
    ).set_index("fig")
    assert df.loc["R2", "analysis name"] == "Analysis A"
    assert df.loc["R2", "plot label"] == "FIGR2"
    for k, d, ext in [
        ("script", "scripts", "py"),
        ("config", "configs/analyses", "yaml"),
        ("data", "data/analyses", "pqt"),
    ]:
        assert df.loc["R2", f"{k} path"] == f"{d}/analysis_a/r.{ext}"
        assert df.loc["S1", f"{k} path"] == f"{d}/analysis_a/s.{ext}"
    assert df.loc["R2", "review path"] == "results/latest/plots/figR2"


def _git(repo, *args):
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.com",
            *args,
        ],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def analysis_repo(tmp_path):
    import yaml

    repo = tmp_path / "proj"
    repo.mkdir()
    (repo / ".gitignore").write_text("outputs/\n")
    (repo / "README.md").write_text("# proj\n")
    cfg = dict(
        input_path=".",
        output_path="results/latest.yaml",
        pub_path="../proj-pub",
        tag="v2",
        tag_pattern=r"(?<=outputs/)v\d+(?=/)",
        figs=FIGS,
        ana_to_sis={"Analysis A": [2], "Analysis B": []},
        copy={"README.md": "README.md"},
    )
    (repo / "to_pub.cfg").write_text(yaml.safe_dump(cfg, sort_keys=False))
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    _touch_plots(repo)
    return repo


def test_to_pub_needs_the_worktree(analysis_repo, capsys):
    from roux.workflow.pub import to_pub

    with pytest.raises(ValueError, match="to be made by the user"):
        to_pub(input_path=str(analysis_repo / "to_pub.cfg"), dry_run="True", git="True")
    assert "worktree add --orphan -b pub" in capsys.readouterr().out


def test_to_pub_dry_run(analysis_repo, tmp_path, capsys):
    from roux.workflow.pub import to_pub

    _git(
        analysis_repo,
        "worktree",
        "add",
        "-q",
        "--orphan",
        "-b",
        "pub",
        str(tmp_path / "proj-pub"),
    )
    ## the paths of the params file are relative to its directory, not to the current one
    assert to_pub(input_path=str(analysis_repo / "to_pub.cfg"), dry_run="True") is None
    lines = capsys.readouterr().out.splitlines()
    root = analysis_repo
    assert lines == [
        f"panel FIG1C {root}/outputs/v2/c -> scripts/analysis_a/a.py configs/analyses/analysis_a/a.yaml data/analyses/analysis_a/a.pqt",
        f"panel FIG1D plot1 {root}/outputs/v2/d1 -> scripts/analysis_a/b_1.py configs/analyses/analysis_a/b_1.yaml data/analyses/analysis_a/b_1.pqt",
        f"panel FIG1D plot2 {root}/outputs/v2/d2 -> scripts/analysis_a/b_2.py configs/analyses/analysis_a/b_2.yaml data/analyses/analysis_a/b_2.pqt",
        f"panel FIG2 {root}/outputs/v2/q -> scripts/analysis_b/q.py configs/analyses/analysis_b/q.yaml data/analyses/analysis_b/q.pqt",
        f"panel FIGS2 plot1 {root}/outputs/v2/s1 -> scripts/analysis_a/s_1.py configs/analyses/analysis_a/s_1.yaml data/analyses/analysis_a/s_1.pqt",
        f"panel FIGS2 plot2 {root}/outputs/v2/s2 -> scripts/analysis_a/s_2.py configs/analyses/analysis_a/s_2.yaml data/analyses/analysis_a/s_2.pqt",
        f"copy {root}/README.md -> README.md",
        "write configs/analyses.yaml",
        "write pyproject.toml",
        "write .gitignore",
    ]
    ## nothing written
    assert not (analysis_repo / "results").exists()
    assert sorted(p.name for p in (tmp_path / "proj-pub").iterdir()) == [".git"]


def test_to_pub_figure_without_analysis(analysis_repo, tmp_path):
    import yaml

    from roux.workflow.pub import to_pub

    _git(
        analysis_repo,
        "worktree",
        "add",
        "-q",
        "--orphan",
        "-b",
        "pub",
        str(tmp_path / "proj-pub"),
    )
    cfg = yaml.safe_load((analysis_repo / "to_pub.cfg").read_text())
    cfg["ana_to_sis"] = {"Analysis A": []}
    (analysis_repo / "to_pub.cfg").write_text(yaml.safe_dump(cfg))
    with pytest.raises(AssertionError, match=r"without an analysis.*\['2', 'S2'\]"):
        to_pub(
            input_path=str(analysis_repo / "to_pub.cfg"),
            dry_run="True",
            allow_dirty="True",
        )


## S3: the panels (review files) and the scripts of the paper repository
PLOT_PY = """from pathlib import Path
import matplotlib.pyplot as plt
def plot_(
    plotp="/an/old/path",
    data=None,
    df1=None,
    kws_plot=None,
    ax=None,
    fig=None,
    outd=None,
    fun_data=None,
    **kws_set,
    ):

    ## get the inputs
    from roux.viz.io import get_plot_inputs
    plotp,data,kws_plot=get_plot_inputs(plotp=plotp,df1=data,kws_plot=kws_plot,outd=f"{Path(__file__).parent}");
    data=fun_data(data) if not fun_data is None else data;


    ## plotting
    if ax is None:fig,ax=plt.subplots() #noqa
    ax.plot(data["x"], data["y"], **kws_plot)  # a comment
    ax.set_title("#1")
    ax.stats = {"n": len(data)}
    ax.set(**kws_set)
    return ax
"""


def _save_plot(plot_path):
    """A plot as saved by `roux.viz.io.to_plot`: `<plot>.pdf` and `<plot>/{data.pqt,config.yaml,plot.py}`."""
    import pandas as pd
    import yaml

    d = plot_path.with_suffix("")
    d.mkdir(parents=True)
    pd.DataFrame({"x": [1, 2, 3], "y": [1, 4, 9]}).to_parquet(d / "data.pqt")
    (d / "config.yaml").write_text(yaml.safe_dump({"color": "k"}))
    (d / "plot.py").write_text(PLOT_PY)
    plot_path.write_text("")


def test_clean_plot_script():
    from roux.workflow.pub import _clean_plot_script

    text = _clean_plot_script(PLOT_PY)
    assert "# a comment" not in text and "#noqa" not in text
    assert 'ax.set_title("#1")' in text
    assert "plotp=__file__," in text and "/an/old/path" not in text
    assert "\n\n\n" not in text
    assert not any(s != s.rstrip() for s in text.split("\n"))
    compile(text, "plot.py", "exec")


def test_to_panel(tmp_path):
    from roux.lib.io import read_dict, read_table
    from roux.workflow.pub import _to_panel

    _save_plot(tmp_path / "outputs/v1/c.pdf")
    review = tmp_path / "review/c"
    assert _to_panel(str(tmp_path / "outputs/v1/c"), str(review)) == {"n": 3}
    assert sorted(p.name for p in review.iterdir()) == [
        "config.yaml",
        "data.pqt",
        "plot.py",
        "stats.yaml",
    ]
    assert read_table(str(review / "data.pqt")).shape == (3, 2)
    assert read_dict(str(review / "config.yaml")) == {"color": "k"}
    assert "plotp=__file__," in (review / "plot.py").read_text()
    ## not remade: the saved stats
    mtime = (review / "data.pqt").stat().st_mtime_ns
    assert _to_panel(str(tmp_path / "outputs/v1/c"), str(review)) == {"n": 3}
    assert (review / "data.pqt").stat().st_mtime_ns == mtime


def test_to_pub_script(tmp_path):
    from roux.workflow.pub import _to_pub_script

    (tmp_path / "helpers").mkdir()
    (tmp_path / "helpers/__init__.py").write_text("")
    (tmp_path / "helpers/mod.py").write_text(
        "import math\n\n\ndef f(x):\n    return math.sqrt(x)\n\n\ndef g():\n    return f(1)\n"
    )
    script = PLOT_PY.replace(
        "    ## plotting\n",
        "    ## plotting\n    try:\n        import sys\n        sys.path.append('../')\n"
        "        from helpers.mod import f\n    except ImportError:\n        pass\n",
    )
    (tmp_path / "plot.py").write_text(script)
    outp = _to_pub_script(
        str(tmp_path / "plot.py"),
        str(tmp_path / "out/a.py"),
        src_dir_path=str(tmp_path),
        inline=["helpers"],
    )
    text = Path(outp).read_text()
    compile(text, outp, "exec")
    assert "from helpers" not in text and "sys.path.append" not in text
    assert "    import math\n    ## from the source: helpers.mod\n    def f(x):" in text
    assert "def g" not in text
    assert "def run(" in text and "kws_plot" not in text and "config" in text
    assert "get_plot_inputs" not in text
    ## without `inline`: the imports are kept
    _to_pub_script(
        str(tmp_path / "plot.py"),
        str(tmp_path / "out/b.py"),
        src_dir_path=str(tmp_path),
    )
    assert "from helpers.mod import f" in (tmp_path / "out/b.py").read_text()
    ## a function that needs another function of its module: both copied
    (tmp_path / "plot.py").write_text(script.replace("import f\n", "import g\n"))
    _to_pub_script(
        str(tmp_path / "plot.py"),
        str(tmp_path / "out/c.py"),
        src_dir_path=str(tmp_path),
        inline="helpers",
    )
    text = (tmp_path / "out/c.py").read_text()
    compile(text, "c.py", "exec")
    assert "def g():" in text and "def f(x):" in text
    ## a local import in a function's body, of a function needing another one: all copied, each once, the
    ## imports of their modules first; the copies run without the local package
    (tmp_path / "helpers/other.py").write_text(
        "import os\n\n\ndef h():\n    from helpers.mod import g, f\n    return g() + f(4)\n"
    )
    (tmp_path / "plot.py").write_text("from helpers.other import h\n")
    _to_pub_script(
        str(tmp_path / "plot.py"),
        str(tmp_path / "out/d.py"),
        src_dir_path=str(tmp_path),
        inline="helpers",
    )
    text = (tmp_path / "out/d.py").read_text()
    assert "from helpers" not in text
    assert [text.count(f"def {k}(") for k in "hgf"] == [1, 1, 1]
    assert text.index("import os") < text.index("def h(")
    assert text.index("import math") < text.index("def h(")
    ns = {}
    exec(compile(text, "d.py", "exec"), ns)
    assert ns["h"]() == 3.0
    ## `import <module> as <alias>`: the functions used as `<alias>.<name>` copied, the alias dropped; a
    ## `get_plot_inputs` call over several lines dropped whole
    (tmp_path / "plot.py").write_text(
        "from roux.viz.io import get_plot_inputs\n\n\ndef plot_(plotp=None, data=None, kws_plot=None):\n"
        "    plotp, data, kws_plot = get_plot_inputs(\n        plotp=plotp, df1=data, kws_plot=kws_plot\n    )\n"
        "    import helpers.mod as hm\n    return hm.g() + hm.f(9)\n"
    )
    _to_pub_script(
        str(tmp_path / "plot.py"),
        str(tmp_path / "out/e.py"),
        src_dir_path=str(tmp_path),
        inline="helpers",
    )
    text = (tmp_path / "out/e.py").read_text()
    assert "hm." not in text and "import helpers" not in text
    assert "get_plot_inputs" not in text
    ns = {}
    exec(compile(text, "e.py", "exec"), ns)
    assert ns["run"]() == 4.0
    with pytest.raises(AssertionError, match="without an alias"):
        (tmp_path / "plot.py").write_text("import helpers.mod\n")
        _to_pub_script(
            str(tmp_path / "plot.py"),
            str(tmp_path / "out/f.py"),
            src_dir_path=str(tmp_path),
            inline="helpers",
        )


def test_to_pub(tmp_path, caplog, capsys):
    """A full run: the review files, then the paper repository; a rerun lists the stale files."""
    import json

    import yaml

    from roux.lib.io import read_dict
    from roux.workflow.pub import to_pub

    repo = tmp_path / "proj"
    repo.mkdir()
    (repo / ".gitignore").write_text("outputs/\nresults/\nscripts\n")
    (repo / "README.md").write_text("# proj\n")
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "proj"\n\n[tool.uv.sources]\nlib = { path = "../lib" }\n\n[tool.ruff]\nline-length = 88\n'
    )
    figs = {
        1: {"A": {"script": "a", "plots": ["outputs/v1/a1.pdf", "outputs/v1/a2.pdf"]}}
    }
    cfg = dict(
        input_path=".",
        output_path="results/latest.yaml",
        pub_path="../proj-pub",
        figs=figs,
        ana_to_sis={"Analysis A": []},
        copy={"README.md": "README.md"},
        gitignore=["!scripts/"],
        cols_desc={"x": "the x values", "z": "not a column"},
        git=True,
    )
    (repo / "to_pub.cfg").write_text(yaml.safe_dump(cfg, sort_keys=False))
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    out = tmp_path / "proj-pub"
    _git(repo, "worktree", "add", "-q", "--orphan", "-b", "pub", str(out))
    for name in ["a1", "a2"]:
        _save_plot(repo / f"outputs/v1/{name}.pdf")

    assert to_pub(input_path=str(repo / "to_pub.cfg")).endswith("results/latest.yaml")

    ## review files
    review = repo / "results/latest"
    files = {str(p.relative_to(review)) for p in review.rglob("*") if p.is_file()}
    assert {
        "plots.tsv",
        "plots/fig1A1.pdf",
        "plots/fig1A2.pdf",
        "plots/stats.yaml",
        "plots/stats_fmt.json",
        "tables/source_data.xlsx",
        *[
            f"plots/fig1A{i}/{f}"
            for i in [1, 2]
            for f in ["config.yaml", "data.pqt", "plot.py", "stats.yaml"]
        ],
    } <= files
    assert read_dict(str(review / "plots/stats.yaml")) == {"1A1:n": 3, "1A2:n": 3}
    assert json.loads((review / "plots/stats_fmt.json").read_text()) == {
        "{{1A1:n}}": "3",
        "{{1A2:n}}": "3",
    }

    ## the paper repository
    pub_files = [
        "README.md",
        "configs/analyses.yaml",
        "configs/analyses/analysis_a/a_1.yaml",
        "configs/analyses/analysis_a/a_2.yaml",
        "data/analyses/analysis_a/a_1.pqt",
        "data/analyses/analysis_a/a_2.pqt",
        "pyproject.toml",
        "scripts/analysis_a/a_1.py",
        "scripts/analysis_a/a_2.py",
        ".gitignore",
    ]
    assert sorted(
        p.relative_to(out).as_posix()
        for p in out.rglob("*")
        if p.is_file() and ".git" != p.name
    ) == sorted(pub_files)
    assert read_dict(str(out / "configs/analyses.yaml")) == {
        "analysis_a": ["a_1", "a_2"]
    }
    script = (out / "scripts/analysis_a/a_1.py").read_text()
    assert "def run(" in script and "get_plot_inputs" not in script
    pyproject = (out / "pyproject.toml").read_text()
    assert "[tool.uv.sources]" not in pyproject and "../lib" not in pyproject
    assert "[project]" in pyproject and "[tool.ruff]" in pyproject
    assert (out / ".gitignore").read_text().startswith("outputs/\nresults/\nscripts\n")
    assert (out / ".gitignore").read_text().endswith("\n!scripts/\n")
    ## the commit: printed, not run
    printed = capsys.readouterr().out
    assert "add -A" in printed and "commit -m" in printed
    assert _git_out(out, "status", "--porcelain") != ""
    assert (
        subprocess.run(
            ["git", "-C", str(out), "rev-parse", "--verify", "-q", "HEAD"]
        ).returncode
        == 1
    )
    ## no temporary directory left
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []
    ## the marker
    marker = read_dict(str(repo / "results/latest.yaml"))
    assert sorted(marker["files"]) == sorted(pub_files)
    assert marker["pub"]["branch"] == "pub"

    ## rerun: the panels are not remade, the hand-made and stale files are kept (listed)
    (out / "NOTES.md").write_text("by hand\n")
    (out / "scripts/analysis_a/old.py").write_text("")
    to_pub(input_path=str(repo / "to_pub.cfg"))
    assert "stale?): ['scripts/analysis_a/old.py']" in caplog.text
    assert (out / "NOTES.md").exists() and (out / "scripts/analysis_a/old.py").exists()


def test_to_pub_folder(tmp_path, capsys):
    """By default a plain folder in the review directory (no git); the sources pinned, or editable."""
    import yaml

    from roux.lib.io import read_dict
    from roux.workflow.pub import to_pub

    ## a local package (the source), a git repository
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "x.py").write_text("")
    _git(lib, "init", "-q")
    _git(lib, "add", "-A")
    _git(lib, "commit", "-q", "-m", "init")
    rev = _git_out(lib, "rev-parse", "HEAD").strip()

    repo = tmp_path / "proj"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "proj"\ndependencies = [\n    "lib[all]",\n    "other>=1",\n    "keep",\n]\n\n'
        '[tool.uv.sources]\nlib = { path = "../lib", editable = true }\nother = { path = "../other" }\n'
    )
    cfg = dict(
        input_path=".",
        output_path="results/latest.yaml",
        figs={1: {"A": {"script": "a", "plots": ["outputs/v1/a1.pdf"]}}},
        ana_to_sis={"Analysis A": []},
        excel=False,
        deps_drop="other",
        sources={"lib": "https://example.com/lib"},
        review_stats=False,
    )
    (repo / "to_pub.cfg").write_text(yaml.safe_dump(cfg, sort_keys=False))
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    _save_plot(repo / "outputs/v1/a1.pdf")

    to_pub(input_path=str(repo / "to_pub.cfg"))
    out = repo / "results/latest/repo"
    assert not (out / ".git").exists() and "git -C" not in capsys.readouterr().out
    assert (out / "scripts/analysis_a/a.py").exists()
    ## without the review-level stats (review_stats); those of each plot kept
    assert not (repo / "results/latest/plots/stats.yaml").exists()
    assert (repo / "results/latest/plots/fig1/stats.yaml").exists()
    assert read_dict(str(out / "configs/analyses.yaml")) == {"analysis_a": ["a"]}
    pyproject = (out / "pyproject.toml").read_text()
    assert '"lib[all]",' in pyproject and '"keep",' in pyproject
    assert "other" not in pyproject and "../lib" not in pyproject
    assert f'lib = {{ git = "https://example.com/lib", rev = "{rev}" }}' in pyproject
    marker = read_dict(str(repo / "results/latest.yaml"))
    assert marker["pub"] == {"path": str(out), "branch": None, "editable": False}

    ## editable: the local repository, for a test here
    to_pub(input_path=str(repo / "to_pub.cfg"), editable="True")
    pyproject = (out / "pyproject.toml").read_text()
    assert f'lib = {{ path = "{lib.resolve()}", editable = true }}' in pyproject
    assert "git =" not in pyproject


def test_get_lock_pins(tmp_path):
    from roux.workflow.pub import _get_lock_pins

    (tmp_path / "uv.lock").write_text(
        'version = 1\n\n[[package]]\nname = "numpy"\nversion = "1.26.4"\n'
        'source = { registry = "https://pypi.org/simple" }\n\n'
        '[[package]]\nname = "lib"\nversion = "0.1"\nsource = { editable = "../lib" }\n'
    )
    assert _get_lock_pins(tmp_path / "uv.lock") == ["numpy==1.26.4"]


def test_to_pub_lock(tmp_path, monkeypatch):
    """`lock`: the analysis repository's .python-version and uv.lock (the local source, then its git url)."""
    import yaml

    from roux.workflow.pub import to_pub

    monkeypatch.setenv(
        "UV_OFFLINE", "1"
    )  ## no package index needed: only a local package
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "pyproject.toml").write_text(
        '[project]\nname = "lib"\nversion = "0.1"\nrequires-python = ">=3.10"\n'
    )
    _git(lib, "init", "-q")
    _git(lib, "add", "-A")
    _git(lib, "commit", "-q", "-m", "init")
    rev = _git_out(lib, "rev-parse", "HEAD").strip()

    repo = tmp_path / "proj"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "proj"\nversion = "0.1"\nrequires-python = ">=3.10"\ndependencies = [\n    "lib",\n]\n\n'
        '[tool.uv.sources]\nlib = { path = "../lib", editable = true }\n'
    )
    (repo / ".python-version").write_text("3.12\n")
    subprocess.run(["uv", "lock", "--directory", str(repo)], check=True)
    cfg = dict(
        input_path=".",
        output_path="results/latest.yaml",
        figs={1: {"A": {"script": "a", "plots": ["outputs/v1/a1.pdf"]}}},
        ana_to_sis={"Analysis A": []},
        excel=False,
        sources={"lib": "https://example.com/lib"},
        lock=True,
    )
    (repo / "to_pub.cfg").write_text(yaml.safe_dump(cfg, sort_keys=False))
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    _save_plot(repo / "outputs/v1/a1.pdf")

    out = repo / "results/latest/repo"
    ## editable: the lock of the local source
    to_pub(input_path=str(repo / "to_pub.cfg"), editable="True")
    assert (out / ".python-version").read_text() == "3.12\n"
    assert (
        f'source = {{ editable = "{lib.resolve()}" }}' in (out / "uv.lock").read_text()
    )
    ## to publish: the git url at the commit, in the lock and the pyproject.toml
    to_pub(input_path=str(repo / "to_pub.cfg"))
    text = (out / "uv.lock").read_text()
    assert f'source = {{ git = "https://example.com/lib?rev={rev}#{rev}" }}' in text
    assert f'git = "https://example.com/lib?rev={rev}"' in text
    assert "editable" not in text and str(lib) not in text
    assert f'rev = "{rev}"' in (out / "pyproject.toml").read_text()


README = """# Title

## Contents
<!-- dev -->
    ├── nbs/   ## notebooks
<!-- /dev -->
<!-- pub
    ├── scripts/   ## plot scripts
-->

## Usage
<!-- dev -->
python workflow.py --go
<!-- /dev -->
<!-- pub
uv sync

{{analyses}}
-->

## Citation
"""


def test_to_pub_readme(tmp_path):
    from roux.workflow.pub import _to_pub_readme, to_pub

    text = _to_pub_readme(README, {"Analysis A": [1, "R2"], "Analysis B": []})
    assert text == (
        "# Title\n\n## Contents\n    ├── scripts/   ## plot scripts\n\n"
        "## Usage\nuv sync\n\n"
        "| | Analysis | Figures |\n|--|--------|-----------|\n"
        "| 1 | Analysis A | 1, S1, R2 |\n| 2 | Analysis B | 2 |\n\n"
        "## Citation\n"
    )
    with pytest.raises(AssertionError, match="unmatched"):
        _to_pub_readme("<!-- dev -->\nx\n", {"A": []})

    ## in to_pub: README.md of the paper repository
    import yaml

    repo = tmp_path / "proj"
    repo.mkdir()
    (repo / "README.md").write_text(README)
    cfg = dict(
        input_path=".",
        output_path="results/latest.yaml",
        figs={1: {"A": {"script": "a", "plots": ["outputs/v1/a1.pdf"]}}},
        ana_to_sis={"Analysis A": []},
        excel=False,
        readme_path="README.md",
    )
    (repo / "to_pub.cfg").write_text(yaml.safe_dump(cfg, sort_keys=False))
    _save_plot(repo / "outputs/v1/a1.pdf")
    to_pub(input_path=str(repo / "to_pub.cfg"))
    text = (repo / "results/latest/repo/README.md").read_text()
    assert "uv sync" in text and "workflow.py" not in text and "<!--" not in text
    ## not both `readme_path` and a copied README.md
    cfg["copy"] = {"README.md": "README.md"}
    (repo / "to_pub.cfg").write_text(yaml.safe_dump(cfg, sort_keys=False))
    with pytest.raises(AssertionError, match="not both"):
        to_pub(input_path=str(repo / "to_pub.cfg"))


def test_to_review(tmp_path, monkeypatch):
    """The review files only: no git repository, no paper repository."""
    import yaml

    from roux.lib.io import read_dict
    from roux.workflow.pub import to_review

    repo = tmp_path / "proj"
    repo.mkdir()
    cfg = dict(
        input_path=".",
        output_path="results/latest.yaml",
        pub_path="../proj-pub",
        figs={1: {"A": {"script": "a", "plots": ["outputs/v1/a1.pdf"]}}},
        ana_to_sis={"Analysis A": []},
        copy={"README.md": "README.md"},
    )
    (repo / "to_pub.cfg").write_text(yaml.safe_dump(cfg, sort_keys=False))
    _save_plot(repo / "outputs/v1/a1.pdf")
    (repo / "outputs/v1/a1.png").write_text("")

    monkeypatch.chdir(repo)
    df = to_review("to_pub.cfg")
    assert df["plot label"].tolist() == ["FIG1"]
    review = repo / "results/latest"
    assert {
        "plots.tsv",
        "plots/fig1.pdf",
        "plots/fig1.png",
        "plots/stats.yaml",
        "tables/source_data.xlsx",
        "plots/fig1/data.pqt",
    } <= {str(p.relative_to(review)) for p in review.rglob("*") if p.is_file()}
    assert read_dict(str(review / "plots/stats.yaml")) == {"1:n": 3}
    assert (
        not (tmp_path / "proj-pub").exists()
        and not (repo / "results/latest.yaml").exists()
    )
    ## without the review-level stats: only those of each plot
    (review / "plots/stats.yaml").unlink()
    (review / "plots/stats_fmt.json").unlink()
    to_review("to_pub.cfg", review_stats=False)
    assert not (review / "plots/stats.yaml").exists()
    assert not (review / "plots/stats_fmt.json").exists()
    assert read_dict(str(review / "plots/fig1/stats.yaml")) == {"n": 3}


def test_to_panel_saved_stats(tmp_path):
    """The plot's saved stats.yaml: copied (no replot); with force_stats, merged with the replotted ax.stats."""
    from roux.lib.io import read_dict, to_dict
    from roux.workflow.pub import _to_panel

    _save_plot(tmp_path / "outputs/v1/c.pdf")
    to_dict({"m": 1, "n": 2}, str(tmp_path / "outputs/v1/c/stats.yaml"))
    review = tmp_path / "review/c"
    assert _to_panel(str(tmp_path / "outputs/v1/c"), str(review)) == {"m": 1, "n": 2}
    assert read_dict(str(review / "stats.yaml")) == {"m": 1, "n": 2}
    ## the replotted ax.stats ({"n": 3}) added; the saved ones win
    (tmp_path / "outputs/v1/c/stats.yaml").write_text("m: 1\n")
    assert _to_panel(str(tmp_path / "outputs/v1/c"), str(review), force_stats=True) == {
        "n": 3,
        "m": 1,
    }


def test_to_review_missing(tmp_path, monkeypatch, caplog):
    """Not all plots expected (`check=False`): warned and skipped; the args override the params file."""
    import yaml

    from roux.lib.io import read_table
    from roux.workflow.pub import to_review

    repo = tmp_path / "proj"
    repo.mkdir()
    cfg = dict(
        input_path=".",
        output_path="results/latest.yaml",
        tag="v1",
        tag_pattern=r"(?<=outputs/)v\d+(?=/)",
        figs={
            1: {
                "A": {"script": "a", "plots": ["outputs/v1/a.pdf"]},
                "B": {"script": "b", "plots": ["outputs/v1/b.pdf"]},
            }
        },
        ana_to_sis={"Analysis A": []},
    )
    (repo / "to_pub.cfg").write_text(yaml.safe_dump(cfg, sort_keys=False))
    _save_plot(repo / "outputs/test/a.pdf")

    monkeypatch.chdir(repo)
    with pytest.raises(ValueError, match="not found: 1B"):
        to_review("to_pub.cfg", tag="test", review_path="results/test")
    df = to_review("to_pub.cfg", tag="test", review_path="results/test", check=False)
    assert df["plot label"].tolist() == ["FIG1A"]
    assert "not found: 1B" in caplog.text
    review = repo / "results/test"
    assert (review / "plots/fig1A/data.pqt").exists()
    assert not (review / "plots/fig1B").exists()
    assert read_table(str(review / "plots.tsv"))["exists"].tolist() == [
        True,
        False,
    ]
    assert not (repo / "results/latest").exists()
    ## the png (secondary): missing -> a warning; the pdf (primary): missing -> an error
    assert (review / "plots/fig1A.pdf").exists() and not (
        review / "plots/fig1A.png"
    ).exists()
    assert "png not copied" in caplog.text
    ## a plot given by its png, without a pdf
    (repo / "outputs/test/a.png").write_text("")
    (repo / "outputs/test/a.pdf").unlink()
    with pytest.raises(FileNotFoundError, match="pdf not copied"):
        to_review(
            "to_pub.cfg",
            tag="test",
            review_path="results/test2",
            figs={1: {"A": {"script": "a", "plots": ["outputs/v1/a.png"]}}},
        )


def test_review_stale(tmp_path, monkeypatch):
    """The review copies that differ from their sources: listed, checked, archived and remade (`archive`)."""
    import tarfile

    from roux.lib.io import read_dict, to_dict
    from roux.workflow.pub import check_review, get_review_stale, to_review

    repo = tmp_path / "proj"
    repo.mkdir()
    figs = {1: {"A": {"script": "a", "plots": ["outputs/v1/a1.pdf"]}}}
    _save_plot(repo / "outputs/v1/a1.pdf")
    to_dict({"n": 3}, str(repo / "outputs/v1/a1/stats.yaml"))
    monkeypatch.chdir(repo)
    kws = dict(input_path=".", review_path="results/latest", figs=figs)
    to_review(**kws, ana_to_sis={"Analysis A": []}, excel=False)
    assert get_review_stale("results/latest", figs) == {}
    check_review("results/latest", figs)

    ## a changed source, and a copy of a plot no longer in figs (plots.tsv: not a copy)
    to_dict({"n": 4}, str(repo / "outputs/v1/a1/stats.yaml"))
    (repo / "results/latest/plots/fig9.pdf").write_text("")
    assert get_review_stale("results/latest", figs) == {
        "1": ["stats"],
        "9": ["not in figs"],
    }
    with pytest.raises(ValueError, match=r"1 \(stats\)"):
        check_review("results/latest", figs)
    check_review("results/latest", figs, ids=[2])

    ## archived and remade
    to_review(**kws, ana_to_sis={"Analysis A": []}, excel=False, archive=True)
    assert get_review_stale("results/latest", figs) == {}
    assert read_dict("results/latest/plots/fig1/stats.yaml") == {"n": 4}
    (bak,) = (repo / "results/latest/.bak").glob("plots_*.tar.gz")
    with tarfile.open(bak) as tar:
        names = tar.getnames()
    assert "plots/fig9.pdf" in names and "plots/fig1/stats.yaml" in names
    assert "plots.tsv" not in names


def _git_out(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout


def test_format_number():
    from roux.lib.str import format_number

    _vals = [
        0.00000002,
        0.002367729,
        -0.23677299175778388,
        562.0,
        23677299.0,
        3.9220394750515513e-219,
        1.352054248160119e-07,
    ]
    assert [format_number(x) for x in _vals] == [
        "2e-8",
        "0.002",
        "-0.24",
        "562",
        "23.7e6",
        "3e-219",
        "1e-7",
    ]
    assert [format_number(x) for x in [7, -3, 2000000, 0.5]] == [
        "7",
        "-3",
        "2e6",
        "0.5",
    ]
