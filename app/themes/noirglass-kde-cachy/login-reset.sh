#!/usr/bin/env bash
# Put the Plasma Login Manager screen back to KDE's default look (same as the KCM's "Reset").
set -uo pipefail
KV=NoirGlass
PLH="$(getent passwd plasmalogin | cut -d: -f6)"; PLH="${PLH:-/var/lib/plasmalogin}"
if [ -f /etc/plasmalogin.conf.pre-noirglass ]; then
  sudo mv /etc/plasmalogin.conf.pre-noirglass /etc/plasmalogin.conf
else
  sudo kwriteconfig6 --file /etc/plasmalogin.conf --group Greeter --group Wallpaper --group org.kde.image --group General --key Image --delete
fi
sudo rm -rf "$PLH/.config" "$PLH/.cache" "$PLH/wallpapers/"noirglass-* "/usr/share/plasma/desktoptheme/$KV" "/usr/share/color-schemes/$KV.colors"
echo ":: Login screen reset to KDE default (shows at next logout/boot)."
