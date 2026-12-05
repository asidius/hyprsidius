# Noir Glass for Hyprland v1.0.0

Black frosted glass for the **CachyOS Hyprland edition**: Hyprland 0.55+ (Lua config), Noctalia v5 shell, Noctalia greeter on greetd.
Same look as Noir Glass Shell on KDE: translucent kitty, Luciole, Kvantum/GTK apps, Noctalia bar/dock/panels, lock screen, login screen.
Firefox is left alone (no theming).

## Install
Run from inside your Hyprland session (it reads your monitors from `hyprctl`):

    unzip noirglass-hyprland-v1.0.0.zip && cd noirglass-hyprland
    ./install.sh                  # theme + Hyprland module + Noctalia config + login screen
    ./install.sh --no-pkgs        # skip pacman / AUR
    ./install.sh --keep-apps      # do not offer to uninstall unused apps
    ./install.sh --config         # only regenerate monitors/workspaces after plugging in a new monitor
    ./install.sh --hdmi-full-range  # limited-colour HDMI monitor: EDID override, reboot after

Undo: `./uninstall.sh` (`--keep-theme`, `--purge-pkgs`). Backups: `~/.config/noirglass-hyprland-backup-*`.

## What it changes
| What | Where |
|---|---|
| Hyprland module (look, keys, rules) | `~/.config/hypr/noirglass/{init,look,binds,rules}.lua` |
| Your monitors and workspaces (generated) | `~/.config/hypr/noirglass/generated.lua` |
| One line that loads the module last | end of `~/.config/hypr/hyprland.lua` (between `Noir Glass` markers) |
| Noctalia config + palette | `~/.config/noctalia/config.toml`, `zz-noirglass.toml`, `palettes/NoirGlass.json` |
| Login screen | `/var/lib/noctalia-greeter/greeter.toml` + wallpaper |
| kitty, fastfetch, starship, btop, fish | `~/.config/...` |
| GTK, Kvantum, portal, Luciole | `~/.config/gtk-3.0,gtk-4.0`, `Kvantum`, `xdg-desktop-portal/hyprland-portals.conf`, `luciole` |

Noctalia changes made in its Settings window (`~/.local/state/noctalia/settings.toml`) are kept and still win.

## Monitors and workspaces
Each monitor gets its native resolution at its highest refresh rate (a 180 Hz panel never falls back to 60 Hz).
Main monitor: workspace `1` + `gaming`. Second monitor: `2` `3` `4` `5` (Firefox 2, Discord 3, Steam 4, Spotify 5).
With one monitor all five are on it. Edit `generated.lua` freely, or re-run `./install.sh --config`.

## Keys (yours; CachyOS's Noctalia keys stay)
| Key | Action |
|---|---|
| `Super+Q` / `Escape` | close / kill |
| `Super+F` / `D` | fullscreen / maximize |
| `Super+J` / `Alt+Space` | toggle split / float |
| `Super+1..5` | move window to workspace and follow |
| `Super+Shift+1..5` | switch workspace |
| `Super+G` / `Shift+G` | go to / move to gaming workspace |
| `Super+wheel` | step through workspaces |
| `Super+Return` `T` `E` `W` `C` | kitty, kitty, Luciole, Firefox, calculator |
| `Super+Shift+S` / `Shift+A` | screenshot region / annotate |
| `Super+Space` `X` `L` `V` `Z` `Tab` | launcher, control center, lock, clipboard, settings, window switcher (CachyOS defaults) |

## Troubleshooting
- A key or rule that your Hyprland version rejects shows a notification naming it; everything else still loads.
- No blur behind the Noctalia bar/dock: run `hyprctl layers`, check the namespaces start with `noctalia-`, and adjust the regex in `look.lua`.
- After a `cachyos-hypr-noctalia` package update replaces `hyprland.lua`, run `./install.sh --no-pkgs --keep-apps --no-login` again.
- Menus show a dark box: set `popups = false` under `decoration.blur` in `look.lua`.
