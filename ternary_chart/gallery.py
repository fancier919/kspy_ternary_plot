from __future__ import annotations

import importlib
import math
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, TypedDict, cast

from PySide6.QtCore import QByteArray, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPixmap,
    QResizeEvent,
    QShowEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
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
    LegendGroups,
    create_double_ternary_chart,
    create_ternary_chart,
    load_config,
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
    legend_groups: LegendGroups | None
    gap_pct: float | None
    svg_images: list[dict[str, Any]] | None
    config_path: str | Path | None
    config: dict[str, Any] | None
    row: str | int
    col: str | int
    title: str


def _sanitize_filename(name: str) -> str:
    safe = "".join(
        ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in name
    ).strip("_")
    return safe or "chart"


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
        serieses_abc_raw = spec.get("serieses_abc", spec.get("serieses")) or {}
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
            legend_groups=spec.get("legend_groups"),
            gap_pct=spec.get("gap_pct"),
            svg_images=spec.get("svg_images"),
            config_path=spec.get("config_path") or None,
            config=spec.get("config") or None,
        )
    else:
        serieses_raw = spec.get("serieses") or {}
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
            legend_groups=spec.get("legend_groups"),
            svg_images=spec.get("svg_images"),
            config_path=spec.get("config_path") or None,
            config=spec.get("config") or None,
        )

    return save_ternary_chart_bytes(
        fig,
        fmt=fmt,
        dpi=dpi,
        pad_inches=pad_inches,
        transparent=transparent,
        close=True,
    )


def copy_specs_to_excel_clipboard(
    items: Sequence[tuple[str, Mapping[str, Any]]],
    *,
    dpi: int = 300,
) -> None:
    """Copy one or more charts as vector SVG shapes into the Excel clipboard.

    Uses a running Excel instance (ActiveWorkbook / ActiveSheet) to insert
    temporary SVG pictures and cut them into the clipboard, restoring the
    workbook's Saved status if it was previously saved.
    """
    if not items:
        raise ValueError("No charts selected.")

    try:
        win32_client = importlib.import_module("win32com.client")
    except ImportError as exc:
        raise RuntimeError(
            "Excel クリップボードコピーには pywin32 が必要です。"
        ) from exc

    try:
        excel = win32_client.GetActiveObject("Excel.Application")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "起動中の Excel が見つかりません。Excel を開いた状態で実行してください。"
        ) from exc

    wb = excel.ActiveWorkbook
    ws = excel.ActiveSheet
    if wb is None or ws is None:
        raise RuntimeError(
            "Excel に開いているブックがありません。ブックを1つ開いてください。"
        )

    was_saved = bool(wb.Saved)
    prev_updating = bool(excel.ScreenUpdating)
    added_shapes: list[Any] = []

    try:
        excel.ScreenUpdating = False
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            left_offset = 10.0
            shape_names: list[str] = []

            for idx, (title, spec) in enumerate(items):
                svg_bytes = render_chart_spec_bytes(spec, fmt="svg", dpi=dpi)
                svg_file = tmp_root / f"{idx:03d}_{_sanitize_filename(title)}.svg"
                svg_file.write_bytes(svg_bytes)

                shp = ws.Shapes.AddPicture(
                    Filename=str(svg_file.resolve()),
                    LinkToFile=False,
                    SaveWithDocument=True,
                    Left=left_offset,
                    Top=10.0,
                    Width=-1,
                    Height=-1,
                )
                added_shapes.append(shp)
                shape_names.append(str(shp.Name))
                left_offset += float(shp.Width) + 12.0

            if len(added_shapes) == 1:
                added_shapes[0].Cut()
            else:
                ws.Shapes.Range(shape_names).Cut()
            added_shapes.clear()
    except Exception:
        for shp in added_shapes:
            try:
                shp.Delete()
            except Exception:  # noqa: BLE001
                pass
        raise
    finally:
        if was_saved:
            try:
                wb.Saved = True
            except Exception:  # noqa: BLE001
                pass
        try:
            excel.ScreenUpdating = prev_updating
        except Exception:  # noqa: BLE001
            pass


