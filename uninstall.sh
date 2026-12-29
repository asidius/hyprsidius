#!/usr/bin/env bash
# Removes Hyprsidius from this PC.   hyprsidius --uninstall
#   --yes     don't ask
#   --purge   also delete settings and backups (~/.config/hyprsidius)
set -u
YES=; PURGE=
for a in "$@"; do case "$a" in --yes) YES=1;; --purge) PURGE=1;; *) echo "Unknown option: $a"; exit 2;; esac; done
ask(){ [ -n "$YES" ] && return 0; local r; read -r -p "$1 [y/N] " r; [[ "$r" == [yY]* ]]; }

C="${XDG_CONFIG_HOME:-$HOME/.config}"
SHARE="$HOME/.local/share"

if compgen -G "$HOME/.config/noirglass*backup-*" >/dev/null || compgen -G "$HOME/.config/blackice*backup-*" >/dev/null; then
  echo "A Noir Glass or Black ICE backup exists. If the theme is still applied, remove it in Hyprsidius first:"
  echo "its uninstaller is deleted with the app."
fi
ask "Uninstall Hyprsidius?" || { echo "Nothing changed."; exit 0; }
if [ -z "$PURGE" ] && [ -z "$YES" ] && ask "Also delete your settings and backups?"; then PURGE=1; fi

# KDE wallpaper watcher
if command -v systemctl >/dev/null; then systemctl --user disable --now hyprsidius-kde-borders.path >/dev/null 2>&1; fi
rm -f "$C"/systemd/user/hyprsidius-kde-borders.{path,service}
command -v systemctl >/dev/null && systemctl --user daemon-reload >/dev/null 2>&1

pkill -f '(^|/)hyprsidius( --daemon| --tray| --page .*)?$' 2>/dev/null

# Waybar's workspaces and Noctalia's services, as they were
[ -x "$HOME/.local/bin/hyprsidius" ] && "$HOME/.local/bin/hyprsidius" --restore

# Omarchy bar: its own workspaces widget back
if [ -d "$C/omarchy/plugins/hyprsidius.workspaces" ]; then
  if command -v omarchy >/dev/null; then
    omarchy plugin enable omarchy.workspaces >/dev/null 2>&1
    omarchy plugin disable hyprsidius.workspaces >/dev/null 2>&1
  fi
  rm -rf "$C/omarchy/plugins/hyprsidius.workspaces"
fi
# Omarchy's shell on CachyOS lives in Hyprsidius's folder: stop it and give Noctalia its start lines back
pkill -f "quickshell.*$SHARE/hyprsidius/omarchy-shell/shell" 2>/dev/null
pkill -f "$SHARE/hyprsidius/omarchy-shell/bin/omarchy-launch-shell" 2>/dev/null
if [ -d "$C/hypr" ]; then
  grep -rlF '[hyprsidius-off] ' "$C/hypr" --include='*.lua' --include='*.conf' 2>/dev/null | while read -r f; do
    sed -i -E 's/^([[:space:]]*)(--|#) \[hyprsidius-off\] /\1/' "$f"
  done
fi

# Hyprland: startup and include lines (the old file is kept as .hyprsidius-bak)
for f in "$C/hypr/hyprland.lua" "$C/hypr/hyprland.conf" "$C/hypr/user.lua"; do
  [ -f "$f" ] && grep -q 'hyprsidius' "$f" && sed -i.hyprsidius-bak \
    -e '/^[[:space:]]*\(--\|#\) hyprsidius\( rules\)\?[[:space:]]*$/d' \
    -e '/require("hyprsidius-rules")/d' \
    -e '/hyprsidius.*--daemon/d' "$f"
done
rm -f "$C/hypr/hyprsidius-rules.lua"

# KDE shortcut for Replug USB
command -v kwriteconfig6 >/dev/null && kwriteconfig6 --file kglobalshortcutsrc --group services --group hyprsidius-usb-replug.desktop --key _launch --delete

rm -f "$C"/autostart/hyprsidius-{tray,resume,usb-replug}.desktop
rm -f "$SHARE"/applications/{dev.ptdev.Hyprsidius,dev.ptdev.HyprsidiusQt,hyprsidius,hyprsidius-usb-replug}.desktop
[ -d "$SHARE/icons/hicolor" ] && find "$SHARE/icons/hicolor" \( -name 'hyprsidius*' -o -name 'dev.ptdev.Hyprsidius*' \) -delete
rm -rf "$HOME/.cache/hyprsidius"

# Replug USB root helper
if [ -e /usr/local/lib/hyprsidius ] || [ -e /etc/polkit-1/rules.d/49-hyprsidius-usb-replug.rules ]; then
  echo ":: Removing the USB replug helper (needs your password)"
  sudo rm -rf /usr/local/lib/hyprsidius /etc/polkit-1/rules.d/49-hyprsidius-usb-replug.rules || echo "!! The helper is still there"
fi

# mvpn, installed by earlier versions
if [ -f /usr/local/lib/mvpn/uninstall.sh ] && [ -z "$YES" ] && ask "mvpn is installed. Remove it too? (disconnects the VPN and logs this PC out)"; then
  sudo bash /usr/local/lib/mvpn/uninstall.sh --root && rm -f "$C/autostart/mvpn-gui.desktop" || echo "!! mvpn is still there"
fi

[ -n "$PURGE" ] && rm -rf "$C/hyprsidius"
rm -rf "$HOME/.local/bin/hyprsidius" "$SHARE/hyprsidius"
command -v hyprctl >/dev/null && hyprctl reload >/dev/null 2>&1
echo "Hyprsidius is uninstalled.${PURGE:+ Settings deleted.}"
[ -n "$PURGE" ] || echo "Settings are kept in $C/hyprsidius."
