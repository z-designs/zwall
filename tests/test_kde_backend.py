"""Unit tests for zwall.kde_backend."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zwall.kde_backend import (
    KDEBackend,
    build_evaluate_script,
    is_flatpak,
    normalize_kde_path,
    parse_kconfig_sections,
    to_host_path,
    to_kde_image_uri,
    update_kconfig_file,
)
from zwall.models import FillMode


class TestNormalizeKdePath(unittest.TestCase):
    def test_empty_and_whitespace(self) -> None:
        self.assertIsNone(normalize_kde_path(""))
        self.assertIsNone(normalize_kde_path("   "))
        self.assertIsNone(normalize_kde_path('""'))
        self.assertIsNone(normalize_kde_path("''"))

    def test_plain_paths_and_quotes(self) -> None:
        self.assertEqual(
            normalize_kde_path("/home/user/Pictures/sky.jpg"),
            "/home/user/Pictures/sky.jpg",
        )
        self.assertEqual(
            normalize_kde_path('  "/home/user/My Pics/sky.jpg"  '),
            "/home/user/My Pics/sky.jpg",
        )
        self.assertEqual(
            normalize_kde_path("'/usr/share/wallpapers/Next'"),
            "/usr/share/wallpapers/Next",
        )

    def test_trailing_slashes(self) -> None:
        self.assertEqual(
            normalize_kde_path("/usr/share/wallpapers/Next/"),
            "/usr/share/wallpapers/Next",
        )
        self.assertEqual(
            normalize_kde_path("/usr/share/wallpapers/F45///"),
            "/usr/share/wallpapers/F45",
        )
        self.assertEqual(normalize_kde_path("/"), "/")

    def test_file_uris_with_spaces_and_percent_encoding(self) -> None:
        self.assertEqual(
            normalize_kde_path("file:///home/user/My%20Wallpapers/Mount%20Fuji%20%231.png"),
            "/home/user/My Wallpapers/Mount Fuji #1.png",
        )
        self.assertEqual(
            normalize_kde_path("file:///usr/share/wallpapers/Next/"),
            "/usr/share/wallpapers/Next",
        )
        self.assertEqual(
            normalize_kde_path('"file:///tmp/caf%C3%A9%20view.webp"'),
            "/tmp/café view.webp",
        )


class TestToKdeImageUri(unittest.TestCase):
    def test_regular_file_returns_file_uri(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "sunset beach.png"
            img.write_bytes(b"fake")
            uri = to_kde_image_uri(img)
            self.assertTrue(uri.startswith("file://"))
            self.assertIn("sunset%20beach.png", uri)
            self.assertEqual(normalize_kde_path(uri), str(img.resolve()))

    def test_kpackage_directory_returns_path_with_trailing_slash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "MyPackage"
            (pkg / "contents" / "images").mkdir(parents=True)
            uri = to_kde_image_uri(pkg)
            self.assertEqual(uri, f"{pkg.resolve()}/")
            self.assertFalse(uri.startswith("file://"))

    def test_flatpak_run_host_path_is_translated_to_host_path(self) -> None:
        self.assertEqual(
            to_host_path(Path("/run/host/usr/share/wallpapers/F45")),
            Path("/usr/share/wallpapers/F45"),
        )
        self.assertEqual(
            to_host_path(Path("/usr/share/wallpapers/F45")),
            Path("/usr/share/wallpapers/F45"),
        )


class TestKConfigHelpers(unittest.TestCase):
    def test_parse_kconfig_sections(self) -> None:
        raw = """
# Top-level comment
orphan_key=ignored

[General]
; semicolon comment
theme = Breeze
equation = a=b=c

[Containments][1][Wallpaper][org.kde.image][General]
Image=file:///home/user/wall.jpg
FillMode=2
"""
        parsed = parse_kconfig_sections(raw)
        self.assertNotIn("", parsed)
        self.assertEqual(
            parsed["[General]"],
            {"theme": "Breeze", "equation": "a=b=c"},
        )
        self.assertEqual(
            parsed["[Containments][1][Wallpaper][org.kde.image][General]"],
            {"Image": "file:///home/user/wall.jpg", "FillMode": "2"},
        )

    def test_update_kconfig_file_preserves_unrelated_and_comments(self) -> None:
        original = """# KDE Screen Locker configuration
[Daemon]
Autolock=true
Timeout=10

[Greeter]
# Keep this comment
Theme=org.kde.breeze.desktop
WallpaperPlugin=org.kde.color

