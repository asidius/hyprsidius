#!/usr/bin/env bash
# Noir Glass for Hyprland v1.0.0 - black frosted glass for the CachyOS Hyprland edition
# (Hyprland 0.55+ Lua config, Noctalia v5 shell, Noctalia greeter on greetd).
#
#   ./install.sh                  theme + Hyprland module + Noctalia config + login screen
#   ./install.sh --no-pkgs        skip pacman / AUR
#   ./install.sh --no-login       leave the login screen alone
#   ./install.sh --keep-apps      do not offer to uninstall unused apps (apps/remove-apps.conf)
#   ./install.sh --config         only regenerate monitors/workspaces (hypr/noirglass/generated.lua), e.g. after a new monitor
#   ./install.sh --hdmi-full-range  also fix limited-range RGB on an HDMI monitor (EDID override, needs a reboot)
#
# Run it from inside your Hyprland session (it reads your monitors from hyprctl). Nothing restarts the session:
# Hyprland reloads its config by itself, Noctalia reloads its config by itself. Undo: ./uninstall.sh
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CFG="${XDG_CONFIG_HOME:-$HOME/.config}"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}"
TS="$(date +%Y%m%d-%H%M%S)"
BACKUP="$CFG/noirglass-hyprland-backup-$TS"
UI_FONT="${UI_FONT:-JetBrainsMono Nerd Font}"
WALL="$DATA/wallpapers/noirglass-ridge.png"
HYPR="$CFG/hypr"; NGDIR="$HYPR/noirglass"
MARK_BEGIN="-- >>> Noir Glass (install.sh) >>>"; MARK_END="-- <<< Noir Glass <<<"
DO_PKGS=1; DO_LOGIN=1; KEEP_APPS=0; CONFIG_ONLY=0; HDMI=0
for a in "$@"; do case "$a" in
  --no-pkgs) DO_PKGS=0;; --no-login) DO_LOGIN=0;; --keep-apps) KEEP_APPS=1;; --config) CONFIG_ONLY=1;; --hdmi-full-range) HDMI=1;;
  -h|--help) sed -n '2,13p' "$0"; exit 0;;
esac; done

