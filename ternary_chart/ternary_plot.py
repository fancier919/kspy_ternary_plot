from __future__ import annotations

import importlib
import io
import json
import math
import re
import shutil
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from weakref import WeakKeyDictionary

import matplotlib.image as mpimg
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.image import AxesImage
from matplotlib.legend import Legend
from matplotlib.text import Text
from numpy.typing import NDArray

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "config.json"
USER_CONFIG_PATH = Path.home() / ".plt_ternary" / "config.json"
SQRT3 = math.sqrt(3.0)
TRIANGLE_HEIGHT = 100.0 * SQRT3 / 2.0  # 86.60254037844386
GENERIC_FONT_FAMILIES = {"sans-serif", "serif", "monospace", "cursive", "fantasy"}
_SVG_NS = "http://www.w3.org/2000/svg"


@dataclass
class _SvgOverlay:
    ax: Axes
    svg_bytes: bytes
    position: tuple[float, float]
    width: float | None
    height: float | None
    coords: Literal["axes", "data"]
    anchor: tuple[float, float]
    alpha: float
    zorder: float
    render_width: int
    materialized: bool = False


_PENDING_SVG_OVERLAYS: WeakKeyDictionary[Figure, list[_SvgOverlay]] = (
    WeakKeyDictionary()
)


def _should_rasterize_points(total_points: int, cfg: dict[str, Any]) -> bool:
    """Decide whether plotted data points should be rasterized for SVG output."""
    plot_cfg = cfg.get("plot", {})
    mode = str(plot_cfg.get("rasterize_mode", "auto")).lower()
    if mode == "always":
        return True
    if mode == "never":
        return False
    if mode == "auto":
        threshold = int(plot_cfg.get("rasterize_threshold", 500))
        return total_points >= threshold
    raise ValueError(
        f"Unsupported plot.rasterize_mode '{mode}'. "
        "Expected 'auto', 'always', or 'never'."
    )


@lru_cache(maxsize=1)
def _get_installed_fonts() -> frozenset[str]:
    """Return cached set of font family names known to matplotlib."""
    return frozenset(f.name for f in font_manager.fontManager.ttflist)


def _resolve_font_family(
    font_family: str | list[str] | None,
) -> str | list[str] | None:
    """Filter configured font names to those installed in matplotlib."""
    if not font_family:
        return None
    candidates = [font_family] if isinstance(font_family, str) else list(font_family)
    installed = _get_installed_fonts()
    resolved = [
        name
        for name in candidates
        if name in installed or name in GENERIC_FONT_FAMILIES
    ]
    return resolved or None


def _get_renderer(fig: Figure) -> Any:
    """Obtain a matplotlib renderer without triggering a full canvas draw."""
    canvas = fig.canvas
    get_renderer = getattr(canvas, "get_renderer", None)
    if callable(get_renderer):
        return get_renderer()
    canvas.draw()
    get_renderer_after = getattr(canvas, "get_renderer", None)
    if callable(get_renderer_after):
        return get_renderer_after()
    raise RuntimeError("Could not obtain a renderer from the matplotlib canvas.")


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge override dict into a copy of base dict."""
    merged = dict(base)
    for key, value in override.items():
        base_value = merged.get(key)
        if isinstance(base_value, dict) and isinstance(value, dict):
            merged[key] = _deep_merge(base_value, value)
        else:
            merged[key] = value
    return merged


def init_user_config(*, overwrite: bool = False) -> Path:
    """Copy the bundled default config.json to USER_CONFIG_PATH.

    Args:
        overwrite: Overwrite if USER_CONFIG_PATH already exists.

    Returns:
        Path to USER_CONFIG_PATH.
    """
    USER_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if overwrite or not USER_CONFIG_PATH.exists():
        shutil.copy2(DEFAULT_CONFIG_PATH, USER_CONFIG_PATH)
    return USER_CONFIG_PATH


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load chart configuration from JSON with user-config fallback.

    Resolution order when config_path is omitted:
    1. USER_CONFIG_PATH (~/.plt_ternary/config.json) if it exists
    2. Bundled DEFAULT_CONFIG_PATH

    User/custom settings are deep-merged on top of the bundled defaults,
    so partial config files are also valid.
    """
    with DEFAULT_CONFIG_PATH.open("r", encoding="utf-8") as f:
        default_cfg: dict[str, Any] = json.load(f)

    if config_path:
        target = Path(config_path)
        with target.open("r", encoding="utf-8") as f:
            override_cfg: dict[str, Any] = json.load(f)
        return _deep_merge(default_cfg, override_cfg)

    if USER_CONFIG_PATH.exists():
        with USER_CONFIG_PATH.open("r", encoding="utf-8") as f:
            user_cfg: dict[str, Any] = json.load(f)
        return _deep_merge(default_cfg, user_cfg)

    return default_cfg