[Greeter][Wallpaper][org.kde.image][General]
Image=file:///old/image.png
SlideInterval=300
"""
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "kscreenlockerrc"
            cfg.write_text(original, encoding="utf-8")

            update_kconfig_file(
                cfg,
                {
                    "[Greeter]": {
                        "WallpaperPlugin": "org.kde.image",
                        "NewGreeterKey": "yes",
                    },
                    "[Greeter][Wallpaper][org.kde.image][General]": {
                        "Image": "file:///new/image.png",
                        "FillMode": "1",
                    },
                    "[BrandNew][Section]": {
                        "Alpha": "1",
                        "Beta": "2",
                    },
                },
            )

            text = cfg.read_text(encoding="utf-8")
            self.assertIn("# KDE Screen Locker configuration", text)
            self.assertIn("# Keep this comment", text)

            parsed = parse_kconfig_sections(text)
            self.assertEqual(parsed["[Daemon]"], {"Autolock": "true", "Timeout": "10"})
            self.assertEqual(
                parsed["[Greeter]"],
                {
                    "Theme": "org.kde.breeze.desktop",
                    "WallpaperPlugin": "org.kde.image",
                    "NewGreeterKey": "yes",
                },
            )
            self.assertEqual(
                parsed["[Greeter][Wallpaper][org.kde.image][General]"],
                {
                    "Image": "file:///new/image.png",
                    "SlideInterval": "300",
                    "FillMode": "1",
                },
            )
            self.assertEqual(
                parsed["[BrandNew][Section]"],
                {"Alpha": "1", "Beta": "2"},
            )

    def test_update_kconfig_file_creates_missing_file_and_parents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "nested" / "dir" / "kscreenlockerrc"
            self.assertFalse(cfg.exists())

            update_kconfig_file(
                cfg,
                {
                    "[Greeter]": {"WallpaperPlugin": "org.kde.image"},
                    "[Greeter][Wallpaper][org.kde.image][General]": {
                        "Image": "/usr/share/wallpapers/Next/",
                        "FillMode": "2",
                    },
                },
            )

            self.assertTrue(cfg.is_file())
            parsed = parse_kconfig_sections(cfg.read_text(encoding="utf-8"))
            self.assertEqual(parsed["[Greeter]"]["WallpaperPlugin"], "org.kde.image")
            self.assertEqual(
                parsed["[Greeter][Wallpaper][org.kde.image][General]"]["Image"],
                "/usr/share/wallpapers/Next/",
            )
            self.assertEqual(
                parsed["[Greeter][Wallpaper][org.kde.image][General]"]["FillMode"],
                "2",
            )


class TestBuildEvaluateScript(unittest.TestCase):
    def test_all_displays_and_specific_screen(self) -> None:
        script_all = build_evaluate_script("file:///tmp/wp.jpg", FillMode.FILL, screen_index=-1)
        self.assertIn("var targetScreen = -1;", script_all)
        self.assertIn("var useGeo = false;", script_all)
        self.assertIn("else if (d.screen !== targetScreen)", script_all)
        self.assertIn('d.wallpaperPlugin = "org.kde.image";', script_all)
        self.assertIn('d.writeConfig("Image", "file:///tmp/wp.jpg");', script_all)
        self.assertIn('d.writeConfig("PreviewImage", "file:///tmp/wp.jpg");', script_all)
        self.assertIn('d.writeConfig("FillMode", 2);', script_all)

        script_screen1 = build_evaluate_script(
            "file:///tmp/wp.jpg",
            FillMode.FIT,
            screen_index=1,
            screen_geometry=(1920, 0, 2560, 1440),
        )
        self.assertIn("var targetScreen = 1;", script_screen1)
        self.assertIn("var useGeo = true;", script_screen1)
        self.assertIn("var targetX = 1920, targetY = 0, targetW = 2560, targetH = 1440;", script_screen1)
        self.assertIn("screenGeometry(d.screen)", script_screen1)
        self.assertIn('d.writeConfig("FillMode", 1);', script_screen1)

    def test_all_fill_modes_emit_expected_kde_integers(self) -> None:
        expected = {
            FillMode.FILL: 2,
            FillMode.FIT: 1,
            FillMode.STRETCH: 0,
            FillMode.CENTER: 6,
            FillMode.TILE: 3,
        }
        for mode, kde_int in expected.items():
            with self.subTest(mode=mode):
                script = build_evaluate_script("file:///a.png", mode, screen_index=0)
                self.assertIn(f'd.writeConfig("FillMode", {kde_int});', script)

    def test_js_string_escaping_for_quotes_spaces_and_backslashes(self) -> None:
        tricky_uri = 'file:///home/user/O\'Brien "Quotes" & \\Spaces/img.jpg'
        script = build_evaluate_script(tricky_uri, FillMode.CENTER, screen_index=2)

        match = re.search(r'd\.writeConfig\("Image", (".*")\);', script)
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(json.loads(match.group(1)), tricky_uri)

        preview_match = re.search(r'd\.writeConfig\("PreviewImage", (".*")\);', script)
        self.assertIsNotNone(preview_match)
        assert preview_match is not None
        self.assertEqual(json.loads(preview_match.group(1)), tricky_uri)
        self.assertIn("var targetScreen = 2;", script)
        self.assertIn('d.writeConfig("FillMode", 6);', script)


class TestKDEBackendReadCurrentState(unittest.TestCase):
    def test_missing_config_files_return_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend = KDEBackend(config_home=Path(tmp))
            state = backend.read_current_state()
            self.assertEqual(state.desktop_by_screen, {})
            self.assertIsNone(state.primary_desktop_image)
            self.assertEqual(state.desktop_fill_mode, FillMode.FILL)
            self.assertIsNone(state.lockscreen_image)
            self.assertEqual(state.lockscreen_fill_mode, FillMode.FILL)

    def test_multi_monitor_appletsrc_and_kscreenlockerrc(self) -> None:
        appletsrc = """
