# Hyprsidius

<img src="docs/logo.png" alt="Hyprsidius logo" width="200">

![Hyprsidius on Ryoku](docs/screenshot.png)

One app to set up my PCs, whichever OS they run. It detects the setup and shows only what fits it:

| Setup | Pages |
|---|---|
| Ryoku (Arch or CachyOS edition) | Windows, scenes, workspaces, monitors, keybinds, mouse, apps, gaming, programs, System, Settings. Under niri: gaming, programs, System, Settings |
| Omarchy | Hyprland tools (windows, scenes, workspaces, monitors, keybinds, ...), System |
| CachyOS Hyprland | Hyprland tools, Noir Glass or Black ICE for Hyprland, System |
| CachyOS KDE | Noir Glass 1.6.6 or Black ICE for KDE + border settings, apps (pacman/AUR), Gaming, Terminal, System |
| Bazzite KDE | Noir Glass 1.6.6 or Black ICE, Bazzite edition + border settings, apps (Flathub, Homebrew, rpm-ostree), Terminal, System |

System (every setup): **Replug USB** cuts every USB device off for a few seconds and connects it again
(fixes USB audio dongles that come up quiet after a shutdown), optionally after every login.
### Ryoku

**Dossier theme** (Omarchy): Look page > Dossier theme, or `hyprsidius --dossier-theme`. Makes Omarchy match MiniNord and MiniAgent; switch it off to get your old theme back.

Detected by `/etc/ryoku-release`. Ryoku manages its own look, so Look, themes, Power, Terminal and the Omarchy bar are hidden,
and imported border or blur settings are not applied. Hyprsidius adds its line to `~/.config/hypr/user.lua`
(updates never touch it), not `hyprland.lua`. The workspace lock (1-5 and gaming) still applies.
Not yet tested on a real Ryoku machine.

Wrong setup detected? System > Your setup > Choose it myself.

## Windows

Everything about an app's window is on the **Windows** page (Hyprland setups).

- **Float all windows**: every app floats on every workspace. An app set to Tile stays tiled.
- **Remember where I leave windows**: a floating app reopens with its last size and position. Needs the background
  service. Apps with more than one window open are left alone, and your own rules always win.
- **Default size for other apps**: size and centring for floating apps with no rules.
- **Per app**: the workspace it opens on, window mode, size, position, pin, opacity, animations and border.

Per-workspace float, layout and gaps stay on the Workspaces page, as do the Omarchy bar symbols (Japanese, Roman, dots or your own for each workspace, with a gamepad for gaming). Whole-workspace layouts are Scenes.

## Install or update

```fish
curl -fsSL https://raw.githubusercontent.com/asidius/hyprsidius/main/get.sh | bash
```

Run the same command to update, or press **Update** when the app says a new version is available.
Your settings in `~/.config/hyprsidius` are always kept, and a copy is saved to
`~/.config/hyprsidius/backups/` before every update.

## Uninstall

```fish
hyprsidius --uninstall        # or the button in Settings (KDE: System)
```

Remove an applied theme in the app first. Settings are kept unless you say otherwise (`--purge`).

## What goes where

| What | Where |
|---|---|
| Program (one file, Rust) | `~/.local/bin/hyprsidius` |
| Its data (themes, icons, helper scripts, uninstaller) | `~/.local/share/hyprsidius/` |
| Launcher | `~/.local/share/applications/dev.ptdev.Hyprsidius.desktop` |
| Icons | `~/.local/share/icons/hicolor/` |
| Settings and backups | `~/.config/hyprsidius/` |
| Generated Hyprland file | `~/.config/hypr/hyprsidius-rules.lua` (loaded by one line in `hyprland.lua`; `user.lua` on Ryoku) |

Since 7.0.0 Hyprsidius is a single Rust program (window, background service and tray icon), about 30 MB of
memory with the window open and 13 MB for the service and tray. It needs no Python or Qt. The install and setup scripts stay shell scripts.

## Building

```fish
cd rust; cargo build --release        # target/release/hyprsidius
```

`HYPRSIDIUS_APP_DIR=app target/release/hyprsidius` runs it from the source tree.

## Releasing a new version

1. Bump the version in `rust/Cargo.toml` and the `VERSION` file.
2. Build the release binary and put it on the `bin` branch (`hyprsidius-x86_64` and its `.sha256`), which
   `install.sh` downloads. The workflow in `.github/workflows/release.yml` does this on push when it can.
3. Commit and push to `main`. Installed copies show the update banner the next time the app opens.

## Look

The same dossier style as MiniNord and MiniAgent: paper on ink, JetBrains Mono and Playfair Display
(both under the SIL Open Font License), a kana subset of Noto Serif CJK, and Mini's line art.
