"""Entry point for ZWall."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from . import __app_id__, __app_name__
from .ui.main_window import MainWindow


def _find_icon_path() -> Path | None:
    candidates = [
        Path(__file__).resolve().parent.parent / "assets" / f"{__app_id__}.svg",
        Path("/app/share/icons/hicolor/scalable/apps") / f"{__app_id__}.svg",
        Path.home() / ".local/share/icons/hicolor/scalable/apps" / f"{__app_id__}.svg",
    ]
    for p in candidates:
        if p.is_file():
            return p
    return None


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationDisplayName(__app_name__)
    app.setDesktopFileName(__app_id__)

    icon_path = _find_icon_path()
    if icon_path:
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow(icon_path=icon_path)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
