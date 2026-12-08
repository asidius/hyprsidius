"""mvpn (PT Dev's Mullvad VPN app with split tunnelling), bundled with Hyprsidius: install, update,
open and remove it from the VPN page. Its own installer does the work; Hyprsidius runs the root part
directly so no KDE/GNOME pop-up tools are needed (Omarchy has neither)."""

import re
import shutil
import subprocess
from pathlib import Path

from core import APP_DIR

SRC = APP_DIR / "extras" / "mvpn"
LIB = Path("/usr/local/lib/mvpn")
LOG = "/var/log/mvpn-install.log"


def _version(gui_py):
    try:
        m = re.search(r'(?m)^VERSION = "([^"]+)"', Path(gui_py).read_text(errors="replace"))
        return m[1] if m else None
    except OSError:
        return None


def bundled_version():
    return _version(SRC / "mvpn-gui.py")


def installed_version():
    return _version(LIB / "mvpn-gui.py") if (LIB / "mvpn-gui.py").exists() else None


def _key(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "0"))


def update_available():
    i, b = installed_version(), bundled_version()
    return bool(i and b and _key(b) > _key(i))


def official_mullvad_running():
    return subprocess.run(["systemctl", "is-active", "-q", "mullvad-daemon"]).returncode == 0


def running():
    return subprocess.run(["pgrep", "-f", str(LIB / "mvpn-gui.py")], capture_output=True).returncode == 0


def install():
    """Install or update. Blocks until done (call from a thread). Returns (ok, message)."""
    if not shutil.which("pacman"):
        return False, "mvpn needs pacman (Omarchy or CachyOS)"
    if not shutil.which("pkexec"):
        return False, "pkexec is missing (install polkit)"
    was_open = running()
    r = subprocess.run(["pkexec", "/bin/bash", str(SRC / "install.sh"), "--root"])
    if r.returncode == 3:
        return False, "The official Mullvad app is running. Remove it first; both can't control the network"
    if r.returncode in (126, 127):
        return False, "Cancelled"
    if r.returncode != 0:
        return False, f"Install failed. Details in {LOG}"
    if was_open:
        subprocess.run(["pkill", "-f", str(LIB / "mvpn-gui.py")])
    open_app()
    return True, f"mvpn {installed_version() or ''} installed and opening".replace("  ", " ")


def open_app():
    exe = shutil.which("mvpn-gui") or "/usr/local/bin/mvpn-gui"
    if Path(exe).exists():
        subprocess.Popen([exe], start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    return False


def uninstall():
    """Blocks (call from a thread). Disconnects, turns lockdown off, logs this PC out of Mullvad, removes all."""
    script = LIB / "uninstall.sh"
    if not script.exists():
        return False, "mvpn isn't installed"
    subprocess.run(["pkill", "-f", str(LIB / "mvpn-gui.py")])
    r = subprocess.run(["pkexec", "/bin/bash", str(script), "--root"])
    if r.returncode in (126, 127):
        return False, "Cancelled"
    (Path.home() / ".config/autostart/mvpn-gui.desktop").unlink(missing_ok=True)
    return (r.returncode == 0 and not LIB.exists()), ("mvpn removed" if not LIB.exists() else "Uninstall failed")