def _draw_triangle_base(
    ax: Axes,
    vertices: tuple[str, str, str],
    cfg: dict[str, Any],
) -> None:
    """Draw equilateral triangle frame (0..100%), dashed grid, ticks, and labels."""
    tri_cfg = cfg["triangle"]
    grid_cfg = cfg["grid"]
    tick_cfg = cfg["ticks"]
    vert_cfg = cfg["vertices"]

    # Equilateral triangle vertices in % units:
    # A (bottom-left) = (0, 0), B (bottom-right) = (100, 0), C (top) = (50, 50*sqrt(3))
    v_a = (0.0, 0.0)
    v_b = (100.0, 0.0)
    v_c = (50.0, TRIANGLE_HEIGHT)

    # Outer triangle edges
    ax.plot(
        [v_a[0], v_b[0], v_c[0], v_a[0]],
        [v_a[1], v_b[1], v_c[1], v_a[1]],
        color=tri_cfg["edge_color"],
        linewidth=tri_cfg["edge_linewidth"],
        zorder=2,
    )

    grid_steps = grid_cfg["steps"]
    tick_steps = tick_cfg.get("steps", grid_steps)
    tick_len = tick_cfg["mark_length"]
    label_offset = tick_cfg["label_offset"]
    show_marks = tick_cfg.get("show_marks", True)

    # Unit direction vectors for tick extensions (extending each grid line outward)
    # Bottom edge (B ticks): extend B-constant line downward-left (-0.5, -sqrt(3)/2)
    vec_bottom = (-0.5, -SQRT3 / 2.0)
    # Right edge (C ticks): extend C-constant horizontal line rightward (+1, 0)
    vec_right = (1.0, 0.0)
    # Left edge (A ticks): extend A-constant line upward-left (-0.5, +sqrt(3)/2)
    vec_left = (-0.5, SQRT3 / 2.0)

    # --- Dashed Grid Lines ---
    for t in grid_steps:
        # 1. C = t% (horizontal line from left edge to right edge)
        p_left_c = (t * 0.5, t * SQRT3 / 2.0)
        p_right_c = (100.0 - t * 0.5, t * SQRT3 / 2.0)
        ax.plot(
            [p_left_c[0], p_right_c[0]],
            [p_left_c[1], p_right_c[1]],
            color=grid_cfg["color"],
            linewidth=grid_cfg["linewidth"],
            linestyle=grid_cfg["linestyle"],
            alpha=grid_cfg["alpha"],
            zorder=1,
        )

        # 2. A = t% (line from bottom edge at x=100-t to left edge at C=100-t)
        p_bottom_a = (100.0 - t, 0.0)
        p_left_a = ((100.0 - t) * 0.5, (100.0 - t) * SQRT3 / 2.0)
        ax.plot(
            [p_bottom_a[0], p_left_a[0]],
            [p_bottom_a[1], p_left_a[1]],
            color=grid_cfg["color"],
            linewidth=grid_cfg["linewidth"],
            linestyle=grid_cfg["linestyle"],
            alpha=grid_cfg["alpha"],
            zorder=1,
        )

        # 3. B = t% (line from bottom edge at x=t to right edge at C=100-t)
        p_bottom_b = (float(t), 0.0)
        p_right_b = (50.0 + t * 0.5, (100.0 - t) * SQRT3 / 2.0)
        ax.plot(
            [p_bottom_b[0], p_right_b[0]],
            [p_bottom_b[1], p_right_b[1]],
            color=grid_cfg["color"],
            linewidth=grid_cfg["linewidth"],
            linestyle=grid_cfg["linestyle"],
            alpha=grid_cfg["alpha"],
            zorder=1,
        )

    # --- Ticks & Labels ---
    label_dist = (tick_len if show_marks else 0.0) + label_offset
    for t in tick_steps:
        p_bottom_b = (float(t), 0.0)
        p_right_c = (100.0 - t * 0.5, t * SQRT3 / 2.0)
        p_left_a = ((100.0 - t) * 0.5, (100.0 - t) * SQRT3 / 2.0)

        # Bottom edge: B = t% at (t, 0), extended along vec_bottom
        if show_marks:
            ax.plot(
                [p_bottom_b[0], p_bottom_b[0] + vec_bottom[0] * tick_len],
                [p_bottom_b[1], p_bottom_b[1] + vec_bottom[1] * tick_len],
                color=tick_cfg["mark_color"],
                linewidth=tick_cfg["mark_linewidth"],
                zorder=3,
            )
        ax.text(
            p_bottom_b[0] + vec_bottom[0] * label_dist,
            p_bottom_b[1] + vec_bottom[1] * label_dist,
            str(t),
            fontsize=tick_cfg["fontsize"],
            color=tick_cfg["color"],
            ha="center",
            va="center",
        )

        # Right edge: C = t% at p_right_c, extended along vec_right
        if show_marks:
            ax.plot(
                [p_right_c[0], p_right_c[0] + vec_right[0] * tick_len],
                [p_right_c[1], p_right_c[1] + vec_right[1] * tick_len],
                color=tick_cfg["mark_color"],
                linewidth=tick_cfg["mark_linewidth"],
                zorder=3,
            )
        ax.text(
            p_right_c[0] + vec_right[0] * label_dist,
            p_right_c[1] + vec_right[1] * label_dist,
            str(t),
            fontsize=tick_cfg["fontsize"],
            color=tick_cfg["color"],
            ha="center",
            va="center",
        )

        # Left edge: A = t% at p_left_a, extended along vec_left
        if show_marks:
            ax.plot(
                [p_left_a[0], p_left_a[0] + vec_left[0] * tick_len],
                [p_left_a[1], p_left_a[1] + vec_left[1] * tick_len],
                color=tick_cfg["mark_color"],
                linewidth=tick_cfg["mark_linewidth"],
                zorder=3,
            )
        ax.text(
            p_left_a[0] + vec_left[0] * label_dist,
            p_left_a[1] + vec_left[1] * label_dist,
            str(t),
            fontsize=tick_cfg["fontsize"],
            color=tick_cfg["color"],
            ha="center",
            va="center",
        )

    # Vertex labels (A: bottom-left, B: bottom-right, C: top)
    label_a, label_b, label_c = vertices
    ax.text(
        v_a[0] - vert_cfg["offset_left"],
        v_a[1],
        label_a,
        fontsize=vert_cfg["fontsize"],
        fontweight=vert_cfg["fontweight"],
        color=vert_cfg["color"],
        ha="right",
        va="center",
    )
    ax.text(
        v_b[0] + vert_cfg["offset_right"],
        v_b[1],
        label_b,
        fontsize=vert_cfg["fontsize"],
        fontweight=vert_cfg["fontweight"],
        color=vert_cfg["color"],
        ha="left",
        va="center",
    )
    ax.text(
        v_c[0],
        v_c[1] + vert_cfg["offset_top"],
        label_c,
        fontsize=vert_cfg["fontsize"],
        fontweight=vert_cfg["fontweight"],
        color=vert_cfg["color"],
        ha="center",
        va="bottom",
    )


def _plot_series(
    ax: Axes,
    serieses: dict[str, dict[str, list[float]]] | None,
    cfg: dict[str, Any],
) -> bool:
    """Plot series using marker styles defined in config."""
    series_map = serieses or {}
    if not series_map:
        return False

    styles = cfg["series_styles"]
    if len(styles) < len(series_map):
        raise ValueError(
            f"Config defines only {len(styles)} series_styles, "
            f"but {len(series_map)} series were provided."
        )

    total_points = sum(len(coords.get("X", [])) for coords in series_map.values())
    rasterized = _should_rasterize_points(total_points, cfg)

    for idx, (name, coords) in enumerate(series_map.items()):
        xs = coords.get("X", []) if coords else []
        ys = coords.get("Y", []) if coords else []
        if len(xs) != len(ys):
            raise ValueError(
                f"Series '{name}' has mismatched lengths: "
                f"len(X)={len(xs)}, len(Y)={len(ys)}."
            )

        style = styles[idx]
        ax.plot(
            xs,
            ys,
            label=name,
            linestyle="none",
            marker=style["marker"],
            markersize=style["markersize"],
            markerfacecolor=style["facecolor"],
            markeredgecolor=style["edgecolor"],
            markeredgewidth=style["edgewidth"],
            alpha=style.get("alpha", 1.0),
            zorder=5,
            rasterized=rasterized,
        )
    return True


