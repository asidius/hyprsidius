#!/usr/bin/env bash
# Double-click and choose "Execute" (also installed at /usr/local/lib/mvpn/uninstall.sh)
set -uo pipefail
SELF=$(readlink -f "$0")
ask() { if command -v kdialog >/dev/null; then kdialog --title mvpn --yesno "$1"; else zenity --question --title mvpn --text "$1"; fi; }
say() { if command -v kdialog >/dev/null; then kdialog --title mvpn --msgbox "$1"; else zenity --info --title mvpn --text "$1"; fi; }

if [[ ${1:-} != --root ]]; then
  ask "Uninstall mvpn? This disconnects the VPN, turns off lockdown, and removes this computer from your Mullvad account." || exit 0
  pkill -f /usr/local/lib/mvpn/mvpn-gui.py
  cp "$SELF" /tmp/mvpn-uninstall.sh && chmod +x /tmp/mvpn-uninstall.sh
  if pkexec /tmp/mvpn-uninstall.sh --root; then say "mvpn has been removed."; else say "Uninstall failed or was cancelled."; fi
  rm -f /tmp/mvpn-uninstall.sh "$HOME/.config/autostart/mvpn-gui.desktop"
  exit
fi

set -x
if [[ -x /usr/local/bin/mvpn ]]; then
  /usr/local/bin/mvpn lockdown off || true
  /usr/local/bin/mvpn disconnect || true
  [[ -f /etc/mvpn/device ]] && timeout 30 /usr/local/bin/mvpn logout || true
fi
systemctl disable --now mvpnd.socket mvpnd.service mvpn-splitd.service mvpn-watchdog.timer mvpn-lockdown.service mvpn.service 2>/dev/null || true
nft delete table inet mvpn 2>/dev/null || true
rm -f /usr/local/bin/mvpn /usr/local/bin/mvpn-gui /etc/sudoers.d/mvpn \
      /etc/systemd/system/mvpn*.service /etc/systemd/system/mvpn*.timer /etc/systemd/system/mvpnd.socket \
      /usr/share/applications/mvpn.desktop /etc/xdg/autostart/mvpn-gui.desktop \
      /usr/share/icons/hicolor/scalable/apps/mvpn.svg
rm -rf /usr/local/lib/mvpn /etc/mvpn /run/mvpn
rmdir /sys/fs/cgroup/mvpn-exclude /sys/fs/cgroup/mvpn-include /sys/fs/cgroup/mvpn-api 2>/dev/null || true
systemctl daemon-reload
