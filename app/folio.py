"""Omarchy's Folio file manager: drive mounting fix. Folio before 0.8.5 only lists drives that are already
mounted; 0.8.5 added "List unmounted drives in sidebar and mount them via UDisks2". While Omarchy's
package is older, build the newer release from source and install it over the packaged binary. A later
package with a higher version replaces it as normal (pacman owns /usr/bin/folio)."""

import json
import re
import shlex
import subprocess
from pathlib import Path

REPO = "omacom/folio"
MIN = (0, 8, 5)
MARK = Path.home() / ".cache/hyprsidius/folio-built"


def _v(s):
    return tuple(int(x) for x in re.findall(r"\d+", s or "")[:3]) or (0,)


def package_version():
    """'0.8.4' from pacman, or None when Folio isn't installed."""
    try:
        out = subprocess.run(["pacman", "-Q", "folio"], capture_output=True, text=True, timeout=10).stdout.split()
        return out[1].split("-")[0] if len(out) > 1 else None
    except Exception:
        return None


def built_version():
    """The version Hyprsidius built and installed over the package, if that's still what's in place."""
    try:
        v = MARK.read_text().strip()
    except OSError:
        return None
    pkg = package_version()
    return v if pkg and _v(v) > _v(pkg) else None  # a newer package replaced the build


def latest_tag(timeout=6):
    from core import _gh
    try:
        tags = json.loads(_gh(f"https://api.github.com/repos/{REPO}/tags?per_page=30",
                              "application/vnd.github+json", timeout))
        good = sorted((t["name"] for t in tags if re.fullmatch(r"v?\d+\.\d+\.\d+", t["name"])), key=_v)
        return good[-1] if good else "v0.8.5"
    except Exception:
        return "v0.8.5"


def state():
    """('missing'|'ok'|'built'|'needed', detail)."""
    pkg = package_version()
    if not pkg:
        return "missing", "Folio isn't installed"
    b = built_version()
    if b:
        return "built", f"Folio {b} (built by Hyprsidius) is in place over the {pkg} package"
    if _v(pkg) >= MIN:
        return "ok", f"Folio {pkg} already lists and mounts drives"
    return "needed", f"Folio {pkg} only lists drives that are already mounted"


def script(tag):
    q = shlex.quote
    d = Path.home() / ".cache/hyprsidius/folio-build"
    return "\n".join([
        "set -e",
        f"echo ':: Building Folio {tag} (adds drive mounting from the sidebar)'",
        "sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm base-devel cmake git qt6-base "
        "qt6-declarative qt6-multimedia qt6-wayland qt6-svg glib2 fontconfig wayland zlib",
        f"rm -rf {q(str(d))}",
        f"git clone --depth 1 --branch {q(tag)} https://github.com/{REPO}.git {q(str(d))}",
        f"cd {q(str(d))} && bin/build",
        f"sudo install -Dm755 {q(str(d / 'build/folio'))} /usr/bin/folio",
        f"mkdir -p {q(str(MARK.parent))} && echo {q(tag.lstrip('v'))} > {q(str(MARK))}",
        "pkill -x folio || true",
        f"rm -rf {q(str(d))}",
        f"echo; echo ':: Done. Open Folio: your drives are under Devices, click one to mount it.'",
        "echo '   A newer Folio package from Omarchy will replace this build on a normal update.'",
    ])


def run(tag):
    from core import run_in_terminal
    p = Path.home() / ".cache/hyprsidius/folio-fix.sh"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(script(tag) + "\n")
    return run_in_terminal(f"bash {shlex.quote(str(p))} || echo '!! The build stopped, see above'; echo; "
                           "read -r -p 'Press Enter to close. ' _")