def _draw_info_box(
    ax: Axes,
    info: dict[str, str | float] | None,
    cfg: dict[str, Any],
) -> None:
    """Draw the information text box."""
    if not info:
        return

    text = str(info.get("text", ""))
    if not text:
        return

    box_cfg = cfg["info_box"]
    fontsize = info.get("fontsize", box_cfg["fontsize"])
    color = str(info.get("color", box_cfg["color"]))
    text_kwargs: dict[str, Any] = {
        "transform": ax.transAxes,
        "fontsize": fontsize,
        "color": color,
        "ha": box_cfg.get("ha", "left"),
        "va": box_cfg.get("va", "top"),
        "bbox": {
            "boxstyle": f"square,pad={box_cfg['pad']}",
            "facecolor": box_cfg["facecolor"],
            "edgecolor": box_cfg["edgecolor"],
            "linewidth": box_cfg["linewidth"],
        },
        "zorder": 10,
    }
    if "fontfamily" in info:
        text_kwargs["fontfamily"] = info["fontfamily"]

    ax.text(
        box_cfg["x"],
        box_cfg["y"],
        text,
        **text_kwargs,
    )


def _draw_vertex_box(
    ax: Axes,
    vertex_descriptions: dict[str, str] | tuple[str, ...] | None,
    vertices: tuple[str, ...],
    cfg: dict[str, Any],
) -> Text | None:
    """Draw the top-right vertex description box (e.g. A: Component 1)."""
    if not vertex_descriptions:
        return None

    if isinstance(vertex_descriptions, dict):
        lines = [f"{k}: {v}" for k, v in vertex_descriptions.items()]
    else:
        lines = [
            f"{k}: {v}"
            for k, v in zip(vertices, vertex_descriptions, strict=True)
        ]

    text = "\n".join(lines)
    if not text:
        return None

    vbox_cfg = cfg.get("vertex_box", {})
    x = vbox_cfg.get("x", 0.97)
    y = vbox_cfg.get("y", 0.96)
    fontsize = vbox_cfg.get("fontsize", 9.5)
    color = vbox_cfg.get("color", "#111111")
    frameon = vbox_cfg.get("frameon", True)

    text_kwargs: dict[str, Any] = {
        "transform": ax.transAxes,
        "fontsize": fontsize,
        "color": color,
        "ha": "right",
        "va": "top",
        "multialignment": "left",
        "zorder": 10,
    }
    if frameon:
        text_kwargs["bbox"] = {
            "boxstyle": f"square,pad={vbox_cfg.get('pad', 0.5)}",
            "facecolor": vbox_cfg.get("facecolor", "#FFFFFF"),
            "edgecolor": vbox_cfg.get("edgecolor", "#0F2B3C"),
            "linewidth": vbox_cfg.get("linewidth", 1.0),
        }

    return ax.text(x, y, text, **text_kwargs)


LegendGroups = Sequence[Sequence[str]] | Mapping[str, Sequence[str]]


def _build_legend_box(
    ax: Axes,
    handles: Sequence[Any],
    labels: Sequence[str],
    leg_cfg: dict[str, Any],
    *,
    anchor_x: float,
    anchor_y: float,
    title_override: str | None = None,
) -> Legend:
    """Create a styled matplotlib Legend box."""
    title = title_override if title_override is not None else leg_cfg.get("title")
    legend = ax.legend(
        handles,
        labels,
        loc=leg_cfg["loc"],
        bbox_to_anchor=(anchor_x, anchor_y),
        borderaxespad=0.0,
        fontsize=leg_cfg["fontsize"],
        title=title,
        frameon=leg_cfg["frameon"],
        fancybox=leg_cfg["fancybox"],
        facecolor=leg_cfg["facecolor"],
        edgecolor=leg_cfg["edgecolor"],
        framealpha=leg_cfg["framealpha"],
        borderpad=leg_cfg["borderpad"],
        handlelength=leg_cfg.get("handlelength", 0.8),
        handletextpad=leg_cfg.get("handletextpad", 0.4),
    )
    if leg_cfg["frameon"]:
        legend.get_frame().set_linewidth(leg_cfg["linewidth"])
        legend.set_zorder(10)
    return legend


def _draw_legends_and_align(
    ax: Axes,
    fig: Figure,
    has_series: bool,
    cfg: dict[str, Any],
    *,
    vertex_text: Text | None,
    legend_groups: LegendGroups | None,
) -> None:
    """Draw one or two independent legend boxes and align vertex description box."""
    legend_y_override: float | None = None
    vbox_axes = None
    renderer = None
    if vertex_text is not None:
        renderer = _get_renderer(fig)
        bbox_patch = vertex_text.get_bbox_patch()
        if bbox_patch is not None:
            vertex_text.update_bbox_position_size(renderer)
            bbox_disp = bbox_patch.get_window_extent(renderer=renderer)
        else:
            bbox_disp = vertex_text.get_window_extent(renderer=renderer)
        vbox_axes = ax.transAxes.inverted().transform_bbox(bbox_disp)
        gap = cfg.get("vertex_box", {}).get("gap", 0.03)
        legend_y_override = float(vbox_axes.y0) - gap

    if not has_series:
        return

    all_handles, all_labels = ax.get_legend_handles_labels()
    label_to_handle = dict(zip(all_labels, all_handles, strict=True))

    # Build list of (optional_title, handles, labels)
    groups: list[tuple[str | None, list[Any], list[str]]] = []
    if legend_groups is None:
        groups.append((None, list(all_handles), list(all_labels)))
    elif isinstance(legend_groups, Mapping):
        for g_title, names in legend_groups.items():
            gh = [label_to_handle[n] for n in names if n in label_to_handle]
            gl = [n for n in names if n in label_to_handle]
            if gh:
                groups.append((str(g_title), gh, gl))
    else:
        for names in legend_groups:
            gh = [label_to_handle[n] for n in names if n in label_to_handle]
            gl = [n for n in names if n in label_to_handle]
            if gh:
                groups.append((None, gh, gl))

    if not groups:
        return

    leg_cfg = cfg["legend"]
    anchor1_x = float(leg_cfg["bbox_to_anchor"][0])
    anchor1_y = (
        legend_y_override
        if legend_y_override is not None
        else float(leg_cfg["bbox_to_anchor"][1])
    )

    title1, handles1, labels1 = groups[0]
    legend1 = _build_legend_box(
        ax,
        handles1,
        labels1,
        leg_cfg,
        anchor_x=anchor1_x,
        anchor_y=anchor1_y,
        title_override=title1,
    )

    if vertex_text is not None and vbox_axes is not None and renderer is not None:
        leg_disp = legend1.get_window_extent(renderer=renderer)
        leg_axes = ax.transAxes.inverted().transform_bbox(leg_disp)
        if leg_axes.width > vbox_axes.width:
            vertex_text.set_horizontalalignment("left")
            vertex_text.set_x(float(leg_axes.x0))
        else:
            vertex_text.set_horizontalalignment("right")
            vertex_text.set_x(float(leg_axes.x1))

    if len(groups) < 2:
        return

    # Keep legend1 when adding subsequent independent legend boxes
    ax.add_artist(legend1)
    prev_legend = legend1
    leg2_raw = cfg.get("legend2", {})
    leg2_cfg = _deep_merge(leg_cfg, leg2_raw) if isinstance(leg2_raw, dict) else leg_cfg

    for g_idx, (g_title, g_handles, g_labels) in enumerate(groups[1:], start=2):
        custom_anchor = leg2_raw.get("bbox_to_anchor") if g_idx == 2 else None
        if isinstance(custom_anchor, (list, tuple)) and len(custom_anchor) == 2:
            ax2_x = float(custom_anchor[0])
            ax2_y = float(custom_anchor[1])
        else:
            if renderer is None:
                renderer = _get_renderer(fig)
            prev_disp = prev_legend.get_window_extent(renderer=renderer)
            prev_axes = ax.transAxes.inverted().transform_bbox(prev_disp)
            gap2 = float(leg2_cfg.get("gap", 0.03))
            ax2_x = anchor1_x
            ax2_y = float(prev_axes.y0) - gap2

        prev_legend = _build_legend_box(
            ax,
            g_handles,
            g_labels,
            leg2_cfg,
            anchor_x=ax2_x,
            anchor_y=ax2_y,
            title_override=g_title,
        )
        if g_idx < len(groups):
            ax.add_artist(prev_legend)