[Containments][1]
lastScreen=0
plugin=org.kde.plasma.folder

[Containments][1][Wallpaper][org.kde.image][General]
FillMode=1
Image=file:///home/user/My%20Pictures/monitor%200.jpg

[Containments][2]
lastScreen=1
plugin=org.kde.desktopcontainment

[Containments][2][Wallpaper][org.kde.image][General]
Image=/usr/share/wallpapers/Next/

[Containments][3]
lastScreen=0
plugin=org.kde.panel

[Containments][3][Wallpaper][org.kde.image][General]
Image=file:///should/be/ignored/panel.png

[Containments][4]
lastScreen=-1
plugin=org.kde.plasma.folder

[Containments][4][Wallpaper][org.kde.image][General]
Image=file:///should/be/ignored/unassigned.png
"""
        lockerrc = """
[Daemon]
Timeout=5

[Greeter]
WallpaperPlugin=org.kde.image

[Greeter][Wallpaper][org.kde.image][General]
FillMode=6
Image=file:///home/user/Lock%20Screen/night.png
"""
        with tempfile.TemporaryDirectory() as tmp:
            cfg_home = Path(tmp)
            (cfg_home / "plasma-org.kde.plasma.desktop-appletsrc").write_text(
                appletsrc, encoding="utf-8"
            )
            (cfg_home / "kscreenlockerrc").write_text(lockerrc, encoding="utf-8")

            backend = KDEBackend(config_home=cfg_home)
            state = backend.read_current_state()

            self.assertEqual(
                state.desktop_by_screen,
                {
                    0: "/home/user/My Pictures/monitor 0.jpg",
                    1: "/usr/share/wallpapers/Next",
                },
            )
            self.assertEqual(
                state.primary_desktop_image,
                "/home/user/My Pictures/monitor 0.jpg",
            )
            self.assertEqual(state.desktop_fill_mode, FillMode.FIT)
            self.assertEqual(
                state.lockscreen_image,
                "/home/user/Lock Screen/night.png",
            )
            self.assertEqual(state.lockscreen_fill_mode, FillMode.CENTER)

    def test_primary_desktop_image_falls_back_when_screen_zero_absent(self) -> None:
        appletsrc = """
[Containments][7]
lastScreen=2
plugin=org.kde.plasma.folder

