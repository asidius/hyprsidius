#!/usr/bin/env bash
# Noir Glass login screen (Plasma Login Manager, the screen you see at boot).
# The login screen runs as the system user "plasmalogin", so it cannot see files in your home folder.
# This copies the Noir Glass Plasma style, colours, fonts, cursor and a wallpaper to where that user can read them,
# exactly like System Settings > Login Screen > "Apply Plasma Settings" does, plus sets the wallpaper.
# Needs sudo. Shows from the next logout/boot (the current session is not touched).
# Undo: ./login-reset.sh
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CFG="${XDG_CONFIG_HOME:-$HOME/.config}"
KV=NoirGlass; WALL="$HERE/wallpaper/noirglass-lock.png"
say(){ printf '\033[1;97m::\033[0m %s\n' "$*"; }; warn(){ printf '\033[1;33m!!\033[0m %s\n' "$*"; }

if ! systemctl is-enabled plasmalogin.service >/dev/null 2>&1; then
  warn "Plasma Login Manager is not your login screen - nothing to do."; exit 0
fi
PLH="$(getent passwd plasmalogin | cut -d: -f6)"; PLH="${PLH:-/var/lib/plasmalogin}"
say "Login screen user home: $PLH (sudo needed)"

# 1. theme files system-wide so the greeter can load them
sudo install -d /usr/share/plasma/desktoptheme /usr/share/color-schemes
sudo rm -rf "/usr/share/plasma/desktoptheme/$KV"
sudo cp -r "$HERE/kde/plasma/$KV" /usr/share/plasma/desktoptheme/
sudo install -m644 "$HERE/kde/color-schemes/$KV.colors" /usr/share/color-schemes/

# 2. greeter config = your colours/fonts/cursor, Plasma style Noir Glass, plain Breeze widgets
#    (Kvantum's theme lives in your home, the greeter cannot reach it)
TMP="$(mktemp -d)"
cp "$CFG/kdeglobals" "$TMP/kdeglobals" 2>/dev/null || : > "$TMP/kdeglobals"
kwriteconfig6 --file "$TMP/kdeglobals" --group KDE --key widgetStyle Breeze
printf '[Theme]\nname=%s\n' "$KV" > "$TMP/plasmarc"
[ -f "$CFG/kcminputrc" ] && cp "$CFG/kcminputrc" "$TMP/kcminputrc"
[ -f "$CFG/fontconfig/fonts.conf" ] && { mkdir -p "$TMP/fontconfig"; cp "$CFG/fontconfig/fonts.conf" "$TMP/fontconfig/"; }
for f in kxkbrc plasma-localerc kwinoutputconfig.json; do [ -f "$CFG/$f" ] && cp "$CFG/$f" "$TMP/$f"; done

sudo rm -rf "$PLH/.cache"
sudo install -d -o plasmalogin -g plasmalogin -m755 "$PLH/.config" "$PLH/.config/fontconfig" "$PLH/wallpapers"
for f in kdeglobals plasmarc kcminputrc kxkbrc plasma-localerc kwinoutputconfig.json fontconfig/fonts.conf; do
  [ -f "$TMP/$f" ] && sudo install -o plasmalogin -g plasmalogin -m644 "$TMP/$f" "$PLH/.config/$f"
done
rm -rf "$TMP"

# 3. wallpaper (pre-darkened lock image; the greeter blurs it when you start typing)
sudo install -o plasmalogin -g plasmalogin -m644 "$WALL" "$PLH/wallpapers/$(basename "$WALL")"
[ -f /etc/plasmalogin.conf ] && sudo cp -n /etc/plasmalogin.conf /etc/plasmalogin.conf.pre-noirglass
sudo touch /etc/plasmalogin.conf
sudo kwriteconfig6 --file /etc/plasmalogin.conf --group Greeter --key WallpaperPluginId org.kde.image
sudo kwriteconfig6 --file /etc/plasmalogin.conf --group Greeter --key ShowClock true
sudo kwriteconfig6 --file /etc/plasmalogin.conf --group Greeter --group Wallpaper --group org.kde.image --group General \
  --key Image "file://$PLH/wallpapers/$(basename "$WALL")"
sudo kwriteconfig6 --file /etc/plasmalogin.conf --group Greeter --group Wallpaper --group org.kde.image --group General --key FillMode 2

say "Login screen set to Noir Glass. You will see it at the next logout or boot."
