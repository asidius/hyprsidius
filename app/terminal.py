"""fastfetch logos and Starship prompt styles: choosing, uploading and applying them."""

import json
import re
import shutil
import subprocess
import time
from pathlib import Path

from core import XDG_CONFIG

FF_DIR = XDG_CONFIG / "fastfetch"
FF_LOGOS = FF_DIR / "logos"
STARSHIP_FILE = Path.home() / ".config" / "starship.toml"
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

# used when `starship preset --list` can't be run
STARSHIP_PRESETS = ["bracketed-segments", "catppuccin-powerline", "gruvbox-rainbow", "jetpack",
                    "nerd-font-symbols", "no-empty-icons", "no-nerd-font", "no-runtime-versions",
                    "pastel-powerline", "plain-text-symbols", "pure-preset", "tokyo-night"]
STARSHIP_NOTES = {
    "no-nerd-font": "Works without a Nerd Font",
    "plain-text-symbols": "Works without a Nerd Font",
    "pure-preset": "Minimal, two lines",
    "bracketed-segments": "Plain [brackets] around each part",
    "nerd-font-symbols": "Needs a Nerd Font",
    "catppuccin-powerline": "Needs a Nerd Font",
    "gruvbox-rainbow": "Needs a Nerd Font",
    "pastel-powerline": "Needs a Nerd Font",
    "tokyo-night": "Needs a Nerd Font",
    "jetpack": "Needs a Nerd Font",
}
# builtin logos worth offering first; the full list comes from fastfetch itself
FF_COMMON = ["Arch", "CachyOS", "Arch_small", "Linux", "Hyprland", "Debian", "Fedora", "NixOS", "Manjaro",
             "EndeavourOS", "Ubuntu", "Gentoo", "Void", "openSUSE", "Garuda", "Omarchy"]


def have(cmd):
    return shutil.which(cmd) is not None


def strip_jsonc(text):
    """JSON with // and /* */ comments and trailing commas, as fastfetch allows, to plain JSON."""
    out, i, n, instr = [], 0, len(text), False
    while i < n:
        c = text[i]
        if instr:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 1
            elif c == '"':
                instr = False
        elif c == '"':
            instr = True
            out.append(c)
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        else:
            out.append(c)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def ff_config_path():
    for name in ("config.jsonc", "config.json"):
        if (FF_DIR / name).exists():
            return FF_DIR / name
    return FF_DIR / "config.jsonc"


def ff_config():
    p = ff_config_path()
    try:
        return json.loads(strip_jsonc(p.read_text()))
    except (OSError, ValueError):
        return {}


def ff_current_logo():
    """A short description of the logo fastfetch uses now."""
    logo = ff_config().get("logo")
    if logo is None:
        return "Default (your distro's logo)"
    if isinstance(logo, str):
        return logo
    src, kind = logo.get("source", ""), logo.get("type", "auto")
    if kind == "builtin" or (not Path(str(src)).suffix and "/" not in str(src)):
        return f"Built in: {src}" if src else "Default (your distro's logo)"
    return f"{kind}: {Path(str(src)).name}"


def _backup(path):
    """One copy of the original, kept next to it, never overwritten."""
    bak = path.with_name(path.name + ".hyprsidius-bak")
    if path.exists() and not bak.exists():
        shutil.copy2(path, bak)


def ff_write_logo(logo):
    """Set the logo in fastfetch's config. Everything else in it is kept; comments are not (a copy of the
    original is saved next to it once)."""
    p = ff_config_path()
    cfg = ff_config()
    _backup(p)
    if logo is None:
        cfg.pop("logo", None)
    else:
        cfg["logo"] = logo
    cfg.setdefault("$schema", "https://github.com/fastfetch-cli/fastfetch/raw/dev/doc/json_schema.json")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=4) + "\n")


def ff_logo_builtin(name):
    ff_write_logo({"source": name, "type": "builtin"})


def ff_logo_ascii(path, color=None):
    """Copy a text file into fastfetch's logos folder and use it as the logo."""
    FF_LOGOS.mkdir(parents=True, exist_ok=True)
    dst = FF_LOGOS / Path(path).name
    if Path(path).resolve() != dst.resolve():
        shutil.copy2(path, dst)
    logo = {"source": str(dst), "type": "file"}
    if color:
        logo["color"] = {"1": color}
    ff_write_logo(logo)
    return dst


