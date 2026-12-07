from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, TypedDict, cast

from PySide6.QtCore import QByteArray, Qt, Signal
from PySide6.QtGui import QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .ternary_plot import (
    create_double_ternary_chart,
    create_ternary_chart,
    save_ternary_chart_bytes,
)


class ChartSpec(TypedDict, total=False):
    """Input dictionary schema for a single chart in TernaryGalleryWindow."""

    chart_type: Literal["single", "double"]
    serieses: dict[str, dict[str, list[float]]]
    serieses_abc: dict[str, dict[str, list[float]]]
    serieses_cda: dict[str, dict[str, list[float]]] | None
    info: dict[str, str | float] | None
    vertices: tuple[str, str, str] | tuple[str, str, str, str]
    vertex_descriptions: dict[str, str] | tuple[str, ...] | None
    gap_pct: float | None
    svg_images: list[dict[str, Any]] | None
    config_path: str | Path | None
    config: dict[str, Any] | None
    row: str | int
    col: str | int
    title: str


def _is_double_spec(spec: Mapping[str, Any]) -> bool:
    chart_type = spec.get("chart_type")
    if chart_type == "double":
        return True
    if chart_type == "single":
        return False
    return "serieses_abc" in spec or spec.get("serieses_cda") is not None


def render_chart_spec_bytes(
    spec: Mapping[str, Any],
    *,
    fmt: str = "png",
    dpi: int | None = None,
    pad_inches: float | None = None,
    transparent: bool = False,
) -> bytes:
    """Render a ChartSpec dict into image bytes (PNG, SVG, etc.)."""
    if _is_double_spec(spec):
        serieses_abc_raw = spec.get("serieses_abc", spec.get("serieses"))
        if not isinstance(serieses_abc_raw, dict):
            raise TypeError(
                "Double chart spec requires dict 'serieses_abc' or 'serieses'."
            )
        serieses_abc = cast(dict[str, dict[str, list[float]]], serieses_abc_raw)
        vertices_raw = spec.get("vertices")
        if isinstance(vertices_raw, (list, tuple)) and len(vertices_raw) == 4:
            vertices_4: tuple[str, str, str, str] = (
                str(vertices_raw[0]),
                str(vertices_raw[1]),
                str(vertices_raw[2]),
                str(vertices_raw[3]),
            )
        else:
            vertices_4 = ("A", "B", "C", "D")
        fig, _ax = create_double_ternary_chart(
            serieses_abc=serieses_abc,
            serieses_cda=spec.get("serieses_cda"),
            info=spec.get("info"),
            vertices=vertices_4,
            vertex_descriptions=spec.get("vertex_descriptions"),
            gap_pct=spec.get("gap_pct"),
            svg_images=spec.get("svg_images"),
            config_path=spec.get("config_path"),
            config=spec.get("config"),
        )
    else:
        serieses_raw = spec.get("serieses")
        if not isinstance(serieses_raw, dict):
            raise TypeError("Single chart spec requires dict 'serieses'.")
        serieses = cast(dict[str, dict[str, list[float]]], serieses_raw)
        vertices_raw = spec.get("vertices")
        if isinstance(vertices_raw, (list, tuple)) and len(vertices_raw) == 3:
            vertices_3: tuple[str, str, str] = (
                str(vertices_raw[0]),
                str(vertices_raw[1]),
                str(vertices_raw[2]),
            )
        else:
            vertices_3 = ("A", "B", "C")
        fig, _ax = create_ternary_chart(
            serieses=serieses,
            info=spec.get("info"),
            vertices=vertices_3,
            vertex_descriptions=spec.get("vertex_descriptions"),
            svg_images=spec.get("svg_images"),
            config_path=spec.get("config_path"),
            config=spec.get("config"),
        )

    return save_ternary_chart_bytes(
        fig,
        fmt=fmt,
        dpi=dpi,
        pad_inches=pad_inches,
        transparent=transparent,
        close=True,
    )


