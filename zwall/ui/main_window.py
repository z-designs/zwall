"""Main application window for ZWall."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import (
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QGuiApplication,
    QIcon,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import __app_name__
from ..kde_backend import KDEBackend, to_host_path
from ..models import AppSettings, CurrentWallpaperState, DisplayInfo, FillMode, WallpaperItem
from ..scanner import (
    IMAGE_EXTENSIONS,
    default_pictures_dir,
    is_supported_image,
    item_from_path,
    scan_image_folder,
    scan_system_wallpapers,
)
from ..theme import ThemePalette, build_stylesheet, resolve_palette
from ..thumbnails import ThumbnailCache
from .gallery import WallpaperGallery
from .preview_stage import PreviewStage


class MainWindow(QMainWindow):
    """Clean macOS System Settings-style window for KDE Desktop & Lock Screen wallpapers."""

    def __init__(
        self,
        backend: Optional[KDEBackend] = None,
        settings: Optional[AppSettings] = None,
        icon_path: Optional[Path] = None,
    ) -> None:
        super().__init__()
        self.setObjectName("RootWindow")
        self.setWindowTitle(__app_name__)
        self.resize(1120, 760)
        self.setMinimumSize(860, 580)
        self.setAcceptDrops(True)

        if icon_path and icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.backend = backend or KDEBackend()
        self.settings = settings or AppSettings.load()
        self.palette_tokens: ThemePalette = resolve_palette(self.settings.theme_mode)
        self.thumb_cache = ThumbnailCache(parent=self)

        self.state: CurrentWallpaperState = CurrentWallpaperState()
        self.system_items: list[WallpaperItem] = []
        self.pictures_items: list[WallpaperItem] = []
        self.folder_items: dict[str, list[WallpaperItem]] = {}
        self.ad_hoc_items: dict[str, WallpaperItem] = {}

        self.active_nav: str = "all"  # "all" | "system" | "pictures" | "recent" | "folder:<path>"
        self.selected_item: Optional[WallpaperItem] = None

        self._nav_buttons: dict[str, QPushButton] = {}
        self._folder_rows: list[QWidget] = []

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._hide_toast)

        self._build_ui()
        self._apply_theme()
        self._refresh_displays()
        self._load_all_libraries()
        self._sync_current_kde_state()

    def _build_ui(self) -> None:
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Left Sidebar ----
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(226)
        side_layout = QVBoxLayout(self.sidebar)
        side_layout.setContentsMargins(14, 16, 14, 14)
        side_layout.setSpacing(6)

        # App brand header
        brand_title = QLabel("ZWall")
        brand_title.setObjectName("BrandTitle")
        brand_sub = QLabel("KDE Wallpaper & Lock Screen")
        brand_sub.setObjectName("BrandSubtitle")
        side_layout.addWidget(brand_title)
        side_layout.addWidget(brand_sub)
        side_layout.addSpacing(8)

        # Search input
        self.search_input = QLineEdit()
        self.search_input.setObjectName("SearchInput")
        self.search_input.setPlaceholderText("Search wallpapers…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._render_gallery)
        side_layout.addWidget(self.search_input)
        side_layout.addSpacing(4)

        # Library section
        lib_label = QLabel("Library")
        lib_label.setObjectName("SidebarSection")
        side_layout.addWidget(lib_label)

        for key, title in (
            ("all", "All Wallpapers"),
            ("system", "Fedora && KDE"),
            ("pictures", "My Pictures"),
            ("recent", "Recent"),
        ):
            btn = self._create_nav_button(key, title)
            side_layout.addWidget(btn)

        # Custom folders section header + "+" button
        folders_head = QHBoxLayout()
        folders_head.setContentsMargins(0, 8, 0, 0)
        folders_lbl = QLabel("Folders")
        folders_lbl.setObjectName("SidebarSection")
        add_folder_btn = QPushButton("+")
        add_folder_btn.setObjectName("SmallIconButton")
        add_folder_btn.setToolTip("Add a wallpaper folder")
        add_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_folder_btn.clicked.connect(self._on_add_folder)
        folders_head.addWidget(folders_lbl)
        folders_head.addStretch(1)
        folders_head.addWidget(add_folder_btn)
        side_layout.addLayout(folders_head)

        self.folders_container = QVBoxLayout()
        self.folders_container.setContentsMargins(0, 0, 0, 0)
        self.folders_container.setSpacing(2)
        side_layout.addLayout(self.folders_container)

        side_layout.addStretch(1)

        # Sidebar footer actions
        footer_div = QFrame()
        footer_div.setObjectName("Hairline")
        side_layout.addWidget(footer_div)
        side_layout.addSpacing(6)

        self.btn_choose_file = QPushButton("Choose Image…")
        self.btn_choose_file.setObjectName("SecondaryButton")
        self.btn_choose_file.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_choose_file.clicked.connect(self._on_choose_image)
        side_layout.addWidget(self.btn_choose_file)

        self.btn_test_lock = QPushButton("Lock Screen Now")
        self.btn_test_lock.setObjectName("SecondaryButton")
        self.btn_test_lock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_test_lock.setToolTip("Lock your session to preview the lock screen")
        self.btn_test_lock.clicked.connect(self._on_trigger_lock)
        side_layout.addWidget(self.btn_test_lock)

        # Theme switcher pill
        theme_pill = QFrame()
        theme_pill.setObjectName("SegmentedContainer")
        tp_layout = QHBoxLayout(theme_pill)
        tp_layout.setContentsMargins(2, 2, 2, 2)
        tp_layout.setSpacing(2)
        self._theme_buttons: dict[str, QPushButton] = {}
        for mode_key, mode_lbl in (("auto", "Auto"), ("light", "Light"), ("dark", "Dark")):
            tb = QPushButton(mode_lbl)
            tb.setObjectName("SegmentButton")
            tb.setCursor(Qt.CursorShape.PointingHandCursor)
            tb.clicked.connect(lambda _=False, m=mode_key: self._on_theme_changed(m))
            tp_layout.addWidget(tb)
            self._theme_buttons[mode_key] = tb
        side_layout.addWidget(theme_pill)

        # ---- Main Scrollable Content ----
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content_host = QWidget()
        self.content_layout = QVBoxLayout(content_host)
        self.content_layout.setContentsMargins(24, 20, 24, 28)
        self.content_layout.setSpacing(18)

        # Live preview stage
        self.stage = PreviewStage(self.palette_tokens)
        self.stage.set_sync_checked(self.settings.sync_lockscreen)
        self.stage.applyDesktopRequested.connect(self._on_apply_desktop)
        self.stage.applyLockscreenRequested.connect(self._on_apply_lockscreen)
        self.stage.applyBothRequested.connect(self._on_apply_both)
        self.stage.matchDesktopToLockRequested.connect(self._on_match_desktop_to_lock)
        self.stage.displayChanged.connect(self._on_display_changed)
        self.stage.syncToggled.connect(self._on_sync_toggled)
        self.stage.fileDroppedOnDesktop.connect(lambda p: self._handle_dropped_file(p, target="desktop"))
        self.stage.fileDroppedOnLockscreen.connect(lambda p: self._handle_dropped_file(p, target="lockscreen"))
        self.content_layout.addWidget(self.stage)

        # Gallery heading row + Light/Dark KPackage variant toggle
        gal_head = QHBoxLayout()
        gal_head.setSpacing(10)
        self.gallery_heading = QLabel("All Wallpapers")
        self.gallery_heading.setObjectName("GalleryHeading")
        self.gallery_count = QLabel("")
        self.gallery_count.setObjectName("GalleryCount")

        gal_head.addWidget(self.gallery_heading)
        gal_head.addWidget(self.gallery_count)
        gal_head.addStretch(1)

        # Variant preview segmented toggle (for Fedora/KDE dual light/dark packages)
        variant_pill = QFrame()
        variant_pill.setObjectName("SegmentedContainer")
        vp_layout = QHBoxLayout(variant_pill)
        vp_layout.setContentsMargins(2, 2, 2, 2)
        vp_layout.setSpacing(2)
        self.btn_variant_light = QPushButton("Light")
        self.btn_variant_light.setObjectName("SegmentButton")
        self.btn_variant_light.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_variant_light.setToolTip("Preview light variant of adaptive KDE wallpapers")
        self.btn_variant_light.clicked.connect(lambda: self._on_variant_changed(False))

        self.btn_variant_dark = QPushButton("Dark")
        self.btn_variant_dark.setObjectName("SegmentButton")
        self.btn_variant_dark.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_variant_dark.setToolTip("Preview dark variant of adaptive KDE wallpapers")
        self.btn_variant_dark.clicked.connect(lambda: self._on_variant_changed(True))

        vp_layout.addWidget(self.btn_variant_light)
        vp_layout.addWidget(self.btn_variant_dark)
        gal_head.addWidget(variant_pill)

        self.content_layout.addLayout(gal_head)

        # Responsive thumbnail gallery
        self.gallery = WallpaperGallery(self.palette_tokens, self.thumb_cache)
        self.gallery.set_prefer_dark_variant(self.settings.prefer_dark_kpackage_preview)
        self.gallery.itemSelected.connect(self._on_item_selected)
        self.gallery.itemActivated.connect(self._on_item_double_clicked)
        self.gallery.itemContextAction.connect(self._on_item_context_action)
        self.content_layout.addWidget(self.gallery)
        self.content_layout.addStretch(1)

        self.scroll_area.setWidget(content_host)

        root.addWidget(self.sidebar)
        root.addWidget(self.scroll_area, 1)
        self.setCentralWidget(central)

        # Floating toast banner
        self.toast = QLabel("", self)
        self.toast.setObjectName("ToastBanner")
        self.toast.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.toast.hide()

        self._update_nav_highlights()
        self._update_theme_buttons()
        self._update_variant_buttons()

    def _create_nav_button(self, key: str, label: str) -> QPushButton:
        btn = QPushButton(label)
        btn.setObjectName("NavButton")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda _=False, k=key: self._select_nav(k))
        self._nav_buttons[key] = btn
        return btn

    def _rebuild_folder_nav(self) -> None:
        for w in self._folder_rows:
            w.deleteLater()
        self._folder_rows.clear()
        for k in list(self._nav_buttons.keys()):
            if k.startswith("folder:"):
                del self._nav_buttons[k]

        for folder_str in self.settings.custom_folders:
            p = Path(folder_str)
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(2)

            nav_key = f"folder:{folder_str}"
            btn = self._create_nav_button(nav_key, p.name or folder_str)
            btn.setToolTip(folder_str)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

            rm = QPushButton("×")
            rm.setObjectName("SmallIconButton")
            rm.setToolTip(f"Remove {p.name} from sidebar")
            rm.setCursor(Qt.CursorShape.PointingHandCursor)
            rm.clicked.connect(lambda _=False, f=folder_str: self._on_remove_folder(f))

            hl.addWidget(btn, 1)
            hl.addWidget(rm)
            self.folders_container.addWidget(row)
            self._folder_rows.append(row)

        self._update_nav_highlights()

    def _apply_theme(self) -> None:
        self.palette_tokens = resolve_palette(self.settings.theme_mode)
        self.setStyleSheet(build_stylesheet(self.palette_tokens))
        self.stage.set_theme(self.palette_tokens)
        self.gallery.set_theme(self.palette_tokens)
        self._update_theme_buttons()

    def _update_theme_buttons(self) -> None:
        for mode_key, btn in self._theme_buttons.items():
            btn.setProperty("active", mode_key == self.settings.theme_mode)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _update_variant_buttons(self) -> None:
        dark = self.settings.prefer_dark_kpackage_preview
        for btn, is_active in ((self.btn_variant_light, not dark), (self.btn_variant_dark, dark)):
            btn.setProperty("active", is_active)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _update_nav_highlights(self) -> None:
        for key, btn in self._nav_buttons.items():
            btn.setProperty("active", key == self.active_nav)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _refresh_displays(self) -> None:
        displays = [DisplayInfo(-1, "All Displays")]
        app = QGuiApplication.instance()
        if app is not None:
            for idx, screen in enumerate(app.screens()):
                geo = screen.geometry()
                displays.append(
                    DisplayInfo(
                        screen_index=idx,
                        name=screen.name() or f"Display {idx + 1}",
                        x=geo.x(),
                        y=geo.y(),
                        width=geo.width(),
                        height=geo.height(),
                    )
                )
        self.stage.set_displays(displays)

    def _load_all_libraries(self) -> None:
        self.system_items = scan_system_wallpapers()
        pics_dir = default_pictures_dir()
        self.pictures_items = scan_image_folder(pics_dir, source="pictures") if pics_dir.is_dir() else []

        self.folder_items.clear()
        for folder_str in self.settings.custom_folders:
            p = Path(folder_str)
            if p.is_dir():
                self.folder_items[folder_str] = scan_image_folder(p, source="folder")

        self._rebuild_folder_nav()
        self._render_gallery()

    def _sync_current_kde_state(self) -> None:
        self.state = self.backend.read_current_state()
        self.stage.set_fill_mode(self.state.desktop_fill_mode)
        self._refresh_stage_previews()
        self._refresh_active_badges()

    def _active_desktop_path_for_selected_display(self) -> Optional[Path]:
        screen_idx = self.stage.selected_display_index()
        raw: Optional[str] = None
        if screen_idx >= 0 and screen_idx in self.state.desktop_by_screen:
            raw = self.state.desktop_by_screen[screen_idx]
        else:
            raw = self.state.primary_desktop_image
        return Path(raw) if raw else None

    def _refresh_stage_previews(self) -> None:
        fill = self.stage.selected_fill_mode()
        if self.selected_item is not None:
            preview_img = self.selected_item.preview_path(
                prefer_dark=self.settings.prefer_dark_kpackage_preview
            )
            self.stage.desktop_canvas.set_wallpaper(preview_img, fill_mode=fill, is_preview=True)
            self.stage.lock_canvas.set_wallpaper(preview_img, fill_mode=fill, is_preview=True)
            self.stage.desktop_status.setText("Previewing selection")
            self.stage.lock_status.setText("Previewing selection")
            parts = []
            if self.selected_item.is_kpackage:
                parts.append("Adaptive KDE package" if self.selected_item.preview_dark else "KDE wallpaper")
            else:
                parts.append(self.selected_item.apply_path.parent.name)
            if self.selected_item.dimensions:
                parts.append(self.selected_item.dimensions)
            if self.selected_item.author:
                parts.append(self.selected_item.author)
            self.stage.update_stage_info(self.selected_item.name, " — ".join(parts) if parts else str(self.selected_item.apply_path))
            self.stage.set_has_selection(True)
        else:
            desk_path = self._active_desktop_path_for_selected_display()
            lock_path = Path(self.state.lockscreen_image) if self.state.lockscreen_image else None
            self.stage.desktop_canvas.set_wallpaper(desk_path, fill_mode=self.state.desktop_fill_mode, is_preview=False)
            self.stage.lock_canvas.set_wallpaper(lock_path, fill_mode=self.state.lockscreen_fill_mode, is_preview=False)
            self.stage.desktop_status.setText(desk_path.name if desk_path else "Not detected")
            self.stage.lock_status.setText(lock_path.name if lock_path else "Default")
            self.stage.update_stage_info(
                "Current Desktop & Lock Screen",
                "Click any wallpaper below to preview, or drag an image onto either screen",
            )
            self.stage.set_has_selection(False)

    def _refresh_active_badges(self) -> None:
        desktop_paths = set(self.state.desktop_by_screen.values())
        self.gallery.set_active_paths(desktop_paths, self.state.lockscreen_image)

    def _all_known_items_by_id(self) -> dict[str, WallpaperItem]:
        merged: dict[str, WallpaperItem] = {}
        for item in self.system_items:
            merged[item.id] = item
        for item in self.pictures_items:
            merged.setdefault(item.id, item)
        for lst in self.folder_items.values():
            for item in lst:
                merged.setdefault(item.id, item)
        for k, item in self.ad_hoc_items.items():
            merged.setdefault(k, item)
        return merged

    def _current_view_items(self) -> tuple[str, list[WallpaperItem]]:
        if self.active_nav == "system":
            return "Fedora & KDE", list(self.system_items)
        if self.active_nav == "pictures":
            return "My Pictures", list(self.pictures_items)
        if self.active_nav == "recent":
            by_id = self._all_known_items_by_id()
            recent_items: list[WallpaperItem] = []
            for p_str in self.settings.recent_paths:
                if p_str in by_id:
                    recent_items.append(by_id[p_str])
                else:
                    p = Path(p_str)
                    if p.exists():
                        wp = item_from_path(p, source="recent")
                        if wp:
                            recent_items.append(wp)
            return "Recent", recent_items
        if self.active_nav.startswith("folder:"):
            folder_str = self.active_nav.split("folder:", 1)[1]
            return Path(folder_str).name or folder_str, list(self.folder_items.get(folder_str, []))

        # "all"
        combined: list[WallpaperItem] = []
        seen: set[str] = set()
        for group in (self.system_items, self.pictures_items, *self.folder_items.values(), list(self.ad_hoc_items.values())):
            for item in group:
                if item.id not in seen:
                    seen.add(item.id)
                    combined.append(item)
        return "All Wallpapers", combined

    def _render_gallery(self) -> None:
        title, items = self._current_view_items()
        query = self.search_input.text().strip().lower()
        if query:
            items = [
                w
                for w in items
                if query in w.name.lower()
                or query in w.author.lower()
                or query in str(w.apply_path).lower()
            ]
        self.gallery_heading.setText(title)
        self.gallery_count.setText(f"{len(items)} {'item' if len(items) == 1 else 'items'}")
        self.gallery.set_items(items)
        self._refresh_active_badges()

    # ---- Slots & Actions ----

    def _select_nav(self, key: str) -> None:
        self.active_nav = key
        self._update_nav_highlights()
        self._render_gallery()

    def _on_item_selected(self, item: WallpaperItem) -> None:
        self.selected_item = item
        self._refresh_stage_previews()

    def _on_item_double_clicked(self, item: WallpaperItem) -> None:
        self.selected_item = item
        self._refresh_stage_previews()
        if self.settings.sync_lockscreen:
            self._apply_wallpaper(item, desktop=True, lockscreen=True)
        else:
            self._apply_wallpaper(item, desktop=True, lockscreen=False)

    def _on_item_context_action(self, action: str, item: WallpaperItem) -> None:
        if action == "both":
            self._apply_wallpaper(item, desktop=True, lockscreen=True)
        elif action == "desktop":
            self._apply_wallpaper(item, desktop=True, lockscreen=False)
        elif action == "lock":
            self._apply_wallpaper(item, desktop=False, lockscreen=True)
        elif action == "reveal":
            target = item.apply_path if item.apply_path.is_dir() else item.apply_path.parent
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _on_apply_desktop(self) -> None:
        if self.selected_item is None:
            return
        self._apply_wallpaper(
            self.selected_item,
            desktop=True,
            lockscreen=self.settings.sync_lockscreen,
        )

    def _on_apply_lockscreen(self) -> None:
        if self.selected_item is None:
            return
        self._apply_wallpaper(self.selected_item, desktop=False, lockscreen=True)

    def _on_apply_both(self) -> None:
        if self.selected_item is None:
            return
        self._apply_wallpaper(self.selected_item, desktop=True, lockscreen=True)

    def _on_match_desktop_to_lock(self) -> None:
        desk = self._active_desktop_path_for_selected_display()
        if desk is None or not desk.exists():
            self.show_toast("No active desktop wallpaper detected")
            return
        ok, msg = self.backend.set_lockscreen_wallpaper(
            desk, fill_mode=self.stage.selected_fill_mode()
        )
        if ok:
            self.state.lockscreen_image = str(desk)
            self.state.lockscreen_fill_mode = self.stage.selected_fill_mode()
            self._refresh_active_badges()
            if self.selected_item is None:
                self._refresh_stage_previews()
            self.show_toast("Lock Screen matched to Desktop")
        else:
            self.show_toast(msg)

    def _apply_wallpaper(self, item: WallpaperItem, desktop: bool, lockscreen: bool) -> None:
        fill_mode = self.stage.selected_fill_mode()
        display = self.stage.selected_display()
        screen_idx = display.screen_index
        # If the user explicitly toggled Dark/Light on a KPackage, still apply the KPackage natively
        # so KDE adapts automatically, unless they picked a plain image.
        target_path = item.apply_target(prefer_dark=self.settings.prefer_dark_kpackage_preview)
        host_str = str(to_host_path(target_path))

        errors: list[str] = []
        if desktop:
            ok, msg = self.backend.set_desktop_wallpaper(
                target_path,
                fill_mode=fill_mode,
                screen_index=screen_idx,
                screen_geometry=display.geometry_tuple,
            )
            if ok:
                if screen_idx == -1:
                    if not self.state.desktop_by_screen:
                        self.state.desktop_by_screen[0] = host_str
                    else:
                        for k in list(self.state.desktop_by_screen.keys()):
                            self.state.desktop_by_screen[k] = host_str
                else:
                    self.state.desktop_by_screen[screen_idx] = host_str
                self.state.desktop_fill_mode = fill_mode
            else:
                errors.append(msg)

        if lockscreen:
            ok, msg = self.backend.set_lockscreen_wallpaper(target_path, fill_mode=fill_mode)
            if ok:
                self.state.lockscreen_image = host_str
                self.state.lockscreen_fill_mode = fill_mode
            else:
                errors.append(msg)

        if not errors:
            self.settings.record_recent(item.id)
            self.settings.save()
            self._refresh_active_badges()
            if desktop and lockscreen:
                self.show_toast(f"Applied “{item.name}” to Desktop & Lock Screen")
            elif desktop:
                self.show_toast(f"Applied “{item.name}” to Desktop")
            else:
                self.show_toast(f"Applied “{item.name}” to Lock Screen")
        else:
            self.show_toast(" • ".join(errors))

    def _on_display_changed(self, _screen_index: int) -> None:
        if self.selected_item is None:
            self._refresh_stage_previews()

    def _on_sync_toggled(self, checked: bool) -> None:
        self.settings.sync_lockscreen = checked
        self.settings.save()

    def _on_theme_changed(self, mode: str) -> None:
        self.settings.theme_mode = mode
        self.settings.save()
        self._apply_theme()

    def _on_variant_changed(self, prefer_dark: bool) -> None:
        self.settings.prefer_dark_kpackage_preview = prefer_dark
        self.settings.save()
        self._update_variant_buttons()
        self.gallery.set_prefer_dark_variant(prefer_dark)
        self._refresh_stage_previews()

    def _on_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Add Wallpaper Folder", str(default_pictures_dir())
        )
        if not folder:
            return
        resolved = str(Path(folder).resolve())
        if resolved not in self.settings.custom_folders:
            self.settings.custom_folders.append(resolved)
            self.settings.save()
            self.folder_items[resolved] = scan_image_folder(Path(resolved), source="folder")
            self._rebuild_folder_nav()
        self._select_nav(f"folder:{resolved}")

    def _on_remove_folder(self, folder_str: str) -> None:
        self.settings.custom_folders = [f for f in self.settings.custom_folders if f != folder_str]
        self.settings.save()
        self.folder_items.pop(folder_str, None)
        if self.active_nav == f"folder:{folder_str}":
            self.active_nav = "all"
        self._rebuild_folder_nav()
        self._render_gallery()

    def _on_choose_image(self) -> None:
        exts = " ".join(f"*{ext}" for ext in sorted(IMAGE_EXTENSIONS))
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Wallpaper Image",
            str(default_pictures_dir()),
            f"Images ({exts});;All Files (*)",
        )
        if not file_path:
            return
        self._handle_dropped_file(Path(file_path), target="preview")

    def _on_trigger_lock(self) -> None:
        ok, msg = self.backend.trigger_lock_screen()
        if not ok:
            self.show_toast(msg)

    def _handle_dropped_file(self, path: Path, target: str = "preview") -> None:
        wp = item_from_path(path, source="custom")
        if wp is None:
            self.show_toast("Unsupported image format")
            return
        self.ad_hoc_items[wp.id] = wp
        self.selected_item = wp
        self.gallery.set_selected_id(wp.id)
        self._refresh_stage_previews()
        if target == "desktop":
            self._apply_wallpaper(wp, desktop=True, lockscreen=self.settings.sync_lockscreen)
        elif target == "lockscreen":
            self._apply_wallpaper(wp, desktop=False, lockscreen=True)
        else:
            self.show_toast(f"Loaded “{wp.name}” — click Set Desktop, Lock Screen, or Both")

    # ---- Window Drag & Drop ----

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and is_supported_image(Path(url.toLocalFile())):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if is_supported_image(p):
                    self._handle_dropped_file(p, target="preview")
                    event.acceptProposedAction()
                    return
        event.ignore()

    # ---- Toast ----

    def show_toast(self, message: str, duration_ms: int = 3200) -> None:
        self.toast.setText(message)
        self.toast.adjustSize()
        self._position_toast()
        self.toast.show()
        self.toast.raise_()
        self._toast_timer.start(duration_ms)

    def _hide_toast(self) -> None:
        self.toast.hide()

    def _position_toast(self) -> None:
        w = min(self.width() - 48, self.toast.sizeHint().width() + 24)
        h = self.toast.sizeHint().height()
        x = (self.width() - w) // 2
        y = self.height() - h - 22
        self.toast.setGeometry(x, y, w, h)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.toast.isVisible():
            self._position_toast()

    def closeEvent(self, event) -> None:
        self.thumb_cache.shutdown()
        super().closeEvent(event)
