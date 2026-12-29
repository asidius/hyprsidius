#!/usr/bin/env bash
# Noir Glass for Hyprland - undo. Removes the Noir Glass line from ~/.config/hypr/hyprland.lua, the module, the Noctalia
# overrides and the login screen look, and restores your files from the oldest Noir Glass backup.
#   ./uninstall.sh                restore everything
#   ./uninstall.sh --keep-theme   only remove the Hyprland module + login look, keep kitty/GTK/Kvantum/Noctalia files
#   ./uninstall.sh --purge-pkgs   also remove luciole-git and the WhiteSur cursor theme
# Packages that came with the CachyOS Hyprland edition (noctalia, noctalia-greeter, greetd, hyprland) are never touched.
set -uo pipefail
CFG="${XDG_CONFIG_HOME:-$HOME/.config}"; DATA="${XDG_DATA_HOME:-$HOME/.local/share}"; STATE="${XDG_STATE_HOME:-$HOME/.local/state}"
KEEP=0; PURGE=0
for a in "$@"; do case "$a" in --keep-theme) KEEP=1;; --purge-pkgs) PURGE=1;; esac; done
say(){ printf '\033[1;97m::\033[0m %s\n' "$*"; }; warn(){ printf '\033[1;33m!!\033[0m %s\n' "$*"; }
sudo -v || exit 1

say "Hyprland: removing the Noir Glass module"
if [ -f "$CFG/hypr/hyprland.lua" ]; then
  python3 - "$CFG/hypr/hyprland.lua" <<'PY'
import re, sys
p = sys.argv[1]; s = open(p).read()
s = re.sub(r"\n*-- >>> Noir Glass \(install\.sh\) >>>.*?-- <<< Noir Glass <<<\n?", "\n", s, flags=re.S)
open(p, "w").write(s.rstrip("\n") + "\n")
PY
fi
rm -rf "$CFG/hypr/noirglass" "$CFG/xdg-desktop-portal/hyprland-portals.conf"
rm -f "$CFG/noctalia/zz-noirglass.toml"
grep -l 'X-NoirGlass-Hidden' "$DATA/applications/"*.desktop 2>/dev/null | xargs -r rm -f

say "Login screen: back to the previous look"
if [ -f /var/lib/noctalia-greeter/greeter.toml.pre-noirglass ]; then
  sudo mv /var/lib/noctalia-greeter/greeter.toml.pre-noirglass /var/lib/noctalia-greeter/greeter.toml
else
  sudo rm -f /var/lib/noctalia-greeter/greeter.toml
fi
sudo rm -f /var/lib/noctalia-greeter/noirglass-wallpaper.png

if [ "$KEEP" = 0 ]; then
  B="$(ls -d "$CFG/noirglass-hyprland-backup-"* 2>/dev/null | sort | head -1)"
  if [ -n "$B" ]; then
    say "Restoring files from $B"
    # not hyprland.lua: only our line was added to it (removed above), and you may have edited it since
    ( cd "$B" && find . \( -type f -o -type l \) ! -name .noirglass-hyprland ! -path ./.config/hypr/hyprland.lua ) | while read -r rel; do
      rel="${rel#./}"; mkdir -p "$HOME/$(dirname "$rel")"; cp -a "$B/$rel" "$HOME/$rel"
    done
    [ -e "$B/.config/gtk-3.0/gtk.css" ] || rm -f "$CFG/gtk-3.0/gtk.css"
    [ -e "$B/.config/gtk-4.0/gtk.css" ] || rm -f "$CFG/gtk-4.0/gtk.css"
    [ -e "$B/.config/Kvantum/kvantum.kvconfig" ] || rm -f "$CFG/Kvantum/kvantum.kvconfig"
    [ -e "$B/.config/xdg-terminals.list" ] || rm -f "$CFG/xdg-terminals.list"
    [ -e "$B/.config/noctalia" ] || rm -f "$CFG/noctalia/config.toml"
  else
    warn "No backup found - theme files left as they are"
  fi
  rm -rf "$CFG/Kvantum/NoirGlass" "$CFG/noctalia/palettes/NoirGlass.json" "$HOME/.local/bin/noirglass-dither"
fi

if [ "$PURGE" = 1 ]; then
  say "Removing packages the installer added"
  sudo pacman -Rns --noconfirm luciole-git whitesur-cursor-theme-git 2>/dev/null || true
fi
command -v hyprctl >/dev/null && hyprctl reload >/dev/null 2>&1
say "Done. Log out and back in. Backups stay in $CFG/noirglass-hyprland-backup-*"
