# /// script
# requires-python = ">=3.10"
# dependencies = ["pandas", "matplotlib"]
# ///
"""Plot AFL++ edge coverage per power schedule from out_exp/NN_<schedule>/.

Usage:
    uv run scripts/plot_coverage.py out_exp results

Writes coverage_time.png, coverage_execs.png and final_edges.csv to the
output directory. Each run is drawn as a thin line; the bold line is the
median of the runs of one schedule, computed on a common grid by forward
fill (edges_found never decreases, so the last value at or before a grid
point is the run's value there). Grid points before a run's first row are
left empty, and the median is only drawn where every run has data.
"""

import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import numpy.typing as npt
import pandas as pd
from matplotlib.ticker import FuncFormatter

matplotlib.use("Agg")  # no figure exists yet, so switching after import is safe

DURATION_S = 3600
TIME_GRID = np.arange(60, DURATION_S + 1, 10, dtype=float)
COLORS = {"explore": "#2a78d6", "fast": "#eb6834"}
FINAL_COLS = ["edges_found", "total_execs", "saved_crashes", "saved_hangs"]
RUN_DIR = re.compile(r"^(\d+)_(.+)$")

FloatArray = npt.NDArray[np.float64]
TickFormat = Callable[[float, int | None], str]


@dataclass(frozen=True)
class Run:
    run: int
    schedule: str
    df: pd.DataFrame

    def col(self, name: str) -> FloatArray:
        return np.asarray(self.df[name], dtype=np.float64)


def read_plot_data(path: Path) -> pd.DataFrame:
    with open(path) as f:
        header = f.readline()
    if not header.startswith("#"):
        raise ValueError(f"{path}: first line is not a '#' header")
    names = [c.strip() for c in header.lstrip("#").split(",")]
    df = pd.read_csv(
        path, comment="#", header=None, names=names, skipinitialspace=True
    )
    return df.drop(columns=["map_size"])


def load_runs(exp_dir: Path) -> list[Run]:
    runs: list[Run] = []
    for d in sorted(exp_dir.iterdir()):
        m = RUN_DIR.match(d.name)
        if not d.is_dir() or not m:
            continue
        df = read_plot_data(d / "default" / "plot_data")
        run = int(m.group(1))
        schedule = m.group(2)
        assert schedule in COLORS, f"run {run}: no color for schedule {schedule}"
        for col in ("relative_time", "edges_found", "total_execs"):
            assert df[col].is_monotonic_increasing, f"run {run}: {col} decreases"
        last_t = int(df["relative_time"].iloc[-1])
        assert last_t == DURATION_S, f"run {run}: last relative_time {last_t}"
        runs.append(Run(run, schedule, df))
    if not runs:
        raise SystemExit(f"no NN_<schedule> run directories in {exp_dir}")
    return sorted(runs, key=lambda r: r.run)


def forward_fill(x: FloatArray, y: FloatArray, grid: FloatArray) -> FloatArray:
    """Value of the last (x, y) row with x <= g, NaN before the first row."""
    idx = np.searchsorted(x, grid, side="right") - 1
    out = y[np.clip(idx, 0, None)]
    out[idx < 0] = np.nan
    return out


def at_cut(run: Run, cut: float) -> float:
    """edges_found of one run at total_execs == cut (the exec plot's cut)."""
    grid = np.array([cut], dtype=np.float64)
    filled = forward_fill(run.col("total_execs"), run.col("edges_found"), grid)
    value = float(filled[0])
    assert not np.isnan(value), f"run {run.run}: no data at {cut:,.0f} execs"
    return value


def median_curve(runs: Sequence[Run], xcol: str, grid: FloatArray) -> FloatArray:
    filled = np.vstack(
        [forward_fill(r.col(xcol), r.col("edges_found"), grid) for r in runs]
    )
    # NaN wherever any run has no data yet.
    return np.median(filled, axis=0)


