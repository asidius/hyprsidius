#!/usr/bin/env bash
# Noir Glass custom lock screen: smooth monochrome blur, no banding, no stutter.
# Installs a small Plasma shell package (org.noirglass.desktop) that only replaces the
# lock screen; everything else falls back to the normal Plasma desktop.
# Undo any time: ./lockscreen-disable.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CFG="${XDG_CONFIG_HOME:-$HOME/.config}"; DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
NEW=org.noirglass.desktop; OLD=org.kde.plasma.desktop
DEST="$DATA/plasma/shells/$NEW"

echo ":: Installing lock screen package -> $DEST"
mkdir -p "$DATA/plasma/shells"; rm -rf "$DEST"; cp -r "$HERE/kde/shell/$NEW" "$DEST"

echo ":: Stopping Plasma (panels vanish for a few seconds)"
kquitapp6 plasmashell >/dev/null 2>&1 || true; sleep 2
# carry your panels/widgets over to the new shell name (plasma-<shell>-appletsrc)
if [ -f "$CFG/plasma-$OLD-appletsrc" ]; then
  [ -f "$CFG/plasma-$NEW-appletsrc" ] && cp -a "$CFG/plasma-$NEW-appletsrc" "$CFG/plasma-$NEW-appletsrc.bak"
  cp -a "$CFG/plasma-$OLD-appletsrc" "$CFG/plasma-$NEW-appletsrc"
fi
kwriteconfig6 --file plasmashellrc --group Shell --key ShellPackage "$NEW"
rm -rf "$HOME/.cache/plasmashell/qmlcache" 2>/dev/null || true
kstart plasmashell >/dev/null 2>&1 &
sleep 3
echo ":: Done. Preview safely (does NOT lock):  /usr/libexec/kscreenlocker_greet --testing"
echo "   Press Esc or type your password to close the preview."
