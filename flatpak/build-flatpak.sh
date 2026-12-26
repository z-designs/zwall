#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"
BUILD_DIR="$PROJECT_DIR/build-flatpak"
REPO_DIR="$PROJECT_DIR/flatpak-repo"
BUNDLE_OUT="$PROJECT_DIR/ZWall.flatpak"
APP_ID="io.github.zdesigns.ZWall"
MANIFEST="$SCRIPT_DIR/$APP_ID.yml"

RUNTIME_VER="$(awk -F"'" '/runtime-version:/ {print $2}' "$MANIFEST")"
BASE_VER="$(awk -F"'" '/base-version:/ {print $2}' "$MANIFEST")"

flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo

if command -v flatpak-builder >/dev/null 2>&1; then
    BUILDER=(flatpak-builder)
else
    echo "Host flatpak-builder not found — using org.flatpak.Builder from Flathub..."
    flatpak install --user -y flathub org.flatpak.Builder
    BUILDER=(flatpak run org.flatpak.Builder)
fi

echo "Ensuring KDE Platform/SDK ($RUNTIME_VER) and PySide BaseApp ($BASE_VER) are installed..."
flatpak install --user -y flathub \
    "org.kde.Platform//$RUNTIME_VER" \
    "org.kde.Sdk//$RUNTIME_VER" \
    "io.qt.PySide.BaseApp//$BASE_VER"

echo "Building Flatpak..."
"${BUILDER[@]}" --force-clean --user --install-deps-from=flathub \
    --repo="$REPO_DIR" "$BUILD_DIR" "$MANIFEST"

echo "Creating standalone bundle: $BUNDLE_OUT"
flatpak build-bundle "$REPO_DIR" "$BUNDLE_OUT" "$APP_ID"

echo "Installing Flatpak for current user..."
flatpak install --user --reinstall -y "$BUNDLE_OUT"

echo "Done! Launch with: flatpak run $APP_ID"
