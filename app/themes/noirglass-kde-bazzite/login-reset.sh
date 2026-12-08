#!/usr/bin/env bash
# Put the login screen (Plasma Login Manager or SDDM) back to its default look.
set -uo pipefail
for GU in plasmalogin sddm; do
  getent passwd "$GU" >/dev/null || continue
  H="$(getent passwd "$GU" | cut -d: -f6)"; [ -n "$H" ] || continue
  sudo rm -rf "$H/.config/kdeglobals" "$H/.config/plasmarc" "$H/.cache" "$H/wallpapers/"noirglass-* \
    "$H/.local/share/plasma/desktoptheme/NoirGlass" "$H/.local/share/color-schemes/NoirGlass.colors"
done
if [ -f /etc/plasmalogin.conf.pre-noirglass ]; then
  sudo mv /etc/plasmalogin.conf.pre-noirglass /etc/plasmalogin.conf
elif [ -f /etc/plasmalogin.conf ]; then
  sudo kwriteconfig6 --file /etc/plasmalogin.conf --group Greeter --group Wallpaper --group org.kde.image --group General --key Image --delete
fi
echo ":: Login screen reset (shows at next logout/boot)."
