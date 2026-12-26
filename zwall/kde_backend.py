"""KDE Plasma 6 backend for reading and applying Desktop & Lock Screen wallpapers.

Supports:
- Native Fedora KDE Plasma 6 (QtDBus -> plasma-apply-wallpaperimage / qdbus / kwriteconfig6)
- Flatpak sandbox execution (QtDBus directly via --talk-name=org.kde.PlasmaShell,
  direct KConfig INI read/write for kscreenlockerrc, plus flatpak-spawn --host fallback)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional
from urllib.parse import unquote, urlparse

from .models import CurrentWallpaperState, FillMode


def is_flatpak() -> bool:
    return bool(os.environ.get("FLATPAK_ID")) or Path("/.flatpak-info").exists()


def normalize_kde_path(raw: str) -> Optional[str]:
    """Convert a KDE config Image= value (file:// URL or plain path) into a clean filesystem path."""
    if not raw:
        return None
    val = raw.strip().strip('"').strip("'")
    if not val:
        return None
    if val.startswith("file://"):
        parsed = urlparse(val)
        val = unquote(parsed.path)
    # Strip trailing slash for consistent comparison (unless root)
    if len(val) > 1 and val.endswith("/"):
        val = val.rstrip("/")
    return val


def to_host_path(path: Path) -> Path:
    """Translate Flatpak /run/host/... sandbox mount paths back to host paths."""
    resolved = path.expanduser().resolve()
    parts = resolved.parts
    if len(parts) >= 3 and parts[0] == "/" and parts[1] == "run" and parts[2] == "host":
        return Path("/", *parts[3:])
    return resolved


def to_kde_image_uri(path: Path) -> str:
    """Format a local path for KDE Plasma Image= configuration (host-visible path)."""
    resolved = path.expanduser().resolve()
    host_path = to_host_path(resolved)
    if resolved.is_dir():
        # KDE wallpaper KPackage directory
        return str(host_path) + "/"
    return host_path.as_uri()


def _xdg_config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))


def parse_kconfig_sections(text: str) -> dict[str, dict[str, str]]:
    """Parse KDE's hierarchical INI syntax ([Group][SubGroup]) preserving exact section names."""
    sections: dict[str, dict[str, str]] = {}
    current_section = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current_section = line
            sections.setdefault(current_section, {})
            continue
        if "=" in line and current_section:
            key, val = line.split("=", 1)
            sections[current_section][key.strip()] = val.strip()
    return sections


def update_kconfig_file(path: Path, updates: dict[str, dict[str, str]]) -> None:
    """Update keys in a KDE INI config file while preserving unrelated sections and comments."""
    lines: list[str] = []
    if path.exists():
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()

    remaining: dict[str, dict[str, str]] = {
        sec: dict(kv) for sec, kv in updates.items()
    }

    output: list[str] = []
    current_sec: Optional[str] = None

    def flush_section(sec: Optional[str]) -> None:
        if sec and sec in remaining and remaining[sec]:
            for k, v in remaining[sec].items():
                output.append(f"{k}={v}")
            remaining[sec].clear()

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            flush_section(current_sec)
            current_sec = stripped
            output.append(line)
            continue

        if current_sec and current_sec in remaining and "=" in stripped and not stripped.startswith("#"):
            key = stripped.split("=", 1)[0].strip()
            if key in remaining[current_sec]:
                val = remaining[current_sec].pop(key)
                output.append(f"{key}={val}")
                continue

        output.append(line)

    flush_section(current_sec)

    # Append any sections that did not exist yet
    for sec, kv in remaining.items():
        if not kv:
            continue
        if output and output[-1].strip():
            output.append("")
        output.append(sec)
        for k, v in kv.items():
            output.append(f"{k}={v}")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(output) + "\n", encoding="utf-8")