def _read_svg_bytes(svg: str | Path) -> bytes:
    """Read SVG bytes from a file path or raw SVG XML string."""
    if isinstance(svg, Path):
        return svg.read_bytes()
    if svg.lstrip().startswith("<"):
        return svg.encode("utf-8")
    return Path(svg).read_bytes()


def _render_svg_to_rgba(
    svg_bytes: bytes,
    render_width: int = 512,
) -> NDArray[Any]:
    """Rasterize SVG bytes into an RGBA numpy array (H, W, 4)."""
    try:
        from PySide6.QtCore import QByteArray, Qt
        from PySide6.QtGui import QGuiApplication, QImage, QPainter
        from PySide6.QtSvg import QSvgRenderer

        app = QGuiApplication.instance()
        if app is None:
            app = QGuiApplication([])

        renderer = QSvgRenderer(QByteArray(svg_bytes))
        if not renderer.isValid():
            raise ValueError("Invalid SVG content.")

        default_size = renderer.defaultSize()
        w0 = default_size.width() if default_size.width() > 0 else 100
        h0 = default_size.height() if default_size.height() > 0 else 100
        img_w = max(1, render_width)
        img_h = max(1, round(img_w * (h0 / w0)))

        image = QImage(img_w, img_h, QImage.Format.Format_RGBA8888)
        image.fill(Qt.GlobalColor.transparent)

        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        renderer.render(painter)
        painter.end()

        buf = memoryview(image.constBits())
        arr = (
            np.frombuffer(buf, dtype=np.uint8)
            .reshape((img_h, image.bytesPerLine()))[:, : img_w * 4]
            .reshape((img_h, img_w, 4))
            .copy()
        )
        return arr
    except ImportError:
        pass

    try:
        cairosvg = importlib.import_module("cairosvg")
        png_bytes = cairosvg.svg2png(
            bytestring=svg_bytes,
            output_width=render_width,
        )
        if not isinstance(png_bytes, bytes):
            raise TypeError("cairosvg.svg2png did not return bytes.")
        return mpimg.imread(io.BytesIO(png_bytes), format="png")
    except ImportError as exc:
        raise RuntimeError(
            "Rendering SVG requires PySide6 (QtSvg) or cairosvg."
        ) from exc


def _parse_svg_viewbox(svg_bytes: bytes) -> tuple[float, float, float, float]:
    """Extract (vb_x, vb_y, vb_w, vb_h) from SVG root element."""
    root = ET.fromstring(svg_bytes)
    viewbox = root.attrib.get("viewBox")
    if viewbox:
        parts = [float(p) for p in viewbox.replace(",", " ").split()]
        if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
            return (parts[0], parts[1], parts[2], parts[3])

    def _num(val: str | None, default: float) -> float:
        if not val:
            return default
        m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)", val)
        return float(m.group(1)) if m else default

    w = _num(root.attrib.get("width"), 100.0)
    h = _num(root.attrib.get("height"), 100.0)
    return (0.0, 0.0, w, h)


def _compute_overlay_data_extent(
    ax: Axes,
    position: tuple[float, float],
    width: float | None,
    height: float | None,
    coords: Literal["axes", "data"],
    anchor: tuple[float, float],
    svg_aspect: float,
) -> tuple[float, float, float, float]:
    """Compute (x0, x1, y0, y1) in Axes data coordinates."""
    xlim = ax.get_xlim()
    ylim = ax.get_ylim()
    x_span = xlim[1] - xlim[0]
    y_span = ylim[1] - ylim[0]

    px, py = position
    if coords == "axes":
        cx = xlim[0] + px * x_span
        cy = ylim[0] + py * y_span
        if width is not None and height is not None:
            data_w = float(width) * x_span
            data_h = float(height) * y_span
        elif width is not None:
            data_w = float(width) * x_span
            data_h = data_w * svg_aspect
        elif height is not None:
            data_h = float(height) * y_span
            data_w = data_h / svg_aspect
        else:
            data_w = 0.15 * x_span
            data_h = data_w * svg_aspect
    elif coords == "data":
        cx, cy = px, py
        if width is not None and height is not None:
            data_w = float(width)
            data_h = float(height)
        elif width is not None:
            data_w = float(width)
            data_h = data_w * svg_aspect
        elif height is not None:
            data_h = float(height)
            data_w = data_h / svg_aspect
        else:
            data_w = 15.0
            data_h = data_w * svg_aspect
    else:
        raise ValueError(f"Unsupported coords '{coords}'. Expected 'axes' or 'data'.")

    ax_f, ay_f = anchor
    x0 = cx - data_w * ax_f
    x1 = x0 + data_w
    y0 = cy - data_h * ay_f
    y1 = y0 + data_h
    return (x0, x1, y0, y1)


def _materialize_raster_overlay(overlay: _SvgOverlay) -> AxesImage:
    """Rasterize and attach a pending SVG overlay to its Axes via imshow."""
    rgba = _render_svg_to_rgba(overlay.svg_bytes, render_width=overlay.render_width)
    img_h, img_w = rgba.shape[:2]
    svg_aspect = img_h / img_w

    xlim = overlay.ax.get_xlim()
    ylim = overlay.ax.get_ylim()
    extent = _compute_overlay_data_extent(
        overlay.ax,
        overlay.position,
        overlay.width,
        overlay.height,
        overlay.coords,
        overlay.anchor,
        svg_aspect,
    )
    artist = overlay.ax.imshow(
        rgba,
        extent=extent,
        aspect="equal",
        alpha=overlay.alpha,
        zorder=overlay.zorder,
        interpolation="antialiased",
    )
    overlay.ax.set_xlim(xlim)
    overlay.ax.set_ylim(ylim)
    overlay.materialized = True
    return artist


