#!/usr/bin/env bash
set -euo pipefail

APP_ID="io.github.zdesigns.ZWall"
INSTALL_LIB="${XDG_DATA_HOME:-$HOME/.local/share}/zwall"
INSTALL_BIN="$HOME/.local/bin/zwall"
INSTALL_APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
INSTALL_ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

rm -rf "$INSTALL_LIB"
rm -f "$INSTALL_BIN"
rm -f "$INSTALL_APPS/$APP_ID.desktop"
rm -f "$INSTALL_ICONS/$APP_ID.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$INSTALL_APPS" 2>/dev/null || true
fi

echo "ZWall has been uninstalled. (User preferences remain in ~/.config/zwall if you want to remove them.)"
