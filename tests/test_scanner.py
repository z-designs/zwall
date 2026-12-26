"""Unit tests for zwall.scanner and AppSettings in zwall.models."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from zwall.models import AppSettings
from zwall.scanner import (
    item_from_path,
    scan_image_folder,
    scan_kpackage,
    scan_system_wallpapers,
)


def _touch(path: Path, data: bytes = b"img") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class TestScanKPackage(unittest.TestCase):
    def test_metadata_light_dark_and_best_resolution_selection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "Alpine_Peak"
            meta = {
                "KPlugin": {
                    "Name": "Alpine Peak",
                    "Authors": [{"Name": "Ada Lovelace"}],
                }
            }
            (pkg / "metadata.json").parent.mkdir(parents=True, exist_ok=True)
            (pkg / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")

            # Candidate light images: portrait high-res, square/4:3 huge, 1080p 16:9, 4K 16:9
            _touch(pkg / "contents" / "images" / "2160x3840.png")  # portrait -> lower priority
            _touch(pkg / "contents" / "images" / "4096x3072.png")  # 4:3 (1.33) -> no 16:9/16:10 bonus
            _touch(pkg / "contents" / "images" / "1920x1080.png")  # 16:9 smaller
            best_light = _touch(pkg / "contents" / "images" / "3840x2160.png")  # 16:9 highest-res

            # Candidate dark images: 16:10 high-res should beat 1080p
            _touch(pkg / "contents" / "images_dark" / "1920x1080.jpg")
            best_dark = _touch(pkg / "contents" / "images_dark" / "2560x1600.jpg")

            item = scan_kpackage(pkg, source="system")
            self.assertIsNotNone(item)
            assert item is not None

            self.assertTrue(item.is_kpackage)
            self.assertEqual(item.name, "Alpine Peak")
            self.assertEqual(item.author, "Ada Lovelace")
            self.assertEqual(item.source, "system")
            self.assertEqual(item.apply_path, pkg.resolve())
            self.assertEqual(item.preview_light, best_light.resolve())
            self.assertEqual(item.preview_dark, best_dark.resolve())
            self.assertEqual(item.dimensions, "3840×2160")

            # Verify WallpaperItem helper methods
            self.assertEqual(item.preview_path(prefer_dark=False), best_light.resolve())
            self.assertEqual(item.preview_path(prefer_dark=True), best_dark.resolve())
            self.assertEqual(item.apply_target(prefer_dark=True, force_image=False), pkg.resolve())
            self.assertEqual(item.apply_target(prefer_dark=True, force_image=True), best_dark.resolve())

    def test_fallback_without_metadata_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "summer_sunset-v2"
            img = _touch(pkg / "contents" / "images" / "2560x1440.webp")

            item = scan_kpackage(pkg, source="folder")
            self.assertIsNotNone(item)
            assert item is not None

            self.assertEqual(item.name, "summer sunset v2")
            self.assertEqual(item.author, "")
            self.assertEqual(item.preview_light, img.resolve())
            self.assertIsNone(item.preview_dark)
            self.assertEqual(item.dimensions, "2560×1440")

    def test_malformed_metadata_falls_back_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "Broken-Meta"
            _touch(pkg / "contents" / "images" / "1920x1080.jpg")
            (pkg / "metadata.json").write_text("{not valid json", encoding="utf-8")

            item = scan_kpackage(pkg)
            self.assertIsNotNone(item)
            assert item is not None
            self.assertEqual(item.name, "Broken Meta")
            self.assertEqual(item.author, "")

    def test_dark_only_and_screenshot_fallback_and_invalid_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Dark-only KPackage promotes dark image to preview_light
            dark_only = root / "DarkOnly"
            dark_img = _touch(dark_only / "contents" / "images_dark" / "1920x1080.png")
            item = scan_kpackage(dark_only)
            self.assertIsNotNone(item)
            assert item is not None
            self.assertEqual(item.preview_light, dark_img.resolve())
            self.assertIsNone(item.preview_dark)

            # Screenshot fallback when contents/images is missing
            shot_pkg = root / "ShotOnly"
            shot_img = _touch(shot_pkg / "contents" / "screenshot.png")
            shot_item = scan_kpackage(shot_pkg)
            self.assertIsNotNone(shot_item)
            assert shot_item is not None
            self.assertEqual(shot_item.preview_light, shot_img.resolve())

            # Directory without contents/ returns None
            not_a_pkg = root / "PlainDir"
            _touch(not_a_pkg / "1920x1080.png")
            self.assertIsNone(scan_kpackage(not_a_pkg))

            # Empty contents/ returns None
            empty_pkg = root / "EmptyPkg"
            (empty_pkg / "contents" / "images").mkdir(parents=True)
            self.assertIsNone(scan_kpackage(empty_pkg))


class TestScanSystemWallpapers(unittest.TestCase):
    def test_scan_temp_system_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Valid KPackage
            pkg = root / "Zeta_Pack"
            (pkg / "metadata.json").parent.mkdir(parents=True)
            (pkg / "metadata.json").write_text(
                json.dumps({"KPlugin": {"Name": "Zeta Breeze"}}),
                encoding="utf-8",
            )
            _touch(pkg / "contents" / "images" / "3840x2160.jpg")

            # Symlink pointing to the same KPackage should be deduplicated
            (root / "Default").symlink_to(pkg)

            # Standalone supported image and unsupported file
            standalone = _touch(root / "alpha_sky.png")
            _touch(root / "readme.txt", b"hello")

            items = scan_system_wallpapers(extra_roots=[root])
            # Filter to items under our temp root in case /run/host/usr/share/wallpapers exists
            local_items = [i for i in items if i.folder_path == root or i.apply_path.is_relative_to(root.resolve())]

            self.assertEqual(len(local_items), 2)
            self.assertEqual([i.name for i in local_items], ["alpha sky", "Zeta Breeze"])
            self.assertFalse(local_items[0].is_kpackage)
            self.assertEqual(local_items[0].apply_path, standalone.resolve())
            self.assertTrue(local_items[1].is_kpackage)
            self.assertEqual(local_items[1].apply_path, pkg.resolve())

    @unittest.skipUnless(
        Path("/usr/share/wallpapers").is_dir(),
        "/usr/share/wallpapers not present on this system",
    )
    def test_scan_real_usr_share_wallpapers(self) -> None:
        system_root = Path("/usr/share/wallpapers")
        items = scan_system_wallpapers(extra_roots=[system_root])
        self.assertGreater(len(items), 0, "Expected at least one system wallpaper")

        # IDs must be unique and every preview image must exist on disk
        ids = [item.id for item in items]
        self.assertEqual(len(ids), len(set(ids)))
        for item in items:
            self.assertTrue(item.name)
            self.assertEqual(item.source, "system")
            self.assertTrue(item.preview_light.is_file(), f"Missing preview for {item.name}")

        # Verify well-known Fedora / KDE KPackages if installed on this host
        by_dir_name = {item.apply_path.name: item for item in items if item.is_kpackage}
        for known in ("F45", "Next"):
            if (system_root / known / "contents").is_dir():
                self.assertIn(known, by_dir_name)
                pkg_item = by_dir_name[known]
                self.assertTrue(pkg_item.is_kpackage)
                self.assertTrue(pkg_item.preview_light.is_file())


class TestScanImageFolder(unittest.TestCase):
    def test_recursive_hidden_nested_kpackage_and_extensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Top-level supported images (mixed case extensions)
            top_jpg = _touch(root / "mountain_view.JPG")
            top_webp = _touch(root / "ocean-wave.webp")

            # Unsupported files should be ignored
            _touch(root / "notes.txt", b"text")
            _touch(root / "vector.svg", b"<svg/>")
            _touch(root / "anim.gif", b"GIF89a")
            _touch(root / "data.json", b"{}")

            # Hidden file and hidden directory should be skipped
            _touch(root / ".hidden_wall.png")
            _touch(root / ".secret_dir" / "inside.jpg")

            # Nested regular subfolder
            nested_img = _touch(root / "trips" / "2026" / "fjord.avif")

            # Nested KPackage: should appear as a single KPackage item, not raw contents/images files
            nested_pkg = root / "packages" / "CustomTheme"
            (nested_pkg / "metadata.json").parent.mkdir(parents=True)
            (nested_pkg / "metadata.json").write_text(
                json.dumps({"KPlugin": {"Name": "Custom Theme"}}),
                encoding="utf-8",
            )
            _touch(nested_pkg / "contents" / "images" / "1920x1080.png")
            _touch(nested_pkg / "contents" / "images" / "3840x2160.png")
            _touch(nested_pkg / "contents" / "images_dark" / "3840x2160.png")

            items = scan_image_folder(root, source="pictures", recursive=True)
            by_path = {item.apply_path: item for item in items}

            self.assertEqual(len(items), 4)
            self.assertIn(top_jpg.resolve(), by_path)
            self.assertIn(top_webp.resolve(), by_path)
            self.assertIn(nested_img.resolve(), by_path)
            self.assertIn(nested_pkg.resolve(), by_path)

            pkg_item = by_path[nested_pkg.resolve()]
            self.assertTrue(pkg_item.is_kpackage)
            self.assertEqual(pkg_item.name, "Custom Theme")
            self.assertEqual(pkg_item.source, "pictures")
            self.assertEqual(pkg_item.preview_light.name, "3840x2160.png")
            self.assertIsNotNone(pkg_item.preview_dark)

            # Non-recursive scan finds only top-level images (and top-level KPackages, not nested ones)
            non_recursive = scan_image_folder(root, recursive=False)
            self.assertEqual(
                {i.apply_path for i in non_recursive},
                {top_jpg.resolve(), top_webp.resolve()},
            )

    def test_max_items_and_missing_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for idx in range(10):
                _touch(root / f"img_{idx:02d}.png")

            limited = scan_image_folder(root, max_items=3)
            self.assertEqual(len(limited), 3)

            missing = scan_image_folder(root / "nope")
            self.assertEqual(missing, [])

    def test_item_from_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            img = _touch(root / "dawn_sky.png")
            txt = _touch(root / "notes.txt")
            pkg = root / "Pkg"
            _touch(pkg / "contents" / "images" / "1920x1080.jpg")

            img_item = item_from_path(img)
            self.assertIsNotNone(img_item)
            assert img_item is not None
            self.assertFalse(img_item.is_kpackage)
            self.assertEqual(img_item.name, "dawn sky")

            pkg_item = item_from_path(pkg)
            self.assertIsNotNone(pkg_item)
            assert pkg_item is not None
            self.assertTrue(pkg_item.is_kpackage)

            self.assertIsNone(item_from_path(txt))


class TestAppSettings(unittest.TestCase):
    def test_load_missing_and_corrupt_returns_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "settings.json"
            s = AppSettings.load(missing)
            self.assertEqual(s.custom_folders, [])
            self.assertEqual(s.recent_paths, [])
            self.assertEqual(s.theme_mode, "auto")
            self.assertFalse(s.sync_lockscreen)
            self.assertFalse(s.prefer_dark_kpackage_preview)

            corrupt = Path(tmp) / "corrupt.json"
            corrupt.write_text("{bad json", encoding="utf-8")
            s2 = AppSettings.load(corrupt)
            self.assertEqual(s2, AppSettings())

    def test_save_and_load_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "nested" / "settings.json"
            original = AppSettings(
                custom_folders=["/home/user/Wallpapers", "/data/Photos"],
                recent_paths=["/a.jpg", "/b.png"],
                theme_mode="dark",
                sync_lockscreen=True,
                prefer_dark_kpackage_preview=True,
            )
            original.save(settings_path)
            self.assertTrue(settings_path.is_file())

            loaded = AppSettings.load(settings_path)
            self.assertEqual(loaded, original)

    def test_record_recent_deduplicates_orders_and_caps_at_24(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.json"
            settings = AppSettings()

            for i in range(30):
                settings.record_recent(f"/wallpapers/img_{i:02d}.jpg")

            # Most recent is first, capped at 24
            self.assertEqual(len(settings.recent_paths), 24)
            self.assertEqual(settings.recent_paths[0], "/wallpapers/img_29.jpg")
            self.assertEqual(settings.recent_paths[-1], "/wallpapers/img_06.jpg")

            # Recording an existing path moves it to the front without duplicating
            settings.record_recent("/wallpapers/img_10.jpg")
            self.assertEqual(len(settings.recent_paths), 24)
            self.assertEqual(settings.recent_paths[0], "/wallpapers/img_10.jpg")
            self.assertEqual(settings.recent_paths.count("/wallpapers/img_10.jpg"), 1)

            # Save and reload preserves the capped order
            settings.save(settings_path)
            reloaded = AppSettings.load(settings_path)
            self.assertEqual(reloaded.recent_paths, settings.recent_paths)


if __name__ == "__main__":
    unittest.main()
