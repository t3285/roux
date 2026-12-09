"""The figures of `roux run-workflow --figs` (roux/workflow/figs.py) on a toy image plot."""

import pytest
import yaml


def _png(path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(2, 2))
    ax.plot([0, 1], [0, 1])
    fig.savefig(path)
    plt.close(fig)


def test_to_single_figure_makes_its_folder(tmp_path):
    from roux.workflow.figs import to_single_figure

    _png(tmp_path / "img.png")
    out = tmp_path / "to_docs/figs/figS2.png"  ## its folder missing
    assert to_single_figure("img.png", [str(out)], root=str(tmp_path)) == [str(out)]
    assert out.exists()


def test_to_figure_failed_edit(tmp_path):
    import matplotlib.pyplot as plt

    from roux.workflow.figs import to_figure
    from roux.workflow.figs_layout import get_layout
    from roux.workflow.phases import exit_figs_failed

    _png(tmp_path / "img.png")
    (tmp_path / "e.py").write_text(
        "def edit(fig, axs):\n    raise ImportError('moved')\n"
    )
    edits_path = tmp_path / "figs_edits.yaml"
    edits_path.write_text(yaml.safe_dump({"img": {"edit": "e.py"}}))
    layout = get_layout({"figs": {1: {"A": {"plots": [{"rect": [0.5, 0.5, 2, 2]}]}}}})
    failed = []
    fig, paths = to_figure(
        "1",
        layout["figs"]["1"],
        {1: {"A": {"plots": ["img.png"]}}},
        str(tmp_path / "figs"),
        root=str(tmp_path),
        edits_path=str(edits_path),
        failed=failed,
    )
    plt.close(fig)
    ## the figure saved (the plot unedited), the failed edit collected
    assert all((tmp_path / "figs" / f"fig1.{e}").exists() for e in ["png", "svg"])
    assert len(failed) == 1 and failed[0].startswith(
        "figure 1: img.png: its edit failed: ImportError"
    )
    ## `--figs`: exit 1 after all the figures
    with pytest.raises(
        SystemExit, match="1 plot\\(s\\) not drawn or edit\\(s\\) failed"
    ):
        exit_figs_failed(failed)
    exit_figs_failed([])
