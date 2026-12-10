from __future__ import annotations

import copy
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

from PySide6.QtCore import QByteArray, QEvent, QObject, Qt, QTimer, Signal  # noqa: E402
from PySide6.QtGui import QColor, QPixmap, QResizeEvent  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .ternary_plot import (  # noqa: E402
    DEFAULT_CONFIG_PATH,
    USER_CONFIG_PATH,
    _deep_merge,
    create_double_ternary_chart,
    create_ternary_chart,
    load_config,
    save_ternary_chart_bytes,
)

_SQRT3_HALF = math.sqrt(3.0) / 2.0
_MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*", "p", "h", "+", "x"]
_LINESTYLES = ["--", "-", ":", "-."]
_LEGEND_LOCS = [
    "upper right",
    "upper left",
    "lower left",
    "lower right",
    "center right",
    "center left",
    "upper center",
    "lower center",
]
_DOUBLE_EDGES = ["ab", "bc", "ca", "cd", "da", "ac"]


def _make_demo_series(n_series: int) -> dict[str, dict[str, list[float]]]:
    """Build deterministic demo points for up to n_series series."""
    base_abc = [
        [(60, 20, 20), (50, 30, 20), (55, 25, 20)],
        [(20, 60, 20), (25, 55, 20), (30, 50, 20)],
        [(20, 20, 60), (25, 20, 55), (15, 25, 60)],
        [(34, 33, 33), (40, 30, 30)],
        [(10, 45, 45), (45, 10, 45)],
        [(45, 45, 10), (35, 55, 10)],
        [(70, 15, 15), (65, 20, 15)],
        [(15, 70, 15), (20, 65, 15)],
    ]
    count = max(1, min(n_series, len(base_abc)))
    out: dict[str, dict[str, list[float]]] = {}
    for i in range(count):
        pts = base_abc[i]
        xs: list[float] = []
        ys: list[float] = []
        for a, b, c in pts:
            t = a + b + c
            b_p = 100.0 * b / t
            c_p = 100.0 * c / t
            xs.append(b_p + 0.5 * c_p)
            ys.append(c_p * _SQRT3_HALF)
        out[f"Series {i + 1}"] = {"X": xs, "Y": ys}
    return out


