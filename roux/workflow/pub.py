"""
Analysis repository to a paper repository (`to_pub`: a plain folder, or a worktree on an orphan branch).

The paper repository holds, per analysis, the scripts, configs and source data of the figure panels.
"""

import logging
import re
from pathlib import Path

## the stats helpers: moved to roux.lib.dict (used by roux.viz.io.to_plot), importable from here too
from roux.lib.dict import _clean_stats_key, get_fig_stats, get_stats_dict  # noqa
from roux.workflow._worktree import _check_pub_worktree, _git
from roux.workflow.pms import read_cli_pm


def _get_scripts(x: dict, label: str) -> list:
    """
    The script names of a panel, one per plot.

    Parameters:
        x (dict): `{script: (optional), plots: [...]}`; `script` is a name (`<name>_<plot i>` if several plots), a list (one per plot) or missing (the base names of the plot files).
        label (str): of the panel, for the messages.

    Returns:
        names (list): one per plot.
    """
    assert isinstance(x, dict) and isinstance(x.get("plots"), list), (
        f"{label}: expected {{script: (optional), plots: [...]}}, got: {x}"
    )
    ps, s = x["plots"], x.get("script")
    if s is None:
        s = [Path(p).with_suffix("").name for p in ps]
    elif isinstance(s, str):
        s = [s] if len(ps) == 1 else [f"{s}_{i}" for i in range(1, len(ps) + 1)]
    assert len(s) == len(ps), f"{label}: {len(s)} scripts for {len(ps)} plots"
    return s


def read_figs(
    figs: dict,
    tag: str = None,
    tag_pattern: str = None,
    input_path: str = ".",
    check: bool = True,
):
    """
    The plots of the figures, with their ids and the names of their scripts.

    Parameters:
        figs (dict): `{fig: {panel: {script, plots}}}`, or `{fig: {script, plots}}` for a figure without panels (its plots are numbered as panels). See `_get_scripts` for `script`.
        tag (str): the version of the outputs: replaces the matches of `tag_pattern` in the plot paths.
        tag_pattern (str): regular expression of the version in the plot paths e.g. `(?<=outputs/)v\\d+(?=/)`; without it, the paths are kept.
        input_path (str): the root of the repository; the plot paths are relative to it.
        check (bool): raise if a plot or its directory (the saved plot inputs) is missing; else the column `exists` marks them.

    Returns:
        df (DataFrame): one row per plot, with the columns
            `fig` (`<fig><panel><plot>`, without the blank ids e.g. `1C`, `1D1`),
            `input path` (the plot path without suffix),
            `script label`, `fig i`, `panel i`, `plot i` (blank if single),
            `plot label` (e.g. `FIG1C plot1`),
            `exists`.

    Usage:
        figs:
            1:
                C:
                    script: counts_paired
                    plots:
                        - outputs/v1/a/dists_counts.pdf
            S2:
                script: counts_per_sample
                plots:
                    - outputs/v1/b/dists_samples
    """
    import pandas as pd

    rows = []
    for figi, panels in figs.items():
        if panels is None:
            continue
        figi = str(figi)
        assert isinstance(panels, dict), f"{figi}: expected a mapping, got: {panels}"
        if "plots" in panels:
            ## a figure without panels: its plots are numbered as panels
            rows += [
                dict(figi=figi, paneli=str(j), ploti="1", plot=p, script=s)
                for j, (p, s) in enumerate(
                    zip(panels["plots"], _get_scripts(panels, figi)), 1
                )
            ]
            continue
        for paneli, x in panels.items():
            if x is None:
                continue
            scripts = _get_scripts(x, f"{figi}{paneli}")
            rows += [
                dict(figi=figi, paneli=str(paneli), ploti=str(j), plot=p, script=s)
                for j, (p, s) in enumerate(zip(x["plots"], scripts), 1)
            ]

    ## unique script names (the files of the paper repository), before anything is read or written
    names = [r["script"] for r in rows]
    dups = sorted({n for n in names if names.count(n) > 1})
    if dups:
        raise ValueError(f"script names not unique (set `script` in `figs`): {dups}")

    for r in rows:
        p = r["plot"]
        if tag is not None and tag_pattern is not None:
            p = re.sub(tag_pattern, tag, p)
        p = Path(input_path) / p
        label = f"{r['figi']}{r['paneli']}"
        r["exists"] = p.exists() and p.with_suffix("").exists()
        if not r["exists"]:
            msg = f"not found: {label} {p} (or its directory)"
            if check:
                raise ValueError(msg)
            logging.warning(msg)
        elif not p.with_suffix(".pdf").exists():
            logging.warning(f"pdf not found: {label} {p.with_suffix('.pdf')}")
        r["input path"] = p.with_suffix("").as_posix()

    df = pd.DataFrame(
        [
            {
                "fig": None,
                "input path": r["input path"],
                "script label": r["script"],
                "fig i": r["figi"],
                "panel i": r["paneli"],
                "plot i": r["ploti"],
                "exists": r["exists"],
            }
            for r in rows
        ],
        columns=[
            "fig",
            "input path",
            "script label",
            "fig i",
            "panel i",
            "plot i",
            "exists",
        ],
    )
    if len(df) == 0:
        return df.assign(**{"plot label": []})
    ## ids: blank if single
    df["panel i"] = df.groupby("fig i")["panel i"].transform(
        lambda x: "" if len(x) == 1 else x
    )
    df["plot i"] = df.groupby(["fig i", "panel i"])["plot i"].transform(
        lambda x: "" if len(x) == 1 else x
    )
    ## a figure without panels: the panel numbers are the plot numbers
    df["plot i"] = df.apply(
        lambda x: (
            x["panel i"]
            if (x["panel i"].isdigit() and x["plot i"] == "")
            else x["plot i"]
        ),
        axis=1,
    )
    df["panel i"] = df.apply(
        lambda x: x["panel i"] if (x["panel i"] != x["plot i"]) else "", axis=1
    )
    df["plot label"] = df.apply(
        lambda x: (
            f"FIG{x['fig i']}{x['panel i']}"
            + ("" if x["plot i"] == "" else f" plot{x['plot i']}")
        ),
        axis=1,
    )
    ## the ids of the review files: as the labels e.g. `1C` (FIG1C), `1D1` (FIG1D plot1)
    df["fig"] = df["fig i"] + df["panel i"] + df["plot i"]
    dups = sorted(df.loc[df["fig"].duplicated(), "fig"].unique())
    if dups:
        raise ValueError(f"fig ids not unique: {dups}")
    return df


