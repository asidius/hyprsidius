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


USER = APP_DIR / "usb-replug-user.sh"
METHODS = [("auto", "Best available (recommended)"),
           ("power", "Cut the power to the audio dongle's port (needs uhubctl)"),
           ("controller", "Reset the USB controllers"),
           ("ports", "Turn the ports off and on (lightest)")]


def helper_current():
    try:
        return helper_installed() and HELPER.read_bytes() == SRC.read_bytes()
    except OSError:
        return False


def uhubctl_installed():
    return bool(shutil.which("uhubctl"))


def replug(seconds=3, method=None, audio=None):
    """Start it: replug as root, then refresh the audio. Asks for the password unless the helper is installed
    and up to date (an old helper is updated on the way, with the same single prompt)."""
    from core import load_config
    if not shutil.which("pkexec"):
        return False, "pkexec is missing (install polkit)"
    cfg = load_config()
    method = method or cfg.get("usb_replug_method", "auto")
    audio = cfg.get("usb_replug_audio", True) if audio is None else audio
    if helper_current():
        root = ["pkexec", str(HELPER)]
    elif helper_installed():  # helper from an older version: update it, then run it
        root = ["pkexec", "/bin/bash", "-c", install_script() + f' && exec {shlex.quote(str(HELPER))} "$@"', "replug"]
    else:
        root = ["pkexec", "/bin/bash", str(SRC)]
    subprocess.Popen(["/bin/bash", str(USER), str(int(seconds)), method, "1" if audio else "0", *root],
                     start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    return True, f"USB devices unplugged for {int(seconds)} seconds" + (", then audio refreshes" if audio else "")


def uhubctl_script():
    from osdetect import pkg_manager
    pm = pkg_manager()
    if pm == "pacman":  # not in the official repos: those first, then the AUR helper you have
        return ("sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm uhubctl 2>/dev/null || "
                "{ h=$(command -v paru || command -v yay); [ -n \"$h\" ] && \"$h\" -S --needed --noconfirm uhubctl; } || "
                "echo 'uhubctl is in the AUR: install paru or yay first.'")
    if pm == "rpm-ostree":
        return "sudo rpm-ostree install --idempotent --allow-inactive uhubctl && echo 'Reboot once to use it.'"
    if pm == "dnf":
        return "sudo dnf install -y uhubctl"
    return ""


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
    if not helper_current():
        r = subprocess.run(["pkexec", "/bin/bash", "-c", install_script()], capture_output=True, text=True)
        if r.returncode != 0:
            return False, "Not set up: " + ((r.stderr or "password not given").strip().splitlines() or ["cancelled"])[-1]
    AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    AUTOSTART.write_text(
        "[Desktop Entry]\nType=Application\nName=Hyprsidius USB replug\n"
        "Comment=Replugs USB devices once after login (fixes quiet USB audio)\n"
        f"Exec={Path.home() / '.local/bin/hyprsidius'} --usb-replug-login {int(delay)}\n"
        "NoDisplay=true\nX-GNOME-Autostart-enabled=true\n")
    return True, "USB devices will be replugged after every login"


def remove_helper():
    AUTOSTART.unlink(missing_ok=True)
    r = subprocess.run(["pkexec", "/bin/bash", "-c", f"rm -f {shlex.quote(str(HELPER))} {shlex.quote(str(POLKIT))}"],
                       capture_output=True, text=True)
    return r.returncode == 0


# ---------------------------------------------------------------- keyboard shortcut
KDE_DESKTOP = Path.home() / ".local/share/applications/hyprsidius-usb-replug.desktop"


def kde_key(key):
    """'SUPER + CTRL + U' -> 'Meta+Ctrl+U' (KDE's spelling)."""
    names = {"SUPER": "Meta", "META": "Meta", "WIN": "Meta", "CTRL": "Ctrl", "CONTROL": "Ctrl", "ALT": "Alt",
             "SHIFT": "Shift"}
    parts = [p.strip() for p in key.replace("+", " + ").split("+") if p.strip()]
    return "+".join(names.get(p.upper(), p.upper() if len(p) == 1 else p.capitalize()) for p in parts)


def set_kde_shortcut(key):
    """Give 'Replug USB' a global shortcut in KDE (None removes it). Active after the next login."""
    bin_ = Path.home() / ".local/bin/hyprsidius"
    if key:
        KDE_DESKTOP.parent.mkdir(parents=True, exist_ok=True)
        KDE_DESKTOP.write_text("[Desktop Entry]\nType=Application\nName=Replug USB\n"
                               "Comment=Hyprsidius: disconnect and reconnect every USB device\n"
                               f"Exec={bin_} --usb-replug\nIcon=dev.ptdev.Hyprsidius\nNoDisplay=true\n"
                               f"X-KDE-Shortcuts={kde_key(key)}\n")
    else:
        KDE_DESKTOP.unlink(missing_ok=True)
    if shutil.which("kwriteconfig6"):
        if key:
            subprocess.run(["kwriteconfig6", "--file", "kglobalshortcutsrc", "--group", "services", "--group",
                            KDE_DESKTOP.name, "--key", "_launch", kde_key(key)], check=False)
        else:
            subprocess.run(["kwriteconfig6", "--file", "kglobalshortcutsrc", "--group", "services", "--group",
                            KDE_DESKTOP.name, "--key", "_launch", "--delete"], check=False)
