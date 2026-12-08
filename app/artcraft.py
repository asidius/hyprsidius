"""ArtCraft (getartcraft.com/linux): open-source creative apps. Installed from its Flatpak remote, which works on every setup."""

import shutil
import subprocess

import osdetect
from core import run_in_terminal

URL = "https://getartcraft.com/linux"
REMOTE = "artcraft-oci"
REPO = "https://getartcraft.com/artcraft-oci.flatpakrepo"
LAUNCHER = "ai.storyteller.artcraft-launcher"
PDFCRAFT = "ai.storyteller.pdfcraft"
APPS = [(LAUNCHER, "ArtCraft Launcher", "Installs and updates all the ArtCraft apps"),
        (PDFCRAFT, "PdfCraft", "PDF workbench: read, organize, combine, split, secure")]


def installed_ids():
    if not shutil.which("flatpak"):
        return set()
    r = subprocess.run(["flatpak", "list", "--user", "--app", "--columns=application"],
                       capture_output=True, text=True)
    return set(r.stdout.split())


def script(ids, os_key=None):
    need = ""
    if not shutil.which("flatpak"):  # Bazzite ships it; the Arch-based setups may not
        need = ("sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm flatpak || exit 1\n"
                if shutil.which("pacman") else "echo 'Install flatpak first'; exit 1\n")
    return (f"{need}flatpak remote-add --user --if-not-exists {REMOTE} {REPO} || exit 1\n"
            f"flatpak install --user -y {REMOTE} {' '.join(ids)}")


def install(ids):
    return run_in_terminal(script(ids))


def update():
    return run_in_terminal(f"flatpak update --user -y {' '.join(installed_ids() & {a[0] for a in APPS}) or LAUNCHER}")