class _RotatedHeaderLabel(QWidget):
    """Row header widget that renders text rotated 90 degrees counter-clockwise."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = text
        self.setFixedWidth(38)
        self.setMinimumHeight(80)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: ARG002
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        rect = self.rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#E8F1F8"))
        painter.drawRoundedRect(rect, 4, 4)

        font = QFont(self.font())
        font.setBold(True)
        font.setPixelSize(13)
        painter.setFont(font)
        painter.setPen(QColor("#0F2B3C"))

        painter.save()
        painter.translate(0, rect.height())
        painter.rotate(-90)
        text_rect = QRect(4, 2, rect.height() - 8, rect.width() - 4)
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
            self._text,
        )
        painter.restore()


class _ZoomableImageView(QGraphicsView):
    """QGraphicsView supporting Ctrl+wheel zoom, drag pan, and fit-to-window."""

    zoom_changed = Signal(float)

    def __init__(self, pixmap: QPixmap, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self._item = QGraphicsPixmapItem(pixmap)
        self._item.setTransformationMode(
            Qt.TransformationMode.SmoothTransformation
        )
        self._scene.addItem(self._item)
        self._scene.setSceneRect(QRectF(pixmap.rect()))
        self.setScene(self._scene)

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorUnderMouse
        )
        self.setBackgroundBrush(QColor("#F4F6F8"))
        self._fitted_once = False

    def current_scale(self) -> float:
        return float(self.transform().m11())

    def fit_to_window(self) -> None:
        rect = self._scene.sceneRect()
        if not rect.isNull():
            self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
            self.zoom_changed.emit(self.current_scale())

    def reset_zoom(self) -> None:
        self.resetTransform()
        self.zoom_changed.emit(self.current_scale())

    def zoom_by(self, factor: float) -> None:
        new_scale = self.current_scale() * factor
        if 0.05 <= new_scale <= 20.0:
            self.scale(factor, factor)
            self.zoom_changed.emit(self.current_scale())

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._fitted_once:
            self._fitted_once = True
            self.fit_to_window()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta > 0:
                self.zoom_by(1.15)
            elif delta < 0:
                self.zoom_by(1.0 / 1.15)
            event.accept()
            return
        super().wheelEvent(event)


class _ChartDetailDialog(QDialog):
    """Modal dialog showing a zoomable preview with clipboard and export tools."""

    def __init__(
        self,
        title: str,
        spec: Mapping[str, Any],
        *,
        window_size: tuple[int, int] = (900, 740),
        detail_dpi: int = 240,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._spec = spec
        self._detail_dpi = detail_dpi
        self.setWindowTitle(title)
        self.resize(window_size[0], window_size[1])

        raw_png = render_chart_spec_bytes(spec, fmt="png", dpi=detail_dpi)
        self._pixmap = QPixmap()
        self._pixmap.loadFromData(QByteArray(raw_png))

        layout = QVBoxLayout(self)

        # Top zoom toolbar
        zoom_bar = QHBoxLayout()
        btn_back = QPushButton("← 戻る", self)
        btn_back.clicked.connect(self.accept)
        zoom_bar.addWidget(btn_back)
        zoom_bar.addSpacing(8)

        btn_in = QPushButton("拡大 (+)", self)
        btn_out = QPushButton("縮小 (-)", self)
        btn_fit = QPushButton("ウィンドウに合わせる", self)
        btn_100 = QPushButton("100%", self)
        self._zoom_label = QLabel("100%", self)

        zoom_bar.addWidget(btn_in)
        zoom_bar.addWidget(btn_out)
        zoom_bar.addWidget(btn_fit)
        zoom_bar.addWidget(btn_100)
        zoom_bar.addSpacing(8)
        zoom_bar.addWidget(self._zoom_label)
        zoom_bar.addStretch(1)
        zoom_bar.addWidget(QLabel("Ctrl + ホイールで拡大縮小 / ドラッグで移動", self))
        layout.addLayout(zoom_bar)

        self._view = _ZoomableImageView(self._pixmap, self)
        self._view.zoom_changed.connect(
            lambda s: self._zoom_label.setText(f"{round(s * 100)}%")
        )
        btn_in.clicked.connect(lambda: self._view.zoom_by(1.2))
        btn_out.clicked.connect(lambda: self._view.zoom_by(1.0 / 1.2))
        btn_fit.clicked.connect(self._view.fit_to_window)
        btn_100.clicked.connect(self._view.reset_zoom)
        layout.addWidget(self._view, stretch=1)

        # Bottom action buttons
        btn_row = QHBoxLayout()
        btn_copy_png = QPushButton("クリップボードへコピー (PNG)", self)
        btn_copy_png.clicked.connect(self._copy_png)
        btn_row.addWidget(btn_copy_png)

        btn_copy_excel = QPushButton("Excel 用コピー (SVG)", self)
        btn_copy_excel.clicked.connect(self._copy_excel_svg)
        btn_row.addWidget(btn_copy_excel)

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

    def _copy_png(self) -> None:
        QApplication.clipboard().setPixmap(self._pixmap)
        QMessageBox.information(
            self, "コピー完了", "PNG 画像をクリップボードにコピーしました。"
        )

    def _copy_excel_svg(self) -> None:
        try:
            copy_specs_to_excel_clipboard([(self._title, self._spec)], dpi=300)
            QMessageBox.information(
                self,
                "コピー完了",
                "Excel 貼り付け用 SVG をクリップボードにコピーしました。",
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Excel コピーエラー", str(exc))

    def _export(self, fmt: str, *, dpi: int) -> None:
        ext_filter = "SVG (*.svg)" if fmt == "svg" else "PNG (*.png)"
        default_name = f"{_sanitize_filename(self._title)}.{fmt}"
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
    """Selectable & clickable card showing chart title and scaled PNG preview."""

    clicked = Signal(str)
    selection_changed = Signal(str, bool)

    def __init__(
        self,
        key: str,
        title: str,
        pixmap: QPixmap,
        card_width: int,
        *,
        selected: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.key = key
        self.title = title
        self._pixmap = pixmap

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFrameShadow(QFrame.Shadow.Plain)
        self._update_border(selected)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(4)

        self._check = QCheckBox(self)
        chk_w = max(24, self._check.sizeHint().width())
        self._check.setFixedWidth(chk_w)
        self._check.setChecked(selected)
        self._check.toggled.connect(self._on_toggled)
        header.addWidget(self._check)

        self._title_label = QLabel(title, self)
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_label.setStyleSheet("font-weight: bold; color: #0F2B3C;")
        header.addWidget(self._title_label, stretch=1)

        right_spacer = QWidget(self)
        right_spacer.setFixedWidth(chk_w)
        header.addWidget(right_spacer)
        layout.addLayout(header)

        self._img_label = QLabel(self)
        self._img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._img_label.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self._img_label)

        self.set_card_width(card_width)

    def _update_border(self, selected: bool) -> None:
        border = "2px solid #1F77B4" if selected else "1px solid #CFD8DC"
        self.setStyleSheet(
            f"_ChartCard {{ background: #FFFFFF; border: {border}; "
            "border-radius: 4px; }"
            "_ChartCard:hover { border: 1px solid #1F77B4; }"
        )

    def _on_toggled(self, checked: bool) -> None:
        self._update_border(checked)
        self.selection_changed.emit(self.key, checked)

    def set_selected(self, checked: bool) -> None:
        self._check.blockSignals(True)
        self._check.setChecked(checked)
        self._check.blockSignals(False)
        self._update_border(checked)

    def set_card_width(self, card_width: int) -> None:
        img_w = max(80, card_width - 14)
        scaled = self._pixmap.scaledToWidth(
            img_w, Qt.TransformationMode.SmoothTransformation
        )
        self._img_label.setPixmap(scaled)
        self.setFixedWidth(card_width)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if not self._check.geometry().contains(pos):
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
        detail_window_size: tuple[int, int] | None = None,
        detail_dpi: int | None = None,
        config_path: str | Path | None = None,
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

        gal_cfg = load_config(config_path).get("gallery", {})
        if detail_window_size is not None:
            self._detail_window_size = detail_window_size
        else:
            sz = gal_cfg.get("detail_window_size", [900, 740])
            self._detail_window_size = (int(sz[0]), int(sz[1]))
        self._detail_dpi = (
            detail_dpi
            if detail_dpi is not None
            else int(gal_cfg.get("detail_dpi", 240))
        )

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
        self._selected_keys: set[str] = set()
        self._visible_keys: list[str] = list(self._charts.keys())
        self._cards: dict[str, _ChartCard] = {}
        self._last_auto_cols: int = self._columns

        self.setWindowTitle(window_title)
        self.resize(1240, 840)

        self._build_ui()
        self._render_all_previews()
        self._rebuild_grid()

    def _build_ui(self) -> None:
        central = QWidget(self)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(8, 8, 8, 8)
        root_layout.setSpacing(6)

        # Toolbar row 1: Back + View controls
        bar1 = QHBoxLayout()
        btn_back = QPushButton("← 戻る", self)
        btn_back.clicked.connect(self.close)
        bar1.addWidget(btn_back)
        bar1.addSpacing(10)

        bar1.addWidget(QLabel("検索:", self))
        self._search_edit = QLineEdit(self)
        self._search_edit.setPlaceholderText("タイトルで絞り込み...")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.setMaximumWidth(240)
        self._search_edit.textChanged.connect(self._rebuild_grid)
        bar1.addWidget(self._search_edit)

        bar1.addSpacing(10)
        bar1.addWidget(QLabel("カード幅(px):", self))
        self._width_spin = QSpinBox(self)
        self._width_spin.setRange(180, 900)
        self._width_spin.setSingleStep(40)
        self._width_spin.setValue(self._card_width)
        self._width_spin.valueChanged.connect(self._on_width_changed)
        bar1.addWidget(self._width_spin)

        self._col_spin: QSpinBox | None = None
        self._compact_check: QCheckBox | None = None
        self._row_header_combo: QComboBox | None = None
        if self._is_matrix:
            bar1.addSpacing(10)
            bar1.addWidget(QLabel("行ラベル:", self))
            self._row_header_combo = QComboBox(self)
            self._row_header_combo.addItems(["折り返し", "90°回転"])
            self._row_header_combo.currentIndexChanged.connect(self._rebuild_grid)
            bar1.addWidget(self._row_header_combo)

            bar1.addSpacing(10)
            self._compact_check = QCheckBox("空セルを詰める", self)
            self._compact_check.toggled.connect(self._rebuild_grid)
            bar1.addWidget(self._compact_check)
        else:
            bar1.addSpacing(10)
            bar1.addWidget(QLabel("列数:", self))
            self._col_spin = QSpinBox(self)
            self._col_spin.setRange(1, 10)
            self._col_spin.setValue(self._columns)
            self._col_spin.valueChanged.connect(self._on_columns_changed)
            bar1.addWidget(self._col_spin)

        bar1.addStretch(1)
        self._count_label = QLabel(self)
        bar1.addWidget(self._count_label)
        root_layout.addLayout(bar1)

        # Toolbar row 2: Selection, clipboard & export controls
        bar2 = QHBoxLayout()

        btn_sel_all = QPushButton("全選択", self)
        btn_sel_all.clicked.connect(self._select_all_visible)
        bar2.addWidget(btn_sel_all)

        btn_sel_none = QPushButton("全解除", self)
        btn_sel_none.clicked.connect(self._clear_selection)
        bar2.addWidget(btn_sel_none)

        bar2.addSpacing(8)
        btn_save_sel_svg = QPushButton("選択を保存 (SVG)...", self)
        btn_save_sel_svg.clicked.connect(lambda: self._export_selected("svg"))
        bar2.addWidget(btn_save_sel_svg)

        btn_save_sel_png = QPushButton("選択を保存 (PNG)...", self)
        btn_save_sel_png.clicked.connect(lambda: self._export_selected("png"))
        bar2.addWidget(btn_save_sel_png)

        btn_copy_sel_png = QPushButton("選択をコピー (PNG)", self)
        btn_copy_sel_png.clicked.connect(self._copy_selected_png)
        bar2.addWidget(btn_copy_sel_png)

        btn_copy_sel_excel = QPushButton("選択をExcel用コピー (SVG)", self)
        btn_copy_sel_excel.clicked.connect(self._copy_selected_excel_svg)
        bar2.addWidget(btn_copy_sel_excel)

        bar2.addStretch(1)

        btn_save_all = QPushButton("全体を保存 (PNG)...", self)
        btn_save_all.clicked.connect(self._save_gallery_snapshot)
        bar2.addWidget(btn_save_all)

        btn_copy_all = QPushButton("全体をコピー (PNG)", self)
        btn_copy_all.clicked.connect(self._copy_gallery_snapshot)
        bar2.addWidget(btn_copy_all)

        root_layout.addLayout(bar2)

        # Scrollable grid container
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._grid_container = QWidget(self._scroll)
        self._grid_container.setObjectName("galleryGridContainer")
        self._grid_container.setStyleSheet(
            "QWidget#galleryGridContainer { background: #FFFFFF; }"
        )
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
        self._cards.clear()
        while self._grid_layout.count():
            item = self._grid_layout.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

    def _update_count_label(self) -> None:
        self._count_label.setText(
            f"表示: {len(self._visible_keys)} / {len(self._charts)} 件"
            f"（選択: {len(self._selected_keys)} 件）"
        )

    def _on_width_changed(self, value: int) -> None:
        self._card_width = value
        self._rebuild_grid()

    def _on_columns_changed(self, value: int) -> None:
        self._columns = value
        self._rebuild_grid()

    def _on_card_selection_changed(self, key: str, checked: bool) -> None:
        if checked:
            self._selected_keys.add(key)
        else:
            self._selected_keys.discard(key)
        self._update_count_label()

    def _select_all_visible(self) -> None:
        for key in self._visible_keys:
            self._selected_keys.add(key)
            if key in self._cards:
                self._cards[key].set_selected(True)
        self._update_count_label()

    def _clear_selection(self) -> None:
        self._selected_keys.clear()
        for card in self._cards.values():
            card.set_selected(False)
        self._update_count_label()

    def _get_selected_ordered_keys(self) -> list[str]:
        return [k for k in self._charts if k in self._selected_keys]

    def _open_detail(self, key: str) -> None:
        dlg = _ChartDetailDialog(
            self._titles[key],
            self._charts[key],
            window_size=self._detail_window_size,
            detail_dpi=self._detail_dpi,
            parent=self,
        )
        dlg.exec()

    def _export_selected(self, fmt: str) -> None:
        keys = self._get_selected_ordered_keys()
        if not keys:
            QMessageBox.information(
                self, "未選択", "出力するグラフをチェックボックスで選択してください。"
            )
            return

        if len(keys) == 1:
            key = keys[0]
            ext_filter = "SVG (*.svg)" if fmt == "svg" else "PNG (*.png)"
            default_name = f"{_sanitize_filename(self._titles[key])}.{fmt}"
            path_str, _ = QFileDialog.getSaveFileName(
                self, f"{fmt.upper()} として保存", default_name, ext_filter
            )
            if not path_str:
                return
            try:
                data = render_chart_spec_bytes(
                    self._charts[key], fmt=fmt, dpi=300
                )
                Path(path_str).write_bytes(data)
                self.statusBar().showMessage(f"保存しました: {path_str}", 4000)
            except Exception as exc:  # noqa: BLE001
                QMessageBox.critical(self, "保存エラー", str(exc))
            return

        dir_str = QFileDialog.getExistingDirectory(
            self, f"選択した {len(keys)} 件の {fmt.upper()} 保存先フォルダを選択"
        )
        if not dir_str:
            return
        out_dir = Path(dir_str)
        try:
            for idx, key in enumerate(keys, start=1):
                self.statusBar().showMessage(
                    f"保存中... ({idx}/{len(keys)}): {self._titles[key]}"
                )
                QApplication.processEvents()
                data = render_chart_spec_bytes(
                    self._charts[key], fmt=fmt, dpi=300
                )
                out_file = out_dir / f"{_sanitize_filename(self._titles[key])}.{fmt}"
                out_file.write_bytes(data)
            self.statusBar().showMessage(
                f"{len(keys)} 件を {out_dir} に保存しました。", 5000
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "保存エラー", str(exc))

    def _copy_selected_png(self) -> None:
        keys = self._get_selected_ordered_keys()
        if not keys:
            QMessageBox.information(
                self, "未選択", "コピーするグラフをチェックボックスで選択してください。"
            )
            return

        if len(keys) == 1:
            key = keys[0]
            raw = render_chart_spec_bytes(
                self._charts[key], fmt="png", dpi=self._detail_dpi
            )
            img = QImage()
            img.loadFromData(QByteArray(raw))
            QApplication.clipboard().setImage(img)
            self.statusBar().showMessage(
                f"コピーしました (PNG): {self._titles[key]}", 4000
            )
            return

        # Compose multiple selected charts into a single grid QImage
        images: list[QImage] = []
        for key in keys:
            raw = render_chart_spec_bytes(
                self._charts[key], fmt="png", dpi=self._preview_dpi
            )
            img = QImage()
            img.loadFromData(QByteArray(raw))
            images.append(img)

        cols = min(len(images), max(1, self._columns))
        rows = math.ceil(len(images) / cols)
        cell_w = max(im.width() for im in images)
        cell_h = max(im.height() for im in images)
        pad = 12
        total_w = cols * cell_w + (cols + 1) * pad
        total_h = rows * cell_h + (rows + 1) * pad

        canvas = QImage(total_w, total_h, QImage.Format.Format_ARGB32)
        canvas.fill(QColor("#FFFFFF"))
        painter = QPainter(canvas)
        for idx, im in enumerate(images):
            r = idx // cols
            c = idx % cols
            x = pad + c * (cell_w + pad) + (cell_w - im.width()) // 2
            y = pad + r * (cell_h + pad) + (cell_h - im.height()) // 2
            painter.drawImage(QPointF(x, y), im)
        painter.end()

        QApplication.clipboard().setImage(canvas)
        self.statusBar().showMessage(
            f"選択した {len(keys)} 件を1枚の PNG としてコピーしました。", 4000
        )

    def _copy_selected_excel_svg(self) -> None:
        keys = self._get_selected_ordered_keys()
        if not keys:
            QMessageBox.information(
                self,
                "未選択",
                "Excel 用にコピーするグラフをチェックボックスで選択してください。",
            )
            return
        try:
            items = [(self._titles[k], self._charts[k]) for k in keys]
            copy_specs_to_excel_clipboard(items, dpi=300)
            self.statusBar().showMessage(
                f"選択した {len(keys)} 件を Excel 貼り付け用 SVG としてコピーしました。",
                5000,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Excel コピーエラー", str(exc))

    def _draw_card_on_painter(
        self,
        painter: QPainter,
        key: str,
        x: int,
        y: int,
        card_w: int,
        card_h: int,
    ) -> None:
        """Draw a single chart card (border, centered title, image) offscreen."""
        rect = QRect(x, y, card_w, card_h)
        painter.setPen(QColor("#CFD8DC"))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawRoundedRect(rect, 4, 4)

        title_font = QFont(self.font())
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor("#0F2B3C"))
        title_h = 24
        painter.drawText(
            QRect(x + 6, y + 6, card_w - 12, title_h),
            int(Qt.AlignmentFlag.AlignCenter),
            self._titles[key],
        )

        pm = self._pixmaps[key]
        img_w = max(80, card_w - 14)
        scaled = pm.scaledToWidth(
            img_w, Qt.TransformationMode.SmoothTransformation
        )
        img_x = x + (card_w - scaled.width()) // 2
        img_y = y + 6 + title_h + 4
        painter.drawPixmap(img_x, img_y, scaled)

    def _compute_card_height(self, key: str, card_w: int) -> int:
        pm = self._pixmaps[key]
        img_w = max(80, card_w - 14)
        img_h = max(1, round(pm.height() * (img_w / max(1, pm.width()))))
        return 6 + 24 + 4 + img_h + 6

    def _render_gallery_snapshot(self) -> QImage:
        """Render the current gallery layout offscreen without touching the UI."""
        card_w = self._card_width
        spacing = 10
        margin = 12
        compact = (
            self._compact_check is not None and self._compact_check.isChecked()
        )
        keys = self._visible_keys
        if not keys:
            empty_img = QImage(320, 120, QImage.Format.Format_ARGB32)
            empty_img.fill(QColor("#FFFFFF"))
            return empty_img

        if self._is_matrix and not compact:
            rows: list[str] = (
                list(self._row_order_arg)
                if self._row_order_arg is not None
                else []
            )
            cols: list[str] = (
                list(self._col_order_arg)
                if self._col_order_arg is not None
                else []
            )
            for spec in self._charts.values():
                r_val = str(spec.get("row", ""))
                c_val = str(spec.get("col", ""))
                if r_val not in rows:
                    rows.append(r_val)
                if c_val not in cols:
                    cols.append(c_val)

            cell_map: dict[tuple[str, str], list[str]] = {}
            for k in keys:
                spec = self._charts[k]
                rc = (str(spec.get("row", "")), str(spec.get("col", "")))
                cell_map.setdefault(rc, []).append(k)

            rotate = (
                self._row_header_combo is not None
                and self._row_header_combo.currentIndex() == 1
            )
            row_hdr_w = 38 if rotate else 110
            col_hdr_h = 34
            row_heights: list[int] = []
            for r_label in rows:
                max_h = 80
                for c_label in cols:
                    ckeys = cell_map.get((r_label, c_label), [])
                    if ckeys:
                        stack_h = sum(
                            self._compute_card_height(k, card_w) for k in ckeys
                        ) + 6 * (len(ckeys) - 1)
                        max_h = max(max_h, stack_h)
                row_heights.append(max_h)

            total_w = (
                margin * 2
                + row_hdr_w
                + spacing
                + len(cols) * card_w
                + max(0, len(cols) - 1) * spacing
            )
            total_h = (
                margin * 2
                + col_hdr_h
                + spacing
                + sum(row_heights)
                + max(0, len(rows) - 1) * spacing
            )
            image = QImage(total_w, total_h, QImage.Format.Format_ARGB32)
            image.fill(QColor("#FFFFFF"))
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

            hdr_font = QFont(self.font())
            hdr_font.setBold(True)
            hdr_font.setPixelSize(13)

            # Column headers
            for c_idx, c_label in enumerate(cols):
                cx = margin + row_hdr_w + spacing + c_idx * (card_w + spacing)
                hdr_rect = QRect(cx, margin, card_w, col_hdr_h)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#E8F1F8"))
                painter.drawRoundedRect(hdr_rect, 4, 4)
                painter.setFont(hdr_font)
                painter.setPen(QColor("#0F2B3C"))
                painter.drawText(
                    hdr_rect,
                    int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                    c_label or "-",
                )

            # Rows
            cur_y = margin + col_hdr_h + spacing
            for r_idx, r_label in enumerate(rows):
                rh = row_heights[r_idx]
                rhdr_rect = QRect(margin, cur_y, row_hdr_w, rh)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#E8F1F8"))
                painter.drawRoundedRect(rhdr_rect, 4, 4)
                painter.setFont(hdr_font)
                painter.setPen(QColor("#0F2B3C"))
                if rotate:
                    painter.save()
                    painter.translate(margin, cur_y + rh)
                    painter.rotate(-90)
                    painter.drawText(
                        QRect(4, 2, rh - 8, row_hdr_w - 4),
                        int(
                            Qt.AlignmentFlag.AlignCenter
                            | Qt.TextFlag.TextWordWrap
                        ),
                        r_label or "-",
                    )
                    painter.restore()
                else:
                    painter.drawText(
                        rhdr_rect.adjusted(6, 4, -6, -4),
                        int(
                            Qt.AlignmentFlag.AlignCenter
                            | Qt.TextFlag.TextWordWrap
                        ),
                        r_label or "-",
                    )

                for c_idx, c_label in enumerate(cols):
                    cx = margin + row_hdr_w + spacing + c_idx * (card_w + spacing)
                    ckeys = cell_map.get((r_label, c_label), [])
                    if not ckeys:
                        painter.setPen(QColor("#DCE3E8"))
                        painter.setBrush(QColor("#F7F9FA"))
                        painter.drawRoundedRect(QRect(cx, cur_y, card_w, rh), 4, 4)
                    else:
                        cy = cur_y
                        for k in ckeys:
                            ch = self._compute_card_height(k, card_w)
                            self._draw_card_on_painter(
                                painter, k, cx, cy, card_w, ch
                            )
                            cy += ch + 6
                cur_y += rh + spacing

            painter.end()
            return image

        # Wrap grid mode offscreen render
        cols_n = self._effective_wrap_columns()
        rows_n = math.ceil(len(keys) / cols_n)
        row_heights_wrap: list[int] = []
        for r in range(rows_n):
            row_keys = keys[r * cols_n : (r + 1) * cols_n]
            row_heights_wrap.append(
                max(self._compute_card_height(k, card_w) for k in row_keys)
            )
        used_cols = min(cols_n, len(keys))
        total_w = margin * 2 + used_cols * card_w + max(0, used_cols - 1) * spacing
        total_h = (
            margin * 2
            + sum(row_heights_wrap)
            + max(0, rows_n - 1) * spacing
        )
        image = QImage(total_w, total_h, QImage.Format.Format_ARGB32)
        image.fill(QColor("#FFFFFF"))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        cur_y = margin
        for r in range(rows_n):
            row_keys = keys[r * cols_n : (r + 1) * cols_n]
            for c, k in enumerate(row_keys):
                cx = margin + c * (card_w + spacing)
                ch = self._compute_card_height(k, card_w)
                self._draw_card_on_painter(painter, k, cx, cur_y, card_w, ch)
            cur_y += row_heights_wrap[r] + spacing

        painter.end()
        return image

    def _save_gallery_snapshot(self) -> None:
        path_str, _ = QFileDialog.getSaveFileName(
            self, "ギャラリー全体を保存", "ternary_gallery.png", "PNG (*.png)"
        )
        if not path_str:
            return
        image = self._render_gallery_snapshot()
        if image.save(path_str, b"PNG"):
            self.statusBar().showMessage(f"全体画像を保存しました: {path_str}", 4000)
        else:
            QMessageBox.critical(self, "保存エラー", "画像の保存に失敗しました。")

    def _copy_gallery_snapshot(self) -> None:
        image = self._render_gallery_snapshot()
        QApplication.clipboard().setImage(image)
        self.statusBar().showMessage(
            "ギャラリー全体の画像をクリップボードにコピーしました。", 4000
        )

    def _make_col_header(self, text: str) -> QLabel:
        lbl = QLabel(text, self._grid_container)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(
            "font-weight: bold; font-size: 13px; color: #0F2B3C; "
            "background: #E8F1F8; padding: 6px 10px; border-radius: 4px;"
        )
        return lbl

    def _make_row_header(self, text: str) -> QWidget:
        rotate = (
            self._row_header_combo is not None
            and self._row_header_combo.currentIndex() == 1
        )
        if rotate:
            return _RotatedHeaderLabel(text, self._grid_container)
        lbl = QLabel(text, self._grid_container)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        lbl.setFixedWidth(110)
        lbl.setStyleSheet(
            "font-weight: bold; font-size: 13px; color: #0F2B3C; "
            "background: #E8F1F8; padding: 6px 8px; border-radius: 4px;"
        )
        return lbl

    def _make_card(self, key: str, parent: QWidget) -> _ChartCard:
        card = _ChartCard(
            key,
            self._titles[key],
            self._pixmaps[key],
            self._card_width,
            selected=key in self._selected_keys,
            parent=parent,
        )
        card.clicked.connect(self._open_detail)
        card.selection_changed.connect(self._on_card_selection_changed)
        self._cards[key] = card
        return card

    def _rebuild_grid(self) -> None:
        self._clear_grid()
        query = self._search_edit.text().strip().lower()
        self._visible_keys = [
            k
            for k in self._charts
            if not query
            or query in self._titles[k].lower()
            or query in k.lower()
        ]
        self._update_count_label()

        compact = (
            self._compact_check is not None and self._compact_check.isChecked()
        )
        if self._is_matrix and not compact:
            self._build_matrix_layout(self._visible_keys)
        else:
            self._build_wrap_layout(self._visible_keys)

    def _effective_wrap_columns(self) -> int:
        if self._is_matrix:
            spacing = 10
            avail_w = max(self._card_width, self._scroll.viewport().width() - 24)
            return max(1, (avail_w + spacing) // (self._card_width + spacing))
        return self._columns

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        compact = (
            self._compact_check is not None and self._compact_check.isChecked()
        )
        if self._is_matrix and compact:
            new_cols = self._effective_wrap_columns()
            if new_cols != self._last_auto_cols:
                self._rebuild_grid()

    def _build_wrap_layout(self, keys: list[str]) -> None:
        cols = self._effective_wrap_columns()
        self._last_auto_cols = cols
        for idx, key in enumerate(keys):
            r = idx // cols
            c = idx % cols
            card = self._make_card(key, self._grid_container)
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

        for c_idx, c_label in enumerate(cols, start=1):
            hdr = self._make_col_header(c_label or "-")
            hdr.setFixedWidth(self._card_width)
            self._grid_layout.addWidget(hdr, 0, c_idx)

        for r_idx, r_label in enumerate(rows, start=1):
            hdr = self._make_row_header(r_label or "-")
            self._grid_layout.addWidget(hdr, r_idx, 0)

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
                    card = self._make_card(cell_keys[0], self._grid_container)
                    self._grid_layout.addWidget(card, r_idx, c_idx)
                else:
                    stack = QWidget(self._grid_container)
                    vlay = QVBoxLayout(stack)
                    vlay.setContentsMargins(0, 0, 0, 0)
                    vlay.setSpacing(6)
                    for k in cell_keys:
                        vlay.addWidget(self._make_card(k, stack))
                    self._grid_layout.addWidget(stack, r_idx, c_idx)
