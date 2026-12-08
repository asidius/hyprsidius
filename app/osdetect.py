"""Which setup this is: Omarchy, CachyOS Hyprland, CachyOS KDE or Bazzite. The app shows only what fits it."""

import os
import shutil
from pathlib import Path

OMARCHY, CACHY_HYPR, CACHY_KDE, BAZZITE = "omarchy", "cachyos-hyprland", "cachyos-kde", "bazzite"
LABELS = {OMARCHY: "Omarchy", CACHY_HYPR: "CachyOS Hyprland", CACHY_KDE: "CachyOS KDE", BAZZITE: "Bazzite KDE"}
ORDER = [OMARCHY, CACHY_HYPR, CACHY_KDE, BAZZITE]
HYPRLAND = {OMARCHY, CACHY_HYPR}
KDE = {CACHY_KDE, BAZZITE}


def os_release(path="/etc/os-release"):
    out = {}
    try:
        for line in Path(path).read_text().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"')
    except OSError:
        pass
    return out


SHELL_COPY = Path.home() / ".local/share/hyprsidius/omarchy-shell"   # Omarchy's bar on another setup: not Omarchy


def _which_real(cmd):
    p = shutil.which(cmd)
    return bool(p) and not p.startswith(str(SHELL_COPY))


def _is_omarchy():
    return any(p.exists() for p in (Path.home() / ".local/share/omarchy", Path("/usr/share/omarchy"))) \
        or _which_real("omarchy-version") or _which_real("omarchy-menu")


def desktop():
    """'hyprland', 'kde' or '' for the session this runs in."""
    d = (os.environ.get("XDG_CURRENT_DESKTOP", "") + ":" + os.environ.get("XDG_SESSION_DESKTOP", "")).lower()
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or "hyprland" in d:
        return "hyprland"
    if os.environ.get("KDE_FULL_SESSION") or "kde" in d or "plasma" in d:
        return "kde"
    return ""


def detect():
    """(os key, how sure: 'sure' or 'guess', reason)."""
    rel = os_release()
    ids = " ".join(rel.get(k, "") for k in ("ID", "ID_LIKE", "VARIANT_ID", "NAME")).lower()
    if "bazzite" in ids:
        return BAZZITE, "sure", f"/etc/os-release says {rel.get('PRETTY_NAME', 'Bazzite')}"
    if _is_omarchy():
        return OMARCHY, "sure", "Omarchy's files are installed"
    de = desktop()
    cachy = "cachyos" in ids
    name = rel.get("PRETTY_NAME", "this Linux")
    if de == "hyprland":
        return CACHY_HYPR, "sure" if cachy else "guess", f"{name}, Hyprland session"
    if de == "kde":
        if Path("/run/ostree-booted").exists():
            return BAZZITE, "guess", f"{name}, KDE on an image-based (rpm-ostree) system"
        return CACHY_KDE, "sure" if cachy else "guess", f"{name}, KDE Plasma session"
    if shutil.which("hyprctl"):
        return CACHY_HYPR, "guess", f"{name}, Hyprland is installed"
    if Path("/run/ostree-booted").exists():
        return BAZZITE, "guess", f"{name}, image-based system"
    return CACHY_KDE, "guess", f"{name}, desktop not recognised"


def current(cfg=None):
    """The setup the app works for: your manual choice when set, else what was detected."""
    if cfg is None:
        from core import load_config
        cfg = load_config()
    o = (cfg.get("os_override") or "").strip()
    return o if o in LABELS else detect()[0]


def overridden(cfg):
    o = (cfg.get("os_override") or "").strip()
    return o in LABELS and o != detect()[0]


def pkg_manager():
    if Path("/run/ostree-booted").exists() and shutil.which("rpm-ostree"):
        return "rpm-ostree"
    for pm in ("pacman", "dnf"):
        if shutil.which(pm):
            return pm
    return ""
