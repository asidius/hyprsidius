# Hyprsidius

One app to set up my PCs, whichever OS they run. It detects the setup and shows only what fits it:

| Setup | Pages |
|---|---|
| Omarchy | Hyprland tools (windows, scenes, workspaces, monitors, keybinds, ...), Tweaks (one-click CachyOS performance stack: full, with the CachyOS and Easy Anti-Cheat kernels, or without kernel changes), System |
| CachyOS Hyprland | Hyprland tools, Noir Glass or Black ICE for Hyprland, System |
| CachyOS KDE | Noir Glass 1.6.6 or Black ICE for KDE + border settings, apps (pacman/AUR), Gaming, Terminal, System |
| Bazzite KDE | Noir Glass 1.6.6 or Black ICE, Bazzite edition + border settings, apps (Flathub, Homebrew, rpm-ostree), Terminal, System |

System (every setup): **Replug USB** cuts every USB device off for a few seconds and connects it again
(fixes USB audio dongles that come up quiet after a shutdown), optionally after every login.
Wrong setup detected? System > Your setup > Choose it myself.

## Install or update

```fish
curl -fsSL https://raw.githubusercontent.com/asidius/hyprsidius/main/get.sh | bash
```

Run the same command to update, or press **Update** when the app says a new version is available.
Your settings in `~/.config/hyprsidius` are always kept, and a copy is saved to
`~/.config/hyprsidius/backups/` before every update.

## What goes where

| What | Where |
|---|---|
| Program (one file, Rust) | `~/.local/bin/hyprsidius` |
| Its data (themes, icons, mvpn, helper scripts) | `~/.local/share/hyprsidius/` |
| Launcher | `~/.local/share/applications/dev.ptdev.Hyprsidius.desktop` |
| Icons | `~/.local/share/icons/hicolor/` |
| Settings and backups | `~/.config/hyprsidius/` |
| Generated Hyprland file | `~/.config/hypr/hyprsidius-rules.lua` (loaded by one line in `hyprland.lua`) |

Since 7.0.0 Hyprsidius is a single Rust program (window, background service and tray icon), about 30 MB of
memory with the window open and 13 MB for the service and tray. It needs no Python or Qt. mvpn stays its own
app, and the install and setup scripts stay shell scripts.

## Building

```fish
cd rust; cargo build --release        # target/release/hyprsidius
```

`HYPRSIDIUS_APP_DIR=app target/release/hyprsidius` runs it from the source tree. The tests in `rust/tests`
compare it with the Python version it replaced (`app/`), which is kept for that.

## Releasing a new version

1. Bump the version in `rust/Cargo.toml`, the `VERSION` file and `app/core.py`.
2. Build the release binary and put it on the `bin` branch (`hyprsidius-x86_64` and its `.sha256`), which
   `install.sh` downloads. The workflow in `.github/workflows/release.yml` does this on push when it can.
3. Commit and push to `main`. Installed copies show the update banner the next time the app opens.
