"""
Runner of scripts: replots the panels of the analyses from the source data.

Usage (from the repository root):
    python scripts/run.py                                ## all the analyses
    python scripts/run.py "Pancancer survey"             ## an analysis (configs/analyses.yaml)
    python scripts/run.py "Implications" --part-name intragenic_tumor_suppressor_robustness
"""

from pathlib import Path

from roux.lib.io import read_dict, read_table
from roux.lib.log import Logger

logging = Logger()

## the repository root (the folder of `scripts/`)
REPO_DIR_PATH = Path(__file__).resolve().parents[1].as_posix()


def to_label(s: str) -> str:
    """Name -> label e.g. 'Pancancer survey' -> 'pancancer_survey'."""
    return s.lower().replace(" ", "_")


def proc_part(
    analysis_name: str,
    part_name: str,
    repo_dir_path: str = REPO_DIR_PATH,
    force: bool = False,
):
    """Replot a part (panel) of an analysis: `scripts/<analysis>/<part>.py` (its `run`) on
    `data/analyses/<analysis>/<part>.pqt` with `configs/analyses/<analysis>/<part>.yaml`, saved in `outputs/`."""
    outp = f"{repo_dir_path}/outputs/{analysis_name}/{part_name}"
    if Path(outp + ".pdf").exists() and not force:
        logging.warning(f"exists: {outp} ..")
        logging.info("use force=True to overwite.")
        return
    _time_start = logging.processing(f"{analysis_name}/{part_name}", time=True)

    ## the scripts import the repository's helper package (`modules/`, copied from the source): from any working
    ## folder; set here, not at import (importing this module from roux has no side effect)
    import sys

    if repo_dir_path not in sys.path:
        sys.path.insert(0, repo_dir_path)

    from roux.workflow.function import import_from_file

    script = import_from_file(
        f"{repo_dir_path}/scripts/{analysis_name}/{part_name}.py",
    )
    script.run(
        data=read_table(
            f"{repo_dir_path}/data/analyses/{analysis_name}/{part_name}.pqt"
        ),
        config=read_dict(
            f"{repo_dir_path}/configs/analyses/{analysis_name}/{part_name}.yaml"
        ),
    )

    ## save main/last plot
    logging.saving(outp, time=_time_start)
    import matplotlib.pyplot as plt
    from roux.viz.io import to_plot

    Path(outp).parent.mkdir(parents=True, exist_ok=True)
    to_plot(
        outp + ".pdf",
    )
    plt.close("all")
    logging.done(time=_time_start)
    return outp + ".pdf"


def proc(
    analysis_name: str | None = None,
    part_name: str | None = None,
    repo_dir_path: str = REPO_DIR_PATH,
    force: bool = False,
):
    """Replot the parts of an analysis (all the analyses if `analysis_name` is None; all its parts if `part_name`
    is None)."""
    cfg_path = f"{repo_dir_path}/configs/analyses.yaml"

    ## validate
    parts = read_dict(cfg_path)
    analysis_names = list(parts) if analysis_name is None else [to_label(analysis_name)]
    for k in analysis_names:
        assert k in parts, f"{k} not found in {parts.keys()}"
    if part_name is not None:
        assert len(analysis_names) == 1, "part_name needs analysis_name"
        part_name = to_label(part_name)
        assert part_name in parts[analysis_names[0]], (
            f"{part_name} not found in {parts[analysis_names[0]]}"
        )

    outps = []
    for k in analysis_names:
        for part in parts[k] if part_name is None else [part_name]:
            outps.append(proc_part(k, part, repo_dir_path=repo_dir_path, force=force))
    return outps


import argh

## CLI-setup: `python scripts/run.py [analysis name] [--part-name ..] [--force]`
if __name__ == "__main__":  # and sys.stdin.isatty():
    argh.dispatch_command(proc)
