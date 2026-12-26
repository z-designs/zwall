"""Wallpaper discovery for Fedora/KDE system KPackages and user image folders."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Iterable, Optional

from .models import WallpaperItem

IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".jxl",
    ".avif",
    ".bmp",
    ".tif",
    ".tiff",
    ".heic",
    ".heif",
}

_DIM_RE = re.compile(r"(\d{3,5})x(\d{3,5})")


def is_supported_image(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS


def _pick_best_kpackage_image(images_dir: Path) -> Optional[Path]:
    """Pick the best crisp widescreen image from a KDE KPackage contents/images directory."""
    if not images_dir.is_dir():
        return None
    candidates = [p for p in images_dir.iterdir() if is_supported_image(p)]
    if not candidates:
        return None

    def score(path: Path) -> tuple[int, int, int]:
        m = _DIM_RE.search(path.stem)
        if not m:
            return (0, 0, path.stat().st_size if path.exists() else 0)
        w, h = int(m.group(1)), int(m.group(2))
        landscape = 1 if w >= h else 0
        # Prefer 16:9 / 16:10 high-res (around 2560-3840 wide)
        aspect = w / max(h, 1)
        aspect_bonus = 1 if 1.45 <= aspect <= 1.85 else 0
        return (landscape, aspect_bonus, w * h)

    candidates.sort(key=score, reverse=True)
    return candidates[0]


def _extract_dim_label(path: Path) -> str:
    m = _DIM_RE.search(path.stem)
    if m:
        return f"{m.group(1)}×{m.group(2)}"
    return ""


def scan_kpackage(pkg_dir: Path, source: str = "system") -> Optional[WallpaperItem]:
    """Parse a single KDE wallpaper KPackage directory."""
    contents = pkg_dir / "contents"
    if not contents.is_dir():
        return None

    light_img = _pick_best_kpackage_image(contents / "images")
    dark_img = _pick_best_kpackage_image(contents / "images_dark")

    # Some packages put a single screenshot or image directly in contents/
    if light_img is None and dark_img is not None:
        light_img = dark_img
        dark_img = None
    if light_img is None:
        for fallback in (contents / "screenshot.png", contents / "screenshot.jpg"):
            if fallback.is_file():
                light_img = fallback
                break
    if light_img is None:
        return None

    name = pkg_dir.name.replace("_", " ").replace("-", " ")
    author = ""
    meta_file = pkg_dir / "metadata.json"
    if meta_file.is_file():
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8", errors="replace"))
            kplugin = meta.get("KPlugin", {})
            if isinstance(kplugin.get("Name"), str) and kplugin["Name"].strip():
                name = kplugin["Name"].strip()
            authors = kplugin.get("Authors", [])
            if isinstance(authors, list) and authors and isinstance(authors[0], dict):
                author = str(authors[0].get("Name", "")).strip()
        except Exception:
            pass

    resolved_dir = pkg_dir.resolve()
    return WallpaperItem(
        id=str(resolved_dir),
        name=name,
        apply_path=resolved_dir,
        preview_light=light_img.resolve(),
        preview_dark=dark_img.resolve() if dark_img else None,
        source=source,
        folder_path=resolved_dir.parent,
        is_kpackage=True,
        author=author,
        dimensions=_extract_dim_label(light_img),
    )


def scan_system_wallpapers(extra_roots: Optional[Iterable[Path]] = None) -> list[WallpaperItem]:
    """Discover Fedora & KDE system wallpapers (KPackages and standalone images)."""
    roots = list(extra_roots) if extra_roots is not None else [
        Path("/usr/share/wallpapers"),
        Path.home() / ".local/share/wallpapers",
    ]
    # Also support Flatpak host mount if running inside Flatpak
    if Path("/run/host/usr/share/wallpapers").is_dir():
        roots.insert(0, Path("/run/host/usr/share/wallpapers"))

    items: list[WallpaperItem] = []
    seen_ids: set[str] = set()

    for root in roots:
        if not root.is_dir():
            continue
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for entry in entries:
            if entry.is_dir():
                item = scan_kpackage(entry, source="system")
                if item and item.id not in seen_ids:
                    seen_ids.add(item.id)
                    items.append(item)
            elif is_supported_image(entry):
                resolved = entry.resolve()
                item_id = str(resolved)
                if item_id not in seen_ids:
                    seen_ids.add(item_id)
                    items.append(
                        WallpaperItem(
                            id=item_id,
                            name=_pretty_filename(entry),
                            apply_path=resolved,
                            preview_light=resolved,
                            source="system",
                            folder_path=root,
                            is_kpackage=False,
                        )
                    )

    items.sort(key=lambda w: w.name.lower())
    return items


def scan_image_folder(
    folder: Path,
    source: str = "folder",
    recursive: bool = True,
    max_items: int = 500,
) -> list[WallpaperItem]:
    """Scan a user folder for images (and any nested KDE KPackages)."""
    if not folder.is_dir():
        return []

    items: list[WallpaperItem] = []
    seen: set[str] = set()
    resolved_folder = folder.resolve()

    def walk(current: Path, depth: int) -> None:
        if len(items) >= max_items or depth > 4:
            return
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return
        for entry in entries:
            if len(items) >= max_items:
                return
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                # Check if this directory itself is a KDE wallpaper KPackage
                if (entry / "contents").is_dir():
                    pkg = scan_kpackage(entry, source=source)
                    if pkg and pkg.id not in seen:
                        seen.add(pkg.id)
                        items.append(pkg)
                elif recursive:
                    walk(entry, depth + 1)
            elif is_supported_image(entry):
                resolved = entry.resolve()
                key = str(resolved)
                if key not in seen:
                    seen.add(key)
                    items.append(
                        WallpaperItem(
                            id=key,
                            name=_pretty_filename(entry),
                            apply_path=resolved,
                            preview_light=resolved,
                            source=source,
                            folder_path=resolved_folder,
                            is_kpackage=False,
                        )
                    )

    walk(resolved_folder, 0)
    return items


def item_from_path(path: Path, source: str = "custom") -> Optional[WallpaperItem]:
    """Create a WallpaperItem from a single file or KDE KPackage directory."""
    resolved = path.expanduser().resolve()
    if resolved.is_dir():
        return scan_kpackage(resolved, source=source)
    if is_supported_image(resolved):
        return WallpaperItem(
            id=str(resolved),
            name=_pretty_filename(resolved),
            apply_path=resolved,
            preview_light=resolved,
            source=source,
            folder_path=resolved.parent,
            is_kpackage=False,
        )
    return None


def default_pictures_dir() -> Path:
    """Resolve the user's Pictures directory respecting XDG user-dirs."""
    xdg_pics = os.environ.get("XDG_PICTURES_DIR")
    if xdg_pics:
        return Path(xdg_pics).expanduser()
    user_dirs = Path.home() / ".config" / "user-dirs.dirs"
    if user_dirs.is_file():
        try:
            for line in user_dirs.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("XDG_PICTURES_DIR="):
                    val = line.split("=", 1)[1].strip().strip('"')
                    val = val.replace("$HOME", str(Path.home()))
                    return Path(val)
        except OSError:
            pass
    return Path.home() / "Pictures"


def _pretty_filename(path: Path) -> str:
    stem = path.stem.replace("_", " ").replace("-", " ").strip()
    return stem or path.name