def plot(
    runs: Sequence[Run],
    xcol: str,
    grid: FloatArray,
    xlabel: str,
    out_path: Path,
    xticks: Sequence[float],
    xfmt: TickFormat,
    xlim: tuple[float, float] | None = None,
    cut: float | None = None,
) -> None:
    fig, ax = plt.subplots(figsize=(9, 5.5), dpi=150)
    labels: list[tuple[float, float, str]] = []
    for schedule, color in COLORS.items():
        group = [r for r in runs if r.schedule == schedule]
        if not group:
            continue
        for r in group:
            _ = ax.plot(
                r.col(xcol), r.col("edges_found"),
                color=color, lw=0.8, alpha=0.45, drawstyle="steps-post",
            )
        med = median_curve(group, xcol, grid)
        _ = ax.plot(
            grid, med, color=color, lw=2.4, drawstyle="steps-post",
            label=f"{schedule} (median of {len(group)} runs)",
        )
        last = int(np.flatnonzero(~np.isnan(med))[-1])
        labels.append((float(med[last]), float(grid[last]), schedule))
    # Direct labels at the end of each median; push apart if they collide.
    labels.sort()
    for i, (y, x, schedule) in enumerate(labels):
        dy = 0
        if len(labels) == 2 and labels[1][0] - labels[0][0] < 30:
            dy = -6 if i == 0 else 6
        _ = ax.annotate(
            f"{schedule} {y:.0f}", (x, y), xytext=(4, dy),
            textcoords="offset points", va="center", fontsize=9,
            color="#333333",
        )
    if cut is not None:
        _ = ax.axvline(cut, color="#888888", lw=0.8, ls="--")
        _ = ax.annotate(
            f"median cut at shortest run ({cut / 1e6:.1f}M execs)",
            (cut, 1), xycoords=("data", "axes fraction"), xytext=(-4, -4),
            textcoords="offset points", ha="right", va="top", fontsize=8,
            color="#555555",
        )
    ax.set_xscale("log")
    if xlim is not None:
        _ = ax.set_xlim(*xlim)
    _ = ax.set_xticks(xticks)
    ax.xaxis.set_major_formatter(FuncFormatter(xfmt))
    ax.xaxis.set_minor_formatter(FuncFormatter(fmt_blank))
    _ = ax.set_xlabel(xlabel)
    _ = ax.set_ylabel("edges_found")
    ax.grid(True, which="major", color="#e5e5e5", lw=0.6)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    _ = ax.legend(loc="lower right", frameon=False)
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def fmt_blank(_v: float, _pos: int | None) -> str:
    return ""


def fmt_seconds(v: float, _pos: int | None) -> str:
    return f"{v:g}"


def fmt_millions(v: float, _pos: int | None) -> str:
    return f"{v / 1e6:g}M"


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    exp_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    runs = load_runs(exp_dir)

    plot(
        runs, "relative_time", TIME_GRID, "time (s, log scale)",
        out_dir / "coverage_time.png",
        xticks=[60, 120, 300, 600, 1200, 1800, 3600],
        xfmt=fmt_seconds, xlim=(60, DURATION_S * 1.05),
    )

    first = max(float(r.col("total_execs")[0]) for r in runs)
    last = min(float(r.col("total_execs")[-1]) for r in runs)
    exec_grid: FloatArray = np.geomspace(first, last, 400, dtype=np.float64)
    exec_grid[-1] = last  # geomspace may round just past the endpoint
    plot(
        runs, "total_execs", exec_grid, "total_execs (log scale)",
        out_dir / "coverage_execs.png",
        xticks=[3e5, 1e6, 3e6, 1e7, 3e7],
        xfmt=fmt_millions, cut=last,
    )

    final = pd.DataFrame(
        [
            {"run": r.run, "schedule": r.schedule}
            | {c: int(r.df[c].iloc[-1]) for c in FINAL_COLS}
            | {"edges_at_cut": int(at_cut(r, last))}
            for r in runs
        ]
    )
    final.to_csv(out_dir / "final_edges.csv", index=False)
    print(final.to_string(index=False))
    print(f"median exec axis cut at {last:,.0f} execs")


if __name__ == "__main__":
    main()
