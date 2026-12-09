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


def test_label_to_name():
    from roux.lib.str import label_to_name

    assert label_to_name("Pancancer survey") == "pancancer_survey"
    assert label_to_name(r"$\mathit{UGT2A1}$") == "ugt2a1"
    assert label_to_name("Fraction $>$0.5") == "fraction_gt_0_5"
    assert label_to_name(r"$\Delta$PSI ($\geq$10%)") == "delta_psi_ge_10_pct"
    assert label_to_name("$>$") == "gt"  ## a symbol named
    with pytest.raises(ValueError):
        label_to_name("--")


def test_to_figure_titles(tmp_path):
    """The titles: the labels of to_pub.cfg by default; a layout title overrides, `title: ''` removes."""
    import matplotlib.pyplot as plt

    from roux.workflow.figs import to_figure
    from roux.workflow.figs_layout import get_layout, get_title_defaults, to_yaml

    _png(tmp_path / "img.png")
    figs = {
        1: {
            "label": "Figure one",
            "A": {"label": "Panel A", "labels": ["Plot A"], "plots": ["img.png"]},
            "B": {
                "label": "Panel B",
                "labels": ["Plot B1", "Plot B2"],
                "plots": ["img.png", "img.png"],
            },
        }
    }
    assert get_title_defaults(figs) == {
        "1": {
            "ptitles": {"A": "Panel A", "B": "Panel B"},
            "titles": {"A": "Plot A", "B1": "Plot B1", "B2": "Plot B2"},
        }
    }
    raw = {
        "figs": {
            1: {
                "label": "pasted",  ## not a panel
                "A": {"plots": [{"rect": [0.5, 0.5, 2, 2]}]},  ## the defaults
                "B": {
                    "title": "",  ## no panel title
                    "plots": [
                        {"rect": [3, 0.5, 2, 2], "title": "Mine"},
                        {"rect": [5.5, 0.5, 2, 2], "title": ""},
                    ],
                },
            }
        }
    }
    layout = get_layout(raw)
    assert list(layout["figs"]["1"]["panels"]) == ["A", "B"]
    ## saved: only the titles set (also '')
    y = to_yaml(layout)
    assert 'title: "Mine"' in y and y.count('title: ""') == 2 and "Panel A" not in y
    fig, _ = to_figure(
        "1", layout["figs"]["1"], figs, str(tmp_path / "figs"), root=str(tmp_path)
    )
    texts = [t.get_text() for t in fig.texts]
    plt.close(fig)
    assert {"Panel A", "Plot A", "Mine"} <= set(texts)
    assert not {"Panel B", "Plot B1", "Plot B2"} & set(texts)
