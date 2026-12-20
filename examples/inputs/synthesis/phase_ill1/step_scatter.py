"""Step (Python): a scatter plot of the points and the slope of their linear fit."""

from pathlib import Path


def run(input_path: str, output_path: str, scale: float = 1.0) -> None:
    """Writes `<output_path stem>.png` and the stats at `output_path` (`<insight>.stats.yaml`)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd
    import yaml

    data = pd.read_csv(input_path)
    data["y"] = data["y"] * scale
    slope, intercept = np.polyfit(data["x"], data["y"], 1)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(2, 2))
    ax.plot(data["x"], data["y"], "o")
    ax.plot(data["x"], slope * data["x"] + intercept, "-")
    ax.set(xlabel="x", ylabel="y")
    fig.savefig(out.with_name(out.name.split(".")[0] + ".png"), dpi=72, bbox_inches="tight")
    plt.close(fig)
    out.write_text(yaml.safe_dump({"n": len(data), "slope": round(float(slope), 4)}))
