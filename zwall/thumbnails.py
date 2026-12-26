"""Asynchronous thumbnail loader with fast QImageReader prescaling and LRU caching."""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap


class _ThumbSignals(QObject):
    loaded = Signal(str, QImage, str)  # cache_key, QImage, dimensions_str


class _ThumbTask(QRunnable):
    def __init__(self, cache_key: str, path: Path, target_size: QSize) -> None:
        super().__init__()
        self.cache_key = cache_key
        self.path = path
        self.target_size = target_size
        self.signals = _ThumbSignals()

    def _safe_emit(self, image: QImage, dims: str) -> None:
        try:
            self.signals.loaded.emit(self.cache_key, image, dims)
        except RuntimeError:
            pass

    def run(self) -> None:
        try:
            reader = QImageReader(str(self.path))
            reader.setAutoTransform(True)
            orig_size = reader.size()
            dims = ""
            if orig_size.isValid():
                dims = f"{orig_size.width()}×{orig_size.height()}"
                scaled = orig_size.scaled(
                    self.target_size, Qt.AspectRatioMode.KeepAspectRatioByExpanding
                )
                reader.setScaledSize(scaled)

            img = reader.read()
            if img.isNull():
                self._safe_emit(QImage(), "")
                return

            if not dims:
                dims = f"{img.width()}×{img.height()}"

            # Center-crop to exact target aspect ratio for crisp uniform cards
            if img.width() > self.target_size.width() or img.height() > self.target_size.height():
                x = max(0, (img.width() - self.target_size.width()) // 2)
                y = max(0, (img.height() - self.target_size.height()) // 2)
                w = min(self.target_size.width(), img.width())
                h = min(self.target_size.height(), img.height())
                img = img.copy(x, y, w, h)

            self._safe_emit(img, dims)
        except Exception:
            self._safe_emit(QImage(), "")


class ThumbnailCache(QObject):
    """Thread-pooled image thumbnailer with bounded in-memory QPixmap LRU cache."""

    def __init__(self, max_entries: int = 300, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._max_entries = max_entries
        self._cache: OrderedDict[str, tuple[QPixmap, str]] = OrderedDict()
        self._pending: dict[str, list[Callable[[QPixmap, str], None]]] = {}
        self._pool = QThreadPool.globalInstance()
        self._pool.setMaxThreadCount(min(4, max(2, self._pool.maxThreadCount())))

    @staticmethod
    def make_key(path: Path, size: QSize) -> str:
        return f"{path}:{size.width()}x{size.height()}"

    def request(
        self,
        path: Path,
        size: QSize,
        callback: Callable[[QPixmap, str], None],
    ) -> Optional[tuple[QPixmap, str]]:
        """Return cached (pixmap, dimensions) immediately or load asynchronously."""
        key = self.make_key(path, size)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]

        if key in self._pending:
            self._pending[key].append(callback)
            return None

        self._pending[key] = [callback]
        task = _ThumbTask(key, path, size)
        task.signals.loaded.connect(self._on_loaded)
        self._pool.start(task)
        return None

    def shutdown(self) -> None:
        self._pending.clear()
        self._pool.clear()
        self._pool.waitForDone(1500)

    def _on_loaded(self, key: str, image: QImage, dims: str) -> None:
        callbacks = self._pending.pop(key, [])
        if image.isNull():
            return

        pixmap = QPixmap.fromImage(image)
        self._cache[key] = (pixmap, dims)
        self._cache.move_to_end(key)
        while len(self._cache) > self._max_entries:
            self._cache.popitem(last=False)

        for cb in callbacks:
            try:
                cb(pixmap, dims)
            except RuntimeError:
                # Widget was deleted before thumbnail finished loading
                pass
