"""Gaming helpers: Proton-CachyOS installer and Steam launch options."""

import shlex
import shutil
import subprocess

import osdetect as O


def _pkg(name):
    return subprocess.run(["pacman", "-Qq", name], capture_output=True).returncode == 0 if shutil.which("pacman") else False


def _flatpak(app):
    if not shutil.which("flatpak"):
        return False
    try:
        return app in subprocess.run(["flatpak", "list", "--app", "--columns=application"], capture_output=True,
                                     text=True, timeout=10).stdout.split()
    except Exception:
        return False


def _cachy_repos():
    try:
        return any(l.startswith("[cachyos") for l in open("/etc/pacman.conf").read().splitlines())
    except OSError:
        return False


def proton_installed(os_key):
    if os_key == O.BAZZITE:
        return _flatpak("com.vysp3r.ProtonPlus")
    return _pkg("proton-cachyos-slr") or _pkg("proton-cachyos")


def proton_script(os_key):
    """Shell commands that install Proton-CachyOS (and ProtonPlus to manage versions). '' if it can't here."""
    if os_key == O.BAZZITE:
        return ("flatpak install -y --user flathub com.vysp3r.ProtonPlus && echo && "
                "echo 'Open ProtonPlus, pick Steam, add Proton-CachyOS, then restart Steam.'")
    if os_key == O.OMARCHY and not _cachy_repos():
        return ""
    return ("p=proton-cachyos-slr; pacman -Si $p >/dev/null 2>&1 || p=proton-cachyos; "
            "sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm $p protonplus "
            "&& echo && echo 'Restart Steam, then pick proton-cachyos per game (Properties > Compatibility).'")


def launch_options(os_key, gpu):
    """[(title, why, option)] best first."""
    amd = gpu == "amd"
    fsr = "PROTON_FSR4_UPGRADE=1 " if amd else ""
    if os_key == O.BAZZITE:  # GameMode isn't on Bazzite and gamemoderun stops games launching there
        rows = [("Best default", "FSR 4 for games with FSR 3.1 or newer" if amd else "Plain Proton", f"{fsr}%command%"),
                ("With MangoHud", "Same, plus your overlay", f"{fsr}MANGOHUD=1 %command%")]
        lead = f"{fsr}"
    else:
        rows = [("Best default", ("FSR 4 for games with FSR 3.1 or newer, and " if amd else "") +
                 "performance mode while the game runs", f"{fsr}game-performance %command%"),
                ("With MangoHud", "Same, plus your overlay", f"{fsr}game-performance mangohud %command%")]
        lead = f"{fsr}game-performance "
    rows.append(("If a game hangs or the audio drifts", "Turns off NTSYNC for that game",
                 f"PROTON_NO_NTSYNC=1 {lead}%command%"))
    return rows


def quote(s):
    return shlex.quote(s)
