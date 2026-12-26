#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ID="io.github.zdesigns.ZWall"

INSTALL_LIB="${XDG_DATA_HOME:-$HOME/.local/share}/zwall"
INSTALL_BIN="$HOME/.local/bin"
INSTALL_APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
INSTALL_ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

echo "Installing ZWall for current user..."

if ! python3 -c "import PySide6" 2>/dev/null; then
    echo "Error: PySide6 is not installed. On Fedora, install it with:"
    echo "  sudo dnf install python3-pyside6"
    exit 1
fi

mkdir -p "$INSTALL_LIB" "$INSTALL_BIN" "$INSTALL_APPS" "$INSTALL_ICONS"

rm -rf "$INSTALL_LIB/zwall" "$INSTALL_LIB/assets"
cp -r "$SCRIPT_DIR/zwall" "$INSTALL_LIB/zwall"
cp -r "$SCRIPT_DIR/assets" "$INSTALL_LIB/assets"

cat > "$INSTALL_BIN/zwall" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="$INSTALL_LIB\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m zwall "\$@"
EOF
chmod +x "$INSTALL_BIN/zwall"

cp "$SCRIPT_DIR/assets/$APP_ID.svg" "$INSTALL_ICONS/$APP_ID.svg"
sed "s|^Exec=zwall$|Exec=$INSTALL_BIN/zwall|" \
    "$SCRIPT_DIR/assets/$APP_ID.desktop" > "$INSTALL_APPS/$APP_ID.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$INSTALL_APPS" 2>/dev/null || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" 2>/dev/null || true
fi

echo "Installed!"
echo "  Launcher: $INSTALL_APPS/$APP_ID.desktop"
echo "  Binary:   $INSTALL_BIN/zwall"
echo "Open 'ZWall' from KDE Application Launcher / KRunner, or run: zwall"