def build_evaluate_script(
    image_uri: str,
    fill_mode: FillMode,
    screen_index: int = -1,
    screen_geometry: Optional[tuple[int, int, int, int]] = None,
) -> str:
    """Build a safe PlasmaShell JavaScript snippet to set desktop wallpaper.

    When targeting a specific display, prefers matching Plasma's screenGeometry(d.screen)
    against the Qt screen geometry so Plasma ScreenPool ID ordering cannot mismatch monitors.
    """
    js_uri = json.dumps(image_uri)
    js_fill = int(fill_mode.kde_int)
    js_screen = int(screen_index)
    if screen_geometry is not None and screen_index != -1:
        gx, gy, gw, gh = (int(v) for v in screen_geometry)
        geo_vars = (
            f"var useGeo = true;\n"
            f"var targetX = {gx}, targetY = {gy}, targetW = {gw}, targetH = {gh};\n"
        )
    else:
        geo_vars = (
            "var useGeo = false;\n"
            "var targetX = 0, targetY = 0, targetW = 0, targetH = 0;\n"
        )

    return (
        "var targetScreen = " + str(js_screen) + ";\n"
        + geo_vars
        + "var allDesktops = desktops();\n"
        "for (var i = 0; i < allDesktops.length; i++) {\n"
        "    var d = allDesktops[i];\n"
        "    if (targetScreen !== -1) {\n"
        "        if (useGeo) {\n"
        "            if (d.screen < 0) { continue; }\n"
        "            var g = screenGeometry(d.screen);\n"
        "            if (!g || g.x !== targetX || g.y !== targetY || g.width !== targetW || g.height !== targetH) {\n"
        "                continue;\n"
        "            }\n"
        "        } else if (d.screen !== targetScreen) {\n"
        "            continue;\n"
        "        }\n"
        "    }\n"
        "    d.wallpaperPlugin = \"org.kde.image\";\n"
        "    d.currentConfigGroup = [\"Wallpaper\", \"org.kde.image\", \"General\"];\n"
        "    d.writeConfig(\"Image\", " + js_uri + ");\n"
        "    d.writeConfig(\"PreviewImage\", " + js_uri + ");\n"
        "    d.writeConfig(\"FillMode\", " + str(js_fill) + ");\n"
        "}\n"
    )