def ff_logo_image(path, protocol="auto", width=28, height=None):
    """Copy an image into fastfetch's logos folder and use it as the logo."""
    if Path(path).suffix.lower() not in IMAGE_EXT:
        raise ValueError("Pick a PNG, JPG, WebP or GIF image")
    FF_LOGOS.mkdir(parents=True, exist_ok=True)
    dst = FF_LOGOS / Path(path).name
    if Path(path).resolve() != dst.resolve():
        shutil.copy2(path, dst)
    logo = {"source": str(dst), "type": protocol, "width": int(width)}
    if height:
        logo["height"] = int(height)
    ff_write_logo(logo)
    return dst


def ff_builtin_logos():
    """Builtin logo names: the common ones first, then everything fastfetch knows."""
    names = []
    if have("fastfetch"):
        try:
            out = subprocess.run(["fastfetch", "--list-logos", "autocompletion"], capture_output=True,
                                 text=True, timeout=8).stdout
            names = [l.strip() for l in out.splitlines() if l.strip() and " " not in l.strip()]
        except Exception:
            names = []
    if not names:
        return list(FF_COMMON)
    lower = {n.lower(): n for n in names}
    first = [lower[c.lower()] for c in FF_COMMON if c.lower() in lower]
    return first + sorted((n for n in names if n not in first), key=str.lower)


def ff_preview_builtin(name):
    """The logo as text (no colours), or ''."""
    try:
        out = subprocess.run(["fastfetch", "--logo", name, "--logo-type", "builtin", "--pipe", "true",
                              "--structure", "Break"], capture_output=True, text=True, timeout=8).stdout
        return "\n".join(l.rstrip() for l in out.splitlines()).strip("\n")
    except Exception:
        return ""


def ff_preview_file(path, lines=24):
    try:
        text = Path(path).read_text(errors="replace")
    except OSError:
        return ""
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    return "\n".join(l.rstrip() for l in text.splitlines()[:lines])


# ---------------------------------------------------------------- Starship
def starship_presets():
    if have("starship"):
        try:
            out = subprocess.run(["starship", "preset", "--list"], capture_output=True, text=True,
                                 timeout=8).stdout
            names = [l.strip() for l in out.splitlines() if l.strip() and " " not in l.strip()]
            if names:
                return names
        except Exception:
            pass
    return list(STARSHIP_PRESETS)


def starship_config_path():
    import os
    p = os.environ.get("STARSHIP_CONFIG")
    return Path(p) if p else STARSHIP_FILE


def starship_backup():
    p = starship_config_path()
    if p.exists():
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(p, p.with_name(f"{p.name}.hyprsidius-{stamp}.bak"))


def starship_apply_preset(name):
    """Returns (ok, message)."""
    if not have("starship"):
        return False, "Starship isn't installed"
    if name not in starship_presets():
        return False, "Unknown preset"
    p = starship_config_path()
    starship_backup()
    p.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["starship", "preset", name, "-o", str(p)], capture_output=True, text=True, timeout=10)
    if r.returncode != 0:
        return False, (r.stderr.strip().splitlines() or ["starship failed"])[-1]
    return True, f"Starship now uses {name}"


def starship_apply_file(path):
    """Use a custom starship.toml. It must be valid TOML."""
    import tomllib
    try:
        with open(path, "rb") as f:
            tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        return False, f"Not a valid starship.toml: {e}"
    p = starship_config_path()
    starship_backup()
    p.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, p)
    return True, "Your starship.toml is in use"


def starship_current():
    p = starship_config_path()
    if not p.exists():
        return "Starship's default"
    try:
        first = p.read_text(errors="replace").splitlines()[:3]
    except OSError:
        return "Custom"
    return f"Custom file: {p.name}" + (f" ({first[0].lstrip('# ').strip()[:40]})" if first and first[0].startswith("#") else "")


def starship_in_shell():
    """Is 'starship init' in the shell startup files? Returns the shells that have it."""
    found = []
    for name, rel in (("fish", ".config/fish/config.fish"), ("bash", ".bashrc"), ("zsh", ".zshrc")):
        f = Path.home() / rel
        try:
            if "starship init" in f.read_text(errors="replace"):
                found.append(name)
        except OSError:
            pass
    return found
