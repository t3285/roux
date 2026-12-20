"""Step (Python): the cumulative sum of the values, as a line plot."""

from pathlib import Path


def run(input_path: str, output_path: str) -> None:
    """Writes `<output_path stem>.png` and the stats at `output_path` (`<insight>.stats.yaml`)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd
    import yaml

    values = pd.read_csv(input_path)["value"]
    cumsum = values.cumsum()

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(2, 2))
    ax.plot(range(len(cumsum)), cumsum, "-")
    ax.set(xlabel="index", ylabel="cumulative sum")
    fig.savefig(out.with_name(out.name.split(".")[0] + ".png"), dpi=72, bbox_inches="tight")
    plt.close(fig)
    out.write_text(yaml.safe_dump({"n": int(len(values)), "total": int(cumsum.iloc[-1])}))
