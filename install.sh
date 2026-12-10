#!/usr/bin/env bash
# Installs or upgrades Hyprsidius for the current user on Omarchy, CachyOS (Hyprland or KDE) and Bazzite.
# Upgrading is safe to repeat: only the program files are replaced. Your settings in ~/.config/hyprsidius
# are never deleted; a copy goes to ~/.config/hyprsidius/backups/ before every upgrade, and older settings
# formats are converted in place. Also replaces the older "Float Sizes" (hypr-floatsize) install.
set -e
cd "$(dirname "$0")"

# What the app needs: Python with GTK 4 + libadwaita bindings. Each system gets them its own way.
gui_ok(){ /usr/bin/python3 -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1"); from gi.repository import Gtk, Adw' >/dev/null 2>&1; }
need(){
  if [ -n "$HYPRSIDIUS_IN_APP" ]; then echo "NEEDS_PACKAGES: $*"; exit 3; fi   # in-app updater opens a terminal for the password
}
if [ -f /run/ostree-booted ] && command -v rpm-ostree >/dev/null; then          # Bazzite / Fedora Atomic
  if ! gui_ok; then
    need python3-gobject gtk4 libadwaita
    echo ":: Adding python3-gobject, gtk4 and libadwaita to the system image"
    sudo rpm-ostree install --idempotent --apply-live --allow-inactive python3-gobject gtk4 libadwaita \
      || sudo rpm-ostree install --idempotent --allow-inactive python3-gobject gtk4 libadwaita
    gui_ok || echo "NOTE: reboot once, then Hyprsidius can open (the packages are layered)"
  fi
elif command -v pacman >/dev/null; then                                           # Omarchy, CachyOS, Arch
  DEPS=(python python-gobject python-cairo gtk4 libadwaita libnotify xorg-xrandr pyside6)
  MISSING="$(pacman -T "${DEPS[@]}" 2>/dev/null || true)"
  if [ -n "$MISSING" ]; then need $MISSING; sudo pacman -S --needed --noconfirm $MISSING; fi
elif command -v dnf >/dev/null; then                                              # Fedora (not image-based)
  gui_ok || { need python3-gobject gtk4 libadwaita; sudo dnf install -y python3-gobject gtk4 libadwaita libnotify; }
else
  gui_ok || echo "NOTE: install Python GObject, GTK 4 and libadwaita with your package manager"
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
for f in app/*.sh; do
  install -m755 "$f" "$APP/$(basename "$f")"
done
rm -rf "$APP/__pycache__" "$APP/themes" "$APP/icons" "$APP/extras" "$APP/qt"
cp -r app/themes "$APP/themes"
cp -r app/qt "$APP/qt"
rm -rf "$APP/qt/__pycache__"
cp -r app/extras "$APP/extras"
chmod +x "$APP"/extras/*/*.sh 2>/dev/null || true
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
Actions=newlook;

[Desktop Action newlook]
Name=New look (preview)
Exec=$BIN --qt
EOF
cat > "$HOME/.local/share/applications/dev.ptdev.HyprsidiusQt.desktop" <<EOF
[Desktop Entry]
Name=Hyprsidius (new look preview)
Comment=The Qt redesign of Hyprsidius, page by page
Exec=$BIN --qt
Icon=dev.ptdev.Hyprsidius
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
