#!/usr/bin/env bash
# Noir Glass login screen for Bazzite (Plasma Login Manager, or SDDM on older images).
# /usr is read-only on Bazzite, so the theme goes into the login screen user's own home
# (~/.local/share of that user), which KDE reads before /usr/share. Needs sudo.
# Shows from the next logout/boot. Undo: ./login-reset.sh
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CFG="${XDG_CONFIG_HOME:-$HOME/.config}"
KV=NoirGlass; WALL="$HERE/wallpaper/noirglass-lock.png"
say(){ printf '\033[1;97m::\033[0m %s\n' "$*"; }; warn(){ printf '\033[1;33m!!\033[0m %s\n' "$*"; }

if systemctl is-enabled plasmalogin.service >/dev/null 2>&1; then DM=plasmalogin
elif systemctl is-enabled sddm.service >/dev/null 2>&1; then DM=sddm
else warn "Login screen is neither Plasma Login Manager nor SDDM - nothing to do."; exit 0; fi
GU="$DM"; PLH="$(getent passwd "$GU" | cut -d: -f6)"; PLH="${PLH:-/var/lib/$GU}"
say "Login screen: $DM, user home $PLH (sudo needed)"

# 1. theme files in the greeter user's own data folder (/usr is read-only here)
sudo install -d -o "$GU" -g "$GU" -m755 "$PLH/.local" "$PLH/.local/share" "$PLH/.local/share/plasma" \
  "$PLH/.local/share/plasma/desktoptheme" "$PLH/.local/share/color-schemes"
sudo rm -rf "$PLH/.local/share/plasma/desktoptheme/$KV"
sudo cp -r "$HERE/kde/plasma/$KV" "$PLH/.local/share/plasma/desktoptheme/"
sudo install -m644 "$HERE/kde/color-schemes/$KV.colors" "$PLH/.local/share/color-schemes/"
sudo chown -R "$GU:$GU" "$PLH/.local"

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
sudo install -d -o "$GU" -g "$GU" -m755 "$PLH/.config" "$PLH/.config/fontconfig" "$PLH/wallpapers"
for f in kdeglobals plasmarc kcminputrc kxkbrc plasma-localerc kwinoutputconfig.json fontconfig/fonts.conf; do
  [ -f "$TMP/$f" ] && sudo install -o "$GU" -g "$GU" -m644 "$TMP/$f" "$PLH/.config/$f"
done
rm -rf "$TMP"

# 3. wallpaper (Plasma Login Manager only; SDDM takes its background from its theme, which lives in read-only /usr)
if [ "$DM" = sddm ]; then
  say "SDDM: Noir Glass colours, Plasma style and fonts applied. Background stays the theme's own (read-only on Bazzite)."
  exit 0
fi
sudo install -o "$GU" -g "$GU" -m644 "$WALL" "$PLH/wallpapers/$(basename "$WALL")"
[ -f /etc/plasmalogin.conf ] && sudo cp -n /etc/plasmalogin.conf /etc/plasmalogin.conf.pre-noirglass
sudo touch /etc/plasmalogin.conf
sudo kwriteconfig6 --file /etc/plasmalogin.conf --group Greeter --key WallpaperPluginId org.kde.image
sudo kwriteconfig6 --file /etc/plasmalogin.conf --group Greeter --key ShowClock true
sudo kwriteconfig6 --file /etc/plasmalogin.conf --group Greeter --group Wallpaper --group org.kde.image --group General \
  --key Image "file://$PLH/wallpapers/$(basename "$WALL")"
sudo kwriteconfig6 --file /etc/plasmalogin.conf --group Greeter --group Wallpaper --group org.kde.image --group General --key FillMode 2

say "Login screen set to Noir Glass. You will see it at the next logout or boot."
