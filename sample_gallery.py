from __future__ import annotations

import argparse
import math
import sys

import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ternary_chart.gallery import ChartSpec, TernaryGalleryWindow  # noqa: E402

SQRT3_HALF = math.sqrt(3.0) / 2.0


def _make_series(
    seed: int,
    n_per_series: int = 40,
) -> dict[str, dict[str, list[float]]]:
    rng = np.random.default_rng(seed)
    centers = [
        ("Series 1", (12.0, 4.0, 4.0)),
        ("Series 2", (4.0, 12.0, 4.0)),
        ("Series 3", (4.0, 4.0, 12.0)),
    ]
    out: dict[str, dict[str, list[float]]] = {}
    for name, alpha in centers:
        s = rng.dirichlet(alpha, size=n_per_series)
        b_pct = s[:, 1] * 100.0
        c_pct = s[:, 2] * 100.0
        out[name] = {
            "X": (b_pct + 0.5 * c_pct).tolist(),
            "Y": (c_pct * SQRT3_HALF).tolist(),
        }
    return out


def _build_charts(
    *,
    double: bool,
    matrix: bool,
    split_legend: bool = False,
) -> dict[str, ChartSpec]:
    items = [
        ("A-1", "Row_Alpha_LongLabel", "1", 101),
        ("A-3", "Row_Alpha_LongLabel", "3", 103),
        ("B-1", "Row_Beta_LongLabel", "1", 201),
        ("B-2", "Row_Beta_LongLabel", "2", 202),
        ("C-3", "Row_Gamma_LongLabel", "3", 303),
    ]
    charts: dict[str, ChartSpec] = {}
    for key, row, col, seed in items:
        if double:
            spec: ChartSpec = {
                "serieses_abc": _make_series(seed),
                "serieses_cda": _make_series(seed + 50),
                "info": {
                    "text": f"Condition: {key}\nMode: Double",
                    "fontsize": 10,
                    "color": "#0F2B3C",
                },
                "vertices": ("A", "B", "C", "D"),
                "vertex_descriptions": {
                    "A": "Component 1",
                    "B": "Component 2",
                    "C": "Component 3",
                    "D": "Component 4",
                },
            }
        else:
            spec = {
                "serieses": _make_series(seed),
                "info": {
                    "text": f"Condition: {key}\nUnit: %",
                    "fontsize": 10,
                    "color": "#0F2B3C",
                },
                "vertices": ("A", "B", "C"),
                "vertex_descriptions": {
                    "A": "Component 1",
                    "B": "Component 2",
                    "C": "Component 3",
                },
            }
        if split_legend:
            spec["legend_groups"] = [["Series 1", "Series 2"], ["Series 3"]]
        if matrix:
            spec["row"] = row
            spec["col"] = col
        charts[key] = spec
    return charts


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview TernaryGalleryWindow.")
    parser.add_argument(
        "--double",
        action="store_true",
        help="Show double ternary charts instead of single ternary charts.",
    )
    parser.add_argument(
        "--grid",
        action="store_true",
        help="Use simple wrapping grid layout instead of row/col matrix layout.",
    )
    parser.add_argument(
        "--split-legend",
        action="store_true",
        help="Split legend into two independent boxes via legend_groups.",
    )
    args = parser.parse_args()

    app = QApplication(sys.argv)
    charts = _build_charts(
        double=args.double,
        matrix=not args.grid,
        split_legend=args.split_legend,
    )

    if args.grid:
        win = TernaryGalleryWindow(
            charts,
            columns=3,
            card_width=440 if args.double else 340,
            window_title="Ternary Gallery Demo (Grid)",
        )
    else:
        win = TernaryGalleryWindow(
            charts,
            row_order=[
                "Row_Alpha_LongLabel",
                "Row_Beta_LongLabel",
                "Row_Gamma_LongLabel",
            ],
            col_order=["1", "2", "3"],
            card_width=440 if args.double else 340,
            window_title="Ternary Gallery Demo (Matrix)",
        )
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
