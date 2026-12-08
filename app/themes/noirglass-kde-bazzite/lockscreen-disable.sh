#!/usr/bin/env bash
# Restore KDE's stock lock screen and shell. Keeps any panel changes you made meanwhile.
set -euo pipefail
CFG="${XDG_CONFIG_HOME:-$HOME/.config}"; DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
NEW=org.noirglass.desktop; OLD=org.kde.plasma.desktop
kquitapp6 plasmashell >/dev/null 2>&1 || true; sleep 2
[ -f "$CFG/plasma-$NEW-appletsrc" ] && cp -a "$CFG/plasma-$NEW-appletsrc" "$CFG/plasma-$OLD-appletsrc"
kwriteconfig6 --file plasmashellrc --group Shell --key ShellPackage --delete
rm -rf "$DATA/plasma/shells/$NEW" "$HOME/.cache/plasmashell/qmlcache" 2>/dev/null || true
kstart plasmashell >/dev/null 2>&1 &
echo ":: Stock lock screen restored."
