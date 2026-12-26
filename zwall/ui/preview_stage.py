"""macOS-style dual Desktop & Lock Screen live preview stage."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QImageReader,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..models import DisplayInfo, FillMode
from ..scanner import is_supported_image
from ..theme import ThemePalette


def _load_preview_pixmap(path: Optional[Path], target_size: QSize) -> Optional[QPixmap]:
    if path is None or not path.exists():
        return None
    target = path
    if target.is_dir():
        # Resolve KPackage directory to best preview file
        from ..scanner import scan_kpackage

        pkg = scan_kpackage(target)
        if pkg is None:
            return None
        target = pkg.preview_light

    reader = QImageReader(str(target))
    reader.setAutoTransform(True)
    orig = reader.size()
    if orig.isValid():
        scaled = orig.scaled(
            QSize(max(target_size.width() * 2, 720), max(target_size.height() * 2, 450)),
            Qt.AspectRatioMode.KeepAspectRatio,
        )
        reader.setScaledSize(scaled)
    img = reader.read()
    if img.isNull():
        return None
    return QPixmap.fromImage(img)


class ScreenPreviewCanvas(QWidget):
    """Crisp miniature monitor preview for either Desktop or Lock Screen.

    Supports live FillMode rendering, macOS-style lock screen clock overlay or
    subtle KDE desktop panel hint, and direct file drag-and-drop.
    """

    fileDropped = Signal(Path)

    def __init__(self, mode: str, palette: ThemePalette, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.mode = mode  # "desktop" or "lockscreen"
        self._palette = palette
        self._pixmap: Optional[QPixmap] = None
        self._image_path: Optional[Path] = None
        self._fill_mode: FillMode = FillMode.FILL
        self._drag_hover = False
        self._is_previewing_selection = False

        self.setAcceptDrops(True)
        self.setMinimumSize(260, 162)
        self.setMaximumHeight(210)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        if self.mode == "lockscreen":
            self._clock_timer = QTimer(self)
            self._clock_timer.timeout.connect(self.update)
            self._clock_timer.start(30_000)

    def set_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_wallpaper(
        self,
        path: Optional[Path],
        fill_mode: FillMode = FillMode.FILL,
        is_preview: bool = False,
    ) -> None:
        self._fill_mode = fill_mode
        self._is_previewing_selection = is_preview
        if path != self._image_path:
            self._image_path = path
            self._pixmap = _load_preview_pixmap(path, QSize(420, 260))
        self.update()

    def set_fill_mode(self, fill_mode: FillMode) -> None:
        self._fill_mode = fill_mode
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(320, 196)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and is_supported_image(Path(url.toLocalFile())):
                    self._drag_hover = True
                    self.update()
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._drag_hover = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drag_hover = False
        self.update()
        for url in event.mimeData().urls():
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if is_supported_image(p):
                    self.fileDropped.emit(p)
                    event.acceptProposedAction()
                    return
        event.ignore()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        radius = 12.0

        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)

        painter.save()
        painter.setClipPath(clip)

        # Base zwall gradient when empty or Fit/Center has letterboxing
        bg_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if self._palette.is_dark:
            bg_grad.setColorAt(0.0, QColor("#24262E"))
            bg_grad.setColorAt(1.0, QColor("#18191F"))
        else:
            bg_grad.setColorAt(0.0, QColor("#DCE4F2"))
            bg_grad.setColorAt(1.0, QColor("#C6D1E6"))
        painter.fillRect(rect, bg_grad)

        if self._pixmap and not self._pixmap.isNull():
            self._paint_wallpaper(painter, rect, self._pixmap)
        else:
            painter.setPen(QColor(255, 255, 255, 190) if self._palette.is_dark else QColor(60, 70, 90, 170))
            painter.setFont(QFont("Inter", 11))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Drop an image here")

        # Subtle overlay chrome that makes Desktop vs Lock Screen unmistakable
        if self.mode == "desktop":
            self._paint_desktop_chrome(painter, rect)
        else:
            self._paint_lockscreen_chrome(painter, rect)

        if self._drag_hover:
            painter.fillRect(rect, QColor(0, 122, 255, 70))
            painter.setPen(QColor("#FFFFFF"))
            font = QFont("Inter", 12, QFont.Weight.DemiBold)
            painter.setFont(font)
            label = "Drop to set Desktop" if self.mode == "desktop" else "Drop to set Lock Screen"
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

        painter.restore()

        # Outer bezel hairline / active highlight
        if self._drag_hover:
            pen = QPen(QColor(self._palette.accent), 2.5)
        elif self._is_previewing_selection:
            pen = QPen(QColor(self._palette.accent), 2.0)
        else:
            border_col = QColor(255, 255, 255, 36) if self._palette.is_dark else QColor(0, 0, 0, 32)
            pen = QPen(border_col, 1.0)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, radius, radius)

    def _paint_wallpaper(self, painter: QPainter, rect: QRectF, pix: QPixmap) -> None:
        pw, ph = pix.width(), pix.height()
        rw, rh = rect.width(), rect.height()
        if pw <= 0 or ph <= 0:
            return

        if self._fill_mode == FillMode.STRETCH:
            painter.drawPixmap(rect, pix, QRectF(0, 0, pw, ph))
        elif self._fill_mode == FillMode.FIT:
            scale = min(rw / pw, rh / ph)
            tw, th = pw * scale, ph * scale
            target = QRectF(rect.x() + (rw - tw) / 2, rect.y() + (rh - th) / 2, tw, th)
            painter.drawPixmap(target, pix, QRectF(0, 0, pw, ph))
        elif self._fill_mode == FillMode.CENTER:
            # Render scaled gently to represent centered preview
            scale = min(0.72, min(rw / pw, rh / ph))
            tw, th = pw * scale, ph * scale
            target = QRectF(rect.x() + (rw - tw) / 2, rect.y() + (rh - th) / 2, tw, th)
            painter.drawPixmap(target, pix, QRectF(0, 0, pw, ph))
        elif self._fill_mode == FillMode.TILE:
            tile_w = max(48, int(rw / 3))
            tile_h = max(32, int(tile_w * (ph / pw)))
            scaled = pix.scaled(tile_w, tile_h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            painter.drawTiledPixmap(rect, scaled)
        else:
            # FillMode.FILL (preserveAspectCrop)
            scale = max(rw / pw, rh / ph)
            tw, th = pw * scale, ph * scale
            target = QRectF(rect.x() + (rw - tw) / 2, rect.y() + (rh - th) / 2, tw, th)
            painter.drawPixmap(target, pix, QRectF(0, 0, pw, ph))

    def _paint_desktop_chrome(self, painter: QPainter, rect: QRectF) -> None:
        # Subtle KDE Plasma floating panel at the bottom
        bar_h = 15.0
        bar_w = rect.width() * 0.62
        bar_rect = QRectF(
            rect.center().x() - bar_w / 2,
            rect.bottom() - bar_h - 7.0,
            bar_w,
            bar_h,
        )
        painter.setPen(QPen(QColor(255, 255, 255, 55), 0.75))
        painter.setBrush(QColor(24, 24, 28, 138))
        painter.drawRoundedRect(bar_rect, 6.0, 6.0)

        # Tiny app icon dots inside the floating dock
        dot_y = bar_rect.center().y()
        start_x = bar_rect.left() + 12
        colors = ["#4DA3FF", "#6BD98A", "#FF9F5A", "#C48CFF", "#FF6B8A"]
        painter.setPen(Qt.PenStyle.NoPen)
        for i, col in enumerate(colors):
            painter.setBrush(QColor(col))
            painter.drawEllipse(QPointF(start_x + i * 11, dot_y), 3.0, 3.0)

        # Tiny clock pill on right side of dock
        painter.setBrush(QColor(255, 255, 255, 165))
        painter.drawRoundedRect(
            QRectF(bar_rect.right() - 22, dot_y - 2, 14, 4), 2.0, 2.0
        )

    def _paint_lockscreen_chrome(self, painter: QPainter, rect: QRectF) -> None:
        # Gentle top vignette so clock is readable even on bright skies
        vignette = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.top() + rect.height() * 0.6))
        vignette.setColorAt(0.0, QColor(0, 0, 0, 88))
        vignette.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(rect, vignette)

        now = datetime.now()
        time_str = now.strftime("%H:%M")
        date_str = now.strftime("%A, %B %-d")

        # Soft shadow + crisp macOS/Plasma lock clock
        clock_rect = QRectF(rect.left(), rect.top() + 18, rect.width(), 44)
        clock_font = QFont("Inter", 28, QFont.Weight.DemiBold)
        painter.setFont(clock_font)
        painter.setPen(QColor(0, 0, 0, 110))
        painter.drawText(clock_rect.translated(0, 1.5), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, time_str)
        painter.setPen(QColor(255, 255, 255, 245))
        painter.drawText(clock_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, time_str)

        date_rect = QRectF(rect.left(), rect.top() + 58, rect.width(), 20)
        date_font = QFont("Inter", 10, QFont.Weight.Medium)
        painter.setFont(date_font)
        painter.setPen(QColor(0, 0, 0, 100))
        painter.drawText(date_rect.translated(0, 1), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, date_str)
        painter.setPen(QColor(255, 255, 255, 225))
        painter.drawText(date_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, date_str)

        # Tiny frosted unlock capsule at the bottom
        pill_w, pill_h = 74.0, 16.0
        pill = QRectF(rect.center().x() - pill_w / 2, rect.bottom() - pill_h - 10, pill_w, pill_h)
        painter.setPen(QPen(QColor(255, 255, 255, 70), 0.75))
        painter.setBrush(QColor(20, 20, 24, 125))
        painter.drawRoundedRect(pill, 8.0, 8.0)

        painter.setPen(QColor(255, 255, 255, 210))
        painter.setFont(QFont("Inter", 8, QFont.Weight.Medium))
        painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, "Unlock")


class PreviewStage(QFrame):
    """Top stage card displaying Desktop & Lock Screen side-by-side plus apply controls."""

    applyDesktopRequested = Signal()
    applyLockscreenRequested = Signal()
    applyBothRequested = Signal()
    matchDesktopToLockRequested = Signal()
    fillModeChanged = Signal(object)  # FillMode
    displayChanged = Signal(int)  # screen_index
    syncToggled = Signal(bool)
    fileDroppedOnDesktop = Signal(Path)
    fileDroppedOnLockscreen = Signal(Path)

    def __init__(self, palette: ThemePalette, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("StageCard")
        self._palette = palette
        self._displays: list[DisplayInfo] = [DisplayInfo(-1, "All Displays")]

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        # Header row: Selected wallpaper title + metadata
        header = QHBoxLayout()
        header.setSpacing(10)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.title_label = QLabel("Desktop & Lock Screen")
        self.title_label.setObjectName("StageTitle")
        self.meta_label = QLabel("Select a wallpaper below or drop an image onto either preview")
        self.meta_label.setObjectName("StageMeta")
        title_col.addWidget(self.title_label)
        title_col.addWidget(self.meta_label)
        header.addLayout(title_col, 1)

        root.addLayout(header)

        # Dual live previews row
        previews_row = QHBoxLayout()
        previews_row.setSpacing(18)

        # Desktop preview column
        desk_col = QVBoxLayout()
        desk_col.setSpacing(6)
        desk_head = QHBoxLayout()
        desk_title = QLabel("Desktop")
        desk_title.setObjectName("PreviewCaption")
        self.desktop_status = QLabel("Current")
        self.desktop_status.setObjectName("PreviewSubcaption")
        desk_head.addWidget(desk_title)
        desk_head.addStretch(1)
        desk_head.addWidget(self.desktop_status)

        self.desktop_canvas = ScreenPreviewCanvas("desktop", palette)
        self.desktop_canvas.fileDropped.connect(self.fileDroppedOnDesktop.emit)
        desk_col.addLayout(desk_head)
        desk_col.addWidget(self.desktop_canvas)

        # Lock Screen preview column
        lock_col = QVBoxLayout()
        lock_col.setSpacing(6)
        lock_head = QHBoxLayout()
        lock_title = QLabel("Lock Screen")
        lock_title.setObjectName("PreviewCaption")
        self.match_desktop_btn = QPushButton("Match Desktop")
        self.match_desktop_btn.setObjectName("QuietLinkButton")
        self.match_desktop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.match_desktop_btn.setToolTip("Copy your current Desktop wallpaper to the Lock Screen")
        self.match_desktop_btn.clicked.connect(self.matchDesktopToLockRequested.emit)
        self.lock_status = QLabel("Current")
        self.lock_status.setObjectName("PreviewSubcaption")
        lock_head.addWidget(lock_title)
        lock_head.addSpacing(6)
        lock_head.addWidget(self.match_desktop_btn)
        lock_head.addStretch(1)
        lock_head.addWidget(self.lock_status)

        self.lock_canvas = ScreenPreviewCanvas("lockscreen", palette)
        self.lock_canvas.fileDropped.connect(self.fileDroppedOnLockscreen.emit)
        lock_col.addLayout(lock_head)
        lock_col.addWidget(self.lock_canvas)

        previews_row.addLayout(desk_col, 1)
        previews_row.addLayout(lock_col, 1)
        root.addLayout(previews_row)

        # Subtle divider
        divider = QFrame()
        divider.setObjectName("Hairline")
        root.addWidget(divider)

        # Control bar: two calm, non-clipping rows (options row + actions row)
        options_row = QHBoxLayout()
        options_row.setSpacing(10)

        display_lbl = QLabel("Display")
        display_lbl.setObjectName("StageMeta")
        self.display_combo = QComboBox()
        self.display_combo.setMinimumWidth(128)
        self.display_combo.currentIndexChanged.connect(self._on_display_combo_changed)

        fill_lbl = QLabel("Fit")
        fill_lbl.setObjectName("StageMeta")
        self.fill_combo = QComboBox()
        self.fill_combo.setMinimumWidth(118)
        for mode in FillMode:
            self.fill_combo.addItem(mode.label, mode)
        self.fill_combo.currentIndexChanged.connect(self._on_fill_combo_changed)

        self.sync_checkbox = QCheckBox("Sync Lock Screen with Desktop")
        self.sync_checkbox.toggled.connect(self.syncToggled.emit)

        options_row.addWidget(display_lbl)
        options_row.addWidget(self.display_combo)
        options_row.addSpacing(8)
        options_row.addWidget(fill_lbl)
        options_row.addWidget(self.fill_combo)
        options_row.addStretch(1)
        options_row.addWidget(self.sync_checkbox)
        root.addLayout(options_row)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(10)

        hint_lbl = QLabel("Drop any image onto a preview, or double-click a wallpaper below")
        hint_lbl.setObjectName("PreviewSubcaption")

        self.btn_set_desktop = QPushButton("Set Desktop")
        self.btn_set_desktop.setObjectName("SecondaryButton")
        self.btn_set_desktop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_set_desktop.clicked.connect(self.applyDesktopRequested.emit)

        self.btn_set_lock = QPushButton("Set Lock Screen")
        self.btn_set_lock.setObjectName("SecondaryButton")
        self.btn_set_lock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_set_lock.clicked.connect(self.applyLockscreenRequested.emit)

        self.btn_set_both = QPushButton("Set Both")
        self.btn_set_both.setObjectName("PrimaryButton")
        self.btn_set_both.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_set_both.clicked.connect(self.applyBothRequested.emit)

        actions_row.addWidget(hint_lbl)
        actions_row.addStretch(1)
        actions_row.addWidget(self.btn_set_desktop)
        actions_row.addWidget(self.btn_set_lock)
        actions_row.addWidget(self.btn_set_both)
        root.addLayout(actions_row)

        self.set_displays(self._displays)

    def set_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.desktop_canvas.set_theme(palette)
        self.lock_canvas.set_theme(palette)

    def set_displays(self, displays: list[DisplayInfo]) -> None:
        self._displays = displays
        self.display_combo.blockSignals(True)
        self.display_combo.clear()
        for d in displays:
            self.display_combo.addItem(d.label, d.screen_index)
        self.display_combo.blockSignals(False)

    def selected_display(self) -> DisplayInfo:
        idx = self.display_combo.currentIndex()
        if 0 <= idx < len(self._displays):
            return self._displays[idx]
        return DisplayInfo(-1, "All Displays")

    def selected_display_index(self) -> int:
        return self.selected_display().screen_index

    def selected_fill_mode(self) -> FillMode:
        data = self.fill_combo.currentData()
        return data if isinstance(data, FillMode) else FillMode.FILL

    def set_fill_mode(self, mode: FillMode) -> None:
        self.fill_combo.blockSignals(True)
        for i in range(self.fill_combo.count()):
            if self.fill_combo.itemData(i) == mode:
                self.fill_combo.setCurrentIndex(i)
                break
        self.fill_combo.blockSignals(False)
        self.desktop_canvas.set_fill_mode(mode)
        self.lock_canvas.set_fill_mode(mode)

    def set_sync_checked(self, checked: bool) -> None:
        self.sync_checkbox.blockSignals(True)
        self.sync_checkbox.setChecked(checked)
        self.sync_checkbox.blockSignals(False)

    def set_has_selection(self, has_selection: bool) -> None:
        self.btn_set_desktop.setEnabled(has_selection)
        self.btn_set_lock.setEnabled(has_selection)
        self.btn_set_both.setEnabled(has_selection)

    def update_stage_info(self, title: str, subtitle: str) -> None:
        self.title_label.setText(title)
        self.meta_label.setText(subtitle)

    def _on_fill_combo_changed(self) -> None:
        mode = self.selected_fill_mode()
        self.desktop_canvas.set_fill_mode(mode)
        self.lock_canvas.set_fill_mode(mode)
        self.fillModeChanged.emit(mode)

    def _on_display_combo_changed(self) -> None:
        self.displayChanged.emit(self.selected_display_index())
