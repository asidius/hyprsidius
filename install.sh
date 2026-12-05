#!/usr/bin/env bash
# Installs or upgrades Hyprsidius for the current user on CachyOS / Arch.
# Upgrading is safe to repeat: only the program files are replaced. Your settings in ~/.config/hyprsidius
# are never deleted; a copy goes to ~/.config/hyprsidius/backups/ before every upgrade, and older settings
# formats are converted in place. Also replaces the older "Float Sizes" (hypr-floatsize) install.
set -e
cd "$(dirname "$0")"

DEPS=(python python-gobject python-cairo gtk4 libadwaita libnotify xorg-xrandr)
MISSING="$(pacman -T "${DEPS[@]}" 2>/dev/null || true)"
if [ -n "$MISSING" ]; then
  if [ -n "$HYPRSIDIUS_IN_APP" ]; then
    echo "NEEDS_PACKAGES: $MISSING"   # the in-app updater falls back to a terminal for the password
    exit 3
  fi
  sudo pacman -S --needed --noconfirm $MISSING
fi

APP="$HOME/.local/share/hyprsidius"
BIN="$HOME/.local/bin/hyprsidius"

NEW="$(sed -n 's/^VERSION = "\(.*\)"/\1/p' app/core.py)"
OLD="$(cat "$APP/VERSION" 2>/dev/null || true)"
[ -z "$OLD" ] && { [ -f "$APP/main.py" ] || [ -d "$HOME/.local/share/hypr-floatsize" ]; } && OLD="an earlier version"
if [ -n "$OLD" ]; then echo ":: Upgrading Hyprsidius $OLD -> $NEW (your settings are kept)"; else echo ":: Installing Hyprsidius $NEW"; fi

mkdir -p "$APP" "$HOME/.local/bin" "$HOME/.local/share/applications"
for f in app/*.py app/*.css; do
  install -m644 "$f" "$APP/$(basename "$f")"
done
rm -rf "$APP/__pycache__" "$APP/themes" "$APP/icons"
cp -r app/themes "$APP/themes"
cp -r app/icons "$APP/icons"
echo "$NEW" > "$APP/VERSION"

cat > "$BIN" <<EOF
#!/bin/sh
exec /usr/bin/python3 "$APP/main.py" "\$@"
EOF
chmod 755 "$BIN"

# App icon (also used by the tray and notifications)
ICONS="$HOME/.local/share/icons/hicolor"
install -Dm644 app/icons/hyprsidius.svg "$ICONS/scalable/apps/hyprsidius.svg"
install -Dm644 app/icons/hyprsidius-symbolic.svg "$ICONS/symbolic/apps/hyprsidius-symbolic.svg"
install -Dm644 app/icons/hyprsidius.png "$ICONS/256x256/apps/hyprsidius.png"

# Named after the app id so bars and docks match the window to its icon
rm -f "$HOME/.local/share/applications/hyprsidius.desktop"
cat > "$HOME/.local/share/applications/dev.ptdev.Hyprsidius.desktop" <<EOF
[Desktop Entry]
Name=Hyprsidius
Comment=Window layouts, scenes, borders and monitors for Hyprland
Exec=$BIN
Icon=hyprsidius
StartupWMClass=dev.ptdev.Hyprsidius
Terminal=false
Type=Application
Categories=Settings;Utility;
EOF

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
