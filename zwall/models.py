"""Data models and persisted settings for ZWall."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional


class FillMode(Enum):
    """KDE Plasma org.kde.image FillMode values with user-friendly labels."""

    FILL = (2, "preserveAspectCrop", "Fill Screen")
    FIT = (1, "preserveAspectFit", "Fit to Screen")
    STRETCH = (0, "stretch", "Stretch")
    CENTER = (6, "pad", "Center")
    TILE = (3, "tile", "Tile")

    def __init__(self, kde_int: int, cli_name: str, label: str) -> None:
        self.kde_int = kde_int
        self.cli_name = cli_name
        self.label = label

    @classmethod
    def from_kde_int(cls, value: int) -> "FillMode":
        for mode in cls:
            if mode.kde_int == value:
                return mode
        return cls.FILL


@dataclass(frozen=True)
class WallpaperItem:
    """Represents either a standalone image file or a KDE Wallpaper KPackage."""

    id: str
    name: str
    apply_path: Path  # File path or KPackage directory passed to Plasma
    preview_light: Path  # Concrete image file for light preview / thumbnail
    preview_dark: Optional[Path] = None  # Concrete image file for dark variant if dual-theme
    source: str = "folder"  # "system" | "pictures" | "folder" | "custom"
    folder_path: Optional[Path] = None
    is_kpackage: bool = False
    author: str = ""
    dimensions: str = ""

    def preview_path(self, prefer_dark: bool = False) -> Path:
        if prefer_dark and self.preview_dark and self.preview_dark.exists():
            return self.preview_dark
        return self.preview_light

    def apply_target(self, prefer_dark: bool = False, force_image: bool = False) -> Path:
        """Return the path to apply to KDE.

        For KPackages, Plasma natively chooses light/dark if given the package directory;
        if force_image is True, return the concrete image file.
        """
        if self.is_kpackage and not force_image:
            return self.apply_path
        return self.preview_path(prefer_dark=prefer_dark)


@dataclass(frozen=True)
class DisplayInfo:
    """Detected display/monitor metadata."""

    screen_index: int  # -1 means All Displays
    name: str
    x: int = 0
    y: int = 0
    width: int = 0
    height: int = 0

    @property
    def geometry_tuple(self) -> Optional[tuple[int, int, int, int]]:
        if self.screen_index == -1 or self.width <= 0 or self.height <= 0:
            return None
        return (self.x, self.y, self.width, self.height)

    @property
    def label(self) -> str:
        if self.screen_index == -1:
            return "All Displays"
        if self.width and self.height:
            return f"{self.name} ({self.width}×{self.height})"
        return self.name


@dataclass
class CurrentWallpaperState:
    """Snapshot of currently active KDE Desktop and Lock Screen wallpapers."""

    desktop_by_screen: dict[int, str] = field(default_factory=dict)
    desktop_fill_mode: FillMode = FillMode.FILL
    lockscreen_image: Optional[str] = None
    lockscreen_fill_mode: FillMode = FillMode.FILL

    @property
    def primary_desktop_image(self) -> Optional[str]:
        if 0 in self.desktop_by_screen:
            return self.desktop_by_screen[0]
        if self.desktop_by_screen:
            return next(iter(self.desktop_by_screen.values()))
        return None


def config_dir() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "zwall"


@dataclass
class AppSettings:
    """User preferences persisted in ~/.config/zwall/settings.json."""

    custom_folders: list[str] = field(default_factory=list)
    recent_paths: list[str] = field(default_factory=list)
    theme_mode: str = "auto"  # "auto" | "light" | "dark"
    sync_lockscreen: bool = False
    prefer_dark_kpackage_preview: bool = False

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AppSettings":
        target = path or (config_dir() / "settings.json")
        if not target.exists():
            return cls()
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            return cls(
                custom_folders=list(data.get("custom_folders", [])),
                recent_paths=list(data.get("recent_paths", [])),
                theme_mode=str(data.get("theme_mode", "auto")),
                sync_lockscreen=bool(data.get("sync_lockscreen", False)),
                prefer_dark_kpackage_preview=bool(data.get("prefer_dark_kpackage_preview", False)),
            )
        except Exception:
            return cls()

    def save(self, path: Optional[Path] = None) -> bool:
        target = path or (config_dir() / "settings.json")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "custom_folders": self.custom_folders,
                "recent_paths": self.recent_paths[:24],
                "theme_mode": self.theme_mode,
                "sync_lockscreen": self.sync_lockscreen,
                "prefer_dark_kpackage_preview": self.prefer_dark_kpackage_preview,
            }
            target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            return True
        except OSError:
            return False

    def record_recent(self, wallpaper_path: str) -> None:
        norm = str(wallpaper_path)
        self.recent_paths = [p for p in self.recent_paths if p != norm]
        self.recent_paths.insert(0, norm)
        self.recent_paths = self.recent_paths[:24]