def _get_analyses(ana_to_sis: dict) -> dict:
    """
    The analysis of each figure: the i-th analysis has the main figure i, its SI figures and its other figures.

    Parameters:
        ana_to_sis (dict): `{analysis name: [SI figure numbers, or other figure ids as strings, e.g. 'R2']}`, in the order of the main figures. A number `n` is the SI figure `S<n>`; a string is the figure id as is (e.g. of a response letter's figure).

    Returns:
        fig_to_ana (dict): `{fig i: analysis name}` e.g. `{'1': 'Analysis A', 'S1': 'Analysis A', 'R2': 'Analysis A'}`.
    """
    fig_to_ana = {}
    for i, (name, sis) in enumerate(ana_to_sis.items(), 1):
        for k in [str(i)] + [s if isinstance(s, str) else f"S{s}" for s in (sis or [])]:
            assert k not in fig_to_ana, f"figure {k} in two analyses"
            fig_to_ana[k] = name
    return fig_to_ana


def _pub_plan(df_figs, ana_to_sis: dict, review_path: str):
    """
    The files of the paper repository (and the review files), per plot.

    Parameters:
        df_figs (DataFrame): output of `read_figs`.
        ana_to_sis (dict): see `_get_analyses`.
        review_path (str): the review files in the source repository (e.g. `results/latest`).

    Returns:
        df (DataFrame): `df_figs` with `analysis name`, `analysis label` and the output paths
            (`review path`: `<review_path>/plots/fig<id>`, the saved plot's directory; `script path`, `config path`,
            `data path`: relative to `pub_path`).
    """
    from roux.lib.sys import to_path

    fig_to_ana = _get_analyses(ana_to_sis)
    missing = sorted(set(df_figs["fig i"]) - set(fig_to_ana))
    assert not missing, f"figures without an analysis (`ana_to_sis`): {missing}"
    df = df_figs.copy()
    df["analysis name"] = df["fig i"].map(fig_to_ana)
    df["analysis label"] = df["analysis name"].str.lower().apply(to_path)
    df["review path"] = df["fig"].apply(lambda s: f"{review_path}/plots/fig{s}")
    for k, d, ext in [
        ("script", "scripts", "py"),
        ("config", "configs/analyses", "yaml"),
        ("data", "data/analyses", "pqt"),
    ]:
        df[f"{k} path"] = df.apply(
            lambda x: f"{d}/{x['analysis label']}/{x['script label']}.{ext}", axis=1
        )
    return df


