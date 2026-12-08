#!/usr/bin/env bash
# Double-click this file in Dolphin and choose "Execute". You'll get a password prompt; no terminal needed.
set -uo pipefail
HERE=$(dirname "$(readlink -f "$0")")
LOG=/var/log/mvpn-install.log

say() {  # title text [error]
  if command -v kdialog >/dev/null; then
    if [[ ${3:-} ]]; then kdialog --title "$1" --error "$2"; else kdialog --title "$1" --msgbox "$2"; fi
  elif command -v zenity >/dev/null; then if [[ ${3:-} ]]; then zenity --error --title "$1" --text "$2"; else zenity --info --title "$1" --text "$2"; fi
  else echo "$1: $2"; fi
}

if [[ ${1:-} != --root ]]; then
  [[ $EUID -eq 0 ]] && { say mvpn "Run the installer as your normal user, not root." x; exit 1; }
  id -nG | grep -qw wheel || { say mvpn "Your user must be in the 'wheel' (administrator) group." x; exit 1; }
  pkexec "$HERE/install.sh" --root; rc=$?
  [[ $rc -eq 0 ]] && pkill -f /usr/local/lib/mvpn/mvpn-gui.py && sleep 1
  case $rc in
    0)   say "mvpn installed" "mvpn is installed / updated. It's in your app menu under Internet, and it's opening now."
         setsid -f /usr/local/bin/mvpn-gui >/dev/null 2>&1 ;;
    3)   say mvpn "The official Mullvad app is installed and running. Uninstall it first (both can't control the network at once)." x ;;
    126|127) say mvpn "Installation cancelled." ;;
    *)   say mvpn "Installation failed. Details: $LOG" x ;;
  esac
  exit $rc
fi

# ---------- root part (via pkexec) ----------
exec >"$LOG" 2>&1
set -ex
cd "$HERE"
if systemctl is-active -q mullvad-daemon; then exit 3; fi
pacman -S --needed --noconfirm wireguard-tools nftables conntrack-tools jq curl python pyside6 qt6-declarative qt6-svg iputils

install -Dm755 mvpn                         /usr/local/bin/mvpn
install -Dm755 desktop/mvpn-gui             /usr/local/bin/mvpn-gui
install -Dm755 mvpn-gui.py                  /usr/local/lib/mvpn/mvpn-gui.py
install -Dm755 mvpnd.py                     /usr/local/lib/mvpn/mvpnd.py
install -Dm644 qml/Main.qml                 /usr/local/lib/mvpn/qml/Main.qml
install -Dm755 mvpn-splitd.py               /usr/local/lib/mvpn/mvpn-splitd.py
install -Dm755 uninstall.sh                 /usr/local/lib/mvpn/uninstall.sh
# older versions started mvpnd / splitd / watchdog at boot: remove those links first
systemctl disable mvpnd.service mvpn-splitd.service mvpn-watchdog.timer 2>/dev/null || true
for u in systemd/*.service systemd/*.timer systemd/*.socket; do install -Dm644 "$u" "/etc/systemd/system/$(basename "$u")"; done
install -Dm644 desktop/mvpn.desktop         /usr/share/applications/mvpn.desktop
install -Dm644 desktop/mvpn-gui-autostart.desktop /etc/xdg/autostart/mvpn-gui.desktop
install -Dm644 desktop/mvpn.svg             /usr/share/icons/hicolor/scalable/apps/mvpn.svg

echo '%wheel ALL=(root) NOPASSWD: /usr/local/bin/mvpn _join *' > /etc/sudoers.d/mvpn
chmod 440 /etc/sudoers.d/mvpn
visudo -cf /etc/sudoers.d/mvpn

systemctl daemon-reload
# mvpn now runs only while the app is open: the socket starts it on demand
systemctl stop mvpnd.service mvpn-splitd.service mvpn-watchdog.timer 2>/dev/null || true
rm -f /run/mvpn/mvpn.sock
systemctl enable --now mvpnd.socket
systemctl start mvpnd.service             # running now; the app is reopened below
systemctl enable mvpn-lockdown.service
gtk-update-icon-cache -q -t /usr/share/icons/hicolor || true
update-desktop-database -q /usr/share/applications || true
echo DONE