[Containments][7][Wallpaper][org.kde.image][General]
Image=file:///tmp/secondary.png
FillMode=not-an-int
"""
        with tempfile.TemporaryDirectory() as tmp:
            cfg_home = Path(tmp)
            (cfg_home / "plasma-org.kde.plasma.desktop-appletsrc").write_text(
                appletsrc, encoding="utf-8"
            )
            state = KDEBackend(config_home=cfg_home).read_current_state()
            self.assertEqual(state.desktop_by_screen, {2: "/tmp/secondary.png"})
            self.assertEqual(state.primary_desktop_image, "/tmp/secondary.png")
            self.assertEqual(state.desktop_fill_mode, FillMode.FILL)


class TestKDEBackendSetLockscreenWallpaper(unittest.TestCase):
    def test_missing_image_returns_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_home = Path(tmp)
            backend = KDEBackend(config_home=cfg_home)
            ok, msg = backend.set_lockscreen_wallpaper(cfg_home / "does-not-exist.jpg")
            self.assertFalse(ok)
            self.assertIn("Image not found", msg)
            self.assertFalse(backend.lockerrc_path.exists())

    def test_ini_fallback_sets_file_and_kpackage_and_preserves_existing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_home = root / "config"
            cfg_home.mkdir()
            lockerrc = cfg_home / "kscreenlockerrc"
            lockerrc.write_text(
                "# Preserve me\n[Daemon]\nTimeout=15\n",
                encoding="utf-8",
            )

            img = root / "my lock image.png"
            img.write_bytes(b"pngdata")

            backend = KDEBackend(config_home=cfg_home)
            with mock.patch("zwall.kde_backend.shutil.which", return_value=None):
                ok, msg = backend.set_lockscreen_wallpaper(img, fill_mode=FillMode.STRETCH)

            self.assertTrue(ok, msg)
            raw_text = lockerrc.read_text(encoding="utf-8")
            self.assertIn("# Preserve me", raw_text)
            sections = parse_kconfig_sections(raw_text)
            self.assertEqual(sections["[Daemon]"]["Timeout"], "15")
            self.assertEqual(sections["[Greeter]"]["WallpaperPlugin"], "org.kde.image")

            wp_sec = sections["[Greeter][Wallpaper][org.kde.image][General]"]
            self.assertEqual(wp_sec["Image"], to_kde_image_uri(img))
            self.assertEqual(wp_sec["PreviewImage"], to_kde_image_uri(img))
            self.assertEqual(wp_sec["FillMode"], str(FillMode.STRETCH.kde_int))

            state = backend.read_current_state()
            self.assertEqual(state.lockscreen_image, str(img.resolve()))
            self.assertEqual(state.lockscreen_fill_mode, FillMode.STRETCH)

            # Now apply a KPackage directory through the same INI fallback
            pkg_dir = root / "CustomPkg"
            (pkg_dir / "contents" / "images").mkdir(parents=True)
            with mock.patch("zwall.kde_backend.shutil.which", return_value=None):
                ok, msg = backend.set_lockscreen_wallpaper(pkg_dir, fill_mode=FillMode.TILE)

            self.assertTrue(ok, msg)
            state = backend.read_current_state()
            self.assertEqual(state.lockscreen_image, str(pkg_dir.resolve()))
            self.assertEqual(state.lockscreen_fill_mode, FillMode.TILE)

    def test_falls_back_to_ini_when_kwriteconfig6_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_home = root / "config"
            img = root / "wall.jpg"
            img.write_bytes(b"jpgdata")

            backend = KDEBackend(config_home=cfg_home)
            with (
                mock.patch("zwall.kde_backend.is_flatpak", return_value=False),
                mock.patch("zwall.kde_backend.shutil.which", return_value="/fake/kwriteconfig6"),
                mock.patch.object(KDEBackend, "_run_cmd", return_value=(False, "boom")),
            ):
                ok, msg = backend.set_lockscreen_wallpaper(img, fill_mode=FillMode.FIT)

            self.assertTrue(ok, msg)
            state = backend.read_current_state()
            self.assertEqual(state.lockscreen_image, str(img.resolve()))
            self.assertEqual(state.lockscreen_fill_mode, FillMode.FIT)

    @unittest.skipIf(
        shutil.which("kwriteconfig6") is None or is_flatpak(),
        "kwriteconfig6 not available on host",
    )
    def test_kwriteconfig6_path_writes_to_temp_config_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_home = root / "config"
            cfg_home.mkdir()
            lockerrc = cfg_home / "kscreenlockerrc"
            lockerrc.write_text("[Daemon]\nTimeout=20\n", encoding="utf-8")

            img = root / "test wallpaper.jpg"
            img.write_bytes(b"jpgdata")

            backend = KDEBackend(config_home=cfg_home)
            ok, msg = backend.set_lockscreen_wallpaper(img, fill_mode=FillMode.CENTER)

            self.assertTrue(ok, msg)
            self.assertTrue(lockerrc.is_file())
            sections = parse_kconfig_sections(lockerrc.read_text(encoding="utf-8"))
            self.assertEqual(sections["[Daemon]"]["Timeout"], "20")
            self.assertEqual(sections["[Greeter]"]["WallpaperPlugin"], "org.kde.image")

            state = backend.read_current_state()
            self.assertEqual(state.lockscreen_image, str(img.resolve()))
            self.assertEqual(state.lockscreen_fill_mode, FillMode.CENTER)


if __name__ == "__main__":
    unittest.main()