class _NoWheelFilter(QObject):
    """Event filter that disables mouse-wheel value changes on spin/combo boxes."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: ARG002
        if event.type() == QEvent.Type.Wheel:
            event.ignore()
            return True
        return False


class _ColorButton(QPushButton):
    """Push button displaying a hex color and opening QColorDialog on click."""

    color_changed = Signal(str)

    def __init__(
        self,
        color: str = "#000000",
        *,
        allow_none: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._allow_none = allow_none
        self._color = color
        self.setMinimumWidth(88)
        self.clicked.connect(self._pick_color)
        self._refresh()

    def color(self) -> str:
        return self._color

    def set_color(self, color: str) -> None:
        self._color = color
        self._refresh()

    def _refresh(self) -> None:
        if self._color.lower() == "none":
            self.setText("none")
            self.setStyleSheet(
                "QPushButton { background: #F5F5F5; color: #555555; "
                "border: 1px dashed #999999; padding: 2px 6px; }"
            )
            return
        qc = QColor(self._color)
        if not qc.isValid():
            qc = QColor("#000000")
        luma = 0.299 * qc.red() + 0.587 * qc.green() + 0.114 * qc.blue()
        fg = "#000000" if luma > 140 else "#FFFFFF"
        self.setText(self._color.upper())
        self.setStyleSheet(
            f"QPushButton {{ background: {qc.name()}; color: {fg}; "
            "border: 1px solid #666666; padding: 2px 6px; }"
        )

    def _pick_color(self) -> None:
        init = (
            QColor("#FFFFFF")
            if self._color.lower() == "none"
            else QColor(self._color)
        )
        picked = QColorDialog.getColor(init, self, "色を選択")
        if picked.isValid():
            self._color = picked.name().upper()
            self._refresh()
            self.color_changed.emit(self._color)


def _make_dspin(
    val: float,
    lo: float,
    hi: float,
    step: float = 0.1,
    decimals: int = 2,
    parent: QWidget | None = None,
) -> QDoubleSpinBox:
    sp = QDoubleSpinBox(parent)
    sp.setRange(lo, hi)
    sp.setSingleStep(step)
    sp.setDecimals(decimals)
    sp.setValue(val)
    return sp


def _make_ispin(
    val: int,
    lo: int,
    hi: int,
    step: int = 1,
    parent: QWidget | None = None,
) -> QSpinBox:
    sp = QSpinBox(parent)
    sp.setRange(lo, hi)
    sp.setSingleStep(step)
    sp.setValue(val)
    return sp


def _wrap_scroll(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setWidget(widget)
    return area


def _parse_steps(text: str, fallback: list[int | float]) -> list[int | float]:
    out: list[int | float] = []
    for part in text.split(","):
        s = part.strip()
        if not s:
            continue
        try:
            v = float(s)
            out.append(int(v) if v.is_integer() else v)
        except ValueError:
            return fallback
    return out if out else fallback


class _PreviewLabel(QLabel):
    """QLabel that rescales its stored QPixmap smoothly on resize."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pm: QPixmap | None = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(320, 320)
        self.setStyleSheet("background: #F4F6F8; border: 1px solid #CFD8DC;")

    def set_source_pixmap(self, pm: QPixmap) -> None:
        self._pm = pm
        self._update_scaled()

    def _update_scaled(self) -> None:
        if self._pm is None or self._pm.isNull():
            return
        w = max(40, self.width() - 12)
        h = max(40, self.height() - 12)
        scaled = self._pm.scaled(
            w,
            h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.setPixmap(scaled)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_scaled()


class TernaryConfigEditorWindow(QMainWindow):
    """GUI editor for ternary_chart config.json with live chart preview."""

    def __init__(
        self,
        config_path: str | Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._target_path = (
            Path(config_path) if config_path is not None else USER_CONFIG_PATH
        )
        self._cfg: dict[str, Any] = load_config(
            self._target_path if self._target_path.exists() else None
        )
        self._loading = False

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(250)
        self._preview_timer.timeout.connect(self._render_preview)
        self._no_wheel_filter = _NoWheelFilter(self)

        self.setWindowTitle("ternary_chart Config Editor")
        self.resize(1280, 820)

        self._build_ui()
        self._install_no_wheel_on_children(self)
        self._populate_from_cfg(self._cfg)
        self._render_preview()

    def _install_no_wheel_on_children(self, root: QWidget) -> None:
        for child in root.findChildren(QWidget):
            if isinstance(child, (QAbstractSpinBox, QComboBox)):
                child.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                child.installEventFilter(self._no_wheel_filter)

    def _build_ui(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # Top file toolbar
        top_bar = QHBoxLayout()
        self._path_label = QLabel(str(self._target_path), self)
        self._path_label.setStyleSheet("color: #37474F;")
        top_bar.addWidget(QLabel("保存先:", self))
        top_bar.addWidget(self._path_label, stretch=1)

        btn_open = QPushButton("開く...", self)
        btn_open.clicked.connect(self._on_open)
        top_bar.addWidget(btn_open)

        btn_reset = QPushButton("デフォルトに戻す", self)
        btn_reset.clicked.connect(self._on_reset_defaults)
        top_bar.addWidget(btn_reset)

        btn_save_as = QPushButton("別名保存...", self)
        btn_save_as.clicked.connect(self._on_save_as)
        top_bar.addWidget(btn_save_as)

        btn_save = QPushButton("保存", self)
        btn_save.setStyleSheet("font-weight: bold;")
        btn_save.clicked.connect(self._on_save)
        top_bar.addWidget(btn_save)
        root.addLayout(top_bar)

        # Main splitter: left tabs + right live preview
        splitter = QSplitter(Qt.Orientation.Horizontal, self)

        self._tabs = QTabWidget(splitter)
        self._tabs.addTab(_wrap_scroll(self._build_tab_figure()), "図・フォント")
        self._tabs.addTab(_wrap_scroll(self._build_tab_triangle()), "三角形・目盛")
        self._tabs.addTab(_wrap_scroll(self._build_tab_boxes()), "ボックス・凡例")
        self._tabs.addTab(self._build_tab_series(), "系列マーカー")
        self._tabs.addTab(_wrap_scroll(self._build_tab_double()), "2連図・その他")
        splitter.addWidget(self._tabs)

        # Right preview pane
        right = QWidget(splitter)
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(6, 0, 0, 0)
        rlay.setSpacing(6)

        pbar = QHBoxLayout()
        pbar.addWidget(QLabel("プレビュー:", self))
        self._mode_combo = QComboBox(self)
        self._mode_combo.addItems(["単体図 (ABC)", "2連図 (CDA + ABC)"])
        self._mode_combo.currentIndexChanged.connect(self._schedule_preview)
        pbar.addWidget(self._mode_combo)

        self._split_leg_chk = QCheckBox("凡例2分割", self)
        self._split_leg_chk.toggled.connect(self._schedule_preview)
        pbar.addWidget(self._split_leg_chk)

        self._auto_chk = QCheckBox("自動更新", self)
        self._auto_chk.setChecked(True)
        pbar.addWidget(self._auto_chk)

        btn_refresh = QPushButton("今すぐ更新", self)
        btn_refresh.clicked.connect(self._render_preview)
        pbar.addWidget(btn_refresh)
        pbar.addStretch(1)
        rlay.addLayout(pbar)

        self._preview = _PreviewLabel(right)
        rlay.addWidget(self._preview, stretch=1)
        splitter.addWidget(right)

        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 6)
        root.addWidget(splitter, stretch=1)
        self.setCentralWidget(central)

    # ---- Tab 1: Figure / Font / Plot ----
    def _build_tab_figure(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        g_font = QGroupBox("フォント・ラスタライズ", w)
        f1 = QFormLayout(g_font)
        self._font_family = QLineEdit()
        self._font_family.textChanged.connect(self._on_field_changed)
        f1.addRow("font.family (カンマ区切り)", self._font_family)

        self._rast_mode = QComboBox()
        self._rast_mode.addItems(["auto", "always", "never"])
        self._rast_mode.currentIndexChanged.connect(self._on_field_changed)
        f1.addRow("plot.rasterize_mode", self._rast_mode)

        self._rast_thresh = _make_ispin(500, 1, 100000, 50)
        self._rast_thresh.valueChanged.connect(self._on_field_changed)
        f1.addRow("plot.rasterize_threshold", self._rast_thresh)
        lay.addWidget(g_font)

        g_fig = QGroupBox("図全体 (figure)", w)
        f2 = QFormLayout(g_fig)
        self._fig_w = _make_dspin(6.5, 2.0, 20.0, 0.5, 2)
        self._fig_h = _make_dspin(6.0, 2.0, 20.0, 0.5, 2)
        self._fig_w.valueChanged.connect(self._on_field_changed)
        self._fig_h.valueChanged.connect(self._on_field_changed)
        row_sz = QHBoxLayout()
        row_sz.addWidget(QLabel("幅:"))
        row_sz.addWidget(self._fig_w)
        row_sz.addWidget(QLabel("高さ:"))
        row_sz.addWidget(self._fig_h)
        f2.addRow("figsize (inch)", row_sz)

        self._fig_dpi = _make_ispin(150, 72, 600, 10)
        self._fig_dpi.valueChanged.connect(self._on_field_changed)
        f2.addRow("dpi", self._fig_dpi)

        self._fig_pad = _make_dspin(0.02, 0.0, 1.0, 0.01, 3)
        self._fig_pad.valueChanged.connect(self._on_field_changed)
        f2.addRow("pad_inches", self._fig_pad)

        self._fig_bg = _ColorButton("#FFFFFF")
        self._fig_bg.color_changed.connect(self._on_field_changed)
        f2.addRow("facecolor", self._fig_bg)

        self._xlim_min = _make_dspin(-14.0, -100.0, 50.0, 1.0, 1)
        self._xlim_max = _make_dspin(114.0, 50.0, 200.0, 1.0, 1)
        self._xlim_min.valueChanged.connect(self._on_field_changed)
        self._xlim_max.valueChanged.connect(self._on_field_changed)
        row_x = QHBoxLayout()
        row_x.addWidget(self._xlim_min)
        row_x.addWidget(QLabel("〜"))
        row_x.addWidget(self._xlim_max)
        f2.addRow("xlim (%)", row_x)

        self._ylim_min = _make_dspin(-12.0, -100.0, 50.0, 1.0, 1)
        self._ylim_max = _make_dspin(98.0, 50.0, 200.0, 1.0, 1)
        self._ylim_min.valueChanged.connect(self._on_field_changed)
        self._ylim_max.valueChanged.connect(self._on_field_changed)
        row_y = QHBoxLayout()
        row_y.addWidget(self._ylim_min)
        row_y.addWidget(QLabel("〜"))
        row_y.addWidget(self._ylim_max)
        f2.addRow("ylim (%)", row_y)

        self._border_en = QCheckBox("外枠を表示する")
        self._border_en.toggled.connect(self._on_field_changed)
        f2.addRow("outer_border", self._border_en)

        self._border_col = _ColorButton("#0F2B3C")
        self._border_col.color_changed.connect(self._on_field_changed)
        f2.addRow("outer_border.color", self._border_col)

        self._border_lw = _make_dspin(1.2, 0.1, 10.0, 0.1, 2)
        self._border_lw.valueChanged.connect(self._on_field_changed)
        f2.addRow("outer_border.linewidth", self._border_lw)
        lay.addWidget(g_fig)
        lay.addStretch(1)
        return w

    # ---- Tab 2: Triangle / Grid / Ticks / Vertices ----
    def _build_tab_triangle(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        g_tri = QGroupBox("三角形の辺 (triangle)", w)
        f1 = QFormLayout(g_tri)
        self._tri_col = _ColorButton("#0F2B3C")
        self._tri_col.color_changed.connect(self._on_field_changed)
        f1.addRow("edge_color", self._tri_col)
        self._tri_lw = _make_dspin(1.5, 0.1, 10.0, 0.1, 2)
        self._tri_lw.valueChanged.connect(self._on_field_changed)
        f1.addRow("edge_linewidth", self._tri_lw)
        lay.addWidget(g_tri)

        g_grid = QGroupBox("グリッド線 (grid)", w)
        f2 = QFormLayout(g_grid)
        self._grid_steps = QLineEdit()
        self._grid_steps.textChanged.connect(self._on_field_changed)
        f2.addRow("steps (カンマ区切り)", self._grid_steps)
        self._grid_col = _ColorButton("#666666")
        self._grid_col.color_changed.connect(self._on_field_changed)
        f2.addRow("color", self._grid_col)
        self._grid_lw = _make_dspin(0.8, 0.1, 5.0, 0.1, 2)
        self._grid_lw.valueChanged.connect(self._on_field_changed)
        f2.addRow("linewidth", self._grid_lw)
        self._grid_ls = QComboBox()
        self._grid_ls.addItems(_LINESTYLES)
        self._grid_ls.currentIndexChanged.connect(self._on_field_changed)
        f2.addRow("linestyle", self._grid_ls)
        self._grid_alpha = _make_dspin(0.8, 0.0, 1.0, 0.05, 2)
        self._grid_alpha.valueChanged.connect(self._on_field_changed)
        f2.addRow("alpha", self._grid_alpha)
        lay.addWidget(g_grid)

        g_tick = QGroupBox("目盛・ラベル (ticks)", w)
        f3 = QFormLayout(g_tick)
        self._tick_steps = QLineEdit()
        self._tick_steps.textChanged.connect(self._on_field_changed)
        f3.addRow("steps (カンマ区切り)", self._tick_steps)
        self._tick_marks = QCheckBox("目盛線(ひげ)を表示")
        self._tick_marks.toggled.connect(self._on_field_changed)
        f3.addRow("show_marks", self._tick_marks)
        self._tick_len = _make_dspin(2.0, 0.0, 10.0, 0.2, 2)
        self._tick_len.valueChanged.connect(self._on_field_changed)
        f3.addRow("mark_length", self._tick_len)
        self._tick_mcol = _ColorButton("#0F2B3C")
        self._tick_mcol.color_changed.connect(self._on_field_changed)
        f3.addRow("mark_color", self._tick_mcol)
        self._tick_mlw = _make_dspin(1.0, 0.1, 5.0, 0.1, 2)
        self._tick_mlw.valueChanged.connect(self._on_field_changed)
        f3.addRow("mark_linewidth", self._tick_mlw)
        self._tick_off = _make_dspin(4.2, 0.0, 20.0, 0.2, 2)
        self._tick_off.valueChanged.connect(self._on_field_changed)
        f3.addRow("label_offset", self._tick_off)
        self._tick_fs = _make_dspin(10.0, 4.0, 32.0, 0.5, 1)
        self._tick_fs.valueChanged.connect(self._on_field_changed)
        f3.addRow("fontsize", self._tick_fs)
        self._tick_col = _ColorButton("#111111")
        self._tick_col.color_changed.connect(self._on_field_changed)
        f3.addRow("color", self._tick_col)
        lay.addWidget(g_tick)

        g_vert = QGroupBox("頂点ラベル (vertices)", w)
        f4 = QFormLayout(g_vert)
        self._vert_fs = _make_dspin(13.0, 6.0, 40.0, 0.5, 1)
        self._vert_fs.valueChanged.connect(self._on_field_changed)
        f4.addRow("fontsize", self._vert_fs)
        self._vert_fw = QComboBox()
        self._vert_fw.addItems(["normal", "bold"])
        self._vert_fw.currentIndexChanged.connect(self._on_field_changed)
        f4.addRow("fontweight", self._vert_fw)
        self._vert_col = _ColorButton("#111111")
        self._vert_col.color_changed.connect(self._on_field_changed)
        f4.addRow("color", self._vert_col)
        self._vert_ol = _make_dspin(5.0, 0.0, 20.0, 0.5, 2)
        self._vert_or = _make_dspin(5.0, 0.0, 20.0, 0.5, 2)
        self._vert_ot = _make_dspin(4.5, 0.0, 20.0, 0.5, 2)
        for sp in (self._vert_ol, self._vert_or, self._vert_ot):
            sp.valueChanged.connect(self._on_field_changed)
        f4.addRow("offset_left", self._vert_ol)
        f4.addRow("offset_right", self._vert_or)
        f4.addRow("offset_top", self._vert_ot)
        lay.addWidget(g_vert)
        lay.addStretch(1)
        return w

    # ---- Tab 3: Info / Vertex Box / Legend / Legend2 ----
    def _build_tab_boxes(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        g_info = QGroupBox("情報ボックス (info_box)", w)
        f1 = QFormLayout(g_info)
        self._info_x = _make_dspin(0.03, 0.0, 1.0, 0.01, 3)
        self._info_y = _make_dspin(0.96, 0.0, 1.0, 0.01, 3)
        self._info_ha = QComboBox()
        self._info_ha.addItems(["left", "center", "right"])
        self._info_va = QComboBox()
        self._info_va.addItems(["top", "center", "bottom"])
        self._info_fs = _make_dspin(10.0, 4.0, 32.0, 0.5, 1)
        self._info_col = _ColorButton("#111111")
        self._info_fc = _ColorButton("#FFFFFF")
        self._info_ec = _ColorButton("#0F2B3C")
        self._info_lw = _make_dspin(1.0, 0.0, 5.0, 0.1, 2)
        self._info_pad = _make_dspin(0.6, 0.0, 3.0, 0.1, 2)
        for sp in (
            self._info_x,
            self._info_y,
            self._info_fs,
            self._info_lw,
            self._info_pad,
        ):
            sp.valueChanged.connect(self._on_field_changed)
        for cb_a in (self._info_ha, self._info_va):
            cb_a.currentIndexChanged.connect(self._on_field_changed)
        for cb in (self._info_col, self._info_fc, self._info_ec):
            cb.color_changed.connect(self._on_field_changed)
        r_ixy = QHBoxLayout()
        r_ixy.addWidget(QLabel("x:"))
        r_ixy.addWidget(self._info_x)
        r_ixy.addWidget(QLabel("y:"))
        r_ixy.addWidget(self._info_y)
        f1.addRow("位置 (Axes比)", r_ixy)
        r_ial = QHBoxLayout()
        r_ial.addWidget(QLabel("ha:"))
        r_ial.addWidget(self._info_ha)
        r_ial.addWidget(QLabel("va:"))
        r_ial.addWidget(self._info_va)
        f1.addRow("揃え (ha / va)", r_ial)
        f1.addRow("fontsize", self._info_fs)
        f1.addRow("color", self._info_col)
        f1.addRow("facecolor", self._info_fc)
        f1.addRow("edgecolor", self._info_ec)
        f1.addRow("linewidth", self._info_lw)
        f1.addRow("pad", self._info_pad)
        lay.addWidget(g_info)

        g_vb = QGroupBox("頂点説明ボックス (vertex_box)", w)
        f2 = QFormLayout(g_vb)
        self._vb_x = _make_dspin(0.97, 0.0, 1.0, 0.01, 3)
        self._vb_y = _make_dspin(0.96, 0.0, 1.0, 0.01, 3)
        self._vb_fs = _make_dspin(9.5, 4.0, 32.0, 0.5, 1)
        self._vb_col = _ColorButton("#111111")
        self._vb_frame = QCheckBox("枠線を表示")
        self._vb_fc = _ColorButton("#FFFFFF")
        self._vb_ec = _ColorButton("#0F2B3C")
        self._vb_lw = _make_dspin(1.0, 0.0, 5.0, 0.1, 2)
        self._vb_pad = _make_dspin(0.5, 0.0, 3.0, 0.1, 2)
        self._vb_gap = _make_dspin(0.03, 0.0, 0.3, 0.005, 3)
        for sp in (
            self._vb_x,
            self._vb_y,
            self._vb_fs,
            self._vb_lw,
            self._vb_pad,
            self._vb_gap,
        ):
            sp.valueChanged.connect(self._on_field_changed)
        for cb in (self._vb_col, self._vb_fc, self._vb_ec):
            cb.color_changed.connect(self._on_field_changed)
        self._vb_frame.toggled.connect(self._on_field_changed)
        r_vxy = QHBoxLayout()
        r_vxy.addWidget(QLabel("x:"))
        r_vxy.addWidget(self._vb_x)
        r_vxy.addWidget(QLabel("y:"))
        r_vxy.addWidget(self._vb_y)
        f2.addRow("位置 (Axes比)", r_vxy)
        f2.addRow("fontsize", self._vb_fs)
        f2.addRow("color", self._vb_col)
        f2.addRow("frameon", self._vb_frame)
        f2.addRow("facecolor", self._vb_fc)
        f2.addRow("edgecolor", self._vb_ec)
        f2.addRow("linewidth", self._vb_lw)
        f2.addRow("pad", self._vb_pad)
        f2.addRow("gap (凡例との間隔)", self._vb_gap)
        lay.addWidget(g_vb)

        g_leg = QGroupBox("凡例 (legend)", w)
        f3 = QFormLayout(g_leg)
        self._leg_loc = QComboBox()
        self._leg_loc.addItems(_LEGEND_LOCS)
        self._leg_loc.currentIndexChanged.connect(self._on_field_changed)
        f3.addRow("loc", self._leg_loc)
        self._leg_x = _make_dspin(0.97, 0.0, 1.0, 0.01, 3)
        self._leg_y = _make_dspin(0.96, 0.0, 1.0, 0.01, 3)
        self._leg_fs = _make_dspin(9.5, 4.0, 32.0, 0.5, 1)
        self._leg_title = QLineEdit()
        self._leg_title.setPlaceholderText("空でタイトルなし")
        self._leg_title.textChanged.connect(self._on_field_changed)
        self._leg_frame = QCheckBox("枠線を表示")
        self._leg_fancy = QCheckBox("角丸 (fancybox)")
        self._leg_fc = _ColorButton("#FFFFFF")
        self._leg_ec = _ColorButton("#0F2B3C")
        self._leg_falpha = _make_dspin(1.0, 0.0, 1.0, 0.05, 2)
        self._leg_lw = _make_dspin(1.0, 0.1, 5.0, 0.1, 2)
        self._leg_bpad = _make_dspin(0.6, 0.0, 3.0, 0.1, 2)
        self._leg_hlen = _make_dspin(0.8, 0.2, 4.0, 0.1, 2)
        self._leg_htpad = _make_dspin(0.4, 0.0, 3.0, 0.1, 2)
        for sp in (
            self._leg_x,
            self._leg_y,
            self._leg_fs,
            self._leg_falpha,
            self._leg_lw,
            self._leg_bpad,
            self._leg_hlen,
            self._leg_htpad,
        ):
            sp.valueChanged.connect(self._on_field_changed)
        self._leg_frame.toggled.connect(self._on_field_changed)
        self._leg_fancy.toggled.connect(self._on_field_changed)
        self._leg_fc.color_changed.connect(self._on_field_changed)
        self._leg_ec.color_changed.connect(self._on_field_changed)
        r_lxy = QHBoxLayout()
        r_lxy.addWidget(QLabel("x:"))
        r_lxy.addWidget(self._leg_x)
        r_lxy.addWidget(QLabel("y:"))
        r_lxy.addWidget(self._leg_y)
        f3.addRow("bbox_to_anchor", r_lxy)
        f3.addRow("fontsize", self._leg_fs)
        f3.addRow("title", self._leg_title)
        f3.addRow("frameon", self._leg_frame)
        f3.addRow("fancybox", self._leg_fancy)
        f3.addRow("facecolor", self._leg_fc)
        f3.addRow("edgecolor", self._leg_ec)
        f3.addRow("framealpha", self._leg_falpha)
        f3.addRow("linewidth", self._leg_lw)
        f3.addRow("borderpad", self._leg_bpad)
        f3.addRow("handlelength", self._leg_hlen)
        f3.addRow("handletextpad", self._leg_htpad)
        lay.addWidget(g_leg)

        g_leg2 = QGroupBox("2つ目の凡例 (legend2 / legend_groups 使用時)", w)
        f4 = QFormLayout(g_leg2)
        self._leg2_loc = QComboBox()
        self._leg2_loc.addItems(_LEGEND_LOCS)
        self._leg2_loc.currentIndexChanged.connect(self._on_field_changed)
        f4.addRow("loc", self._leg2_loc)
        self._leg2_custom = QCheckBox("位置を手動指定 (OFF時は1つ目の直下)")
        self._leg2_custom.toggled.connect(self._on_field_changed)
        f4.addRow("manual anchor", self._leg2_custom)
        self._leg2_x = _make_dspin(0.97, 0.0, 1.0, 0.01, 3)
        self._leg2_y = _make_dspin(0.60, 0.0, 1.0, 0.01, 3)
        self._leg2_gap = _make_dspin(0.03, 0.0, 0.3, 0.005, 3)
        self._leg2_title = QLineEdit()
        self._leg2_title.setPlaceholderText("空でタイトルなし")
        self._leg2_title.textChanged.connect(self._on_field_changed)
        self._leg2_inherit = QCheckBox("スタイルは legend から継承する")
        self._leg2_inherit.setChecked(True)

        self._leg2_fs = _make_dspin(9.5, 4.0, 32.0, 0.5, 1)
        self._leg2_frame = QCheckBox("枠線を表示")
        self._leg2_fancy = QCheckBox("角丸 (fancybox)")
        self._leg2_fc = _ColorButton("#FFFFFF")
        self._leg2_ec = _ColorButton("#0F2B3C")
        self._leg2_falpha = _make_dspin(1.0, 0.0, 1.0, 0.05, 2)
        self._leg2_lw = _make_dspin(1.0, 0.1, 5.0, 0.1, 2)
        self._leg2_bpad = _make_dspin(0.6, 0.0, 3.0, 0.1, 2)
        self._leg2_hlen = _make_dspin(0.8, 0.2, 4.0, 0.1, 2)
        self._leg2_htpad = _make_dspin(0.4, 0.0, 3.0, 0.1, 2)

        self._leg2_style_widgets: list[QWidget] = [
            self._leg2_fs,
            self._leg2_frame,
            self._leg2_fancy,
            self._leg2_fc,
            self._leg2_ec,
            self._leg2_falpha,
            self._leg2_lw,
            self._leg2_bpad,
            self._leg2_hlen,
            self._leg2_htpad,
        ]
        self._leg2_inherit.toggled.connect(self._on_leg2_inherit_toggled)

        for sp in (
            self._leg2_x,
            self._leg2_y,
            self._leg2_gap,
            self._leg2_fs,
            self._leg2_falpha,
            self._leg2_lw,
            self._leg2_bpad,
            self._leg2_hlen,
            self._leg2_htpad,
        ):
            sp.valueChanged.connect(self._on_field_changed)
        self._leg2_frame.toggled.connect(self._on_field_changed)
        self._leg2_fancy.toggled.connect(self._on_field_changed)
        self._leg2_fc.color_changed.connect(self._on_field_changed)
        self._leg2_ec.color_changed.connect(self._on_field_changed)

        r_l2xy = QHBoxLayout()
        r_l2xy.addWidget(QLabel("x:"))
        r_l2xy.addWidget(self._leg2_x)
        r_l2xy.addWidget(QLabel("y:"))
        r_l2xy.addWidget(self._leg2_y)
        f4.addRow("bbox_to_anchor", r_l2xy)
        f4.addRow("gap", self._leg2_gap)
        f4.addRow("title", self._leg2_title)
        f4.addRow("style", self._leg2_inherit)
        f4.addRow("fontsize", self._leg2_fs)
        f4.addRow("frameon", self._leg2_frame)
        f4.addRow("fancybox", self._leg2_fancy)
        f4.addRow("facecolor", self._leg2_fc)
        f4.addRow("edgecolor", self._leg2_ec)
        f4.addRow("framealpha", self._leg2_falpha)
        f4.addRow("linewidth", self._leg2_lw)
        f4.addRow("borderpad", self._leg2_bpad)
        f4.addRow("handlelength", self._leg2_hlen)
        f4.addRow("handletextpad", self._leg2_htpad)
        lay.addWidget(g_leg2)

        lay.addStretch(1)
        return w

    # ---- Tab 4: Series Styles ----
    def _build_tab_series(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        self._series_table = QTableWidget(0, 7, w)
        self._series_table.setHorizontalHeaderLabels(
            ["マーカー", "サイズ", "塗り色", "白抜き", "枠色", "枠幅", "不透明度"]
        )
        self._series_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self._series_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        hdr = self._series_table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hdr.setStretchLastSection(True)
        lay.addWidget(self._series_table, stretch=1)

        row_btns = QHBoxLayout()
        btn_add = QPushButton("系列を追加", w)
        btn_add.clicked.connect(self._add_series_row)
        btn_del = QPushButton("選択行を削除", w)
        btn_del.clicked.connect(self._delete_series_row)
        row_btns.addWidget(btn_add)
        row_btns.addWidget(btn_del)
        row_btns.addStretch(1)
        lay.addLayout(row_btns)
        return w

    def _insert_series_row(self, style: dict[str, Any]) -> None:
        r = self._series_table.rowCount()
        self._series_table.insertRow(r)

        cb_m = QComboBox()
        cb_m.addItems(_MARKERS)
        marker = str(style.get("marker", "o"))
        if marker not in _MARKERS:
            cb_m.addItem(marker)
        cb_m.setCurrentText(marker)
        cb_m.currentIndexChanged.connect(self._on_field_changed)
        self._series_table.setCellWidget(r, 0, cb_m)

        sp_sz = _make_dspin(float(style.get("markersize", 6.5)), 1.0, 24.0, 0.5, 1)
        sp_sz.valueChanged.connect(self._on_field_changed)
        self._series_table.setCellWidget(r, 1, sp_sz)

        fc_val = str(style.get("facecolor", "#1F77B4"))
        btn_fc = _ColorButton(fc_val, allow_none=True)
        btn_fc.color_changed.connect(self._on_field_changed)
        self._series_table.setCellWidget(r, 2, btn_fc)

        chk_hollow = QCheckBox()
        chk_hollow.setChecked(fc_val.lower() == "none")

        def _on_hollow(checked: bool, b: _ColorButton = btn_fc) -> None:
            if checked:
                b.set_color("none")
            elif b.color().lower() == "none":
                b.set_color("#1F77B4")
            self._on_field_changed()

        chk_hollow.toggled.connect(_on_hollow)
        self._series_table.setCellWidget(r, 3, chk_hollow)

        btn_ec = _ColorButton(str(style.get("edgecolor", "#1F77B4")))
        btn_ec.color_changed.connect(self._on_field_changed)
        self._series_table.setCellWidget(r, 4, btn_ec)

        sp_ew = _make_dspin(float(style.get("edgewidth", 1.0)), 0.0, 6.0, 0.1, 2)
        sp_ew.valueChanged.connect(self._on_field_changed)
        self._series_table.setCellWidget(r, 5, sp_ew)

        sp_al = _make_dspin(float(style.get("alpha", 0.9)), 0.0, 1.0, 0.05, 2)
        sp_al.valueChanged.connect(self._on_field_changed)
        self._series_table.setCellWidget(r, 6, sp_al)

        for widget in (cb_m, sp_sz, sp_ew, sp_al):
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            widget.installEventFilter(self._no_wheel_filter)

    def _add_series_row(self) -> None:
        self._insert_series_row(
            {
                "marker": "o",
                "markersize": 6.5,
                "facecolor": "#17BECF",
                "edgecolor": "#17BECF",
                "edgewidth": 1.0,
                "alpha": 0.9,
            }
        )
        self._on_field_changed()

    def _delete_series_row(self) -> None:
        r = self._series_table.currentRow()
        if r >= 0 and self._series_table.rowCount() > 1:
            self._series_table.removeRow(r)
            self._on_field_changed()

    # ---- Tab 5: Double Ternary / Gallery / Server ----
    def _build_tab_double(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        g_dbl = QGroupBox("2連正三角形 (double_ternary)", w)
        f1 = QFormLayout(g_dbl)
        self._dbl_gap = _make_dspin(5.0, 0.0, 40.0, 0.5, 1)
        self._dbl_fw = _make_dspin(9.5, 3.0, 24.0, 0.5, 2)
        self._dbl_fh = _make_dspin(5.8, 2.0, 20.0, 0.5, 2)
        self._dbl_xmin = _make_dspin(-68.0, -150.0, 50.0, 1.0, 1)
        self._dbl_xmax = _make_dspin(114.0, 50.0, 200.0, 1.0, 1)
        self._dbl_ymin = _make_dspin(-12.0, -100.0, 50.0, 1.0, 1)
        self._dbl_ymax = _make_dspin(98.0, 50.0, 200.0, 1.0, 1)
        for sp in (
            self._dbl_gap,
            self._dbl_fw,
            self._dbl_fh,
            self._dbl_xmin,
            self._dbl_xmax,
            self._dbl_ymin,
            self._dbl_ymax,
        ):
            sp.valueChanged.connect(self._on_field_changed)

        f1.addRow("gap_pct (%)", self._dbl_gap)
        r_dsz = QHBoxLayout()
        r_dsz.addWidget(QLabel("幅:"))
        r_dsz.addWidget(self._dbl_fw)
        r_dsz.addWidget(QLabel("高さ:"))
        r_dsz.addWidget(self._dbl_fh)
        f1.addRow("figsize (inch)", r_dsz)

        r_dx = QHBoxLayout()
        r_dx.addWidget(self._dbl_xmin)
        r_dx.addWidget(QLabel("〜"))
        r_dx.addWidget(self._dbl_xmax)
        f1.addRow("xlim (%)", r_dx)

        r_dy = QHBoxLayout()
        r_dy.addWidget(self._dbl_ymin)
        r_dy.addWidget(QLabel("〜"))
        r_dy.addWidget(self._dbl_ymax)
        f1.addRow("ylim (%)", r_dy)

        edge_box = QWidget()
        egrid = QGridLayout(edge_box)
        egrid.setContentsMargins(0, 0, 0, 0)
        egrid.addWidget(QLabel("辺"), 0, 0)
        egrid.addWidget(QLabel("目盛線"), 0, 1)
        egrid.addWidget(QLabel("ラベル"), 0, 2)
        self._edge_mark_chks: dict[str, QCheckBox] = {}
        self._edge_label_chks: dict[str, QCheckBox] = {}
        for idx, ek in enumerate(_DOUBLE_EDGES, start=1):
            egrid.addWidget(QLabel(ek.upper()), idx, 0)
            cm = QCheckBox()
            cl = QCheckBox()
            cm.toggled.connect(self._on_field_changed)
            cl.toggled.connect(self._on_field_changed)
            self._edge_mark_chks[ek] = cm
            self._edge_label_chks[ek] = cl
            egrid.addWidget(cm, idx, 1)
            egrid.addWidget(cl, idx, 2)
        f1.addRow("6辺の目盛設定", edge_box)

        self._dbl_vob = _make_dspin(4.5, 0.0, 20.0, 0.5, 2)
        self._dbl_vot = _make_dspin(4.5, 0.0, 20.0, 0.5, 2)
        self._dbl_vol = _make_dspin(5.0, 0.0, 20.0, 0.5, 2)
        self._dbl_vor = _make_dspin(5.0, 0.0, 20.0, 0.5, 2)
        self._dbl_ix = _make_dspin(0.02, 0.0, 1.0, 0.01, 3)
        self._dbl_iy = _make_dspin(0.04, 0.0, 1.0, 0.01, 3)
        self._dbl_iha = QComboBox()
        self._dbl_iha.addItems(["left", "center", "right"])
        self._dbl_iva = QComboBox()
        self._dbl_iva.addItems(["bottom", "center", "top"])
        self._dbl_vbx = _make_dspin(0.98, 0.0, 1.0, 0.01, 3)
        self._dbl_vby = _make_dspin(0.96, 0.0, 1.0, 0.01, 3)
        self._dbl_lloc = QComboBox()
        self._dbl_lloc.addItems(_LEGEND_LOCS)
        self._dbl_lx = _make_dspin(0.98, 0.0, 1.0, 0.01, 3)
        self._dbl_ly = _make_dspin(0.96, 0.0, 1.0, 0.01, 3)
        for sp in (
            self._dbl_vob,
            self._dbl_vot,
            self._dbl_vol,
            self._dbl_vor,
            self._dbl_ix,
            self._dbl_iy,
            self._dbl_vbx,
            self._dbl_vby,
            self._dbl_lx,
            self._dbl_ly,
        ):
            sp.valueChanged.connect(self._on_field_changed)
        for cb_a in (self._dbl_iha, self._dbl_iva, self._dbl_lloc):
            cb_a.currentIndexChanged.connect(self._on_field_changed)

        r_dvo = QHBoxLayout()
        r_dvo.addWidget(QLabel("下:"))
        r_dvo.addWidget(self._dbl_vob)
        r_dvo.addWidget(QLabel("上:"))
        r_dvo.addWidget(self._dbl_vot)
        r_dvo.addWidget(QLabel("左:"))
        r_dvo.addWidget(self._dbl_vol)
        r_dvo.addWidget(QLabel("右:"))
        r_dvo.addWidget(self._dbl_vor)
        f1.addRow("vertices.offset", r_dvo)

        r_dixy = QHBoxLayout()
        r_dixy.addWidget(QLabel("x:"))
        r_dixy.addWidget(self._dbl_ix)
        r_dixy.addWidget(QLabel("y:"))
        r_dixy.addWidget(self._dbl_iy)
        f1.addRow("info_box 位置", r_dixy)

        r_dial = QHBoxLayout()
        r_dial.addWidget(QLabel("ha:"))
        r_dial.addWidget(self._dbl_iha)
        r_dial.addWidget(QLabel("va:"))
        r_dial.addWidget(self._dbl_iva)
        f1.addRow("info_box 揃え", r_dial)

        r_dvxy = QHBoxLayout()
        r_dvxy.addWidget(QLabel("x:"))
        r_dvxy.addWidget(self._dbl_vbx)
        r_dvxy.addWidget(QLabel("y:"))
        r_dvxy.addWidget(self._dbl_vby)
        f1.addRow("vertex_box 位置", r_dvxy)

        f1.addRow("legend.loc", self._dbl_lloc)
        r_dlxy = QHBoxLayout()
        r_dlxy.addWidget(QLabel("x:"))
        r_dlxy.addWidget(self._dbl_lx)
        r_dlxy.addWidget(QLabel("y:"))
        r_dlxy.addWidget(self._dbl_ly)
        f1.addRow("legend anchor", r_dlxy)
        lay.addWidget(g_dbl)

        g_dbl_l2 = QGroupBox("2連図用 2つ目の凡例 (double_ternary.legend2)", w)
        f1b = QFormLayout(g_dbl_l2)
        self._dbl_l2_inherit = QCheckBox("共通の legend2 から継承する")
        self._dbl_l2_inherit.setChecked(True)
        self._dbl_l2_loc = QComboBox()
        self._dbl_l2_loc.addItems(_LEGEND_LOCS)
        self._dbl_l2_custom = QCheckBox("位置を手動指定 (OFF時は1つ目の直下)")
        self._dbl_l2_x = _make_dspin(0.98, 0.0, 1.0, 0.01, 3)
        self._dbl_l2_y = _make_dspin(0.60, 0.0, 1.0, 0.01, 3)
        self._dbl_l2_gap = _make_dspin(0.03, 0.0, 0.3, 0.005, 3)
        self._dbl_l2_title = QLineEdit()
        self._dbl_l2_title.setPlaceholderText("空でタイトルなし")
        self._dbl_l2_fs = _make_dspin(9.5, 4.0, 32.0, 0.5, 1)
        self._dbl_l2_frame = QCheckBox("枠線を表示")
        self._dbl_l2_fancy = QCheckBox("角丸 (fancybox)")
        self._dbl_l2_fc = _ColorButton("#FFFFFF")
        self._dbl_l2_ec = _ColorButton("#0F2B3C")
        self._dbl_l2_falpha = _make_dspin(1.0, 0.0, 1.0, 0.05, 2)
        self._dbl_l2_lw = _make_dspin(1.0, 0.1, 5.0, 0.1, 2)
        self._dbl_l2_bpad = _make_dspin(0.6, 0.0, 3.0, 0.1, 2)
        self._dbl_l2_hlen = _make_dspin(0.8, 0.2, 4.0, 0.1, 2)
        self._dbl_l2_htpad = _make_dspin(0.4, 0.0, 3.0, 0.1, 2)

        self._dbl_l2_widgets: list[QWidget] = [
            self._dbl_l2_loc,
            self._dbl_l2_custom,
            self._dbl_l2_x,
            self._dbl_l2_y,
            self._dbl_l2_gap,
            self._dbl_l2_title,
            self._dbl_l2_fs,
            self._dbl_l2_frame,
            self._dbl_l2_fancy,
            self._dbl_l2_fc,
            self._dbl_l2_ec,
            self._dbl_l2_falpha,
            self._dbl_l2_lw,
            self._dbl_l2_bpad,
            self._dbl_l2_hlen,
            self._dbl_l2_htpad,
        ]
        self._dbl_l2_inherit.toggled.connect(self._on_dbl_l2_inherit_toggled)
        self._dbl_l2_loc.currentIndexChanged.connect(self._on_field_changed)
        self._dbl_l2_custom.toggled.connect(self._on_field_changed)
        self._dbl_l2_title.textChanged.connect(self._on_field_changed)
        for sp in (
            self._dbl_l2_x,
            self._dbl_l2_y,
            self._dbl_l2_gap,
            self._dbl_l2_fs,
            self._dbl_l2_falpha,
            self._dbl_l2_lw,
            self._dbl_l2_bpad,
            self._dbl_l2_hlen,
            self._dbl_l2_htpad,
        ):
            sp.valueChanged.connect(self._on_field_changed)
        self._dbl_l2_frame.toggled.connect(self._on_field_changed)
        self._dbl_l2_fancy.toggled.connect(self._on_field_changed)
        self._dbl_l2_fc.color_changed.connect(self._on_field_changed)
        self._dbl_l2_ec.color_changed.connect(self._on_field_changed)

        f1b.addRow("継承", self._dbl_l2_inherit)
        f1b.addRow("loc", self._dbl_l2_loc)
        f1b.addRow("manual anchor", self._dbl_l2_custom)
        r_dl2xy = QHBoxLayout()
        r_dl2xy.addWidget(QLabel("x:"))
        r_dl2xy.addWidget(self._dbl_l2_x)
        r_dl2xy.addWidget(QLabel("y:"))
        r_dl2xy.addWidget(self._dbl_l2_y)
        f1b.addRow("bbox_to_anchor", r_dl2xy)
        f1b.addRow("gap", self._dbl_l2_gap)
        f1b.addRow("title", self._dbl_l2_title)
        f1b.addRow("fontsize", self._dbl_l2_fs)
        f1b.addRow("frameon", self._dbl_l2_frame)
        f1b.addRow("fancybox", self._dbl_l2_fancy)
        f1b.addRow("facecolor", self._dbl_l2_fc)
        f1b.addRow("edgecolor", self._dbl_l2_ec)
        f1b.addRow("framealpha", self._dbl_l2_falpha)
        f1b.addRow("linewidth", self._dbl_l2_lw)
        f1b.addRow("borderpad", self._dbl_l2_bpad)
        f1b.addRow("handlelength", self._dbl_l2_hlen)
        f1b.addRow("handletextpad", self._dbl_l2_htpad)
        lay.addWidget(g_dbl_l2)

        g_gal = QGroupBox("ギャラリー設定 (gallery)", w)
        f2 = QFormLayout(g_gal)
        self._gal_w = _make_ispin(900, 400, 3840, 20)
        self._gal_h = _make_ispin(740, 300, 2160, 20)
        self._gal_dpi = _make_ispin(240, 100, 600, 10)
        r_gsz = QHBoxLayout()
        r_gsz.addWidget(QLabel("幅:"))
        r_gsz.addWidget(self._gal_w)
        r_gsz.addWidget(QLabel("高さ:"))
        r_gsz.addWidget(self._gal_h)
        f2.addRow("detail_window_size (px)", r_gsz)
        f2.addRow("detail_dpi", self._gal_dpi)
        lay.addWidget(g_gal)

        g_srv = QGroupBox("常駐サーバー設定 (server)", w)
        f3 = QFormLayout(g_srv)
        self._srv_host = QLineEdit("127.0.0.1")
        self._srv_port = _make_ispin(8765, 1024, 65535, 1)
        self._srv_start_to = _make_dspin(15.0, 1.0, 120.0, 1.0, 1)
        self._srv_req_to = _make_dspin(30.0, 1.0, 300.0, 1.0, 1)
        self._srv_qt = QCheckBox("起動時に PySide6 を事前ロード")
        f3.addRow("host", self._srv_host)
        f3.addRow("port", self._srv_port)
        f3.addRow("startup_timeout (s)", self._srv_start_to)
        f3.addRow("request_timeout (s)", self._srv_req_to)
        f3.addRow("preload_qt", self._srv_qt)
        lay.addWidget(g_srv)

        lay.addStretch(1)
        return w

    # ---- Sync Config <-> Widgets ----
    def _populate_from_cfg(self, cfg: dict[str, Any]) -> None:
        self._loading = True
        try:
            fam = cfg.get("font", {}).get("family", ["BIZ UDGothic"])
            self._font_family.setText(
                ", ".join(fam) if isinstance(fam, list) else str(fam)
            )
            p_cfg = cfg.get("plot", {})
            self._rast_mode.setCurrentText(str(p_cfg.get("rasterize_mode", "auto")))
            self._rast_thresh.setValue(int(p_cfg.get("rasterize_threshold", 500)))

            fg = cfg["figure"]
            self._fig_w.setValue(float(fg["figsize"][0]))
            self._fig_h.setValue(float(fg["figsize"][1]))
            self._fig_dpi.setValue(int(fg["dpi"]))
            self._fig_pad.setValue(float(fg.get("pad_inches", 0.02)))
            self._fig_bg.set_color(str(fg["facecolor"]))
            self._xlim_min.setValue(float(fg["xlim"][0]))
            self._xlim_max.setValue(float(fg["xlim"][1]))
            self._ylim_min.setValue(float(fg["ylim"][0]))
            self._ylim_max.setValue(float(fg["ylim"][1]))
            ob = fg["outer_border"]
            self._border_en.setChecked(bool(ob["enabled"]))
            self._border_col.set_color(str(ob["color"]))
            self._border_lw.setValue(float(ob["linewidth"]))

            tri = cfg["triangle"]
            self._tri_col.set_color(str(tri["edge_color"]))
            self._tri_lw.setValue(float(tri["edge_linewidth"]))

            gr = cfg["grid"]
            self._grid_steps.setText(", ".join(str(x) for x in gr["steps"]))
            self._grid_col.set_color(str(gr["color"]))
            self._grid_lw.setValue(float(gr["linewidth"]))
            self._grid_ls.setCurrentText(str(gr["linestyle"]))
            self._grid_alpha.setValue(float(gr["alpha"]))

            tk = cfg["ticks"]
            self._tick_steps.setText(
                ", ".join(str(x) for x in tk.get("steps", gr["steps"]))
            )
            self._tick_marks.setChecked(bool(tk.get("show_marks", True)))
            self._tick_len.setValue(float(tk["mark_length"]))
            self._tick_mcol.set_color(str(tk["mark_color"]))
            self._tick_mlw.setValue(float(tk["mark_linewidth"]))
            self._tick_off.setValue(float(tk["label_offset"]))
            self._tick_fs.setValue(float(tk["fontsize"]))
            self._tick_col.set_color(str(tk["color"]))

            vt = cfg["vertices"]
            self._vert_fs.setValue(float(vt["fontsize"]))
            self._vert_fw.setCurrentText(str(vt["fontweight"]))
            self._vert_col.set_color(str(vt["color"]))
            self._vert_ol.setValue(float(vt["offset_left"]))
            self._vert_or.setValue(float(vt["offset_right"]))
            self._vert_ot.setValue(float(vt["offset_top"]))

            ib = cfg["info_box"]
            self._info_x.setValue(float(ib["x"]))
            self._info_y.setValue(float(ib["y"]))
            self._info_ha.setCurrentText(str(ib.get("ha", "left")))
            self._info_va.setCurrentText(str(ib.get("va", "top")))
            self._info_fs.setValue(float(ib["fontsize"]))
            self._info_col.set_color(str(ib["color"]))
            self._info_fc.set_color(str(ib["facecolor"]))
            self._info_ec.set_color(str(ib["edgecolor"]))
            self._info_lw.setValue(float(ib["linewidth"]))
            self._info_pad.setValue(float(ib["pad"]))

            vb = cfg.get("vertex_box", {})
            self._vb_x.setValue(float(vb.get("x", 0.97)))
            self._vb_y.setValue(float(vb.get("y", 0.96)))
            self._vb_fs.setValue(float(vb.get("fontsize", 9.5)))
            self._vb_col.set_color(str(vb.get("color", "#111111")))
            self._vb_frame.setChecked(bool(vb.get("frameon", False)))
            self._vb_fc.set_color(str(vb.get("facecolor", "#FFFFFF")))
            self._vb_ec.set_color(str(vb.get("edgecolor", "#0F2B3C")))
            self._vb_lw.setValue(float(vb.get("linewidth", 1.0)))
            self._vb_pad.setValue(float(vb.get("pad", 0.5)))
            self._vb_gap.setValue(float(vb.get("gap", 0.03)))

            lg = cfg["legend"]
            self._leg_loc.setCurrentText(str(lg["loc"]))
            self._leg_x.setValue(float(lg["bbox_to_anchor"][0]))
            self._leg_y.setValue(float(lg["bbox_to_anchor"][1]))
            self._leg_fs.setValue(float(lg["fontsize"]))
            self._leg_title.setText(
                "" if lg.get("title") is None else str(lg.get("title"))
            )
            self._leg_frame.setChecked(bool(lg["frameon"]))
            self._leg_fancy.setChecked(bool(lg["fancybox"]))
            self._leg_fc.set_color(str(lg.get("facecolor", "#FFFFFF")))
            self._leg_ec.set_color(str(lg["edgecolor"]))
            self._leg_falpha.setValue(float(lg.get("framealpha", 1.0)))
            self._leg_lw.setValue(float(lg["linewidth"]))
            self._leg_bpad.setValue(float(lg["borderpad"]))
            self._leg_hlen.setValue(float(lg.get("handlelength", 0.8)))
            self._leg_htpad.setValue(float(lg.get("handletextpad", 0.4)))

            lg2 = cfg.get("legend2", {})
            self._leg2_loc.setCurrentText(str(lg2.get("loc", "upper right")))
            anc2 = lg2.get("bbox_to_anchor")
            self._leg2_custom.setChecked(
                isinstance(anc2, (list, tuple)) and len(anc2) == 2
            )
            if isinstance(anc2, (list, tuple)) and len(anc2) == 2:
                self._leg2_x.setValue(float(anc2[0]))
                self._leg2_y.setValue(float(anc2[1]))
            self._leg2_gap.setValue(float(lg2.get("gap", 0.03)))
            self._leg2_title.setText(
                "" if lg2.get("title") is None else str(lg2.get("title"))
            )
            leg2_style_keys = (
                "fontsize",
                "frameon",
                "fancybox",
                "facecolor",
                "edgecolor",
                "framealpha",
                "linewidth",
                "borderpad",
                "handlelength",
                "handletextpad",
            )
            has_custom_style = any(k in lg2 for k in leg2_style_keys)
            self._leg2_inherit.setChecked(not has_custom_style)
            eff_lg2 = _deep_merge(lg, lg2) if isinstance(lg2, dict) else lg
            self._leg2_fs.setValue(float(eff_lg2.get("fontsize", 9.5)))
            self._leg2_frame.setChecked(bool(eff_lg2.get("frameon", True)))
            self._leg2_fancy.setChecked(bool(eff_lg2.get("fancybox", False)))
            self._leg2_fc.set_color(str(eff_lg2.get("facecolor", "#FFFFFF")))
            self._leg2_ec.set_color(str(eff_lg2.get("edgecolor", "#0F2B3C")))
            self._leg2_falpha.setValue(float(eff_lg2.get("framealpha", 1.0)))
            self._leg2_lw.setValue(float(eff_lg2.get("linewidth", 1.0)))
            self._leg2_bpad.setValue(float(eff_lg2.get("borderpad", 0.6)))
            self._leg2_hlen.setValue(float(eff_lg2.get("handlelength", 0.8)))
            self._leg2_htpad.setValue(float(eff_lg2.get("handletextpad", 0.4)))
            for sw in self._leg2_style_widgets:
                sw.setEnabled(has_custom_style)

            self._series_table.setRowCount(0)
            for st in cfg.get("series_styles", []):
                self._insert_series_row(st)

            dbl = cfg.get("double_ternary", {})
            self._dbl_gap.setValue(float(dbl.get("gap_pct", 5.0)))
            dfg = dbl.get("figure", {})
            self._dbl_fw.setValue(float(dfg.get("figsize", [9.5, 5.8])[0]))
            self._dbl_fh.setValue(float(dfg.get("figsize", [9.5, 5.8])[1]))
            self._dbl_xmin.setValue(float(dfg.get("xlim", [-68.0, 114.0])[0]))
            self._dbl_xmax.setValue(float(dfg.get("xlim", [-68.0, 114.0])[1]))
            self._dbl_ymin.setValue(float(dfg.get("ylim", [-12.0, 98.0])[0]))
            self._dbl_ymax.setValue(float(dfg.get("ylim", [-12.0, 98.0])[1]))
            dtk = dbl.get("ticks", {})
            dm = dtk.get("show_edge_marks", {})
            dl = dtk.get("show_edge_labels", {})
            for ek in _DOUBLE_EDGES:
                self._edge_mark_chks[ek].setChecked(bool(dm.get(ek, ek != "ac")))
                self._edge_label_chks[ek].setChecked(
                    bool(dl.get(ek, ek not in ("ca", "ac")))
                )
            dvt = dbl.get("vertices", {})
            self._dbl_vob.setValue(float(dvt.get("offset_bottom", 4.5)))
            self._dbl_vot.setValue(float(dvt.get("offset_top", 4.5)))
            self._dbl_vol.setValue(float(dvt.get("offset_left", 5.0)))
            self._dbl_vor.setValue(float(dvt.get("offset_right", 5.0)))
            dib = dbl.get("info_box", {})
            self._dbl_ix.setValue(float(dib.get("x", 0.02)))
            self._dbl_iy.setValue(float(dib.get("y", 0.04)))
            self._dbl_iha.setCurrentText(str(dib.get("ha", "left")))
            self._dbl_iva.setCurrentText(str(dib.get("va", "bottom")))
            dvb = dbl.get("vertex_box", {})
            self._dbl_vbx.setValue(float(dvb.get("x", 0.98)))
            self._dbl_vby.setValue(float(dvb.get("y", 0.96)))
            dlg = dbl.get("legend", {})
            self._dbl_lloc.setCurrentText(str(dlg.get("loc", lg["loc"])))
            dl_anc = dlg.get("bbox_to_anchor", [0.98, 0.96])
            self._dbl_lx.setValue(float(dl_anc[0]))
            self._dbl_ly.setValue(float(dl_anc[1]))

            dl2 = dbl.get("legend2")
            has_dbl_l2 = isinstance(dl2, dict) and len(dl2) > 0
            self._dbl_l2_inherit.setChecked(not has_dbl_l2)
            eff_dl2 = _deep_merge(eff_lg2, dl2) if isinstance(dl2, dict) else eff_lg2
            self._dbl_l2_loc.setCurrentText(
                str(eff_dl2.get("loc", "upper right"))
            )
            dl2_anc = eff_dl2.get("bbox_to_anchor") if has_dbl_l2 else None
            self._dbl_l2_custom.setChecked(
                isinstance(dl2_anc, (list, tuple)) and len(dl2_anc) == 2
            )
            if isinstance(dl2_anc, (list, tuple)) and len(dl2_anc) == 2:
                self._dbl_l2_x.setValue(float(dl2_anc[0]))
                self._dbl_l2_y.setValue(float(dl2_anc[1]))
            self._dbl_l2_gap.setValue(float(eff_dl2.get("gap", 0.03)))
            self._dbl_l2_title.setText(
                "" if eff_dl2.get("title") is None else str(eff_dl2.get("title"))
            )
            self._dbl_l2_fs.setValue(float(eff_dl2.get("fontsize", 9.5)))
            self._dbl_l2_frame.setChecked(bool(eff_dl2.get("frameon", True)))
            self._dbl_l2_fancy.setChecked(bool(eff_dl2.get("fancybox", False)))
            self._dbl_l2_fc.set_color(str(eff_dl2.get("facecolor", "#FFFFFF")))
            self._dbl_l2_ec.set_color(str(eff_dl2.get("edgecolor", "#0F2B3C")))
            self._dbl_l2_falpha.setValue(float(eff_dl2.get("framealpha", 1.0)))
            self._dbl_l2_lw.setValue(float(eff_dl2.get("linewidth", 1.0)))
            self._dbl_l2_bpad.setValue(float(eff_dl2.get("borderpad", 0.6)))
            self._dbl_l2_hlen.setValue(float(eff_dl2.get("handlelength", 0.8)))
            self._dbl_l2_htpad.setValue(float(eff_dl2.get("handletextpad", 0.4)))
            for dw in self._dbl_l2_widgets:
                dw.setEnabled(has_dbl_l2)

            gal = cfg.get("gallery", {})
            gsz = gal.get("detail_window_size", [900, 740])
            self._gal_w.setValue(int(gsz[0]))
            self._gal_h.setValue(int(gsz[1]))
            self._gal_dpi.setValue(int(gal.get("detail_dpi", 240)))

            srv = cfg.get("server", {})
            self._srv_host.setText(str(srv.get("host", "127.0.0.1")))
            self._srv_port.setValue(int(srv.get("port", 8765)))
            self._srv_start_to.setValue(float(srv.get("startup_timeout", 15.0)))
            self._srv_req_to.setValue(float(srv.get("request_timeout", 30.0)))
            self._srv_qt.setChecked(bool(srv.get("preload_qt", True)))
        finally:
            self._loading = False

    def _collect_cfg(self) -> dict[str, Any]:
        cfg = copy.deepcopy(self._cfg)

        fams = [x.strip() for x in self._font_family.text().split(",") if x.strip()]
        cfg.setdefault("font", {})["family"] = fams or ["BIZ UDGothic", "sans-serif"]

        pl = cfg.setdefault("plot", {})
        pl["rasterize_mode"] = self._rast_mode.currentText()
        pl["rasterize_threshold"] = self._rast_thresh.value()

        fg = cfg.setdefault("figure", {})
        fg["figsize"] = [self._fig_w.value(), self._fig_h.value()]
        fg["dpi"] = self._fig_dpi.value()
        fg["pad_inches"] = self._fig_pad.value()
        fg["facecolor"] = self._fig_bg.color()
        fg["xlim"] = [self._xlim_min.value(), self._xlim_max.value()]
        fg["ylim"] = [self._ylim_min.value(), self._ylim_max.value()]
        ob = fg.setdefault("outer_border", {})
        ob["enabled"] = self._border_en.isChecked()
        ob["color"] = self._border_col.color()
        ob["linewidth"] = self._border_lw.value()

        tri = cfg.setdefault("triangle", {})
        tri["edge_color"] = self._tri_col.color()
        tri["edge_linewidth"] = self._tri_lw.value()

        gr = cfg.setdefault("grid", {})
        default_grid_steps = [10, 20, 30, 40, 50, 60, 70, 80, 90]
        gr["steps"] = _parse_steps(
            self._grid_steps.text(), gr.get("steps", default_grid_steps)
        )
        gr["color"] = self._grid_col.color()
        gr["linewidth"] = self._grid_lw.value()
        gr["linestyle"] = self._grid_ls.currentText()
        gr["alpha"] = self._grid_alpha.value()

        tk = cfg.setdefault("ticks", {})
        tk["steps"] = _parse_steps(
            self._tick_steps.text(), tk.get("steps", [20, 40, 60, 80])
        )
        tk["show_marks"] = self._tick_marks.isChecked()
        tk["mark_length"] = self._tick_len.value()
        tk["mark_color"] = self._tick_mcol.color()
        tk["mark_linewidth"] = self._tick_mlw.value()
        tk["label_offset"] = self._tick_off.value()
        tk["fontsize"] = self._tick_fs.value()
        tk["color"] = self._tick_col.color()

        vt = cfg.setdefault("vertices", {})
        vt["fontsize"] = self._vert_fs.value()
        vt["fontweight"] = self._vert_fw.currentText()
        vt["color"] = self._vert_col.color()
        vt["offset_left"] = self._vert_ol.value()
        vt["offset_right"] = self._vert_or.value()
        vt["offset_top"] = self._vert_ot.value()

        ib = cfg.setdefault("info_box", {})
        ib["x"] = self._info_x.value()
        ib["y"] = self._info_y.value()
        ib["ha"] = self._info_ha.currentText()
        ib["va"] = self._info_va.currentText()
        ib["fontsize"] = self._info_fs.value()
        ib["color"] = self._info_col.color()
        ib["facecolor"] = self._info_fc.color()
        ib["edgecolor"] = self._info_ec.color()
        ib["linewidth"] = self._info_lw.value()
        ib["pad"] = self._info_pad.value()

        vb = cfg.setdefault("vertex_box", {})
        vb["x"] = self._vb_x.value()
        vb["y"] = self._vb_y.value()
        vb["fontsize"] = self._vb_fs.value()
        vb["color"] = self._vb_col.color()
        vb["frameon"] = self._vb_frame.isChecked()
        vb["facecolor"] = self._vb_fc.color()
        vb["edgecolor"] = self._vb_ec.color()
        vb["linewidth"] = self._vb_lw.value()
        vb["pad"] = self._vb_pad.value()
        vb["gap"] = self._vb_gap.value()

        lg = cfg.setdefault("legend", {})
        lg["loc"] = self._leg_loc.currentText()
        lg["bbox_to_anchor"] = [self._leg_x.value(), self._leg_y.value()]
        lg["fontsize"] = self._leg_fs.value()
        leg_title_txt = self._leg_title.text().strip()
        lg["title"] = leg_title_txt if leg_title_txt else None
        lg["frameon"] = self._leg_frame.isChecked()
        lg["fancybox"] = self._leg_fancy.isChecked()
        lg["facecolor"] = self._leg_fc.color()
        lg["edgecolor"] = self._leg_ec.color()
        lg["framealpha"] = self._leg_falpha.value()
        lg["linewidth"] = self._leg_lw.value()
        lg["borderpad"] = self._leg_bpad.value()
        lg["handlelength"] = self._leg_hlen.value()
        lg["handletextpad"] = self._leg_htpad.value()

        lg2 = cfg.setdefault("legend2", {})
        lg2["loc"] = self._leg2_loc.currentText()
        lg2["bbox_to_anchor"] = (
            [self._leg2_x.value(), self._leg2_y.value()]
            if self._leg2_custom.isChecked()
            else None
        )
        lg2["gap"] = self._leg2_gap.value()
        leg2_title_txt = self._leg2_title.text().strip()
        if leg2_title_txt:
            lg2["title"] = leg2_title_txt
        elif "title" in lg2:
            lg2["title"] = None

        leg2_style_keys = (
            "fontsize",
            "frameon",
            "fancybox",
            "facecolor",
            "edgecolor",
            "framealpha",
            "linewidth",
            "borderpad",
            "handlelength",
            "handletextpad",
        )
        if self._leg2_inherit.isChecked():
            for k in leg2_style_keys:
                lg2.pop(k, None)
        else:
            lg2["fontsize"] = self._leg2_fs.value()
            lg2["frameon"] = self._leg2_frame.isChecked()
            lg2["fancybox"] = self._leg2_fancy.isChecked()
            lg2["facecolor"] = self._leg2_fc.color()
            lg2["edgecolor"] = self._leg2_ec.color()
            lg2["framealpha"] = self._leg2_falpha.value()
            lg2["linewidth"] = self._leg2_lw.value()
            lg2["borderpad"] = self._leg2_bpad.value()
            lg2["handlelength"] = self._leg2_hlen.value()
            lg2["handletextpad"] = self._leg2_htpad.value()

        styles: list[dict[str, Any]] = []
        for r in range(self._series_table.rowCount()):
            cb_m = self._series_table.cellWidget(r, 0)
            sp_sz = self._series_table.cellWidget(r, 1)
            btn_fc = self._series_table.cellWidget(r, 2)
            btn_ec = self._series_table.cellWidget(r, 4)
            sp_ew = self._series_table.cellWidget(r, 5)
            sp_al = self._series_table.cellWidget(r, 6)
            if (
                isinstance(cb_m, QComboBox)
                and isinstance(sp_sz, QDoubleSpinBox)
                and isinstance(btn_fc, _ColorButton)
                and isinstance(btn_ec, _ColorButton)
                and isinstance(sp_ew, QDoubleSpinBox)
                and isinstance(sp_al, QDoubleSpinBox)
            ):
                styles.append(
                    {
                        "marker": cb_m.currentText(),
                        "markersize": sp_sz.value(),
                        "facecolor": btn_fc.color(),
                        "edgecolor": btn_ec.color(),
                        "edgewidth": sp_ew.value(),
                        "alpha": sp_al.value(),
                    }
                )
        cfg["series_styles"] = styles

        dbl = cfg.setdefault("double_ternary", {})
        dbl["gap_pct"] = self._dbl_gap.value()
        dfg = dbl.setdefault("figure", {})
        dfg["figsize"] = [self._dbl_fw.value(), self._dbl_fh.value()]
        dfg["xlim"] = [self._dbl_xmin.value(), self._dbl_xmax.value()]
        dfg["ylim"] = [self._dbl_ymin.value(), self._dbl_ymax.value()]
        dtk = dbl.setdefault("ticks", {})
        dtk["show_edge_marks"] = {
            ek: self._edge_mark_chks[ek].isChecked() for ek in _DOUBLE_EDGES
        }
        dtk["show_edge_labels"] = {
            ek: self._edge_label_chks[ek].isChecked() for ek in _DOUBLE_EDGES
        }
        dvt = dbl.setdefault("vertices", {})
        dvt["offset_bottom"] = self._dbl_vob.value()
        dvt["offset_top"] = self._dbl_vot.value()
        dvt["offset_left"] = self._dbl_vol.value()
        dvt["offset_right"] = self._dbl_vor.value()
        dib = dbl.setdefault("info_box", {})
        dib["x"] = self._dbl_ix.value()
        dib["y"] = self._dbl_iy.value()
        dib["ha"] = self._dbl_iha.currentText()
        dib["va"] = self._dbl_iva.currentText()
        dvb = dbl.setdefault("vertex_box", {})
        dvb["x"] = self._dbl_vbx.value()
        dvb["y"] = self._dbl_vby.value()
        dlg = dbl.setdefault("legend", {})
        dlg["loc"] = self._dbl_lloc.currentText()
        dlg["bbox_to_anchor"] = [self._dbl_lx.value(), self._dbl_ly.value()]

        if self._dbl_l2_inherit.isChecked():
            dbl.pop("legend2", None)
        else:
            dl2 = dbl.setdefault("legend2", {})
            dl2["loc"] = self._dbl_l2_loc.currentText()
            dl2["bbox_to_anchor"] = (
                [self._dbl_l2_x.value(), self._dbl_l2_y.value()]
                if self._dbl_l2_custom.isChecked()
                else None
            )
            dl2["gap"] = self._dbl_l2_gap.value()
            dl2_t = self._dbl_l2_title.text().strip()
            dl2["title"] = dl2_t if dl2_t else None
            dl2["fontsize"] = self._dbl_l2_fs.value()
            dl2["frameon"] = self._dbl_l2_frame.isChecked()
            dl2["fancybox"] = self._dbl_l2_fancy.isChecked()
            dl2["facecolor"] = self._dbl_l2_fc.color()
            dl2["edgecolor"] = self._dbl_l2_ec.color()
            dl2["framealpha"] = self._dbl_l2_falpha.value()
            dl2["linewidth"] = self._dbl_l2_lw.value()
            dl2["borderpad"] = self._dbl_l2_bpad.value()
            dl2["handlelength"] = self._dbl_l2_hlen.value()
            dl2["handletextpad"] = self._dbl_l2_htpad.value()

        gal = cfg.setdefault("gallery", {})
        gal["detail_window_size"] = [self._gal_w.value(), self._gal_h.value()]
        gal["detail_dpi"] = self._gal_dpi.value()

        srv = cfg.setdefault("server", {})
        srv["host"] = self._srv_host.text().strip() or "127.0.0.1"
        srv["port"] = self._srv_port.value()
        srv["startup_timeout"] = self._srv_start_to.value()
        srv["request_timeout"] = self._srv_req_to.value()
        srv["preload_qt"] = self._srv_qt.isChecked()
        return cfg

    def _on_leg2_inherit_toggled(self, inherit: bool) -> None:
        for sw in self._leg2_style_widgets:
            sw.setEnabled(not inherit)
        self._on_field_changed()

    def _on_dbl_l2_inherit_toggled(self, inherit: bool) -> None:
        for dw in self._dbl_l2_widgets:
            dw.setEnabled(not inherit)
        self._on_field_changed()

    def _on_field_changed(self, *_args: Any) -> None:
        if self._loading:
            return
        if self._auto_chk.isChecked():
            self._schedule_preview()

    def _schedule_preview(self) -> None:
        self._preview_timer.start()

    def _render_preview(self) -> None:
        t0 = time.perf_counter()
        try:
            cfg = self._collect_cfg()
            n_styles = max(1, len(cfg.get("series_styles", [])))
            series = _make_demo_series(n_styles)
            names = list(series.keys())
            legend_groups = None
            if self._split_leg_chk.isChecked() and len(names) >= 2:
                mid = max(1, len(names) // 2)
                legend_groups = {
                    "Group 1": names[:mid],
                    "Group 2": names[mid:],
                }

            info: dict[str, str | float] = {
                "text": "Information\nSample: Preview\nUnit: %",
            }
            if self._mode_combo.currentIndex() == 1:
                fig, _ax = create_double_ternary_chart(
                    series,
                    series,
                    info,
                    vertices=("A", "B", "C", "D"),
                    vertex_descriptions={
                        "A": "Component 1",
                        "B": "Component 2",
                        "C": "Component 3",
                        "D": "Component 4",
                    },
                    legend_groups=legend_groups,
                    config=cfg,
                )
            else:
                fig, _ax = create_ternary_chart(
                    series,
                    info,
                    vertices=("A", "B", "C"),
                    vertex_descriptions={
                        "A": "Component 1",
                        "B": "Component 2",
                        "C": "Component 3",
                    },
                    legend_groups=legend_groups,
                    config=cfg,
                )
            pad = float(cfg.get("figure", {}).get("pad_inches", 0.02))
            png = save_ternary_chart_bytes(
                fig, fmt="png", dpi=130, pad_inches=pad, close=True
            )
            pm = QPixmap()
            pm.loadFromData(QByteArray(png))
            self._preview.set_source_pixmap(pm)
            dt = (time.perf_counter() - t0) * 1000.0
            self.statusBar().showMessage(f"プレビュー更新完了 ({dt:.0f} ms)")
        except Exception as exc:  # noqa: BLE001
            self.statusBar().showMessage(f"プレビューエラー: {exc}")

    def _save_to_path(self, path: Path) -> None:
        cfg = self._collect_cfg()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(cfg, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        self._cfg = cfg
        self._target_path = path
        self._path_label.setText(str(path))
        self.statusBar().showMessage(f"保存しました: {path}", 5000)

    def _on_save(self) -> None:
        try:
            self._save_to_path(self._target_path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "保存エラー", str(exc))

    def _on_save_as(self) -> None:
        path_str, _ = QFileDialog.getSaveFileName(
            self, "設定ファイルを保存", str(self._target_path), "JSON (*.json)"
        )
        if not path_str:
            return
        try:
            self._save_to_path(Path(path_str))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "保存エラー", str(exc))

    def _on_open(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "設定ファイルを開く",
            str(self._target_path.parent),
            "JSON (*.json)",
        )
        if not path_str:
            return
        try:
            with DEFAULT_CONFIG_PATH.open("r", encoding="utf-8") as f:
                base_cfg: dict[str, Any] = json.load(f)
            with Path(path_str).open("r", encoding="utf-8") as f:
                loaded: dict[str, Any] = json.load(f)
            self._cfg = _deep_merge(base_cfg, loaded)
            self._target_path = Path(path_str)
            self._path_label.setText(str(self._target_path))
            self._populate_from_cfg(self._cfg)
            self._render_preview()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "読み込みエラー", str(exc))

    def _on_reset_defaults(self) -> None:
        with DEFAULT_CONFIG_PATH.open("r", encoding="utf-8") as f:
            self._cfg = json.load(f)
        self._populate_from_cfg(self._cfg)
        self._render_preview()
        self.statusBar().showMessage("同梱デフォルト設定を読み込みました", 4000)


def main() -> None:
    app = QApplication(sys.argv)
    target = sys.argv[1] if len(sys.argv) > 1 else None
    win = TernaryConfigEditorWindow(config_path=target)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