class _ChartDetailDialog(QDialog):
    """Modal dialog showing a larger preview with SVG/PNG export buttons."""

    def __init__(
        self,
        title: str,
        spec: Mapping[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._spec = spec
        self.setWindowTitle(title)
        self.resize(860, 720)

        layout = QVBoxLayout(self)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        self._img_label = QLabel(scroll)
        self._img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        scroll.setWidget(self._img_label)
        layout.addWidget(scroll, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        btn_svg = QPushButton("SVG で保存...", self)
        btn_svg.clicked.connect(lambda: self._export("svg", dpi=300))
        btn_row.addWidget(btn_svg)

        btn_png = QPushButton("PNG (300dpi) で保存...", self)
        btn_png.clicked.connect(lambda: self._export("png", dpi=300))
        btn_row.addWidget(btn_png)

        btn_close = QPushButton("閉じる", self)
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)

        layout.addLayout(btn_row)

        raw_png = render_chart_spec_bytes(spec, fmt="png", dpi=220)
        pixmap = QPixmap()
        pixmap.loadFromData(QByteArray(raw_png))
        self._img_label.setPixmap(pixmap)

    def _export(self, fmt: str, *, dpi: int) -> None:
        ext_filter = "SVG (*.svg)" if fmt == "svg" else "PNG (*.png)"
        safe_name = "".join(
            ch if ch.isalnum() or ch in ("-", "_", ".") else "_"
            for ch in self._title
        )
        default_name = f"{safe_name}.{fmt}"
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            f"{fmt.upper()} として保存",
            default_name,
            ext_filter,
        )
        if not path_str:
            return
        try:
            data = render_chart_spec_bytes(self._spec, fmt=fmt, dpi=dpi)
            Path(path_str).write_bytes(data)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "保存エラー", str(exc))


class _ChartCard(QFrame):
    """Clickable card displaying a chart title and its scaled PNG preview."""

    clicked = Signal(str)

    def __init__(
        self,
        key: str,
        title: str,
        pixmap: QPixmap,
        card_width: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.key = key
        self.title = title
        self._pixmap = pixmap

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFrameShadow(QFrame.Shadow.Plain)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            "_ChartCard { background: #FFFFFF; border: 1px solid #CFD8DC; "
            "border-radius: 4px; }"
            "_ChartCard:hover { border: 1px solid #1F77B4; }"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        self._title_label = QLabel(title, self)
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_label.setStyleSheet("font-weight: bold; color: #0F2B3C;")
        layout.addWidget(self._title_label)

        self._img_label = QLabel(self)
        self._img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._img_label)

        self.set_card_width(card_width)

    def set_card_width(self, card_width: int) -> None:
        img_w = max(80, card_width - 14)
        scaled = self._pixmap.scaledToWidth(
            img_w, Qt.TransformationMode.SmoothTransformation
        )
        self._img_label.setPixmap(scaled)
        self.setFixedWidth(card_width)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)
        super().mousePressEvent(event)


