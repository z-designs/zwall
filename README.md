<p align="center">
  <img src="assets/io.github.zdesigns.ZWall.svg" width="96" height="96" alt="ZWall icon" />
</p>

<h1 align="center">ZWall</h1>

<p align="center">
  A clean, macOS-style Wallpaper &amp; Lock Screen Studio for <strong>Fedora KDE Plasma 6</strong>.
</p>

<p align="center">
  <a href="https://github.com/z-designs/zwall/releases/latest/download/ZWall.flatpak">
    <strong>Download ZWall.flatpak (Latest Release)</strong>
  </a>
  &nbsp;&middot;&nbsp;
  <a href="https://github.com/z-designs/zwall/releases">All Releases</a>
</p>

---

## Screenshots

| Light Mode | Dark Mode |
| :---: | :---: |
| ![ZWall Light Mode](docs/screenshots/zwall-light.png) | ![ZWall Dark Mode](docs/screenshots/zwall-dark.png) |

## Features

- **Side-by-side Live Previews** — Preview your **Desktop** (with floating panel hint) and **Lock Screen** (with live clock & date overlay) side by side before applying.
- **One-Click Actions** — `Set Desktop`, `Set Lock Screen`, `Set Both`, `Match Desktop`, and a `Sync Lock Screen with Desktop` toggle.
- **Per-Display Support** — Apply to `All Displays` or target individual connected monitors via KDE PlasmaShell D-Bus (matched by screen geometry).
- **Live Fill Modes** — Preview and apply `Fill Screen`, `Fit to Screen`, `Stretch`, `Center`, or `Tile`.
- **Fedora & KDE Native Support** — Discovers `/usr/share/wallpapers` and `~/.local/share/wallpapers` KPackages (including Fedora's `.jxl` adaptive Light/Dark wallpapers), `~/Pictures`, and any custom folders you add.
- **Drag & Drop** — Drop any image directly onto the Desktop preview, Lock Screen preview, or anywhere in the window.
- **Adaptive Light & Dark Theme** — Follows your KDE system scheme (`Auto`) or switch between `Light` and `Dark`.

## Install

### Option 1: Flatpak Bundle (Recommended)

Download [`ZWall.flatpak`](https://github.com/z-designs/zwall/releases/latest/download/ZWall.flatpak) from [Releases](https://github.com/z-designs/zwall/releases), then install:

```bash
flatpak install --user ZWall.flatpak
flatpak run io.github.zdesigns.ZWall
```

### Option 2: Native User Install (Fedora KDE)

Fedora KDE already includes Qt 6, `plasma-apply-wallpaperimage`, and `kwriteconfig6` (install PySide6 if missing: `sudo dnf install python3-pyside6`):

```bash
git clone https://github.com/z-designs/zwall.git
cd zwall
./install.sh
```

This adds **ZWall** to your KDE Application Launcher / KRunner and `~/.local/bin/zwall` without needing `sudo`. Run `./uninstall.sh` to remove it.

### Option 3: Run Directly from Source

```bash
python3 -m zwall
```

## Building the Flatpak Yourself

```bash
./flatpak/build-flatpak.sh
```

The script automatically uses `flatpak-builder` if installed or `org.flatpak.Builder` from Flathub, builds `ZWall.flatpak`, and installs it for your user.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Known Issues

- **Responsive scaling:** Not all UI elements scale smoothly across different window sizes and display scales (tracked in [Issues](https://github.com/z-designs/zwall/issues)).

## AI Disclaimer

This project was created with the assistance of AI coding tools. While tested on Fedora KDE Plasma 6, please review changes and report any bugs via [GitHub Issues](https://github.com/z-designs/zwall/issues).

## License

MIT — see [LICENSE](LICENSE).
