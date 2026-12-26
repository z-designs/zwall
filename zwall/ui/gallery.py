"""Responsive macOS-style wallpaper thumbnail gallery."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..kde_backend import to_host_path
from ..models import WallpaperItem
from ..theme import ThemePalette
from ..thumbnails import ThumbnailCache

CARD_THUMB_SIZE = QSize(200, 125)  # 16:10 crisp macOS thumbnail ratio


class WallpaperCard(QWidget):
    """Single crisp rounded 16:10 wallpaper tile with selection ring and active badges."""

    clicked = Signal(object)  # WallpaperItem
    doubleClicked = Signal(object)  # WallpaperItem
    contextAction = Signal(str, object)  # action_name, WallpaperItem

    def __init__(
        self,
        item: WallpaperItem,
        palette: ThemePalette,
        thumb_cache: ThumbnailCache,
        prefer_dark: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.item = item
        self._palette = palette
        self._thumb_cache = thumb_cache
        self._prefer_dark = prefer_dark
        self._pixmap: Optional[QPixmap] = None
        self._dimensions = item.dimensions
        self._selected = False
        self._hovered = False
        self._active_desktop = False
        self._active_lock = False

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(CARD_THUMB_SIZE.width() + 8, CARD_THUMB_SIZE.height() + 38)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._open_context_menu)

        self._request_thumbnail()

    def _request_thumbnail(self) -> None:
        path = self.item.preview_path(prefer_dark=self._prefer_dark)
        cached = self._thumb_cache.request(path, CARD_THUMB_SIZE, self._on_thumb_ready)
        if cached is not None:
            self._pixmap, dims = cached
            if dims and not self._dimensions:
                self._dimensions = dims
            self.update()

    def _on_thumb_ready(self, pixmap: QPixmap, dims: str) -> None:
        self._pixmap = pixmap
        if dims and not self._dimensions:
            self._dimensions = dims
        self.update()

    def set_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_prefer_dark_variant(self, prefer_dark: bool) -> None:
        if self._prefer_dark != prefer_dark and self.item.preview_dark is not None:
            self._prefer_dark = prefer_dark
            self._pixmap = None
            self._request_thumbnail()
            self.update()

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self.update()

    def set_active_flags(self, desktop: bool, lock: bool) -> None:
        if self._active_desktop != desktop or self._active_lock != lock:
            self._active_desktop = desktop
            self._active_lock = lock
            self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.item)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.doubleClicked.emit(self.item)
        super().mouseDoubleClickEvent(event)

    def _open_context_menu(self, pos: QPoint) -> None:
        self.clicked.emit(self.item)
        menu = QMenu(self)
        act_both = QAction("Set as Desktop & Lock Screen", self)
        act_desktop = QAction("Set as Desktop Wallpaper", self)
        act_lock = QAction("Set as Lock Screen", self)
        act_reveal = QAction("Open Containing Folder", self)

        act_both.triggered.connect(lambda: self.contextAction.emit("both", self.item))
        act_desktop.triggered.connect(lambda: self.contextAction.emit("desktop", self.item))
        act_lock.triggered.connect(lambda: self.contextAction.emit("lock", self.item))
        act_reveal.triggered.connect(lambda: self.contextAction.emit("reveal", self.item))

        menu.addAction(act_both)
        menu.addSeparator()
        menu.addAction(act_desktop)
        menu.addAction(act_lock)
        menu.addSeparator()
        menu.addAction(act_reveal)
        menu.exec(self.mapToGlobal(pos))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        thumb_rect = QRectF(4, 4, CARD_THUMB_SIZE.width(), CARD_THUMB_SIZE.height())
        radius = 10.0

        # Thumbnail rounded clip
        clip = QPainterPath()
        clip.addRoundedRect(thumb_rect, radius, radius)

        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(thumb_rect, QColor(self._palette.card_bg))

        if self._pixmap and not self._pixmap.isNull():
            painter.drawPixmap(thumb_rect.toRect(), self._pixmap)
        painter.restore()

        # Selection ring or subtle hover/hairline border
        if self._selected:
            painter.setPen(QPen(QColor(self._palette.accent), 2.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(thumb_rect.adjusted(-1, -1, 1, 1), radius + 1, radius + 1)
        elif self._hovered:
            painter.setPen(QPen(QColor(self._palette.card_hover_border), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(thumb_rect, radius, radius)
        else:
            border_c = QColor(255, 255, 255, 26) if self._palette.is_dark else QColor(0, 0, 0, 24)
            painter.setPen(QPen(border_c, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(thumb_rect, radius, radius)

        # Dual light/dark indicator dot (top-left) for adaptive KDE KPackages
        if self.item.preview_dark is not None:
            dot_rect = QRectF(thumb_rect.left() + 8, thumb_rect.top() + 8, 14, 14)
            painter.setPen(QPen(QColor(255, 255, 255, 190), 1.0))
            painter.setBrush(QColor(245, 245, 247, 235))
            painter.drawEllipse(dot_rect)
            # Half dark moon inside circle
            painter.save()
            dot_clip = QPainterPath()
            dot_clip.addEllipse(dot_rect)
            painter.setClipPath(dot_clip)
            painter.fillRect(
                QRectF(dot_rect.center().x(), dot_rect.top(), dot_rect.width() / 2, dot_rect.height()),
                QColor(28, 28, 32, 235),
            )
            painter.restore()

        # Active state badge (top-right)
        badge_text = ""
        if self._active_desktop and self._active_lock:
            badge_text = "Desktop & Lock"
        elif self._active_desktop:
            badge_text = "Desktop"
        elif self._active_lock:
            badge_text = "Lock Screen"

        if badge_text:
            badge_font = QFont("Inter", 9, QFont.Weight.DemiBold)
            painter.setFont(badge_font)
            fm = QFontMetrics(badge_font)
            bw = fm.horizontalAdvance(badge_text) + 14
            bh = 19
            brect = QRectF(thumb_rect.right() - bw - 7, thumb_rect.top() + 7, bw, bh)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(self._palette.accent))
            painter.drawRoundedRect(brect, 9.5, 9.5)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(brect, Qt.AlignmentFlag.AlignCenter, badge_text)

        # Title caption below thumbnail
        name_font = QFont("Inter", 11, QFont.Weight.DemiBold if self._selected else QFont.Weight.Medium)
        painter.setFont(name_font)
        fm_name = QFontMetrics(name_font)
        elided_name = fm_name.elidedText(self.item.name, Qt.TextElideMode.ElideRight, int(thumb_rect.width()))
        painter.setPen(QColor(self._palette.accent if self._selected else self._palette.ink_primary))
        painter.drawText(
            QRectF(thumb_rect.left() + 2, thumb_rect.bottom() + 5, thumb_rect.width() - 4, 16),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_name,
        )

        # Optional subtle dimensions subcaption
        if self._dimensions:
            dim_font = QFont("Inter", 9.5)
            painter.setFont(dim_font)
            painter.setPen(QColor(self._palette.ink_secondary))
            painter.drawText(
                QRectF(thumb_rect.left() + 2, thumb_rect.bottom() + 20, thumb_rect.width() - 4, 14),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                self._dimensions,
            )


class WallpaperGallery(QWidget):
    """Responsive grid container that automatically adjusts columns on resize."""

    itemSelected = Signal(object)  # WallpaperItem
    itemActivated = Signal(object)  # WallpaperItem (double-click)
    itemContextAction = Signal(str, object)

    def __init__(
        self,
        palette: ThemePalette,
        thumb_cache: ThumbnailCache,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette
        self._thumb_cache = thumb_cache
        self._prefer_dark = False
        self._items: list[WallpaperItem] = []
        self._cards: list[WallpaperCard] = []
        self._selected_id: Optional[str] = None
        self._active_desktop_paths: set[str] = set()
        self._active_lock_path: Optional[str] = None
        self._current_cols = 0

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 0)
        self._outer.setSpacing(0)

        self._grid_host = QWidget()
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(14)
        self._grid.setVerticalSpacing(14)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        self._empty_label = QLabel("No wallpapers found in this view.\nDrop an image here or add a folder from the sidebar.")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setObjectName("StageMeta")
        self._empty_label.setContentsMargins(20, 48, 20, 48)
        self._empty_label.hide()

        self._outer.addWidget(self._grid_host)
        self._outer.addWidget(self._empty_label)

    def set_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        for card in self._cards:
            card.set_theme(palette)

    def set_prefer_dark_variant(self, prefer_dark: bool) -> None:
        self._prefer_dark = prefer_dark
        for card in self._cards:
            card.set_prefer_dark_variant(prefer_dark)

    def set_items(self, items: list[WallpaperItem]) -> None:
        self._items = list(items)
        # Remove old cards
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._cards.clear()

        if not self._items:
            self._grid_host.hide()
            self._empty_label.show()
            return

        self._empty_label.hide()
        self._grid_host.show()

        for wp in self._items:
            card = WallpaperCard(wp, self._palette, self._thumb_cache, prefer_dark=self._prefer_dark)
            card.clicked.connect(self._on_card_clicked)
            card.doubleClicked.connect(self.itemActivated.emit)
            card.contextAction.connect(self.itemContextAction.emit)
            card.set_selected(wp.id == self._selected_id)
            card.set_active_flags(
                self._matches_desktop(wp),
                self._matches_lock(wp),
            )
            self._cards.append(card)

        self._current_cols = 0
        self._relayout()

    def set_selected_id(self, item_id: Optional[str]) -> None:
        self._selected_id = item_id
        for card in self._cards:
            card.set_selected(card.item.id == item_id)

    def set_active_paths(self, desktop_paths: set[str], lock_path: Optional[str]) -> None:
        self._active_desktop_paths = {p.rstrip("/") for p in desktop_paths if p}
        self._active_lock_path = lock_path.rstrip("/") if lock_path else None
        for card in self._cards:
            card.set_active_flags(
                self._matches_desktop(card.item),
                self._matches_lock(card.item),
            )

    def _candidate_paths(self, wp: WallpaperItem) -> set[str]:
        raw = [wp.apply_path, wp.preview_light]
        if wp.preview_dark:
            raw.append(wp.preview_dark)
        out: set[str] = set()
        for p in raw:
            out.add(str(p).rstrip("/"))
            out.add(str(to_host_path(p)).rstrip("/"))
        return out

    def _matches_desktop(self, wp: WallpaperItem) -> bool:
        return bool(self._candidate_paths(wp) & self._active_desktop_paths)

    def _matches_lock(self, wp: WallpaperItem) -> bool:
        if not self._active_lock_path:
            return False
        return self._active_lock_path in self._candidate_paths(wp)

    def _on_card_clicked(self, item: WallpaperItem) -> None:
        self.set_selected_id(item.id)
        self.itemSelected.emit(item)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._relayout()

    def _relayout(self) -> None:
        if not self._cards:
            return
        spacing = self._grid.horizontalSpacing()
        card_w = CARD_THUMB_SIZE.width() + 8
        avail = max(card_w, self.width())
        cols = max(1, (avail + spacing) // (card_w + spacing))
        if cols == self._current_cols:
            return
        self._current_cols = cols

        # Detach without deleting
        while self._grid.count():
            self._grid.takeAt(0)

        for idx, card in enumerate(self._cards):
            row = idx // cols
            col = idx % cols
            self._grid.addWidget(card, row, col)
