#!/usr/bin/env bash
# Noir Glass - undo
# Restores the settings you had before you first installed Noir Glass (the oldest backup),
# removes Noir Glass's files and turns its lock screen off.
# Usage:  ./uninstall.sh                 restore the state before the first install
#         ./uninstall.sh <backup-folder> restore a specific backup instead
set -uo pipefail
SLUG=noirglass; NAME="Noir Glass"; KV=NoirGlass
CFG="${XDG_CONFIG_HOME:-$HOME/.config}"; DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
say(){ printf '\033[1;97m::\033[0m %s\n' "$*"; }; warn(){ printf '\033[1;33m!!\033[0m %s\n' "$*"; }

B="${1:-$(ls -d "$CFG/$SLUG-backup-"* 2>/dev/null | sort | head -1)}"
[ -n "$B" ] && [ -d "$B" ] && say "Restoring from $B" || { warn "No backup found - resetting to KDE defaults instead"; B=""; }

say "Stopping Plasma"
kquitapp6 plasmashell >/dev/null 2>&1 || true; sleep 2

# lock screen + shell package back to stock
kwriteconfig6 --file plasmashellrc --group Shell --key ShellPackage --delete
[ -f "$CFG/plasma-org.noirglass.desktop-appletsrc" ] && [ ! -f "$B/plasma-org.kde.plasma.desktop-appletsrc" ] \
  && cp -a "$CFG/plasma-org.noirglass.desktop-appletsrc" "$CFG/plasma-org.kde.plasma.desktop-appletsrc"
rm -rf "$DATA/plasma/shells/org.noirglass.desktop"

if [ -n "$B" ]; then
  # single files
  for f in kdeglobals kwinrc plasmashellrc plasmarc kscreenlockerrc starship.toml \
           plasma-org.kde.plasma.desktop-appletsrc; do
    [ -f "$B/$f" ] && cp -a "$B/$f" "$CFG/$f"
  done
  [ -f "$B/kvantum.kvconfig" ] && cp -a "$B/kvantum.kvconfig" "$CFG/Kvantum/kvantum.kvconfig"
  [ -f "$B/btop.conf" ] && cp -a "$B/btop.conf" "$CFG/btop/btop.conf"
  # folders
  [ -d "$B/kitty" ]     && { rm -rf "$CFG/kitty";         cp -a "$B/kitty" "$CFG/kitty"; }
  [ -d "$B/fastfetch" ] && { rm -rf "$CFG/fastfetch";     cp -a "$B/fastfetch" "$CFG/fastfetch"; }
  [ -d "$B/conf.d" ]    && { rm -rf "$CFG/fish/conf.d";   cp -a "$B/conf.d" "$CFG/fish/conf.d"; }
  # things that did not exist before the install
  [ -f "$B/starship.toml" ] || rm -f "$CFG/starship.toml"
  [ -d "$B/kitty" ]         || rm -rf "$CFG/kitty"
  [ -d "$B/fastfetch" ]     || rm -rf "$CFG/fastfetch"
  [ -f "$B/kvantum.kvconfig" ] || rm -f "$CFG/Kvantum/kvantum.kvconfig"
  [ -d "$B/conf.d" ]        || rm -f "$CFG/fish/conf.d/$SLUG.fish"
  # if the backed-up desktop ran on the custom lock-screen shell, its live panel layout is that file
  if grep -q '^ShellPackage=org.noirglass.desktop' "$B/plasmashellrc" 2>/dev/null && [ -f "$B/plasma-org.noirglass.desktop-appletsrc" ]; then
    cp -a "$B/plasma-org.noirglass.desktop-appletsrc" "$CFG/plasma-org.kde.plasma.desktop-appletsrc"
  fi
  kwriteconfig6 --file plasmashellrc --group Shell --key ShellPackage --delete   # stock shell (custom lock screen removed)
else
  plasma-apply-colorscheme BreezeDark >/dev/null 2>&1 || true
  plasma-apply-desktoptheme breeze-dark >/dev/null 2>&1 || true
  kwriteconfig6 --file kdeglobals --group KDE --key widgetStyle Breeze
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key library org.kde.breeze
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key theme Breeze
  for k in better_blur_dxEnabled kwin4_effect_shapecornersEnabled; do kwriteconfig6 --file kwinrc --group Plugins --key $k false; done
  kwriteconfig6 --file kwinrc --group Plugins --key blurEnabled true
  rm -f "$CFG/fish/conf.d/$SLUG.fish"
fi

say "Removing $NAME files"
rm -rf "$DATA/color-schemes/$KV.colors" "$DATA/aurorae/themes/$KV" "$CFG/Kvantum/$KV" \
       "$DATA/plasma/desktoptheme/$KV" "$CFG/btop/themes/$SLUG.theme" "$HOME/.local/bin/$SLUG-dither" \
       "$CFG/panel-colorizer/presets/Noir Glass" "$DATA/wallpapers/$SLUG-"*
find "$HOME/.cache" -maxdepth 1 \( -name "plasma_theme_*" -o -name "ksvg-elements*" -o -name "plasma-svgelements*" \) -exec rm -rf {} + 2>/dev/null

say "Resetting login screen"; bash "$HERE/login-reset.sh"
rm -f "$HOME/.bashrc.d/noirglass.sh"
echo "   Layered packages stay installed. Remove with: rpm-ostree uninstall kvantum kitty kwin-effects-better-blur-dx kwin-effect-roundcorners"

say "Reloading"
"$(command -v qdbus6 || command -v qdbus-qt6 || echo qdbus6)" org.kde.KWin /KWin reconfigure >/dev/null 2>&1 || true
kstart plasmashell >/dev/null 2>&1 &
sleep 2
say "Done. Log out and back in to finish. Backups were kept in $CFG/$SLUG-backup-*"