say(){ printf '\033[1;97m::\033[0m %s\n' "$*"; }
warn(){ printf '\033[1;33m!!\033[0m %s\n' "$*"; }
trap 'warn "step failed (line $LINENO): $BASH_COMMAND - continuing"' ERR
backup(){ local p; for p in "$@"; do [ -e "$p" ] || continue; mkdir -p "$BACKUP/$(dirname "${p#$HOME/}")"; cp -a "$p" "$BACKUP/${p#$HOME/}"; done; return 0; }

[ "$(id -u)" -eq 0 ] && { warn "Run as your normal user, not root (it asks for sudo when needed)."; exit 1; }
command -v Hyprland >/dev/null || { warn "Hyprland is not installed - this is for the CachyOS Hyprland edition."; exit 1; }

# ---------------------------------------------------------------- Hyprland module + monitors (shared by --config)
gen_hypr() {
  local CUR CSZ
  CUR="$(gsettings get org.gnome.desktop.interface cursor-theme 2>/dev/null | tr -d "'")"; CUR="${CUR:-WhiteSur-cursors}"
  CSZ="$(gsettings get org.gnome.desktop.interface cursor-size 2>/dev/null)"; CSZ="${CSZ:-24}"
  mkdir -p "$NGDIR"
  python3 "$HERE/tools/hypr-config.py" "$NGDIR/generated.lua" "$CUR" "$CSZ"
}
if [ "$CONFIG_ONLY" = 1 ]; then
  [ -d "$NGDIR" ] || { warn "Noir Glass is not installed yet - run ./install.sh first"; exit 1; }
  gen_hypr; command -v hyprctl >/dev/null && hyprctl reload >/dev/null 2>&1; say "Monitors regenerated and Hyprland reloaded."; exit 0
fi

# =====================================================================================
greeter_setup() {
  say "Login screen: Noctalia greeter look"
  command -v noctalia-greeter-session >/dev/null || { warn "noctalia-greeter is not installed - skipping the login screen"; return; }
  local GUSER
  GUSER="$(python3 - <<'PY' 2>/dev/null
import tomllib
try: print(tomllib.load(open('/etc/greetd/config.toml','rb')).get('default_session',{}).get('user','greeter'))
except Exception: print('greeter')
PY
)"; GUSER="${GUSER:-greeter}"
  if [ ! -d /var/lib/noctalia-greeter ]; then
    sudo systemd-tmpfiles --create >/dev/null 2>&1 || true
    sudo env GREETER_USER="$GUSER" noctalia-greeter-apply-appearance --setup-system >/dev/null 2>&1 \
      || warn "noctalia-greeter-apply-appearance --setup-system reported a problem"
  fi
  # the Hyprland session entry the greeter should preselect
  local SES="" f
  for f in /usr/share/wayland-sessions/hyprland-uwsm.desktop /usr/share/wayland-sessions/hyprland.desktop; do
    [ -f "$f" ] && { SES="$(grep -m1 '^Name=' "$f" | cut -d= -f2-)"; break; }
  done
  SES="${SES:-Hyprland}"
  local OUTL CUR CSZ KB
  OUTL="$(python3 "$HERE/tools/greeter-outputs.py" 2>/dev/null)"
  CUR="$(gsettings get org.gnome.desktop.interface cursor-theme 2>/dev/null | tr -d "'")"; CUR="${CUR:-WhiteSur-cursors}"
  CSZ="$(gsettings get org.gnome.desktop.interface cursor-size 2>/dev/null)"; CSZ="${CSZ:-24}"
  KB="$(localectl status 2>/dev/null | awk -F': *' '/X11 Layout/{print $2}')"; KB="${KB:-us}"
  python3 - "$HERE/greeter/greeter.toml.in" "$USER" "$CUR" "$CSZ" "$KB" "$OUTL" "$SES" > /tmp/noirglass-greeter.toml <<'PY'
import sys
t=open(sys.argv[1]).read()
for k,v in zip(['@USER@','@CURSOR@','@CURSOR_SIZE@','@KB_LAYOUT@','@OUTPUT_LINES@','@SESSION@'], sys.argv[2:8]): t=t.replace(k,v)
print(t, end='')
PY
  [ -f /var/lib/noctalia-greeter/greeter.toml ] && sudo cp -n /var/lib/noctalia-greeter/greeter.toml /var/lib/noctalia-greeter/greeter.toml.pre-noirglass
  sudo install -o "$GUSER" -g "$GUSER" -m 0640 /tmp/noirglass-greeter.toml /var/lib/noctalia-greeter/greeter.toml
  sudo install -o "$GUSER" -g "$GUSER" -m 0644 "$HERE/base/wallpaper/noirglass-ridge.png" /var/lib/noctalia-greeter/noirglass-wallpaper.png
  rm -f /tmp/noirglass-greeter.toml
  sudo systemctl enable greetd.service >/dev/null 2>&1 || true
}

sudo -v || { warn "sudo is required"; exit 1; }

# =====================================================================================
if [ "$DO_PKGS" = 1 ]; then
  say "Packages (repo)"
  sudo pacman -S --needed --noconfirm noctalia noctalia-greeter greetd adw-gtk-theme libnotify kvantum kitty fastfetch \
    starship btop imagemagick ttf-jetbrains-mono-nerd ttf-nerd-fonts-symbols-mono gvfs gvfs-smb gvfs-mtp poppler 7zip \
    ffmpegthumbnailer xdg-desktop-portal-gtk xdg-desktop-portal-hyprland kcalc \
    || warn "some repo packages failed"
  AUR=""; command -v paru >/dev/null && AUR=paru; [ -z "$AUR" ] && command -v yay >/dev/null && AUR=yay
  if [ -z "$AUR" ]; then say "Installing paru"; sudo pacman -S --needed --noconfirm paru 2>/dev/null && AUR=paru; fi
  if [ -n "$AUR" ]; then
    say "Packages (AUR): Luciole file manager, cursor"
    $AUR -S --needed --noconfirm luciole-git whitesur-cursor-theme-git || warn "an AUR package failed"
  else
    warn "No AUR helper - Luciole and the cursor theme not installed"
  fi
fi

if [ "$DO_PKGS" = 1 ] && [ "$KEEP_APPS" = 0 ] && [ -t 0 ]; then
  mapfile -t RM < <(sed 's/#.*//' "$HERE/apps/remove-apps.conf" | awk 'NF{print $1}' | while read -r p; do pacman -Q "$p" >/dev/null 2>&1 && echo "$p"; done)
  if [ ${#RM[@]} -gt 0 ]; then
    say "Unused apps that can go (edit apps/remove-apps.conf to keep any):"
    printf '     %s\n' "${RM[@]}"
    read -r -p "   Remove these ${#RM[@]} apps? [Y/n] " ans
    if [[ ! "$ans" =~ ^[Nn] ]]; then
      for p in "${RM[@]}"; do
        sudo pacman -Rns --noconfirm "$p" >/dev/null 2>&1 && echo "     removed $p" || warn "kept $p (another package needs it)"
      done
    fi
  fi
fi

# =====================================================================================
say "Backing up -> $BACKUP"
mkdir -p "$BACKUP"; date > "$BACKUP/.noirglass-hyprland"
backup "$HYPR/hyprland.lua" "$NGDIR" "$CFG/noctalia" "$STATE/noctalia/settings.toml" "$CFG/kitty" "$CFG/fastfetch" "$CFG/starship.toml" \
       "$CFG/fish/conf.d" "$CFG/btop/btop.conf" "$CFG/gtk-3.0/gtk.css" "$CFG/gtk-4.0/gtk.css" "$CFG/Kvantum/kvantum.kvconfig" \
       "$CFG/luciole" "$CFG/mimeapps.list" "$CFG/xdg-terminals.list"

# ---------------------------------------------------------------- theme files
say "Noir Glass theme files"
mkdir -p "$CFG/Kvantum" "$DATA/wallpapers" "$HOME/.local/bin" "$CFG/kitty" "$CFG/fastfetch" "$CFG/fish/conf.d" "$CFG/btop/themes" \
         "$CFG/gtk-3.0" "$CFG/gtk-4.0"
rm -rf "$CFG/Kvantum/NoirGlass"; cp -r "$HERE/base/Kvantum/NoirGlass" "$CFG/Kvantum/"
printf '[General]\ntheme=NoirGlass\n' > "$CFG/Kvantum/kvantum.kvconfig"
cp "$HERE/base/wallpaper/"*.png "$DATA/wallpapers/"
cp "$HERE/base/kitty/"*.conf "$CFG/kitty/"
cp "$HERE/base/fastfetch/config.jsonc" "$CFG/fastfetch/"
[ -f "$CFG/fastfetch/logo.png" ] || cp "$HERE/base/fastfetch/logo.png" "$CFG/fastfetch/"
cp "$HERE/base/fish/conf.d/noirglass.fish" "$CFG/fish/conf.d/"
cp "$HERE/base/starship/starship.toml" "$CFG/starship.toml"
cp "$HERE/base/btop/themes/noirglass.theme" "$CFG/btop/themes/"
[ -f "$CFG/btop/btop.conf" ] && sed -i 's/^color_theme = .*/color_theme = "noirglass"/; s/^theme_background = .*/theme_background = false/' "$CFG/btop/btop.conf"
install -m755 "$HERE/base/bin/noirglass-dither" "$HOME/.local/bin/"
cp "$HERE/apps/gtk/gtk3.css" "$CFG/gtk-3.0/gtk.css"
cp "$HERE/apps/gtk/gtk4.css" "$CFG/gtk-4.0/gtk.css"
command -v gsettings >/dev/null && {
  gsettings set org.gnome.desktop.interface gtk-theme adw-gtk3-dark 2>/dev/null
  gsettings set org.gnome.desktop.interface color-scheme prefer-dark 2>/dev/null
  gsettings set org.gnome.desktop.interface cursor-theme WhiteSur-cursors 2>/dev/null
  gsettings set org.gnome.desktop.interface font-name "$UI_FONT 10" 2>/dev/null; }

say "Luciole: default file manager and file picker"
mkdir -p "$CFG/luciole" "$CFG/xdg-desktop-portal"
cp "$HERE/apps/luciole/config.toml" "$CFG/luciole/config.toml"
if [ -f /usr/share/applications/dev.noctalia.luciole.desktop ]; then
  xdg-mime default dev.noctalia.luciole.desktop inode/directory 2>/dev/null
  for m in application/x-gnome-saved-search application/x-directory; do xdg-mime default dev.noctalia.luciole.desktop "$m" 2>/dev/null; done
else
  warn "Luciole not installed yet - re-run ./install.sh after 'paru -S luciole-git'"
fi
printf '[preferred]\ndefault=hyprland;gtk\norg.freedesktop.impl.portal.FileChooser=luciole;gtk\n' > "$CFG/xdg-desktop-portal/hyprland-portals.conf"
printf 'kitty.desktop\n' > "$CFG/xdg-terminals.list"

python3 - "$HERE/apps/hide-apps.conf" "$DATA/applications" <<'PY'
import os, sys
ids=" ".join(l.split('#')[0] for l in open(sys.argv[1])).split()
dst=sys.argv[2]; os.makedirs(dst, exist_ok=True)
for i in ids:
    src=f"/usr/share/applications/{i}.desktop"; out=os.path.join(dst, f"{i}.desktop")
    if not os.path.exists(src) or (os.path.exists(out) and "X-NoirGlass-Hidden" not in open(out).read()): continue
    lines=[l for l in open(src).read().splitlines() if not l.startswith(("NoDisplay=","Hidden="))]
    k=lines.index("[Desktop Entry]")+1 if "[Desktop Entry]" in lines else 0
    lines[k:k]=["NoDisplay=true","X-NoirGlass-Hidden=true"]
    open(out,"w").write("\n".join(lines)+"\n")
PY

# ---------------------------------------------------------------- Hyprland
say "Hyprland: Noir Glass module (look, keys, rules, your monitors)"
mkdir -p "$NGDIR"
cp "$HERE/hypr/noirglass/"{init,look,binds,rules}.lua "$NGDIR/"
gen_hypr
if [ -f "$HYPR/hyprland.lua" ]; then
  python3 - "$HYPR/hyprland.lua" "$MARK_BEGIN" "$MARK_END" "$NGDIR/init.lua" <<'PY'
import re, sys
p, b, e, init = sys.argv[1:5]
s = open(p).read()
s = re.sub(re.escape(b) + r".*?" + re.escape(e) + r"\n?", "", s, flags=re.S)
s = s.rstrip("\n") + f'\n\n{b}\ndofile("{init}")\n{e}\n'
open(p, "w").write(s)
PY
  say "Added one line to $HYPR/hyprland.lua (loads Noir Glass last, so it overrides the CachyOS defaults it touches)"
else
  warn "$HYPR/hyprland.lua not found. This needs the Lua config (Hyprland 0.55+). Add this to your config: dofile(\"$NGDIR/init.lua\")"
fi

# ---------------------------------------------------------------- Noctalia
say "Noctalia: config, NoirGlass palette, wallpaper"
mkdir -p "$CFG/noctalia/palettes"
cp "$HERE/noctalia/palettes/NoirGlass.json" "$CFG/noctalia/palettes/"
PICS="$(xdg-user-dir PICTURES 2>/dev/null || true)"; WDIR="$DATA/wallpapers"
if [ -n "$PICS" ] && [ -d "$PICS/Wallpapers" ]; then WDIR="$PICS/Wallpapers"; cp -n "$HERE/base/wallpaper/noirglass-ridge.png" "$WDIR/"; fi
sed -e "s|@WALLPAPER@|$WALL|" -e "s|@WALLDIR@|$WDIR|" "$HERE/noctalia/config.toml" > "$CFG/noctalia/config.toml"
cp "$HERE/noctalia/session.toml" "$CFG/noctalia/zz-noirglass.toml"
# Your Noctalia Settings-window changes (bar widgets, wallpaper, lock screen boxes) live in $STATE/noctalia/settings.toml
# and win over these files; they are kept. Only an old non-NoirGlass colour scheme is cleared.
if [ -f "$STATE/noctalia/settings.toml" ]; then
  python3 - "$STATE/noctalia/settings.toml" <<'PY'
import re, sys
p = sys.argv[1]; s = open(p).read()
m = re.search(r'(?ms)^\[theme\]\n(.*?)(?=^\[|\Z)', s)
if m and 'custom_palette = "NoirGlass"' not in m.group(1):
    s = s.replace(m.group(0), ""); open(p, "w").write(s); print("   cleared an old colour scheme from settings.toml")
PY
fi
command -v noctalia >/dev/null && { noctalia config validate >/dev/null 2>&1 && say "Noctalia config valid" || warn "noctalia config validate reported issues: run 'noctalia config validate'"; }

# ---------------------------------------------------------------- optional: HDMI limited range fix
if [ "$HDMI" = 1 ]; then say "HDMI full range (EDID override)"; bash "$HERE/tools/hdmi-full-range.sh" || warn "hdmi-full-range.sh failed"; fi

# ---------------------------------------------------------------- login screen
[ "$DO_LOGIN" = 1 ] && greeter_setup

command -v update-desktop-database >/dev/null && update-desktop-database "$DATA/applications" 2>/dev/null
command -v hyprctl >/dev/null && hyprctl reload >/dev/null 2>&1

echo
say "Done. Hyprland and Noctalia reload their config by themselves; log out and back in once to apply everything."
echo "   Keys (yours): Super+Q close, F fullscreen, D maximize, J split, Alt+Space float, 1..5 move window to a workspace,"
echo "   Shift+1..5 switch, G gaming workspace, Return/T kitty, E Luciole, W Firefox, C calculator, Shift+S screenshot."
echo "   CachyOS keys stay: Super+Space launcher, X control center, L lock, V clipboard, Z settings, Tab window switcher."
echo "   If a key or rule does not work you get a notification naming it. Backup: $BACKUP"
echo "   Limited-colour HDMI monitor? ./install.sh --hdmi-full-range (reboot afterwards)."
