"""'Replug USB': cut every USB device off for a few seconds and connect it again, from a button, and
optionally by itself at every login (no password once the helper is installed)."""

import shlex
import shutil
import subprocess
from pathlib import Path

from core import APP_DIR, XDG_CONFIG

SRC = APP_DIR / "usb-replug.sh"
HELPER = Path("/usr/local/lib/hyprsidius/usb-replug.sh")
POLKIT = Path("/etc/polkit-1/rules.d/49-hyprsidius-usb-replug.rules")
AUTOSTART = XDG_CONFIG / "autostart" / "hyprsidius-usb-replug.desktop"

POLKIT_RULE = """// Hyprsidius: lets an admin user at the desktop run the USB replug helper without a password
polkit.addRule(function(action, subject) {
    if (action.id == "org.freedesktop.policykit.exec" &&
        action.lookup("program") == "%s" &&
        subject.local && subject.active && subject.isInGroup("wheel")) {
        return polkit.Result.YES;
    }
});
""" % HELPER


def helper_installed():
    return HELPER.exists() and POLKIT.exists()


def autostart_on():
    return AUTOSTART.exists()


def replug(seconds=3):
    """Start it. Asks for the password (graphical prompt) unless the helper is installed."""
    if not shutil.which("pkexec"):
        return False, "pkexec is missing (install polkit)"
    if helper_installed():
        cmd = ["pkexec", str(HELPER), str(int(seconds))]
    else:
        cmd = ["pkexec", "/bin/bash", str(SRC), str(int(seconds))]
    subprocess.Popen(cmd, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    return True, f"USB devices unplugged for {int(seconds)} seconds"


def install_script(login=True):
    """Root part of the setup: helper, polkit rule. Run with pkexec bash -c."""
    q = shlex.quote
    return " && ".join([
        f"install -Dm755 {q(str(SRC))} {q(str(HELPER))}",
        f"mkdir -p {q(str(POLKIT.parent))}",
        f"printf %s {q(POLKIT_RULE)} > {q(str(POLKIT))}",
        f"chmod 644 {q(str(POLKIT))}",
    ])


def set_auto(on, seconds=3, delay=6):
    """At every login: replug USB once. Installs the passwordless helper first (one password prompt).
    Returns (ok, message)."""
    if not on:
        AUTOSTART.unlink(missing_ok=True)
        return True, "Won't replug USB at login"
    if not helper_installed():
        r = subprocess.run(["pkexec", "/bin/bash", "-c", install_script()], capture_output=True, text=True)
        if r.returncode != 0:
            return False, "Not set up: " + ((r.stderr or "password not given").strip().splitlines() or ["cancelled"])[-1]
    AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    AUTOSTART.write_text(
        "[Desktop Entry]\nType=Application\nName=Hyprsidius USB replug\n"
        "Comment=Replugs USB devices once after login (fixes quiet USB audio)\n"
        f"Exec=sh -c 'sleep {int(delay)}; pkexec {HELPER} {int(seconds)}'\n"
        "NoDisplay=true\nX-GNOME-Autostart-enabled=true\n")
    return True, "USB devices will be replugged after every login"


def remove_helper():
    AUTOSTART.unlink(missing_ok=True)
    r = subprocess.run(["pkexec", "/bin/bash", "-c", f"rm -f {shlex.quote(str(HELPER))} {shlex.quote(str(POLKIT))}"],
                       capture_output=True, text=True)
    return r.returncode == 0
