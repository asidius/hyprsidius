# Hyprsidius

One app to set up my PCs, whichever OS they run. It detects the setup and shows only what fits it:

| Setup | Pages |
|---|---|
| Omarchy | Hyprland tools (windows, scenes, workspaces, monitors, keybinds, ...), Tweaks (one-click CachyOS performance stack, no kernel changes), System |
| CachyOS Hyprland | Hyprland tools, Noir Glass for Hyprland, System |
| CachyOS KDE | Noir Glass 1.6.6 for KDE + border settings, apps (pacman/AUR), Gaming, Terminal, System |
| Bazzite KDE | Noir Glass 1.6.6 Bazzite edition + border settings, apps (Flathub, Homebrew, rpm-ostree), Terminal, System |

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
| App | `~/.local/share/hyprsidius/` |
| Command | `~/.local/bin/hyprsidius` |
| Launcher | `~/.local/share/applications/dev.ptdev.Hyprsidius.desktop` |
| Icons | `~/.local/share/icons/hicolor/` |
| Settings and backups | `~/.config/hyprsidius/` |
| Generated Hyprland file | `~/.config/hypr/hyprsidius-rules.lua` (loaded by one line in `hyprland.lua`) |

## Releasing a new version

1. Bump `VERSION` in `app/core.py` and in the `VERSION` file.
2. Commit and push to `main`. Installed copies show the update banner the next time the app opens.