def _embed_vector_overlays_into_svg_bytes(
    base_svg_bytes: bytes,
    fig: Figure,
    overlays: list[_SvgOverlay],
    pad_inches: float,
) -> bytes:
    """Merge pending SVG overlays as pure vector <g> elements into exported SVG."""
    if not overlays:
        return base_svg_bytes

    renderer = _get_renderer(fig)
    tight_bbox = fig.get_tightbbox(renderer)

    svg_x0_in = float(tight_bbox.x0) - pad_inches
    svg_y1_in = float(tight_bbox.y1) + pad_inches

    ET.register_namespace("", _SVG_NS)
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    base_root = ET.fromstring(base_svg_bytes)

    ordered = sorted(overlays, key=lambda o: o.zorder)
    for ov in ordered:
        if ov.materialized:
            continue
        vb_x, vb_y, vb_w, vb_h = _parse_svg_viewbox(ov.svg_bytes)
        ov_aspect = vb_h / vb_w

        ax = ov.ax
        ax_bbox_in = ax.get_window_extent(renderer).transformed(
            fig.dpi_scale_trans.inverted()
        )
        xlim = ax.get_xlim()
        ylim = ax.get_ylim()
        x_span = xlim[1] - xlim[0]
        y_span = ylim[1] - ylim[0]
        x0, x1, y0, y1 = _compute_overlay_data_extent(
            ax,
            ov.position,
            ov.width,
            ov.height,
            ov.coords,
            ov.anchor,
            ov_aspect,
        )

        u0 = (x0 - xlim[0]) / x_span
        u1 = (x1 - xlim[0]) / x_span
        v0 = (y0 - ylim[0]) / y_span
        v1 = (y1 - ylim[0]) / y_span

        pt_x0 = (float(ax_bbox_in.x0) + u0 * float(ax_bbox_in.width) - svg_x0_in) * 72.0
        pt_x1 = (float(ax_bbox_in.x0) + u1 * float(ax_bbox_in.width) - svg_x0_in) * 72.0
        pt_y_top = (
            svg_y1_in - (float(ax_bbox_in.y0) + v1 * float(ax_bbox_in.height))
        ) * 72.0
        pt_y_bot = (
            svg_y1_in - (float(ax_bbox_in.y0) + v0 * float(ax_bbox_in.height))
        ) * 72.0

        pt_w = pt_x1 - pt_x0
        pt_h = pt_y_bot - pt_y_top
        sx = pt_w / vb_w
        sy = pt_h / vb_h

        transform = f"translate({pt_x0:.2f},{pt_y_top:.2f}) scale({sx:.6f},{sy:.6f})"
        if vb_x != 0.0 or vb_y != 0.0:
            transform += f" translate({-vb_x:.2f},{-vb_y:.2f})"

        attrib: dict[str, str] = {"transform": transform}
        if ov.alpha < 1.0:
            attrib["opacity"] = f"{ov.alpha:.3f}"

        ov_root = ET.fromstring(ov.svg_bytes)
        group = ET.Element(f"{{{_SVG_NS}}}g", attrib)
        for child in list(ov_root):
            group.append(child)
        base_root.append(group)

    out_buf = io.BytesIO()
    ET.ElementTree(base_root).write(
        out_buf,
        encoding="utf-8",
        xml_declaration=True,
    )
    return out_buf.getvalue()


def add_svg_image(
    ax: Axes,
    svg: str | Path,
    position: tuple[float, float],
    *,
    width: float | None = None,
    height: float | None = None,
    coords: Literal["axes", "data"] = "axes",
    anchor: tuple[float, float] = (0.5, 0.5),
    alpha: float = 1.0,
    zorder: float = 8,
    render_width: int = 512,
    mode: Literal["auto", "raster"] = "auto",
) -> AxesImage | None:
    """Place an SVG image (file path or SVG string) at an arbitrary position.

    Args:
        ax: Target Matplotlib Axes.
        svg: Path to an .svg file or raw SVG XML string.
        position: (x, y) placement coordinate.
            - coords="axes": normalized axes coordinates in [0.0, 1.0].
            - coords="data": % coordinates (A=(0, 0), B=(100, 0), C=(50, 50*sqrt(3))).
        width: Display width in the chosen coordinate system (axes fraction or % units).
            If omitted and height is given, computed preserving SVG aspect ratio.
            If both are omitted, defaults to 0.15 (axes) or 15.0 (data).
        height: Display height in the chosen coordinate system.
        coords: Coordinate system for position/width/height ("axes" or "data").
        anchor: Anchor point inside the image in [0.0, 1.0], e.g.
            (0.5, 0.5) center, (0.0, 0.0) bottom-left, (0.0, 1.0) top-left.
        alpha: Opacity (0.0 to 1.0).
        zorder: Drawing order.
        render_width: Rasterization width in pixels (used for PNG/raster export).
        mode: "auto" (default) merges pure vector <g> when saving as .svg and
            rasterizes when saving as .png; "raster" rasterizes immediately.

    Returns:
        AxesImage when mode="raster", otherwise None (deferred until save).
    """
    svg_bytes = _read_svg_bytes(svg)
    overlay = _SvgOverlay(
        ax=ax,
        svg_bytes=svg_bytes,
        position=position,
        width=width,
        height=height,
        coords=coords,
        anchor=anchor,
        alpha=alpha,
        zorder=zorder,
        render_width=render_width,
    )
    if mode == "raster":
        return _materialize_raster_overlay(overlay)

    fig = ax.get_figure()
    if not isinstance(fig, Figure):
        return _materialize_raster_overlay(overlay)
    _PENDING_SVG_OVERLAYS.setdefault(fig, []).append(overlay)
    return None


