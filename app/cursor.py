"""Omarchy's cursor (Adwaita, size 24, from the adwaita-cursors package) on the other setups."""

import os
import shutil
import subprocess
from pathlib import Path

import osdetect as O
from core import run_in_terminal

THEME, SIZE = "Adwaita", 24
DEFAULT_INDEX = Path.home() / ".local/share/icons/default/index.theme"


def installed():
    return any(Path(d, THEME, "cursors").is_dir() for d in
               ("/usr/share/icons", os.path.expanduser("~/.local/share/icons"), os.path.expanduser("~/.icons")))


def in_use(os_key):
    if os_key in O.KDE:
        try:
            r = subprocess.run(["kreadconfig6", "--file", "kcminputrc", "--group", "Mouse", "--key", "cursorTheme"],
                               capture_output=True, text=True, timeout=3)
            return r.stdout.strip() == THEME
        except (OSError, subprocess.SubprocessError):
            return False
    try:
        return f"Inherits={THEME}" in DEFAULT_INDEX.read_text()
    except OSError:
        return False


def script(os_key):
    s = ["set -e"]
    if os_key == O.BAZZITE:
        s.append(f"if [ ! -d /usr/share/icons/{THEME}/cursors ]; then rpm-ostree install -y adwaita-cursor-theme; "
                 "echo 'Restart, then press Use Omarchy cursor again.'; read -r -p 'Press Enter to close. ' _; exit 0; fi")
    else:
        s.append("pacman -Q adwaita-cursors >/dev/null 2>&1 || sudo pacman -S --needed --noconfirm adwaita-cursors")
    s += [f"mkdir -p {DEFAULT_INDEX.parent}",
          f"printf '[Icon Theme]\\nInherits={THEME}\\n' > {DEFAULT_INDEX}",
          f"command -v gsettings >/dev/null && gsettings set org.gnome.desktop.interface cursor-theme {THEME} || true",
          f"command -v gsettings >/dev/null && gsettings set org.gnome.desktop.interface cursor-size {SIZE} || true"]
    if os_key in O.KDE:
        s += [f"kwriteconfig6 --file kcminputrc --group Mouse --key cursorTheme {THEME}",
              f"kwriteconfig6 --file kcminputrc --group Mouse --key cursorSize {SIZE}",
              f"command -v plasma-apply-cursortheme >/dev/null && plasma-apply-cursortheme {THEME} || true"]
    else:  # Hyprland: live now, and the env lines in Hyprsidius's rules keep it after a restart
        s += [f"hyprctl setcursor {THEME} {SIZE} >/dev/null || true",
              f"{Path.home() / '.local/bin/hyprsidius'} --rules >/dev/null 2>&1 || true"]
    s.append("echo; echo 'Cursor set. Apps already open pick it up when restarted.'; read -r -p 'Press Enter to close. ' _")
    return "\n".join(s)


def apply(os_key):
    if os_key in O.HYPRLAND:
        import core
        cfg = core.load_config()
        cfg["cursor_adwaita"] = True
        core.save_config(cfg)
    return run_in_terminal(script(os_key))
