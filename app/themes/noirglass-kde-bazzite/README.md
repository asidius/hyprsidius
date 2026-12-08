# Noir Glass v1.6.6 (Bazzite edition)


**v1.6.6:** new dotted fastfetch logo (transparent background, no squashing).
Monochrome frosted-glass rice for Bazzite KDE (Plasma 6, Wayland), modelled on the r/unixporn "KDE Plasma mini rice".

## Install (Bazzite KDE)
```bash
unzip noirglass-bazzite-v1.6.6.zip && cd noirglass
./install.sh              # 1st run: layers Kvantum, kitty, Better Blur DX, Rounded Corners (rpm-ostree) + theme
systemctl reboot
./install.sh --no-pkgs    # 2nd run: switches the KWin effects and Kvantum on
```
Other flags: `--no-panels`, `--stock-lock`, `--no-login`.

Bazzite differences from the CachyOS version:
- System packages via `rpm-ostree` (one reboot): `kvantum kitty kwin-effects-better-blur-dx kwin-effect-roundcorners` (effects from COPR repos infinality/kwin-effects-better-blur-dx and matinlotfali/KDE-Rounded-Corners). If the effects don't match Bazzite's KWin, the installer layers only Kvantum + kitty and uses KDE's stock blur.
- starship, btop, imagemagick via Homebrew. Fonts and WhiteSur cursor download into your home.
- Shell: bash gets `~/.bashrc.d/noirglass.sh` (starship + fastfetch in kitty); fish config is installed too. kitty uses fish if installed, else bash.
- Login screen: theme goes into the login user's home (`/var/lib/plasmalogin` or `/var/lib/sddm`), since `/usr` is read-only.
- Remove layered packages: `rpm-ostree uninstall kvantum kitty kwin-effects-better-blur-dx kwin-effect-roundcorners`

## What it sets up
| Part | Result |
|---|---|
| Colour scheme | `NoirGlass` (near-black glass, silver text, no colour accents) |
| App style | Kvantum `NoirGlass` (WhiteSur-dark recoloured), translucent windows, blurred menus, see-through Dolphin view |
| Window decoration | Aurorae `NoirGlass`: near-black frosted titlebar (no bottom/side frame), grey dot buttons (glyph on hover), app icon left |
| Blur | Better Blur DX: strength 9, saturation 0, brightness 55, refraction 6, force-blur list for kitty/Dolphin/Konsole/Settings/Kate/Zen etc. |
| Corners/outline | KDE Rounded Corners: 12px squircle, 2px silver outline on active window, faint 1px on inactive |
| Plasma style | `NoirGlass`: black frosted panels, popups, tooltips; rounded 14px dock with hairline outline; open apps get a short grey dash, the focused app a long bright pill (no box), minimised a dim dash; soft glow on hover |
| Unfocused windows | dimmed grey text, faint outline, smaller shadow (no extra transparency) |
| Lock screen | frosted black wallpaper, Noir Glass style, clock always shown. Optional `./lockscreen-enable.sh`: smooth GPU blur, monochrome, grain-dithered (no banding/stutter) |
| Panels | 30px top bar (launcher, centred `Jun 3 Wed 11:58 PM` clock, media + tray), floating centred dock |
| Terminal | kitty 70% opacity on #050506, mono palette, cursor trail, fastfetch with dithered logo on launch |
| Shell | fish colours + starship glass-pill prompt (Arch badge, user@host, dir, git; duration, status, clock on the right) |
| Extras | btop theme, Zen userChrome.css, Panel Colorizer preset "Noir Glass", generated wallpaper |

## Files go to
| Source | Destination |
|---|---|
| `kde/color-schemes/NoirGlass.colors` | `~/.local/share/color-schemes/` |
| `kde/Kvantum/NoirGlass/` | `~/.config/Kvantum/NoirGlass/` |
| `kde/aurorae/NoirGlass/` | `~/.local/share/aurorae/themes/NoirGlass/` |
| `kde/plasma/NoirGlass/` | `~/.local/share/plasma/desktoptheme/NoirGlass/` |
| `kde/panel-layout.js` | run through plasmashell D-Bus (not copied) |
| `kitty/kitty.conf`, `kitty/noirglass.conf` | `~/.config/kitty/` |
| `fastfetch/config.jsonc`, `fastfetch/logo.png` | `~/.config/fastfetch/` |
| `fish/conf.d/noirglass.fish` | `~/.config/fish/conf.d/` |
| `starship/starship.toml` | `~/.config/starship.toml` |
| `btop/themes/noirglass.theme` | `~/.config/btop/themes/` |
| `panel-colorizer/Noir Glass/` | `~/.config/panel-colorizer/presets/` |
| `wallpaper/noirglass-ridge.png`, `wallpaper/noirglass-lock.png` | `~/.local/share/wallpapers/` |
| `bin/noirglass-dither` | `~/.local/bin/` |
| `zen/userChrome.css` | `<zen profile>/chrome/userChrome.css` (manual) |

Backups of everything replaced: `~/.config/noirglass-backup-<timestamp>/`

## Smooth lock screen (on by default)
The installer runs `./lockscreen-enable.sh`, which installs `kde/shell/org.noirglass.desktop/` to `~/.local/share/plasma/shells/org.noirglass.desktop/`
and switches Plasma to it. Only the lock screen is custom; everything else falls back to the normal desktop.
Your panels are copied to `~/.config/plasma-org.noirglass.desktop-appletsrc`.
Preview without locking: `/usr/lib/kscreenlocker_greet --testing`. Undo: `./lockscreen-disable.sh`.

## Boot login screen (Plasma Login Manager)
The installer runs `./login-apply.sh` (asks for sudo): copies the Plasma style + colour scheme to
`/usr/share/plasma/desktoptheme/` and `/usr/share/color-schemes/`, your colours/fonts/cursor to the
`plasmalogin` user (`/var/lib/plasmalogin/.config/`), the lock wallpaper to `/var/lib/plasmalogin/wallpapers/`,
and sets it in `/etc/plasmalogin.conf` (original kept as `/etc/plasmalogin.conf.pre-noirglass`).
Shows from the next logout/boot. Undo: `./login-reset.sh` (also run by `./uninstall.sh`).
The login screen's layout is KDE's own; only its look is themed.

## Manual bits
- Icons: System Settings > Icons > Get New > **Yet Another Monochrome Icon Set**
- Terminal portrait like the reference: `noirglass-dither ~/Pictures/bust.png`
- Zen: enable `toolkit.legacyUserProfileCustomizations.stylesheets`, install Transparent Zen mod
- Tweak blur live: System Settings > Desktop Effects > Better Blur DX (configure)
- Fastfetch on every new kitty window off: `set -U NOIRGLASS_FASTFETCH 0`

## Undo
`./uninstall.sh` restores the settings you had before the first install (oldest backup in `~/.config/noirglass-backup-*`),
removes the theme's files and turns the custom lock screen off. Restore a specific backup: `./uninstall.sh ~/.config/noirglass-backup-<timestamp>`.
Log out and back in afterwards.

Kvantum + Aurorae assets derived from WhiteSur-kde (GPL-3.0, Vince Liuice).