def create_ternary_chart(
    serieses: dict[str, dict[str, list[float]]] | None = None,
    info: dict[str, str | float] | None = None,
    *,
    vertices: tuple[str, str, str] | None = None,
    vertex_descriptions: dict[str, str] | tuple[str, str, str] | None = None,
    legend_groups: LegendGroups | None = None,
    svg_images: list[dict[str, Any]] | None = None,
    config_path: str | Path | None = None,
    config: dict[str, Any] | None = None,
) -> tuple[Figure, Axes]:
    """Create a ternary plot figure and axes using pre-converted % (X, Y) coordinates.

    Args:
        serieses: Mapping of series name -> {"X": [...], "Y": [...]} in % coordinates
            where A=(0, 0), B=(100, 0), C=(50, 50*sqrt(3)).
            Number of series is limited only by config.json series_styles.
        info: Dictionary for the top-left text box, e.g.
            {"text": "...", "fontsize": 10, "color": "#111111"}.
        vertices: Labels for (bottom-left, bottom-right, top) vertices.
        vertex_descriptions: Optional mapping ({"A": "Component 1", ...})
            or 3-tuple of descriptions displayed above the legend.
        svg_images: Optional list of dicts forwarded to add_svg_image(ax, **item), e.g.
            [{"svg": "logo.svg", "position": (0.04, 0.04), "width": 0.12}].
        config_path: Optional path to a custom JSON config file.
        config: Optional config dict merged on top of loaded config.json
            (overrides only the specified keys).

    Returns:
        Tuple of (Figure, Axes).
    """
    base_cfg = load_config(config_path)
    cfg = _deep_merge(base_cfg, config) if config is not None else base_cfg
    fig_cfg = cfg["figure"]
    font_cfg = cfg.get("font", {})

    rc_params: dict[Any, Any] = {"axes.unicode_minus": False}
    font_family = _resolve_font_family(font_cfg.get("family"))
    if font_family:
        rc_params["font.family"] = font_family

    with plt.rc_context(rc_params):
        figsize = (float(fig_cfg["figsize"][0]), float(fig_cfg["figsize"][1]))
        fig, ax = plt.subplots(
            figsize=figsize,
            dpi=fig_cfg["dpi"],
            facecolor=fig_cfg["facecolor"],
        )
        ax.set_facecolor(fig_cfg["facecolor"])
        ax.set_aspect("equal", adjustable="box")
        ax.set_xlim(*fig_cfg["xlim"])
        ax.set_ylim(*fig_cfg["ylim"])

        # Hide default axis ticks; optionally show outer rectangular border
        ax.set_xticks([])
        ax.set_yticks([])
        border_cfg = fig_cfg["outer_border"]
        for spine in ax.spines.values():
            if border_cfg["enabled"]:
                spine.set_visible(True)
                spine.set_color(border_cfg["color"])
                spine.set_linewidth(border_cfg["linewidth"])
            else:
                spine.set_visible(False)

        resolved_vertices = vertices if vertices is not None else ("A", "B", "C")
        _draw_triangle_base(ax, resolved_vertices, cfg)
        has_series = _plot_series(ax, serieses, cfg)
        _draw_info_box(ax, info, cfg)
        vertex_text = _draw_vertex_box(
            ax, vertex_descriptions, resolved_vertices, cfg
        )

        fig.tight_layout()

        _draw_legends_and_align(
            ax,
            fig,
            has_series,
            cfg,
            vertex_text=vertex_text,
            legend_groups=legend_groups,
        )

        if svg_images:
            for item in svg_images:
                add_svg_image(ax, **item)

    return fig, ax


def _draw_double_triangle_base(
    ax: Axes,
    vertices: tuple[str, str, str, str],
    gap_pct: float,
    cfg: dict[str, Any],
) -> None:
    """Draw double equilateral triangles: ACD (left, inverted) and ABC (right)."""
    tri_cfg = cfg["triangle"]
    grid_cfg = cfg["grid"]
    tick_cfg = cfg["ticks"]
    vert_cfg = cfg["vertices"]

    legacy_edges = tick_cfg.get("show_edges", {})
    default_marks = {
        "ab": True,
        "bc": True,
        "ca": True,
        "cd": True,
        "da": True,
        "ac": False,
    }
    default_labels = {
        "ab": True,
        "bc": True,
        "ca": False,
        "cd": True,
        "da": True,
        "ac": False,
    }
    show_edge_marks = {
        **default_marks,
        **legacy_edges,
        **tick_cfg.get("show_edge_marks", {}),
    }
    show_edge_labels = {
        **default_labels,
        **legacy_edges,
        **tick_cfg.get("show_edge_labels", {}),
    }

    # Right triangle ABC: A=(0,0), B=(100,0), C=(50, H)
    v_a = (0.0, 0.0)
    v_b = (100.0, 0.0)
    v_c = (50.0, TRIANGLE_HEIGHT)

    # Left triangle ACD shifted left by gap_pct:
    # A'=(-gap, 0), C'=(50-gap, H), D=(-50-gap, H)
    g = float(gap_pct)
    v_a_left = (-g, 0.0)
    v_c_left = (50.0 - g, TRIANGLE_HEIGHT)
    v_d = (-50.0 - g, TRIANGLE_HEIGHT)

    for pts in ([v_a, v_b, v_c, v_a], [v_a_left, v_c_left, v_d, v_a_left]):
        ax.plot(
            [p[0] for p in pts],
            [p[1] for p in pts],
            color=tri_cfg["edge_color"],
            linewidth=tri_cfg["edge_linewidth"],
            zorder=2,
        )

    grid_steps = grid_cfg["steps"]
    tick_steps = tick_cfg.get("steps", grid_steps)
    tick_len = tick_cfg["mark_length"]
    label_offset = tick_cfg["label_offset"]
    show_marks = tick_cfg.get("show_marks", True)

    # --- Dashed Grid Lines for ABC (right) ---
    for t in grid_steps:
        # C = t%
        ax.plot(
            [t * 0.5, 100.0 - t * 0.5],
            [t * SQRT3 / 2.0, t * SQRT3 / 2.0],
            color=grid_cfg["color"],
            linewidth=grid_cfg["linewidth"],
            linestyle=grid_cfg["linestyle"],
            alpha=grid_cfg["alpha"],
            zorder=1,
        )
        # A = t%
        ax.plot(
            [100.0 - t, (100.0 - t) * 0.5],
            [0.0, (100.0 - t) * SQRT3 / 2.0],
            color=grid_cfg["color"],
            linewidth=grid_cfg["linewidth"],
            linestyle=grid_cfg["linestyle"],
            alpha=grid_cfg["alpha"],
            zorder=1,
        )
        # B = t%
        ax.plot(
            [float(t), 50.0 + t * 0.5],
            [0.0, (100.0 - t) * SQRT3 / 2.0],
            color=grid_cfg["color"],
            linewidth=grid_cfg["linewidth"],
            linestyle=grid_cfg["linestyle"],
            alpha=grid_cfg["alpha"],
            zorder=1,
        )

        # --- Dashed Grid Lines for ACD (left, shifted by -g) ---
        # A = t% (horizontal at y = (100 - t) * sqrt(3)/2)
        y_a = (100.0 - t) * SQRT3 / 2.0
        half_a = (100.0 - t) * 0.5
        ax.plot(
            [-half_a - g, half_a - g],
            [y_a, y_a],
            color=grid_cfg["color"],
            linewidth=grid_cfg["linewidth"],
            linestyle=grid_cfg["linestyle"],
            alpha=grid_cfg["alpha"],
            zorder=1,
        )
        # D = t% (parallel to A'C')
        ax.plot(
            [50.0 - t - g, -t * 0.5 - g],
            [TRIANGLE_HEIGHT, t * SQRT3 / 2.0],
            color=grid_cfg["color"],
            linewidth=grid_cfg["linewidth"],
            linestyle=grid_cfg["linestyle"],
            alpha=grid_cfg["alpha"],
            zorder=1,
        )
        # C = t% (parallel to A'D)
        ax.plot(
            [-50.0 + t - g, t * 0.5 - g],
            [TRIANGLE_HEIGHT, t * SQRT3 / 2.0],
            color=grid_cfg["color"],
            linewidth=grid_cfg["linewidth"],
            linestyle=grid_cfg["linestyle"],
            alpha=grid_cfg["alpha"],
            zorder=1,
        )

    # --- Ticks & Labels ---
    label_dist = (tick_len if show_marks else 0.0) + label_offset

    def _draw_tick(
        edge_key: str,
        pt: tuple[float, float],
        vec: tuple[float, float],
        value: float,
    ) -> None:
        if show_marks and show_edge_marks.get(edge_key, False):
            ax.plot(
                [pt[0], pt[0] + vec[0] * tick_len],
                [pt[1], pt[1] + vec[1] * tick_len],
                color=tick_cfg["mark_color"],
                linewidth=tick_cfg["mark_linewidth"],
                zorder=3,
            )
        if show_edge_labels.get(edge_key, False):
            ax.text(
                pt[0] + vec[0] * label_dist,
                pt[1] + vec[1] * label_dist,
                str(value),
                fontsize=tick_cfg["fontsize"],
                color=tick_cfg["color"],
                ha="center",
                va="center",
            )

    for t in tick_steps:
        # ABC edges
        _draw_tick("ab", (float(t), 0.0), (-0.5, -SQRT3 / 2.0), t)
        _draw_tick("bc", (100.0 - t * 0.5, t * SQRT3 / 2.0), (1.0, 0.0), t)
        _draw_tick(
            "ca",
            ((100.0 - t) * 0.5, (100.0 - t) * SQRT3 / 2.0),
            (-0.5, SQRT3 / 2.0),
            t,
        )

        # ACD edges (180-degree symmetric to ABC)
        _draw_tick("cd", (50.0 - t - g, TRIANGLE_HEIGHT), (0.5, SQRT3 / 2.0), t)
        _draw_tick(
            "da",
            (-(100.0 - t) * 0.5 - g, (100.0 - t) * SQRT3 / 2.0),
            (-1.0, 0.0),
            t,
        )
        _draw_tick("ac", (t * 0.5 - g, t * SQRT3 / 2.0), (0.5, -SQRT3 / 2.0), t)

    # Vertex labels: A (bottom center between A' and A), B (bottom-right),
    # C (top center between C' and C), D (top-left)
    label_a, label_b, label_c, label_d = vertices
    ax.text(
        -g * 0.5,
        -vert_cfg.get("offset_bottom", 4.5),
        label_a,
        fontsize=vert_cfg["fontsize"],
        fontweight=vert_cfg["fontweight"],
        color=vert_cfg["color"],
        ha="center",
        va="top",
    )
    ax.text(
        v_b[0] + vert_cfg["offset_right"],
        v_b[1],
        label_b,
        fontsize=vert_cfg["fontsize"],
        fontweight=vert_cfg["fontweight"],
        color=vert_cfg["color"],
        ha="left",
        va="center",
    )
    ax.text(
        50.0 - g * 0.5,
        TRIANGLE_HEIGHT + vert_cfg["offset_top"],
        label_c,
        fontsize=vert_cfg["fontsize"],
        fontweight=vert_cfg["fontweight"],
        color=vert_cfg["color"],
        ha="center",
        va="bottom",
    )
    ax.text(
        v_d[0] - vert_cfg["offset_left"],
        v_d[1],
        label_d,
        fontsize=vert_cfg["fontsize"],
        fontweight=vert_cfg["fontweight"],
        color=vert_cfg["color"],
        ha="right",
        va="center",
    )