class KDEBackend:
    """Reads and writes KDE Plasma 6 desktop and lock screen wallpaper state."""

    def __init__(self, config_home: Optional[Path] = None) -> None:
        self.config_home = config_home or _xdg_config_home()

    @property
    def appletsrc_path(self) -> Path:
        return self.config_home / "plasma-org.kde.plasma.desktop-appletsrc"

    @property
    def lockerrc_path(self) -> Path:
        return self.config_home / "kscreenlockerrc"

    def read_current_state(self) -> CurrentWallpaperState:
        state = CurrentWallpaperState()
        self._read_desktop_state(state)
        self._read_lockscreen_state(state)
        return state

    def _read_desktop_state(self, state: CurrentWallpaperState) -> None:
        if not self.appletsrc_path.exists():
            return
        try:
            sections = parse_kconfig_sections(
                self.appletsrc_path.read_text(encoding="utf-8", errors="replace")
            )
        except OSError:
            return

        # Map containment id -> lastScreen for desktop containments
        containment_screens: dict[str, int] = {}
        containment_re = re.compile(r"^\[Containments\]\[(\d+)\]$")
        for sec, kv in sections.items():
            m = containment_re.match(sec)
            if not m:
                continue
            plugin = kv.get("plugin", "")
            if "desktop" not in plugin and "folder" not in plugin:
                continue
            try:
                screen = int(kv.get("lastScreen", "-1"))
            except ValueError:
                screen = -1
            if screen >= 0:
                containment_screens[m.group(1)] = screen

        wp_re = re.compile(
            r"^\[Containments\]\[(\d+)\]\[Wallpaper\]\[org\.kde\.image\]\[General\]$"
        )
        for sec, kv in sections.items():
            m = wp_re.match(sec)
            if not m:
                continue
            cid = m.group(1)
            if cid not in containment_screens:
                continue
            screen = containment_screens[cid]
            img = normalize_kde_path(kv.get("Image", ""))
            if img:
                state.desktop_by_screen[screen] = img
            if "FillMode" in kv:
                try:
                    state.desktop_fill_mode = FillMode.from_kde_int(int(kv["FillMode"]))
                except ValueError:
                    pass

    def _read_lockscreen_state(self, state: CurrentWallpaperState) -> None:
        if not self.lockerrc_path.exists():
            return
        try:
            sections = parse_kconfig_sections(
                self.lockerrc_path.read_text(encoding="utf-8", errors="replace")
            )
        except OSError:
            return

        wp_sec = sections.get("[Greeter][Wallpaper][org.kde.image][General]", {})
        img = normalize_kde_path(wp_sec.get("Image", ""))
        if img:
            state.lockscreen_image = img
        if "FillMode" in wp_sec:
            try:
                state.lockscreen_fill_mode = FillMode.from_kde_int(int(wp_sec["FillMode"]))
            except ValueError:
                pass

    def set_desktop_wallpaper(
        self,
        image_path: Path,
        fill_mode: FillMode = FillMode.FILL,
        screen_index: int = -1,
        screen_geometry: Optional[tuple[int, int, int, int]] = None,
    ) -> tuple[bool, str]:
        """Apply wallpaper to KDE Plasma desktop (all displays or a single screen)."""
        resolved = image_path.expanduser().resolve()
        if not resolved.exists():
            return False, f"Image not found: {resolved}"

        host_path = to_host_path(resolved)
        image_uri = to_kde_image_uri(resolved)
        script = build_evaluate_script(image_uri, fill_mode, screen_index, screen_geometry)

        # 1. For All Displays on host, plasma-apply-wallpaperimage is KDE's official tool
        #    and handles KPackages (including light/dark auto-switching) seamlessly.
        if screen_index == -1 and not is_flatpak():
            tool = shutil.which("plasma-apply-wallpaperimage")
            if tool:
                ok, err = self._run_cmd(
                    [tool, "--fill-mode", fill_mode.cli_name, str(host_path)]
                )
                if ok:
                    return True, "Desktop wallpaper updated"
                # Fall through to D-Bus if plasma-apply-wallpaperimage failed

        # 2. Direct QtDBus call to org.kde.plasmashell (works both natively & in Flatpak!)
        ok, err = self._eval_script_qtdbus(script)
        if ok:
            return True, "Desktop wallpaper updated"

        # 3. Fallback to qdbus-qt6 / qdbus6 CLI (or via flatpak-spawn --host)
        for qdbus_name in ("qdbus-qt6", "qdbus6", "qdbus"):
            cmd = self._host_cmd(qdbus_name)
            if cmd:
                ok, cli_err = self._run_cmd(
                    cmd
                    + [
                        "org.kde.plasmashell",
                        "/PlasmaShell",
                        "org.kde.PlasmaShell.evaluateScript",
                        script,
                    ]
                )
                if ok:
                    return True, "Desktop wallpaper updated"
                err = cli_err

        return False, f"Could not reach KDE PlasmaShell ({err})"

    def set_lockscreen_wallpaper(
        self,
        image_path: Path,
        fill_mode: FillMode = FillMode.FILL,
    ) -> tuple[bool, str]:
        """Apply wallpaper to KDE Plasma 6 lock screen (kscreenlockerrc)."""
        resolved = image_path.expanduser().resolve()
        if not resolved.exists():
            return False, f"Image not found: {resolved}"

        image_uri = to_kde_image_uri(resolved)

        # Prefer KDE's native kwriteconfig6 when on host
        kwrite = shutil.which("kwriteconfig6") if not is_flatpak() else None
        if kwrite:
            commands = [
                [
                    kwrite,
                    "--file",
                    str(self.lockerrc_path),
                    "--group",
                    "Greeter",
                    "--key",
                    "WallpaperPlugin",
                    "org.kde.image",
                ],
                [
                    kwrite,
                    "--file",
                    str(self.lockerrc_path),
                    "--group",
                    "Greeter",
                    "--group",
                    "Wallpaper",
                    "--group",
                    "org.kde.image",
                    "--group",
                    "General",
                    "--key",
                    "Image",
                    image_uri,
                ],
                [
                    kwrite,
                    "--file",
                    str(self.lockerrc_path),
                    "--group",
                    "Greeter",
                    "--group",
                    "Wallpaper",
                    "--group",
                    "org.kde.image",
                    "--group",
                    "General",
                    "--key",
                    "PreviewImage",
                    image_uri,
                ],
                [
                    kwrite,
                    "--file",
                    str(self.lockerrc_path),
                    "--group",
                    "Greeter",
                    "--group",
                    "Wallpaper",
                    "--group",
                    "org.kde.image",
                    "--group",
                    "General",
                    "--key",
                    "FillMode",
                    str(fill_mode.kde_int),
                ],
            ]
            all_ok = True
            last_err = ""
            for cmd in commands:
                ok, err = self._run_cmd(cmd)
                if not ok:
                    all_ok = False
                    last_err = err
                    break
            if all_ok:
                return True, "Lock screen updated"
            # Fall through to direct file update if kwriteconfig6 failed
            _ = last_err

        # Direct KConfig INI update (also works cleanly inside Flatpak with xdg-config access)
        try:
            update_kconfig_file(
                self.lockerrc_path,
                {
                    "[Greeter]": {"WallpaperPlugin": "org.kde.image"},
                    "[Greeter][Wallpaper][org.kde.image][General]": {
                        "Image": image_uri,
                        "PreviewImage": image_uri,
                        "FillMode": str(fill_mode.kde_int),
                    },
                },
            )
            return True, "Lock screen updated"
        except OSError as exc:
            return False, f"Could not write kscreenlockerrc: {exc}"

    def trigger_lock_screen(self) -> tuple[bool, str]:
        """Trigger the KDE lock screen so the user can preview their new background."""
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusMessage

            bus = QDBusConnection.sessionBus()
            if bus.isConnected():
                msg = QDBusMessage.createMethodCall(
                    "org.freedesktop.ScreenSaver",
                    "/ScreenSaver",
                    "org.freedesktop.ScreenSaver",
                    "Lock",
                )
                reply = bus.call(msg)
                if reply.type() != QDBusMessage.MessageType.ErrorMessage:
                    return True, "Locking screen"
        except Exception:
            pass

        cmd = self._host_cmd("loginctl")
        if cmd:
            ok, err = self._run_cmd(cmd + ["lock-session"])
            if ok:
                return True, "Locking screen"
            return False, err

        return False, "Could not trigger lock screen"

    def _eval_script_qtdbus(self, script: str) -> tuple[bool, str]:
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusMessage

            bus = QDBusConnection.sessionBus()
            if not bus.isConnected():
                return False, "D-Bus session bus not connected"

            msg = QDBusMessage.createMethodCall(
                "org.kde.plasmashell",
                "/PlasmaShell",
                "org.kde.PlasmaShell",
                "evaluateScript",
            )
            msg.setArguments([script])
            reply = bus.call(msg)
            if reply.type() == QDBusMessage.MessageType.ErrorMessage:
                return False, reply.errorMessage() or "PlasmaShell D-Bus error"
            return True, ""
        except Exception as exc:
            return False, str(exc)

    def _host_cmd(self, binary: str) -> Optional[list[str]]:
        if is_flatpak():
            if shutil.which("flatpak-spawn"):
                return ["flatpak-spawn", "--host", binary]
            return None
        found = shutil.which(binary)
        return [found] if found else None

    @staticmethod
    def _run_cmd(cmd: list[str]) -> tuple[bool, str]:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=12,
                check=False,
            )
            if proc.returncode == 0:
                return True, proc.stdout.strip()
            msg = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
            return False, msg
        except Exception as exc:
            return False, str(exc)
