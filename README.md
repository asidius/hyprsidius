# Hyprsidius

A simple little tool to manage my Hyprland: per-app floating window sizes and positions, scenes, monitor
profiles and layout, borders and gaps, workspaces, the Noir Glass theme and one-click apps.
Built for CachyOS / Arch with Hyprland 0.55+ (Lua config).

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