def _clean_plot_script(text: str) -> str:
    """
    A plot script, cleaned: without the comments (`#` inside strings kept), the trailing spaces and the consecutive blank lines; a literal `plotp="..."` is replaced by `plotp=__file__`.
    """
    import io
    import tokenize

    tokens = [
        t
        for t in tokenize.generate_tokens(io.StringIO(text).readline)
        if t.type != tokenize.COMMENT
    ]
    text = tokenize.untokenize(tokens)
    text = "\n".join(s.rstrip() for s in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return re.sub(r"plotp\s*=\s*[\"'].*?[\"']\s*,", "plotp=__file__,", text)


def _to_panel(
    input_path: str, review_dir: str, force: bool = False, force_stats: bool = False
):
    """
    The review files of a plot saved by `roux.viz.io.to_plot`: `data.pqt`, `config.yaml`, `plot.py` (cleaned) and `stats.yaml` (flat keys).

    The stats: the plot's own `stats.yaml` (saved by `to_plot`: its given stats and `ax.stats`), copied. The plot is
    replotted for its `ax.stats` (`get_fig_stats`; the saved stats win on the same keys) only if it has no
    `stats.yaml` or with `force_stats` (e.g. a plot saved before `to_plot` kept `ax.stats`, or its `plot.py` edited).

    Parameters:
        input_path (str): the plot path without suffix i.e. the directory of the saved plot inputs.
        review_dir (str): the output directory.
        force (bool): remake the files if `data.pqt` exists.
        force_stats (bool): remake only `stats.yaml` if `data.pqt` exists (the plot replotted; the other files kept).

    Returns:
        stats (dict): the stats, or the saved `stats.yaml` if not remade; None if the data is not tabular (skipped).
    """
    import matplotlib.pyplot as plt

    from roux.lib.dict import flatten_dict
    from roux.lib.io import read_dict, to_dict, to_table
    from roux.viz.io import get_plot_inputs, read_plot

    out = Path(review_dir)
    exists = (out / "data.pqt").exists()
    if exists and not (force or force_stats):
        return (
            read_dict(str(out / "stats.yaml")) if (out / "stats.yaml").exists() else {}
        )
    _, data, kws_plot = get_plot_inputs(input_path)
    if "path" in data:
        logging.warning(f"skipped, a column `path` in the data: {input_path}")
        return None
    saved_path = Path(f"{input_path}/stats.yaml")
    stats = (read_dict(str(saved_path)) or {}) if saved_path.exists() else {}
    if force_stats or not saved_path.exists():
        plt.close("all")
        ax = read_plot(f"{input_path}/plot.py")
        try:
            stats = {**flatten_dict(get_fig_stats(ax)), **flatten_dict(stats)}
        except (TypeError, ValueError, AssertionError) as e:
            logging.warning(f"ax.stats not saved ({e}): {input_path}")
        plt.close("all")
    out.mkdir(parents=True, exist_ok=True)
    if exists and not force:
        ## only the stats remade
        try:
            to_dict(stats, str(out / "stats.yaml"))
        except Exception as e:
            logging.warning(f"stats not saved ({e}): {input_path}")
            stats = {}
        return stats
    to_table(data, str(out / "data.pqt"))
    to_dict(kws_plot, str(out / "config.yaml"))
    try:
        to_dict(stats, str(out / "stats.yaml"))
    except Exception as e:
        logging.warning(f"stats not saved ({e}): {input_path}")
    (out / "plot.py").write_text(
        _clean_plot_script(Path(f"{input_path}/plot.py").read_text())
    )
    return stats


def _to_pub_script(p: str, outp: str, src_dir_path: str, inline: list = None) -> str:
    """
    A plot script (`plot.py` of `to_plot`) -> a script of the paper repository.

    Parameters:
        p (str): input path.
        outp (str): output path.
        src_dir_path (str): the root of the source repository, where the packages of `inline` are.
        inline (list): the local packages (top-level names) whose imports are replaced by the source of the imported functions and of what they need, each once: the other functions of their module that they use, and the functions of the local imports in their bodies (those imports replaced by `pass`); with the imports of these modules. Also inside a `try` block (e.g. with `sys.path.append`).

    Returns:
        outp (str): output path.

    Notes:
        The edits for the runner: the lines with `get_plot_inputs` are dropped, `plot_` -> `run`, `kws_plot` -> `config`.
    """
    import ast
    import textwrap

    inline = [inline] if isinstance(inline, str) else (inline or [])
    text = Path(p).read_text()
    lines = text.split("\n")

    def is_local(n):
        if isinstance(n, ast.ImportFrom):
            return (n.module or "").split(".")[0] in inline
        if isinstance(n, ast.Import):
            local = [a.name.split(".")[0] in inline for a in n.names]
            assert all(local) or not any(local), f"local and other imports: {n.names}"
            return all(local)
        return False

    ## the modules imported with an alias (`import <module> as <alias>`): the alias dropped (`<alias>.f` -> `f`)
    aliases = {}

    def get_pairs(n, scope):
        ## the (module, name) of a local import; of `import <module> as <alias>`: the names used as `<alias>.<name>`
        ## in `scope`
        if isinstance(n, ast.ImportFrom):
            return [(n.module, a.name) for a in n.names]
        pairs = []
        for a in n.names:
            assert a.asname, f"`import {a.name}` without an alias: use `as` or `from`"
            aliases[a.asname] = a.name
            pairs += [
                (a.name, k)
                for k in sorted(
                    {
                        x.attr
                        for x in ast.walk(scope)
                        if isinstance(x, ast.Attribute)
                        and isinstance(x.value, ast.Name)
                        and x.value.id == a.asname
                    }
                )
            ]
        return pairs

    modules = {}

    def read_module(module):
        ## a local module: its source, its functions and classes, its (non-local) imports
        if module not in modules:
            mp = Path(src_dir_path) / (module.replace(".", "/") + ".py")
            mt = mp.read_text()
            mtree = ast.parse(mt)
            defs = {
                x.name: x
                for x in mtree.body
                if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            }
            imps = [
                ast.get_source_segment(mt, x)
                for x in mtree.body
                if isinstance(x, (ast.Import, ast.ImportFrom)) and not is_local(x)
            ]
            modules[module] = (mp, mt, defs, imps)
        return modules[module]

    def get_source(pairs):
        ## the imported functions (`pairs`: (module, name)) and what they need, each once: the other functions of
        ## their module, and the functions of the local imports in their bodies (those imports replaced by `pass`);
        ## the imports of their modules first
        todo, seen, imps, srcs = list(pairs), set(), [], {}
        while todo:
            module, name = todo.pop(0)
            if (module, name) in seen:
                continue
            seen.add((module, name))
            mp, mt, defs, mimps = read_module(module)
            assert name in defs, (mp, name)
            d = defs[name]
            imps += [s for s in mimps if s not in imps]
            used = {x.id for x in ast.walk(d) if isinstance(x, ast.Name)}
            todo += [(module, k) for k in sorted(used & (set(defs) - {name}))]
            nested = [x for x in ast.walk(d) if is_local(x)]
            todo += [p for x in nested for p in get_pairs(x, d)]
            src = ast.get_source_segment(mt, d).split("\n")
            for x in nested:
                i, j = x.lineno - d.lineno, x.end_lineno - d.lineno
                src[i : j + 1] = [" " * x.col_offset + "pass"] + [None] * (j - i)
            srcs.setdefault(module, []).append(
                "\n".join(s for s in src if s is not None)
            )
        return "\n".join(
            imps
            + [
                s
                for module, l in srcs.items()
                for s in [f"## from the source: {module}"] + l
            ]
        )

    ## the blocks to replace: (first line, last line, indent, the nodes with the imports)
    blocks = []
    tree = ast.parse(text)
    for n in ast.walk(tree):
        if isinstance(n, ast.Try) and any(
            is_local(x) for b in n.body for x in ast.walk(b)
        ):
            nodes = [x for b in n.body for x in ast.walk(b) if is_local(x)]
            blocks.append((n.lineno, n.end_lineno, n.col_offset, nodes))
        elif is_local(n):
            blocks.append((n.lineno, n.end_lineno, n.col_offset, [n]))
    ## the outer blocks only (a `try` contains its imports)
    blocks = [
        b
        for b in blocks
        if not any(o[0] <= b[0] and b[1] <= o[1] and o != b for o in blocks)
    ]
    for start, end, col, nodes in sorted(blocks, key=lambda b: b[0], reverse=True):
        code = textwrap.indent(
            get_source([p for n in nodes for p in get_pairs(n, tree)]), " " * col
        )
        lines[start - 1 : end] = code.split("\n")
    text = "\n".join(lines)
    for alias in aliases:
        text = re.sub(rf"(?<![\w.]){re.escape(alias)}\.", "", text)

    ## the edits for the runner: the statements with `get_plot_inputs` dropped (also if over several lines)
    lines = text.split("\n")
    for start, end in sorted(
        {
            (x.lineno, x.end_lineno)
            for x in ast.walk(ast.parse(text))
            if isinstance(x, ast.stmt)
            and not hasattr(x, "body")
            and "get_plot_inputs" in ast.get_source_segment(text, x)
        },
        reverse=True,
    ):
        del lines[start - 1 : end]
    text = "\n".join(lines)
    text = re.sub(r"def plot_\(", "def run(", text).replace("kws_plot", "config")
    Path(outp).parent.mkdir(parents=True, exist_ok=True)
    Path(outp).write_text(text)
    return outp


def _get_source_paths(src: str) -> dict:
    """The local paths (resolved) of the packages in the `[tool.uv.sources]` of `<src>/pyproject.toml`: `{package: path}`."""
    table, paths = None, {}
    for s in (Path(src) / "pyproject.toml").read_text().split("\n"):
        if s.strip().startswith("["):
            table = s.strip()
        elif table == "[tool.uv.sources]":
            m = re.match(r'\s*([\w.-]+)\s*=\s*\{.*path\s*=\s*"([^"]+)"', s)
            if m:
                paths[m.group(1)] = (Path(src) / m.group(2)).resolve()
    return paths


def _get_lock_pins(lock_path: str) -> list:
    """The exact versions of the packages from a package index in a `uv.lock`: `["<name>==<version>", ...]`."""
    return sorted(
        f"{name}=={version}"
        for name, version in re.findall(
            r'\[\[package\]\]\nname = "([^"]+)"\nversion = "([^"]+)"\nsource = \{ registry = ',
            Path(lock_path).read_text(),
        )
    )


def _to_pub_lock(
    out: str, src: str, pyproject: str, sources: dict = None, editable=False
) -> str:
    """
    The `uv.lock` of the paper repository: `uv lock` with the sources as the local repositories (editable; the
    analysis repository's `uv.lock` as the start, so its versions are kept), then, unless `editable`, the entries of
    the sources rewritten as their git urls at the commits of the local repositories (the `pyproject.toml` that
    `_to_pub_pyproject` writes).

    Parameters:
        out (str): the paper repository (with its `pyproject.toml` with the editable sources).
        src (str): the root of the analysis repository.
        pyproject (str): the `pyproject.toml` written to `out` at the end.
        sources (dict): `{package: git url}`, see `_to_pub_pyproject`.
        editable (bool): the lock with the local repositories (no rewrite).

    Returns:
        path (str): of the `uv.lock`.
    """
    import shutil
    import subprocess
    import sys

    from roux.workflow._worktree import _git

    out = Path(out)
    if (Path(src) / "uv.lock").exists():
        shutil.copy2(Path(src) / "uv.lock", out / "uv.lock")
    uv = shutil.which("uv")
    assert uv, "`uv` not found"
    res = subprocess.run(
        [uv, "lock", "--directory", str(out), "--python", sys.executable],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"uv lock failed in {out}:\n{res.stderr}")
    text = (out / "uv.lock").read_text()
    if not editable:
        paths = _get_source_paths(src)
        for name, url in (sources or {}).items():
            rev = _git(paths[name], "rev-parse HEAD")
            q = re.escape(str(paths[name]))
            text, n = re.subn(
                rf'source = \{{ editable = "{q}" \}}',
                f'source = {{ git = "{url}?rev={rev}#{rev}" }}',
                text,
            )
            assert n == 1, f"`{name}`: {n} locked packages from {paths[name]}"
            text = re.sub(rf'editable = "{q}"', f'git = "{url}?rev={rev}"', text)
    (out / "uv.lock").write_text(text)
    (out / "pyproject.toml").write_text(pyproject)
    return str(out / "uv.lock")


def _to_pub_pyproject(
    src: str,
    drop: str = "tool.uv.sources",
    deps_drop: str = None,
    sources: dict = None,
    editable: bool = False,
    pins: list = None,
) -> str:
    """
    The `pyproject.toml` of the paper repository, from that of the analysis repository.

    Parameters:
        src (str): the root of the analysis repository.
        drop (str): tables (comma-separated) not to carry over (e.g. the local sources).
        deps_drop (str): packages (comma-separated) not to carry over from the dependencies and the dependency groups (one requirement per line).
        sources (dict): `{package: git url}`: the `[tool.uv.sources]` of the paper repository, each at the commit (`HEAD`) of its local repository, the `path` of the package in the `[tool.uv.sources]` of the analysis repository.
        editable (bool): the sources as the local repositories (absolute paths, editable), e.g. to test the paper repository where the git urls are not reachable.
        pins (list): `["<name>==<version>", ...]`, the `[tool.uv] constraint-dependencies` (e.g. the versions of the analysis repository's `uv.lock`, `_get_lock_pins`): any resolution keeps them.

    Returns:
        text (str): the `pyproject.toml`.
    """
    from roux.workflow._worktree import _git

    text = (Path(src) / "pyproject.toml").read_text()
    ## the local paths of the sources (before they are dropped)
    paths = _get_source_paths(src)
    drop = {f"[{s.strip()}]" for s in (drop or "").split(",") if s.strip()}
    deps = [s.strip() for s in (deps_drop or "").split(",") if s.strip()]
    lines, skip = [], False
    for s in text.split("\n"):
        if s.strip().startswith("["):
            skip = s.strip() in drop
        if skip or any(
            re.match(rf'\s*"{re.escape(d)}([\[<>=!~ ;].*)?"', s) for d in deps
        ):
            continue
        lines.append(s)
    text = "\n".join(lines).rstrip("\n") + "\n"
    if sources:
        rows = []
        for name, url in sources.items():
            assert name in paths, (
                f"`{name}`: no `path` in the [tool.uv.sources] of {src}/pyproject.toml"
            )
            local = paths[name]
            if editable:
                rows.append(f'{name} = {{ path = "{local}", editable = true }}')
                continue
            if _git(local, "status --porcelain --untracked-files=no"):
                logging.warning(
                    f"{local}: uncommitted changes, not in the pinned commit"
                )
            rev = _git(local, "rev-parse HEAD")
            rows.append(f'{name} = {{ git = "{url}", rev = "{rev}" }}')
        text += "\n[tool.uv.sources]\n" + "\n".join(rows) + "\n"
    if pins:
        assert "\n[tool.uv]\n" not in f"\n{text}", (
            "a [tool.uv] table: its constraint-dependencies not merged"
        )
        text += (
            "\n[tool.uv]\n## the versions of the analysis repository (its uv.lock)\nconstraint-dependencies = [\n"
            + "".join(f'    "{s}",\n' for s in pins)
            + "]\n"
        )
    return text


def _to_pub_readme(text: str, ana_to_sis: dict) -> str:
    """
    The README of the paper repository, filtered from that of the analysis repository: the `<!-- dev -->` ... `<!-- /dev -->` blocks dropped, the `<!-- pub ... -->` blocks uncovered (hidden comments in the analysis repository's README) and `{{analyses}}` filled with the table of the analyses and their figures.

    Parameters:
        text (str): the README of the analysis repository.
        ana_to_sis (dict): see `_get_analyses`.

    Returns:
        text (str): the README of the paper repository.

    Examples:
        <!-- dev -->
        Only in the analysis repository.
        <!-- /dev -->
        <!-- pub
        Only in the paper repository.

        {{analyses}}
        -->
    """
    assert text.count("<!-- dev -->") == text.count("<!-- /dev -->"), (
        "unmatched `<!-- dev -->` and `<!-- /dev -->`"
    )
    text = re.sub(r"<!-- dev -->.*?<!-- /dev -->\n?", "", text, flags=re.DOTALL)
    text = re.sub(r"<!-- pub[ \t]*\n(.*?)\n?-->", r"\1", text, flags=re.DOTALL)
    assert "<!-- pub" not in text, "a `<!-- pub` not followed by a new line"
    ## the analyses and their figures (main, SI and the others e.g. of a response letter)
    fig_to_ana = _get_analyses(ana_to_sis)
    rows = ["| | Analysis | Figures |", "|--|--------|-----------|"] + [
        f"| {i} | {name} | {', '.join(k for k, v in fig_to_ana.items() if v == name)} |"
        for i, name in enumerate(ana_to_sis, 1)
    ]
    return text.replace("{{analyses}}", "\n".join(rows))


def _read_cfg(cfg_path: str) -> dict:
    """
    The params of `to_pub` from a params file: the paths (`*_path` and the sources of `copy`) are relative to its directory (the root of the repository) and are resolved here.
    """
    import os

    from roux.lib.io import read_dict

    root = Path(cfg_path).parent
    kws = read_dict(cfg_path)
    for k, v in kws.items():
        if k.endswith("_path") and isinstance(v, str):
            kws[k] = os.path.normpath(root / v)
    if isinstance(kws.get("copy"), dict):
        kws["copy"] = {os.path.normpath(root / s): d for s, d in kws["copy"].items()}
    return kws


def _get_review_copies(review_path: str) -> dict:
    """
    The review copies of the plots in `<review_path>/plots/`: `fig<id>/` (the saved plot) and `fig<id>.{pdf,png}`.

    Returns:
        copies (dict): `{id: [paths]}`.
    """
    out = {}
    for p in sorted((Path(review_path) / "plots").glob("fig*")):
        if p.is_dir() or p.suffix in [".pdf", ".png"]:
            out.setdefault(p.name.removeprefix("fig").split(".")[0], []).append(p)
    return out


def get_review_stale(
    review_path: str,
    figs: dict,
    tag: str = None,
    tag_pattern: str = None,
    input_path: str = ".",
) -> dict:
    """
    The review copies (`<review_path>/plots/`) of the plots changed since: a plot is unchanged if its stats are the same (`stats.yaml`), or, without stats, its png's pixels (a plot saved again, the same: not stale).

    A copy not made yet: not stale (the review makes it). The copies of plots no longer in `figs`: `not in figs`.

    Parameters:
        review_path (str): the directory of the review files e.g. `results/latest`.
        figs (dict): the plots of the figures, see `read_figs`.
        tag (str), tag_pattern (str): the version of the outputs, see `read_figs`.
        input_path (str): the root of the repository; the plot paths are relative to it.

    Returns:
        stale (dict): `{id: [what differs]}` (the ids of `plots.tsv` e.g. `1C1`).
    """
    import matplotlib.image as mpimg
    import numpy as np

    from roux.lib.io import read_dict

    def read_stats(p: Path) -> dict:
        return (read_dict(str(p)) or {}) if p.exists() else {}

    review = Path(review_path)
    df = read_figs(
        figs, tag=tag, tag_pattern=tag_pattern, input_path=input_path, check=False
    )
    out = {}
    for _, x in df.loc[df["exists"]].iterrows():
        src, dst = Path(x["input path"]), review / f"plots/fig{x['fig']}"
        stats = read_stats(src / "stats.yaml")
        if stats:
            if (dst / "stats.yaml").exists() and stats != read_stats(
                dst / "stats.yaml"
            ):
                out[x["fig"]] = ["stats"]
            continue
        png_src, png_dst = src.with_suffix(".png"), dst.with_suffix(".png")
        if png_src.exists() and png_dst.exists():
            a, b = mpimg.imread(png_src), mpimg.imread(png_dst)
            if a.shape != b.shape or not np.array_equal(a, b):
                out[x["fig"]] = ["png"]
    ## the copies of plots no longer in figs
    for i in _get_review_copies(review_path):
        if i not in set(df["fig"]):
            out.setdefault(i, ["not in figs"])
    return out


def to_review_archive(review_path: str, ids: list) -> Path:
    """
    The review copies of the plots `ids` (`plots/fig<id>/`, `plots/fig<id>.*`) moved into an archive, `<review_path>/.bak/plots_<ISO datetime, basic>.tar.gz` (then removed: the review remakes them).

    Parameters:
        review_path (str): the directory of the review files e.g. `results/latest`.
        ids (list): the ids of the plots (of `plots.tsv` e.g. `1C1`).

    Returns:
        path (Path): of the archive.
    """
    import shutil
    import tarfile
    from datetime import datetime

    review = Path(review_path)
    copies = _get_review_copies(review_path)
    paths = [p for i in ids for p in copies.get(i, [])]
    out = review / f".bak/plots_{datetime.now().strftime('%Y%m%dT%H%M%S')}.tar.gz"
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w:gz") as tar:
        for p in paths:
            tar.add(p, arcname=str(p.relative_to(review)))
    for p in paths:
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    return out


def check_review(
    review_path: str,
    figs: dict,
    ids: list = None,
    tag: str = None,
    tag_pattern: str = None,
    input_path: str = ".",
) -> None:
    """
    Raise if review copies differ from their sources (`get_review_stale`; the copies of plots no longer in `figs` not counted), e.g. before composing the figures from them.

    Parameters:
        review_path (str): the directory of the review files e.g. `results/latest`.
        figs (dict): the plots of the figures, see `read_figs`.
        ids (list): the figures to check (`fig i` e.g. `1`, `S2`); by default all.
        tag (str), tag_pattern (str): the version of the outputs, see `read_figs`.
        input_path (str): the root of the repository; the plot paths are relative to it.
    """
    ids = [str(s) for s in (ids or [])]
    stale = {
        k: v
        for k, v in get_review_stale(
            review_path, figs, tag=tag, tag_pattern=tag_pattern, input_path=input_path
        ).items()
        if v != ["not in figs"]
        and (not ids or re.match(r"[A-Z]?\d+", k).group() in ids)
    }
    if stale:
        raise ValueError(
            "review copies differing from their sources (remake them with `to_review`): "
            + ", ".join(f"{k} ({', '.join(v)})" for k, v in stale.items())
        )


def to_review(
    input_path=None,
    review_path=None,
    figs=None,
    tag=None,
    tag_pattern=None,
    ana_to_sis=None,
    cols_desc=None,
    excel=None,
    check=True,
    force=False,
    force_stats=False,
    review_stats=True,
    archive=False,
):
    """
    The review files of `to_pub`, in the analysis repository only (no git checks, no paper repository).

    In `<review_path>/plots/` (flat, as `roux.viz.io.to_plot` saves a plot): `fig<id>.pdf` (an error if the plot's
    pdf is missing) and `fig<id>.png` (if the plot has one; else a warning) next to `fig<id>/` (data, config, cleaned
    plot script and stats of each plot), `stats.yaml` (`<fig>:<key>`) and `stats_fmt.json` (`{{<fig>:<key>}}`: the
    formatted numbers; these two only with `review_stats`); in `review_path`, `plots.tsv` (the index of the plots)
    and the source data excel.

    Usage:
        From the root of the repository.

        ## the params file of `to_pub` (by default `to_pub.cfg`): `review_path` is the directory of its `output_path`
        to_review("to_pub.cfg")

        ## the other outputs (another tag), not all plots expected: the args override the params file
        to_review("to_pub.cfg", tag="test", review_path="results/test", check=False)

    Parameters:
        input_path (str): path to the repository; or to the params file (a file, by default `to_pub.cfg`): its params, overridden by the args that are given.
        review_path (str): the directory of the review files e.g. `results/latest`; by default, of the params file: the directory of its `output_path`.
        figs (dict): the plots of the figures, see `read_figs`.
        tag (str), tag_pattern (str): the version of the outputs, see `read_figs`.
        ana_to_sis (dict): `{analysis name: [SI figure numbers, or other figure ids as strings, e.g. 'R2']}`, in the order of the main figures, see `_get_analyses`.
        cols_desc (dict): `{column: description}` for the source data excel.
        excel (str): the source data excel (a sheet per plot), relative to `review_path`; by default `tables/source_data.xlsx`.
        check (bool): raise if a plot is missing; else warn and skip it (`exists` in `plots.tsv`).
        force (bool): remake the outputs that exist.
        force_stats (bool): remake the stats (each plot replotted: `stats.yaml`, and `stats.yaml`/`stats_fmt.json` of the review), the other outputs that exist kept.
        review_stats (bool): write the review's `stats.yaml` and `stats_fmt.json` (the stats of all the plots, flat); else only those of each plot (`plots/fig<id>/stats.yaml`).
        archive (bool): the copies that differ from their sources, and those of plots no longer in `figs` (`get_review_stale`): warned about, archived (`to_review_archive`) and remade.

    Returns:
        pd.DataFrame: the plan (see `_pub_plan`) of the plots with data.
    """
    ## params file: its params, overridden by the args that are given
    if input_path is None or Path(input_path).is_file():
        import inspect

        cfg_path = input_path or "to_pub.cfg"
        kws = _read_cfg(cfg_path)
        kws.setdefault("input_path", Path(cfg_path).parent.as_posix())
        keys = set(inspect.signature(to_review).parameters) - {
            "check",
            "force",
            "force_stats",
            "review_stats",
            "archive",
        }
        kws = {k: v for k, v in kws.items() if k in keys or k == "output_path"}
        if review_path is None:
            review_path = Path(kws.pop("output_path")).with_suffix("").as_posix()
        kws.pop("output_path", None)
        args = dict(
            figs=figs,
            tag=tag,
            tag_pattern=tag_pattern,
            ana_to_sis=ana_to_sis,
            cols_desc=cols_desc,
            excel=excel,
        )
        kws.update({k: v for k, v in args.items() if v is not None})
        return to_review(
            review_path=review_path,
            check=check,
            force=force,
            force_stats=force_stats,
            review_stats=review_stats,
            archive=archive,
            **kws,
        )
    assert review_path is not None, "`review_path` is required"
    if excel is None:
        excel = "tables/source_data.xlsx"
    for k, v in dict(figs=figs, ana_to_sis=ana_to_sis).items():
        assert v is not None, f"`{k}` is required"

    ## the stale copies: archived, then remade (missing)
    if archive:
        stale = get_review_stale(
            review_path, figs, tag=tag, tag_pattern=tag_pattern, input_path=input_path
        )
        if stale:
            for k, v in stale.items():
                logging.warning(f"review copy stale: {k} ({', '.join(v)})")
            logging.warning(
                f"archived ({len(stale)}): {to_review_archive(review_path, list(stale))}"
            )

    df = _pub_plan(
        read_figs(
            figs,
            tag=tag,
            tag_pattern=tag_pattern,
            input_path=input_path,
            check=check,
        ),
        ana_to_sis=ana_to_sis,
        review_path=review_path,
    )

    ## the plots, the panels and their stats
    import shutil

    from roux.lib.io import to_table

    review = Path(review_path)
    (review / "plots").mkdir(parents=True, exist_ok=True)
    to_table(df, str(review / "plots.tsv"))
    ## the missing plots (`check=False`): warned by `read_figs`
    df = df.loc[df["exists"], :]
    stats = {}
    for _, x in df.iterrows():
        logging.info(f">>> {x['plot label']}")
        stats[x["fig"]] = _to_panel(
            x["input path"], x["review path"], force=force, force_stats=force_stats
        )
        ## the plot files: the pdf (primary: an error if missing), the png (secondary: a warning if missing)
        for ext in ["pdf", "png"]:
            src, dst = (
                Path(f"{x['input path']}.{ext}"),
                review / f"plots/fig{x['fig']}.{ext}",
            )
            if dst.exists() and not force:
                continue
            try:
                shutil.copy2(src, dst)
            except OSError as e:
                if ext == "pdf":
                    raise FileNotFoundError(
                        f"pdf not copied ({e}): {x['plot label']} {src}"
                    ) from e
                logging.warning(f"png not copied ({e}): {x['plot label']} {src}")

    ## stats: {fig: ax.stats} -> `<fig>:<key>`, and formatted
    if review_stats:
        from roux.lib.dict import flatten_dict
        from roux.lib.io import to_dict
        from roux.lib.str import format_number

        stats_flat = flatten_dict(
            {k: flatten_dict(v, sep=":") for k, v in stats.items() if v}, sep=":"
        )
        to_dict(stats_flat, str(review / "plots/stats.yaml"))
        to_dict(
            {
                "{{" + k + "}}": v if isinstance(v, str) else format_number(v)
                for k, v in stats_flat.items()
            },
            str(review / "plots/stats_fmt.json"),
        )

    ## the plots with data (not skipped)
    from roux.lib.io import read_table, to_excel

    df = df.loc[df["review path"].apply(lambda p: (Path(p) / "data.pqt").exists()), :]
    skipped = sorted(set(stats) - set(df["fig"]))
    if skipped:
        logging.warning(f"no data (skipped): {skipped}")
    dfs = {
        x["plot label"]: read_table(f"{x['review path']}/data.pqt", verbose=False)
        for _, x in df.iterrows()
    }

    ## source data excel: a sheet per plot; the column descriptions as comments
    if excel:
        cols = {c for d in dfs.values() for c in d.columns}
        comments = {c: s for c, s in (cols_desc or {}).items() if c in cols and s}
        (review / excel).parent.mkdir(parents=True, exist_ok=True)
        to_excel(
            {k: d.copy() for k, d in dfs.items()},
            str(review / excel),
            comments=comments or None,
            save_input=True,
        )
    return df


def to_pub(
    input_path=None,
    output_path=None,
    pub_path=None,
    figs=None,
    tag=None,
    tag_pattern=None,
    ana_to_sis=None,
    copy=None,
    readme_path=None,
    gitignore=None,
    cols_desc=None,
    inline=None,
    excel="tables/source_data.xlsx",
    pyproject_drop="tool.uv.sources",
    deps_drop=None,
    sources=None,
    editable="False",
    git="False",
    review_stats="True",
    lock="False",
    allow_dirty="False",
    dry_run="False",
    force="False",
):
    """
    Analysis repository to a paper repository: a plain folder (by default `<review dir>/repo`), or with `git` a
    worktree of the same repository (orphan branch, made by the user).

    The review files (in the directory of `output_path`), see `to_review`: in `plots/`, `fig<id>.pdf` (and `.png`)
    next to `fig<id>/` (data, config, cleaned plot script and stats of each plot), `stats.yaml` (`<fig>:<key>`),
    `stats_fmt.json` (`{{<fig>:<key>}}`: the formatted numbers); `plots.tsv` (the index) and the source data excel.

    Per analysis, the paper repository holds the scripts (`scripts/<analysis>/<script>.py`), their configs
    (`configs/analyses/<analysis>/<script>.yaml`) and the source data (`data/analyses/<analysis>/<script>.pqt`)
    of the figure panels, and `configs/analyses.yaml` (`{analysis label: [script names]}`, the labels as the folder
    names e.g. `analysis_a`). With `git`, nothing is
    committed: the git commands are printed.

    Usage:
        On command line, from the root of the repository.

        ## params file, by default `to_pub.cfg`; its paths are relative to its directory
        roux to-pub --input-path to_pub.cfg --dry-run True

        ## the paper repository with the local sources (editable), e.g. to test it (`uv sync` in it)
        roux to-pub --input-path to_pub.cfg --editable True --force True

        ## params e.g.
        input_path: '.'
        output_path: 'results/latest.yaml' # the review files are in `results/latest/`, the paper repository in `results/latest/repo/`
        tag: 'v2'
        tag_pattern: '(?<=outputs/)v\\d+(?=/)'
        figs: {1: {C: {script: counts, plots: [outputs/v1/a/dists_counts.pdf]}}}
        ana_to_sis: {'Analysis A': [1, 2]}
        sources: {'roux': 'https://github.com/rraadd88/roux'}
        deps_drop: 'intom'

    Parameters:
        input_path (str): path to the repository; or to the params file, if `output_path` is not provided.
        output_path (str): path to the marker, `<dir>.yaml`; `<dir>/` holds the review files.
        pub_path (str): path to the paper repository; by default `<dir>/repo` (`<dir>`: of `output_path`). With `git`, a worktree of the repository on an orphan branch (made by the user: `git worktree add --orphan -b pub <pub_path>`).
        figs (dict): the plots of the figures, see `read_figs`.
        tag (str), tag_pattern (str): the version of the outputs, see `read_figs`.
        ana_to_sis (dict): `{analysis name: [SI figure numbers, or other figure ids as strings, e.g. 'R2']}`, in the order of the main figures, see `_get_analyses`.
        copy (dict): `{source: destination}` files to copy; the destinations are relative to `pub_path`.
        readme_path (str): the README of the repository, filtered into that of the paper repository (`README.md`), see `_to_pub_readme`.
        gitignore (list): lines added to the `.gitignore` of the repository, for the paper repository.
        cols_desc (dict): `{column: description}` for the source data excel.
        inline (list): the local packages of the repository whose functions are copied into the scripts, see `_to_pub_script`.
        excel (str): the source data excel (a sheet per plot), relative to the review directory.
        pyproject_drop (str): tables (comma-separated) of `pyproject.toml` not to carry over.
        deps_drop (str): packages (comma-separated) of `pyproject.toml` not to carry over (e.g. not needed by the plot scripts), see `_to_pub_pyproject`.
        sources (dict): `{package: git url}`: the `[tool.uv.sources]` of the paper repository, at the commits of the local repositories (the `path` of each in the repository's `[tool.uv.sources]`), see `_to_pub_pyproject`.
        editable (bool): `sources` as the local repositories (absolute paths, editable), to test the paper repository here (not to publish).
        git (bool): the paper repository is a worktree of the repository (checked; the git commands printed).
        review_stats (bool): the review's `stats.yaml` and `stats_fmt.json`, see `to_review`.
        lock (bool): the environment of the repository: its `.python-version` (if any), the versions of its `uv.lock` as `[tool.uv] constraint-dependencies` (kept by any resolution) and a `uv.lock` (`uv lock` with the local sources from the repository's `uv.lock`; then, unless `editable`, the sources' entries as their git urls), see `_to_pub_lock`. Needs `uv` (and the package index).
        allow_dirty (bool): allow the modified tracked files in the repository.
        dry_run (bool): only list the actions.
        force (bool): remake the outputs that exist.

    Requirements:
        git>=2.42 (`worktree add --orphan`), with `git`.
    """
    editable, git, review_stats, lock, allow_dirty, dry_run, force = [
        read_cli_pm(x)
        for x in [editable, git, review_stats, lock, allow_dirty, dry_run, force]
    ]

    ## params file
    if input_path is None and output_path is None:
        input_path = "to_pub.cfg"
    if output_path is None:
        from roux.workflow.function import call_with_kws

        overrides = {
            k: v
            for k, v in dict(
                editable=editable,
                git=git,
                lock=lock,
                allow_dirty=allow_dirty,
                dry_run=dry_run,
                force=force,
            ).items()
            if v
        }
        return call_with_kws(to_pub, _read_cfg(input_path), **overrides)

    for k, v in dict(figs=figs, ana_to_sis=ana_to_sis).items():
        assert v is not None, f"`{k}` is required"
    assert not (readme_path and "README.md" in (copy or {}).values()), (
        "README.md: from `readme_path` or `copy`, not both"
    )
    review_path = Path(output_path).with_suffix("").as_posix()
    if pub_path is None:
        assert not git, "`pub_path` is required with `git`"
        pub_path = f"{review_path}/repo"
    src, out = Path(input_path), Path(pub_path)

    ## checks
    dev_branch, dev_sha, pub_branch = None, None, None
    if (src / ".git").exists():
        dirty = _git(src, "status --porcelain --untracked-files=no")
        if dirty and not allow_dirty:
            raise ValueError(f"{src} has uncommitted changes (allow_dirty):\n{dirty}")
        dev_branch = _git(src, "rev-parse --abbrev-ref HEAD")
        dev_sha = _git(src, "rev-parse --short HEAD") + ("+" if dirty else "")
    else:
        assert not git, f"not a repository: {src}"
    if git:
        dev_branch, dev_sha, pub_branch = _check_pub_worktree(src, out, create=False)
    logging.info(f"{src} [{dev_branch} @ {dev_sha}] -> {out} [{pub_branch}]")

    if dry_run:
        ## plan
        df = _pub_plan(
            read_figs(
                figs,
                tag=tag,
                tag_pattern=tag_pattern,
                input_path=input_path,
                check=False,
            ),
            ana_to_sis=ana_to_sis,
            review_path=review_path,
        )
        for _, x in df.iterrows():
            print(
                "panel" if x["exists"] else "missing",
                x["plot label"],
                x["input path"],
                "->",
                x["script path"],
                x["config path"],
                x["data path"],
            )
        for s, d in (copy or {}).items():
            print("copy", s, "->", d)
        for s in (
            ["configs/analyses.yaml", "pyproject.toml", ".gitignore"]
            + (["README.md"] if readme_path else [])
            + ([".python-version", "uv.lock"] if lock else [])
        ):
            print("write", s)
        return

    ## review files (in the source repository)
    import shutil

    from roux.lib.io import to_dict

    df = to_review(
        input_path=input_path,
        review_path=review_path,
        figs=figs,
        tag=tag,
        tag_pattern=tag_pattern,
        ana_to_sis=ana_to_sis,
        cols_desc=cols_desc,
        excel=excel,
        force=force,
        review_stats=review_stats,
    )

    ## the paper repository: written to a temporary directory, then moved in (the other files are kept)
    import tempfile

    from roux.lib.io import read_dict

    files = []
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=f".{out.name}.") as tmp:
        tmp = Path(tmp)

        def put(rel):
            files.append(rel)
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            return tmp / rel

        for _, x in df.iterrows():
            _to_pub_script(
                f"{x['review path']}/plot.py",
                str(put(x["script path"])),
                src_dir_path=input_path,
                inline=inline,
            )
            shutil.copy2(f"{x['review path']}/config.yaml", put(x["config path"]))
            shutil.copy2(f"{x['review path']}/data.pqt", put(x["data path"]))
        to_dict(
            df.groupby("analysis label", sort=False)["script label"]
            .agg(list)
            .to_dict(),
            str(put("configs/analyses.yaml")),
        )
        for s, d in (copy or {}).items():
            shutil.copy2(s, put(d))
        if readme_path:
            put("README.md").write_text(
                _to_pub_readme(Path(readme_path).read_text(), ana_to_sis)
            )
        ## pyproject.toml, without the tables of `pyproject_drop` (e.g. the local sources), with `sources`; with
        ## `lock`, the analysis repository's environment: its `.python-version`, its versions (the pins of its
        ## `uv.lock` as constraints) and the `uv.lock`
        if (src / "pyproject.toml").exists():
            kws_pyproject = dict(
                drop=pyproject_drop, deps_drop=deps_drop, sources=sources
            )
            if lock:
                assert (src / "uv.lock").exists(), f"no uv.lock in {src}"
                kws_pyproject["pins"] = _get_lock_pins(src / "uv.lock")
                if (src / ".python-version").exists():
                    shutil.copy2(src / ".python-version", put(".python-version"))
                ## locked with the local sources, then the git ones (unless `editable`)
                put("pyproject.toml").write_text(
                    _to_pub_pyproject(src, editable=True, **kws_pyproject)
                )
                put("uv.lock")
                _to_pub_lock(
                    tmp,
                    src,
                    pyproject=_to_pub_pyproject(
                        src, editable=editable, **kws_pyproject
                    ),
                    sources=sources,
                    editable=editable,
                )
            else:
                put("pyproject.toml").write_text(
                    _to_pub_pyproject(src, editable=editable, **kws_pyproject)
                )
        ## .gitignore: of the repository + `gitignore` (the later lines win e.g. `!scripts/`)
        put(".gitignore").write_text(
            (
                (src / ".gitignore").read_text().rstrip("\n")
                if (src / ".gitignore").exists()
                else ""
            )
            + "\n\n## the paper repository (`gitignore` of to_pub)\n"
            + "\n".join(gitignore or [])
            + "\n"
        )
        for rel in files:
            (out / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(tmp / rel, out / rel)

    ## stale: the generated kinds of files that are not in this run (not removed)
    stale = sorted(
        p.relative_to(out).as_posix()
        for d in ["scripts", "configs/analyses", "data/analyses"]
        for p in (out / d).rglob("*")
        if p.is_file() and p.relative_to(out).as_posix() not in files
    )
    if stale:
        logging.warning(f"in {out} but not generated (stale?): {stale}")

    ## the commit: by the user
    if git:
        import shlex

        msg = shlex.quote(f"+ from {dev_branch} @ {dev_sha}")
        q = shlex.quote(str(out.resolve()))
        print(
            f"## to commit the paper repository:\ngit -C {q} add -A\ngit -C {q} commit -m {msg}"
        )
    if editable and sources:
        logging.warning(
            f"{out}: the local sources (editable), to test it, not to publish"
        )

    ## marker
    to_dict(
        dict(
            source=dict(branch=dev_branch, sha=dev_sha, tag=tag),
            pub=dict(path=str(out), branch=pub_branch, editable=editable),
            files=files,
        ),
        output_path,
    )
    return output_path