def _plot_double_series(
    ax: Axes,
    serieses_abc: dict[str, dict[str, list[float]]] | None,
    serieses_cda: dict[str, dict[str, list[float]]] | None,
    gap_pct: float,
    cfg: dict[str, Any],
) -> bool:
    """Plot series across ABC (right) and CDA (left, rotated & shifted)."""
    abc_map = serieses_abc or {}
    cda_map = serieses_cda or {}
    ordered_names: list[str] = list(abc_map.keys())
    for name in cda_map:
        if name not in abc_map:
            ordered_names.append(name)

    if not ordered_names:
        return False

    styles = cfg["series_styles"]
    if len(styles) < len(ordered_names):
        raise ValueError(
            f"Config defines only {len(styles)} series_styles, "
            f"but {len(ordered_names)} series were provided."
        )

    total_points = sum(len(c.get("X", [])) for c in abc_map.values()) + sum(
        len(c.get("X", [])) for c in cda_map.values()
    )
    rasterized = _should_rasterize_points(total_points, cfg)

    g = float(gap_pct)
    for idx, name in enumerate(ordered_names):
        style = styles[idx]
        labeled = False

        if name in abc_map:
            coords = abc_map[name]
            xs = coords.get("X", []) if coords else []
            ys = coords.get("Y", []) if coords else []
            if len(xs) != len(ys):
                raise ValueError(
                    f"Series '{name}' (ABC) has mismatched lengths: "
                    f"len(X)={len(xs)}, len(Y)={len(ys)}."
                )
            ax.plot(
                xs,
                ys,
                label=name,
                linestyle="none",
                marker=style["marker"],
                markersize=style["markersize"],
                markerfacecolor=style["facecolor"],
                markeredgecolor=style["edgecolor"],
                markeredgewidth=style["edgewidth"],
                alpha=style.get("alpha", 1.0),
                zorder=5,
                rasterized=rasterized,
            )
            labeled = True

        if name in cda_map:
            coords = cda_map[name]
            raw_xs = coords.get("X", []) if coords else []
            raw_ys = coords.get("Y", []) if coords else []
            if len(raw_xs) != len(raw_ys):
                raise ValueError(
                    f"Series '{name}' (CDA) has mismatched lengths: "
                    f"len(X)={len(raw_xs)}, len(Y)={len(raw_ys)}."
                )
            # Rotate 180 deg from standard (C=(0,0), D=(100,0), A=(50,H)) and shift
            xs = [50.0 - float(x) - g for x in raw_xs]
            ys = [TRIANGLE_HEIGHT - float(y) for y in raw_ys]
            ax.plot(
                xs,
                ys,
                label=None if labeled else name,
                linestyle="none",
                marker=style["marker"],
                markersize=style["markersize"],
                markerfacecolor=style["facecolor"],
                markeredgecolor=style["edgecolor"],
                markeredgewidth=style["edgewidth"],
                alpha=style.get("alpha", 1.0),
                zorder=5,
                rasterized=rasterized,
            )

    return True