class _EmptyCell(QFrame):
    """Placeholder cell keeping matrix column alignment for missing entries."""

    def __init__(self, card_width: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet(
            "background: #F7F9FA; border: 1px dashed #DCE3E8; border-radius: 4px;"
        )
        self.setFixedWidth(card_width)
        self.setMinimumHeight(80)


class TernaryGalleryWindow(QMainWindow):
    """Standalone gallery window for viewing multiple ternary charts side by side.

    Supports two layout modes automatically:
    - Matrix mode: when any chart spec defines 'row'/'col' (or row_order/col_order
      is given). Missing cells remain empty so rows and columns stay aligned.
    - Grid mode: simple left-to-right wrapping grid with adjustable column count.
    """

    def __init__(
        self,
        charts: Mapping[str, Mapping[str, Any]],
        *,
        row_order: Sequence[str | int] | None = None,
        col_order: Sequence[str | int] | None = None,
        columns: int = 3,
        card_width: int = 360,
        preview_dpi: int = 130,
        window_title: str = "Ternary Chart Gallery",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._charts: dict[str, dict[str, Any]] = {
            k: dict(v) for k, v in charts.items()
        }
        self._row_order_arg = (
            [str(r) for r in row_order] if row_order is not None else None
        )
        self._col_order_arg = (
            [str(c) for c in col_order] if col_order is not None else None
        )
        self._columns = max(1, columns)
        self._card_width = max(160, card_width)
        self._preview_dpi = preview_dpi

        self._is_matrix = (
            self._row_order_arg is not None
            or self._col_order_arg is not None
            or any(
                "row" in spec or "col" in spec for spec in self._charts.values()
            )
        )

        self._pixmaps: dict[str, QPixmap] = {}
        self._titles: dict[str, str] = {
            k: str(v.get("title", k)) for k, v in self._charts.items()
        }

        self.setWindowTitle(window_title)
        self.resize(1200, 820)

        self._build_ui()
        self._render_all_previews()
        self._rebuild_grid()

    def _build_ui(self) -> None:
        central = QWidget(self)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(8, 8, 8, 8)
        root_layout.setSpacing(6)

        # Toolbar row
        bar = QHBoxLayout()

        bar.addWidget(QLabel("検索:", self))
        self._search_edit = QLineEdit(self)
        self._search_edit.setPlaceholderText("タイトルで絞り込み...")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.setMaximumWidth(260)
        self._search_edit.textChanged.connect(self._rebuild_grid)
        bar.addWidget(self._search_edit)

        bar.addSpacing(12)
        bar.addWidget(QLabel("カード幅(px):", self))
        self._width_spin = QSpinBox(self)
        self._width_spin.setRange(180, 900)
        self._width_spin.setSingleStep(40)
        self._width_spin.setValue(self._card_width)
        self._width_spin.valueChanged.connect(self._on_width_changed)
        bar.addWidget(self._width_spin)

        self._col_spin: QSpinBox | None = None
        self._compact_check: QCheckBox | None = None
        if self._is_matrix:
            bar.addSpacing(12)
            self._compact_check = QCheckBox("空セルを詰めて表示", self)
            self._compact_check.toggled.connect(self._rebuild_grid)
            bar.addWidget(self._compact_check)
        else:
            bar.addSpacing(12)
            bar.addWidget(QLabel("列数:", self))
            self._col_spin = QSpinBox(self)
            self._col_spin.setRange(1, 10)
            self._col_spin.setValue(self._columns)
            self._col_spin.valueChanged.connect(self._on_columns_changed)
            bar.addWidget(self._col_spin)

        bar.addStretch(1)
        self._count_label = QLabel(self)
        bar.addWidget(self._count_label)
        root_layout.addLayout(bar)

        # Scrollable grid container
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._grid_container = QWidget(self._scroll)
        self._grid_layout = QGridLayout(self._grid_container)
        self._grid_layout.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        self._grid_layout.setSpacing(10)
        self._scroll.setWidget(self._grid_container)
        root_layout.addWidget(self._scroll, stretch=1)

        self.setCentralWidget(central)

    def _render_all_previews(self) -> None:
        total = len(self._charts)
        status_bar = self.statusBar()
        for idx, (key, spec) in enumerate(self._charts.items(), start=1):
            status_bar.showMessage(f"描画中... ({idx}/{total}): {self._titles[key]}")
            QApplication.processEvents()
            png_bytes = render_chart_spec_bytes(
                spec, fmt="png", dpi=self._preview_dpi
            )
            pm = QPixmap()
            pm.loadFromData(QByteArray(png_bytes))
            self._pixmaps[key] = pm
        status_bar.showMessage(f"完了: {total} 件のグラフを表示中", 4000)

    def _clear_grid(self) -> None:
        while self._grid_layout.count():
            item = self._grid_layout.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

    def _on_width_changed(self, value: int) -> None:
        self._card_width = value
        self._rebuild_grid()

    def _on_columns_changed(self, value: int) -> None:
        self._columns = value
        self._rebuild_grid()

    def _open_detail(self, key: str) -> None:
        dlg = _ChartDetailDialog(self._titles[key], self._charts[key], parent=self)
        dlg.exec()

    def _make_header_label(self, text: str) -> QLabel:
        lbl = QLabel(text, self._grid_container)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(
            "font-weight: bold; font-size: 13px; color: #0F2B3C; "
            "background: #E8F1F8; padding: 6px 10px; border-radius: 4px;"
        )
        return lbl

    def _rebuild_grid(self) -> None:
        self._clear_grid()
        query = self._search_edit.text().strip().lower()
        visible_keys = [
            k
            for k in self._charts
            if not query
            or query in self._titles[k].lower()
            or query in k.lower()
        ]
        self._count_label.setText(f"{len(visible_keys)} / {len(self._charts)} 件")

        compact = (
            self._compact_check is not None and self._compact_check.isChecked()
        )
        if self._is_matrix and not compact:
            self._build_matrix_layout(visible_keys)
        else:
            self._build_wrap_layout(visible_keys)

    def _build_wrap_layout(self, keys: list[str]) -> None:
        cols = self._columns
        for idx, key in enumerate(keys):
            r = idx // cols
            c = idx % cols
            card = _ChartCard(
                key,
                self._titles[key],
                self._pixmaps[key],
                self._card_width,
                parent=self._grid_container,
            )
            card.clicked.connect(self._open_detail)
            self._grid_layout.addWidget(card, r, c)

    def _build_matrix_layout(self, visible_keys: list[str]) -> None:
        rows: list[str] = (
            list(self._row_order_arg) if self._row_order_arg is not None else []
        )
        cols: list[str] = (
            list(self._col_order_arg) if self._col_order_arg is not None else []
        )
        for spec in self._charts.values():
            r_val = str(spec.get("row", ""))
            c_val = str(spec.get("col", ""))
            if r_val not in rows:
                rows.append(r_val)
            if c_val not in cols:
                cols.append(c_val)

        # Column headers (row 0, col 1..N)
        for c_idx, c_label in enumerate(cols, start=1):
            hdr = self._make_header_label(c_label or "-")
            hdr.setFixedWidth(self._card_width)
            self._grid_layout.addWidget(hdr, 0, c_idx)

        # Row headers (row 1..M, col 0)
        for r_idx, r_label in enumerate(rows, start=1):
            hdr = self._make_header_label(r_label or "-")
            hdr.setMinimumWidth(48)
            self._grid_layout.addWidget(hdr, r_idx, 0)

        # Group visible keys by (row, col)
        cell_map: dict[tuple[str, str], list[str]] = {}
        for key in visible_keys:
            spec = self._charts[key]
            rc = (str(spec.get("row", "")), str(spec.get("col", "")))
            cell_map.setdefault(rc, []).append(key)

        for r_idx, r_label in enumerate(rows, start=1):
            for c_idx, c_label in enumerate(cols, start=1):
                cell_keys = cell_map.get((r_label, c_label), [])
                if not cell_keys:
                    empty = _EmptyCell(self._card_width, parent=self._grid_container)
                    self._grid_layout.addWidget(empty, r_idx, c_idx)
                elif len(cell_keys) == 1:
                    k = cell_keys[0]
                    card = _ChartCard(
                        k,
                        self._titles[k],
                        self._pixmaps[k],
                        self._card_width,
                        parent=self._grid_container,
                    )
                    card.clicked.connect(self._open_detail)
                    self._grid_layout.addWidget(card, r_idx, c_idx)
                else:
                    # Multiple charts assigned to the same (row, col): stack vertically
                    stack = QWidget(self._grid_container)
                    vlay = QVBoxLayout(stack)
                    vlay.setContentsMargins(0, 0, 0, 0)
                    vlay.setSpacing(6)
                    for k in cell_keys:
                        card = _ChartCard(
                            k,
                            self._titles[k],
                            self._pixmaps[k],
                            self._card_width,
                            parent=stack,
                        )
                        card.clicked.connect(self._open_detail)
                        vlay.addWidget(card)
                    self._grid_layout.addWidget(stack, r_idx, c_idx)
