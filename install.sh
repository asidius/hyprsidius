#!/usr/bin/env bash
# Installs or upgrades Hyprsidius for the current user on Omarchy, CachyOS (Hyprland or KDE) and Bazzite.
# Upgrading is safe to repeat: only the program files are replaced. Your settings in ~/.config/hyprsidius
# are never deleted; a copy goes to ~/.config/hyprsidius/backups/ before every upgrade, and older settings
# formats are converted in place. Also replaces the older "Float Sizes" (hypr-floatsize) install.
set -e
cd "$(dirname "$0")"

# Hyprsidius is one program (written in Rust) plus its data files. All it needs from the system is a few
# small tools most desktops already have: notify-send for messages and xrandr for X11 apps' primary monitor.
need(){
  if [ -n "$HYPRSIDIUS_IN_APP" ]; then echo "NEEDS_PACKAGES: $*"; exit 3; fi   # in-app updater opens a terminal for the password
}
if command -v pacman >/dev/null && ! [ -f /run/ostree-booted ]; then             # Omarchy, CachyOS, Arch
  MISSING="$(pacman -T libnotify xorg-xrandr fontconfig curl 2>/dev/null || true)"
  if [ -n "$MISSING" ]; then
    need $MISSING
    sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm $MISSING   # Omarchy's guard allows it
  fi
fi

APP="$HOME/.local/share/hyprsidius"
BIN="$HOME/.local/bin/hyprsidius"

NEW="$(tr -d '[:space:]' < VERSION)"
OLD="$(cat "$APP/VERSION" 2>/dev/null || true)"
[ -z "$OLD" ] && { [ -f "$APP/main.py" ] || [ -d "$HOME/.local/share/hypr-floatsize" ]; } && OLD="an earlier version"
if [ -n "$OLD" ]; then echo ":: Upgrading Hyprsidius $OLD -> $NEW (your settings are kept)"; else echo ":: Installing Hyprsidius $NEW"; fi

mkdir -p "$APP" "$HOME/.local/bin" "$HOME/.local/share/applications"

# The program: a build in this folder, else the published one for this version, else build it here
REPO="asidius/hyprsidius"
GOT="$(mktemp "$APP/.dl.XXXXXX")"
trap 'rm -f "$GOT" "$GOT.sha"' EXIT
ok_bin(){ [ -s "$1" ] && chmod 755 "$1" && [ "$("$1" --version 2>/dev/null)" = "$NEW" ]; }
fetch_bin(){  # url of the binary; its .sha256 next to it
  local e
  e="$(curl -fsSL --retry 3 --connect-timeout 15 --max-time 900 -o "$GOT" "$1" 2>&1)" || { echo "!! download failed (${1##*/}): ${e##*$'\n'}"; return 1; }
  if curl -fsSL --max-time 30 -o "$GOT.sha" "$1.sha256" 2>/dev/null; then
    [ "$(cut -d' ' -f1 < "$GOT.sha")" = "$(sha256sum "$GOT" | cut -d' ' -f1)" ] || { echo "!! download damaged, trying another source"; return 1; }
  fi
  ok_bin "$GOT" || { echo "!! the published build isn't $NEW yet (it reports '$("$GOT" --version 2>&1 | head -1)')"; return 1; }
}
ARCH="$(uname -m)"
if ok_bin rust/target/release/hyprsidius; then
  cp rust/target/release/hyprsidius "$GOT"
elif [ "$ARCH" = x86_64 ] && { fetch_bin "https://github.com/$REPO/releases/download/v$NEW/hyprsidius-x86_64" \
                              || fetch_bin "https://raw.githubusercontent.com/$REPO/bin/hyprsidius-x86_64"; }; then
  :
elif command -v cargo >/dev/null; then
  echo ":: Building Hyprsidius (a few minutes, once)"
  (cd rust && cargo build --release --locked 2>&1 | tail -3) && cp rust/target/release/hyprsidius "$GOT" && ok_bin "$GOT" \
    || { echo "!! The build failed"; exit 1; }
else
  echo "!! Couldn't get Hyprsidius $NEW for $ARCH (see the lines above). Try again, or install Rust (rustup) so it can be built here."
  exit 1
fi
# the Python app is gone: drop its files from older installs
rm -f "$APP"/*.py "$APP"/glass.css
rm -rf "$APP/qt" "$APP/__pycache__"
for f in app/*.sh; do
  install -m755 "$f" "$APP/$(basename "$f")"
done
rm -rf "$APP/themes" "$APP/icons" "$APP/extras"
cp -r app/themes "$APP/themes"
install -m755 uninstall.sh "$APP/uninstall.sh"
# setup resume went with the Tweaks page
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/hyprsidius-resume.desktop" "${XDG_CONFIG_HOME:-$HOME/.config}/hyprsidius/resume-setup"
cp -r app/icons "$APP/icons"
echo "$NEW" > "$APP/VERSION"

# replace the program in one step: a running copy keeps its old file until it restarts
install -m755 "$GOT" "$BIN.new" && mv -f "$BIN.new" "$BIN"

# App icon (also used by the tray and notifications)
ICONS="$HOME/.local/share/icons/hicolor"
install -Dm644 app/icons/hyprsidius.svg "$ICONS/scalable/apps/hyprsidius.svg"
install -Dm644 app/icons/hyprsidius-symbolic.svg "$ICONS/symbolic/apps/hyprsidius-symbolic.svg"
install -Dm644 app/icons/hyprsidius.png "$ICONS/256x256/apps/hyprsidius.png"
# the same icon under the app id: a name bars and docks haven't cached the old picture under
install -Dm644 app/icons/hyprsidius.svg "$ICONS/scalable/apps/dev.ptdev.Hyprsidius.svg"
install -Dm644 app/icons/hyprsidius.png "$ICONS/256x256/apps/dev.ptdev.Hyprsidius.png"
# every tray style, so bars that look icons up by name (Omarchy's) find the one you picked
for f in app/icons/hyprsidius-tray-*.svg; do install -Dm644 "$f" "$ICONS/scalable/apps/$(basename "$f")"; done
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -f -t "$ICONS" >/dev/null 2>&1 || true

# Named after the app id so bars and docks match the window to its icon
rm -f "$HOME/.local/share/applications/hyprsidius.desktop"
cat > "$HOME/.local/share/applications/dev.ptdev.Hyprsidius.desktop" <<EOF
[Desktop Entry]
Name=Hyprsidius
Comment=Set up and tune Omarchy, CachyOS (Hyprland or KDE) and Bazzite
Exec=$BIN
Icon=dev.ptdev.Hyprsidius
StartupWMClass=dev.ptdev.Hyprsidius
Terminal=false
Type=Application
Categories=Settings;Utility;
EOF
rm -f "$HOME/.local/share/applications/dev.ptdev.HyprsidiusQt.desktop"   # the preview launcher, now the app

# Carry over the old Float Sizes setup, update startup and rules lines, restart the service
"$BIN" --post-install

# Remove the old Float Sizes launcher and app files (settings were copied to ~/.config/hyprsidius)
rm -f "$HOME/.local/bin/hypr-floatsize" "$HOME/.local/share/applications/hypr-floatsize.desktop"
if [ -d "$HOME/.local/share/hypr-floatsize" ]; then
  rm -r "$HOME/.local/share/hypr-floatsize"
fi

if grep -rqs "float-size.sh" "$HOME/.config/hypr/"; then
  echo "NOTE: remove the old float-size.sh startup line from your Hyprland config"
  echo "      and run: pkill -f float-size.sh"
fi
echo "Open 'Hyprsidius' from your app launcher, or run: hyprsidius"