def create_double_ternary_chart(
    serieses_abc: dict[str, dict[str, list[float]]] | None = None,
    serieses_cda: dict[str, dict[str, list[float]]] | None = None,
    info: dict[str, str | float] | None = None,
    *,
    vertices: tuple[str, str, str, str] | None = None,
    vertex_descriptions: dict[str, str] | tuple[str, str, str, str] | None = None,
    legend_groups: LegendGroups | None = None,
    gap_pct: float | None = None,
    svg_images: list[dict[str, Any]] | None = None,
    config_path: str | Path | None = None,
    config: dict[str, Any] | None = None,
) -> tuple[Figure, Axes]:
    """Create a double ternary plot with CDA (left) and ABC (right).

    Args:
        serieses_abc: Series for the right triangle ABC where
            A=(0, 0), B=(100, 0), C=(50, 50*sqrt(3)).
        serieses_cda: Series for the left triangle CDA using the same standard
            ternary coordinate system with C=(0, 0), D=(100, 0), A=(50, 50*sqrt(3)).
            Automatically rotated 180 degrees and shifted left by gap_pct:
            X -> 50 - X - gap_pct, Y -> 50*sqrt(3) - Y.
        info: Dictionary for the bottom-left text box.
        vertices: Labels for (A, B, C, D).
        vertex_descriptions: Optional mapping or 4-tuple displayed above the legend.
        gap_pct: Horizontal separation between AC edges in % of AB (default 5.0).
        svg_images: Optional list of dicts forwarded to add_svg_image(ax, **item).
        config_path: Optional path to a custom JSON config file.
        config: Optional config dict merged on top of loaded config.json.

    Returns:
        Tuple of (Figure, Axes).
    """
    base_cfg = load_config(config_path)
    merged_raw = _deep_merge(base_cfg, config) if config is not None else base_cfg
    double_cfg = merged_raw.get("double_ternary", {})

    # Overlay double_ternary section onto common sections
    cfg = dict(merged_raw)
    for section in (
        "figure",
        "vertices",
        "ticks",
        "info_box",
        "vertex_box",
        "legend",
        "legend2",
    ):
        if isinstance(double_cfg.get(section), dict) and isinstance(
            cfg.get(section), dict
        ):
            cfg[section] = _deep_merge(cfg[section], double_cfg[section])

    resolved_gap = (
        float(gap_pct)
        if gap_pct is not None
        else float(double_cfg.get("gap_pct", 5.0))
    )

    fig_cfg = cfg["figure"]
    font_cfg = cfg.get("font", {})

    rc_params: dict[Any, Any] = {"axes.unicode_minus": False}
    font_family = _resolve_font_family(font_cfg.get("family"))
    if font_family:
        rc_params["font.family"] = font_family

    with plt.rc_context(rc_params):
        figsize = (float(fig_cfg["figsize"][0]), float(fig_cfg["figsize"][1]))
        fig, ax = plt.subplots(
            figsize=figsize,
            dpi=fig_cfg["dpi"],
            facecolor=fig_cfg["facecolor"],
        )
        ax.set_facecolor(fig_cfg["facecolor"])
        ax.set_aspect("equal", adjustable="box")
        ax.set_xlim(*fig_cfg["xlim"])
        ax.set_ylim(*fig_cfg["ylim"])

        ax.set_xticks([])
        ax.set_yticks([])
        border_cfg = fig_cfg["outer_border"]
        for spine in ax.spines.values():
            if border_cfg["enabled"]:
                spine.set_visible(True)
                spine.set_color(border_cfg["color"])
                spine.set_linewidth(border_cfg["linewidth"])
            else:
                spine.set_visible(False)

        resolved_vertices = (
            vertices if vertices is not None else ("A", "B", "C", "D")
        )
        _draw_double_triangle_base(ax, resolved_vertices, resolved_gap, cfg)
        has_series = _plot_double_series(
            ax, serieses_abc, serieses_cda, resolved_gap, cfg
        )
        _draw_info_box(ax, info, cfg)
        vertex_text = _draw_vertex_box(
            ax, vertex_descriptions, resolved_vertices, cfg
        )

        fig.tight_layout()

        _draw_legends_and_align(
            ax,
            fig,
            has_series,
            cfg,
            vertex_text=vertex_text,
            legend_groups=legend_groups,
        )

        if svg_images:
            for item in svg_images:
                add_svg_image(ax, **item)

    return fig, ax


def save_ternary_chart_bytes(
    fig: Figure,
    fmt: str = "png",
    *,
    dpi: int | None = None,
    pad_inches: float | None = None,
    transparent: bool = False,
    close: bool = True,
) -> bytes:
    """Export a created ternary chart Figure to image bytes (PNG, SVG, etc.).

    Pending SVG overlays added via add_svg_image(..., mode="auto") are merged
    as pure vector <g> elements when fmt="svg", and rasterized otherwise.
    """
    resolved_fmt = fmt.lstrip(".").lower()
    resolved_pad = (
        float(pad_inches)
        if pad_inches is not None
        else float(load_config().get("figure", {}).get("pad_inches", 0.02))
    )
    overlays = _PENDING_SVG_OVERLAYS.get(fig, [])

    if resolved_fmt != "svg":
        for ov in overlays:
            if not ov.materialized:
                _materialize_raster_overlay(ov)

    buf = io.BytesIO()
    try:
        fig.savefig(
            buf,
            format=resolved_fmt,
            dpi=dpi if dpi is not None else fig.dpi,
            bbox_inches="tight",
            pad_inches=resolved_pad,
            transparent=transparent,
        )
        raw_bytes = buf.getvalue()
        if resolved_fmt == "svg" and overlays:
            raw_bytes = _embed_vector_overlays_into_svg_bytes(
                raw_bytes, fig, overlays, resolved_pad
            )
    finally:
        if close:
            _PENDING_SVG_OVERLAYS.pop(fig, None)
            plt.close(fig)

    return raw_bytes


def save_ternary_chart(
    fig: Figure,
    output_path: str | Path,
    *,
    dpi: int | None = None,
    pad_inches: float | None = None,
    transparent: bool = False,
    close: bool = True,
) -> Path:
    """Save a created ternary chart Figure to an image file.

    Args:
        fig: Matplotlib Figure returned by create_ternary_chart.
        output_path: Destination image path (e.g. .png, .svg, .pdf).
        dpi: Output DPI. Uses fig.dpi when omitted.
        pad_inches: Outer margin in inches around the tight bounding box.
            Uses config.json figure.pad_inches (default 0.02) when omitted.
        transparent: Whether to save with a transparent background.
        close: Whether to close the figure after saving.

    Returns:
        Resolved Path to the saved file.
    """
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fmt = out.suffix.lstrip(".").lower() or "png"
    data = save_ternary_chart_bytes(
        fig,
        fmt=fmt,
        dpi=dpi,
        pad_inches=pad_inches,
        transparent=transparent,
        close=close,
    )
    out.write_bytes(data)
    return out.resolve()
