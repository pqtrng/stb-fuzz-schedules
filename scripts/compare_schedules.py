# /// script
# requires-python = ">=3.10"
# dependencies = ["pandas", "scipy"]
# ///
"""Compare the fast and explore schedules on final_edges.csv.

Usage:
    uv run scripts/compare_schedules.py results/final_edges.csv results

For each metric (edges_found at 3600 s, edges_at_cut at the exec-axis cut)
reports n and median per schedule, the two-sided exact Mann-Whitney U of
fast vs explore, its p-value, and the Vargha-Delaney A12 of fast vs explore
(counted pair by pair). Writes stats.csv to the output directory.
"""

import sys
from math import comb
from pathlib import Path

import pandas as pd
from scipy.stats import mannwhitneyu

METRICS = ["edges_found", "edges_at_cut"]
A, B = "fast", "explore"


def a12(a: list[int], b: list[int]) -> float:
    """P(random a beats random b), ties counted as half a win."""
    wins = sum(x > y for x in a for y in b)
    ties = sum(x == y for x in a for y in b)
    return (wins + 0.5 * ties) / (len(a) * len(b))


def compare(df: pd.DataFrame, metric: str) -> dict[str, object]:
    a = [int(v) for v in df.loc[df["schedule"] == A, metric]]
    b = [int(v) for v in df.loc[df["schedule"] == B, metric]]
    ties = sorted(set(a) & set(b))
    if ties:
        raise SystemExit(f"{metric}: tied values {ties}; exact p is not valid")
    res = mannwhitneyu(a, b, alternative="two-sided", method="exact")
    u, p = float(res.statistic), float(res.pvalue)
    effect = a12(a, b)
    n_pairs = len(a) * len(b)
    assert effect == u / n_pairs, f"{metric}: A12 {effect} != U/{n_pairs} {u}"
    # Smallest two-sided exact p: one group beats the other in every pair.
    p_min = 2 / comb(len(a) + len(b), len(a))
    assert p >= p_min, f"{metric}: p {p} below minimum {p_min}"
    return {
        "metric": metric,
        f"n_{A}": len(a),
        f"n_{B}": len(b),
        f"median_{A}": float(pd.Series(a).median()),
        f"median_{B}": float(pd.Series(b).median()),
        "U": u,
        "p": p,
        f"A12_{A}_vs_{B}": effect,
    }


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    csv_path, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(csv_path)
    stats = pd.DataFrame([compare(df, m) for m in METRICS])
    stats.to_csv(out_dir / "stats.csv", index=False, float_format="%.4g")
    print(stats.to_string(index=False, float_format="{:.4g}".format))


if __name__ == "__main__":
    main()
