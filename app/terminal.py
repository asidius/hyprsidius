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
    name = Path(str(src)).name
    return f"Image: {name}" if Path(name).suffix.lower() in IMAGE_EXT else f"Text file: {name}"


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


def ff_current_parts():
    """(kind, source, logo dict) for the logo in use: kind is 'default', 'builtin', 'ascii' or 'image'."""
    logo = ff_config().get("logo")
    if logo is None:
        return "default", "", {}
    if isinstance(logo, str):
        logo = {"source": logo}
    src, kind = str(logo.get("source", "")), logo.get("type", "auto")
    if not src:
        return "default", "", logo
    if kind == "builtin":
        return "builtin", src, logo
    path = Path(src).expanduser()
    if path.suffix.lower() in IMAGE_EXT:
        return "image", str(path), logo
    if path.exists() or "/" in src or path.suffix:
        return "ascii", str(path), logo
    return "builtin", src, logo  # a bare name is a builtin logo


def ff_existing():
    """Logos and images you already have: [(label, path, 'image' or 'ascii')]. Looks in fastfetch's own folder,
    the one in use now and Omarchy's branding files."""
    seen, out = set(), []

    def add(path, label=None):
        try:
            path = Path(path).expanduser()
            real = str(path.resolve())
            if real in seen or not path.is_file():
                return
        except OSError:
            return
        seen.add(real)
        kind = "image" if path.suffix.lower() in IMAGE_EXT else "ascii"
        out.append((label or path.name, str(path), kind))
    kind, src, _logo = ff_current_parts()
    if kind in ("ascii", "image"):
        add(src, f"{Path(src).name}  (in use)")
    try:
        for f in sorted(FF_DIR.rglob("*")):
            if f.is_file() and (f.suffix.lower() in IMAGE_EXT | {".txt", ".ascii"}):
                add(f)
    except OSError:
        pass
    for base in (Path.home() / ".config/omarchy/branding", Path.home() / ".local/share/omarchy",
                 Path("/usr/share/omarchy")):
        for name in ("about.txt", "screensaver.txt", "logo.txt"):
            add(base / name, f"Omarchy {name.split('.')[0]}")
    return out


def ff_logo_existing(path):
    """Use a logo or image that's already on this machine. Keeps the display method if it is the one in use."""
    kind, src, logo = ff_current_parts()
    if Path(path).suffix.lower() in IMAGE_EXT:
        same = kind == "image" and Path(src).resolve() == Path(path).resolve()
        return ff_logo_image(path, logo.get("type", "auto") if same else "auto", logo.get("width", 28) if same else 28)
    return ff_logo_ascii(path)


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
    keep = None
    if p.exists():  # starship won't overwrite a file; the copy made above is the backup, so move this one aside
        keep = p.with_name(p.name + ".hyprsidius-tmp")
        p.replace(keep)
    r = subprocess.run(["starship", "preset", name, "-o", str(p)], capture_output=True, text=True, timeout=10)
    if r.returncode != 0 or not p.exists():
        if keep:
            keep.replace(p)  # put your file back
        return False, (r.stderr.strip().splitlines() or ["starship failed"])[-1]
    if keep:
        keep.unlink(missing_ok=True)
    return True, f"Starship now uses {name}"


def starship_apply_file(path):
    """Use a custom starship.toml. It must be valid TOML."""
    import tomllib
    try:
        with open(path, "rb") as f:
            tomllib.load(f)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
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


def _has_init(paths):
    for f in paths:
        try:
            if f.is_file() and "starship init" in f.read_text(errors="replace"):
                return True
        except OSError:
            pass
    return False


def starship_in_shell():
    """Shells whose startup (yours, or Omarchy's defaults) runs 'starship init'."""
    home, found = Path.home(), []
    omarchy_bash = [p for base in (home / ".local/share/omarchy/default/bash", Path("/usr/share/omarchy/default/bash"))
                    if base.is_dir() for p in base.rglob("*")]
    fish = [home / ".config/fish/config.fish", *sorted((home / ".config/fish/conf.d").glob("*.fish"))]
    for name, files in (("fish", fish),
                        ("bash", [home / ".bashrc", home / ".bash_profile", home / ".profile", *omarchy_bash]),
                        ("zsh", [home / ".zshrc"])):
        if _has_init(files):
            found.append(name)
    return found


def starship_missing_shells():
    """Installed shells that don't start Starship, fish first. [(shell, rc file)]"""
    have_init = set(starship_in_shell())
    shells = [sh for sh in ("fish", "bash", "zsh") if sh == "bash" or have(sh)]
    return [(sh, SHELL_LINES[sh][0]) for sh in shells if sh not in have_init]


def user_shell():
    import os
    name = Path(os.environ.get("SHELL", "")).name
    return name if name in ("fish", "bash", "zsh") else "bash"


SHELL_LINES = {
    "fish": ("~/.config/fish/config.fish", "if status is-interactive\n    starship init fish | source\nend"),
    "bash": ("~/.bashrc", 'eval "$(starship init bash)"'),
    "zsh": ("~/.zshrc", 'eval "$(starship init zsh)"'),
}


def starship_add_to_shell(shell):
    """Append the start-up line to the shell's rc file (a copy is kept once). Returns (ok, message)."""
    path, line = SHELL_LINES[shell]
    f = Path(path).expanduser()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        _backup(f)
        old = f.read_text() if f.exists() else ""
        if "starship init" in old:
            return True, "Already set up"
        f.write_text(old.rstrip("\n") + ("\n\n" if old.strip() else "") + "# Starship prompt (added by Hyprsidius)\n"
                     + line + "\n")
    except OSError as e:
        return False, str(e)
    return True, f"Added to {path}. Open a new terminal to see it"


# ---------------------------------------------------------------- previews
_XTERM = ["#000000", "#cd0000", "#00cd00", "#cdcd00", "#3b78ff", "#cd00cd", "#00cdcd", "#e5e5e5",
          "#7f7f7f", "#ff0000", "#00ff00", "#ffff00", "#5c5cff", "#ff00ff", "#00ffff", "#ffffff"]


def _c256(n):
    if n < 16:
        return _XTERM[n]
    if n >= 232:
        v = 8 + (n - 232) * 10
        return f"#{v:02x}{v:02x}{v:02x}"
    n -= 16
    lv = [0, 95, 135, 175, 215, 255]
    return "#%02x%02x%02x" % (lv[n // 36], lv[(n // 6) % 6], lv[n % 6])


def ansi_to_markup(text):
    """Terminal colour codes to Pango markup, so a prompt can be shown in a label."""
    from xml.sax.saxutils import escape as esc
    fg = bg = None
    bold = ital = under = False
    out = []
    pos = 0

    def span(chunk):
        if not chunk:
            return
        attrs = []
        if fg:
            attrs.append(f'foreground="{fg}"')
        if bg:
            attrs.append(f'background="{bg}"')
        if bold:
            attrs.append('weight="bold"')
        if ital:
            attrs.append('style="italic"')
        if under:
            attrs.append('underline="single"')
        out.append(f"<span {' '.join(attrs)}>{esc(chunk)}</span>" if attrs else esc(chunk))
    for m in re.finditer(r"\x1b\[([0-9;]*)m", text):
        span(text[pos:m.start()])
        pos = m.end()
        codes = [int(x) if x else 0 for x in m[1].split(";")] or [0]
        i = 0
        while i < len(codes):
            c = codes[i]
            if c == 0:
                fg = bg = None
                bold = ital = under = False
            elif c == 1:
                bold = True
            elif c == 3:
                ital = True
            elif c == 4:
                under = True
            elif c == 22:
                bold = False
            elif 30 <= c <= 37:
                fg = _XTERM[c - 30]
            elif 90 <= c <= 97:
                fg = _XTERM[c - 82]
            elif 40 <= c <= 47:
                bg = _XTERM[c - 40]
            elif 100 <= c <= 107:
                bg = _XTERM[c - 92]
            elif c == 39:
                fg = None
            elif c == 49:
                bg = None
            elif c in (38, 48) and i + 1 < len(codes):
                if codes[i + 1] == 5 and i + 2 < len(codes):
                    col = _c256(codes[i + 2])
                    i += 2
                elif codes[i + 1] == 2 and i + 4 < len(codes):
                    col = "#%02x%02x%02x" % tuple(min(255, v) for v in codes[i + 2:i + 5])
                    i += 4
                else:
                    col = None
                if c == 38:
                    fg = col
                else:
                    bg = col
            i += 1
    span(text[pos:])
    return "".join(out)


def starship_preview(name):
    """A sample prompt for a preset as Pango markup, or ''. Uses a throwaway copy of the preset."""
    import os
    import tempfile
    if not have("starship"):
        return ""
    try:
        with tempfile.TemporaryDirectory(prefix="hyprsidius-prev-") as d:
            conf = Path(d) / "s.toml"
            r = subprocess.run(["starship", "preset", name, "-o", str(conf)], capture_output=True, timeout=8)
            if r.returncode != 0:
                return ""
            home = Path(d) / "home"
            proj = home / "projects" / "demo"
            proj.mkdir(parents=True)
            (proj / "main.py").write_text("")  # so language modules show up
            env = {**os.environ, "STARSHIP_CONFIG": str(conf), "STARSHIP_CACHE": d, "HOME": str(home),
                   "PWD": str(proj)}
            env.pop("NO_COLOR", None)
            lines = []
            for status in ("0", "1"):
                out = subprocess.run(["starship", "prompt", "--path", str(proj), "--logical-path", str(proj),
                                      "--status", status, "--terminal-width", "80"], capture_output=True,
                                     text=True, timeout=8, env=env, cwd=str(proj)).stdout
                lines.append(out.rstrip("\n"))
            return "\n".join(ansi_to_markup(l) for l in lines)
    except Exception:
        return ""


# ---------------------------------------------------------------- colours that follow the wallpaper
COLOUR_STATE = Path.home() / ".cache" / "hyprsidius" / "term-colours.json"
SS_ACCENTS = ["red", "peach", "yellow", "green", "sapphire", "lavender", "teal", "sky", "blue", "mauve", "pink",
              "maroon", "flamingo", "rosewater"]
SS_SPAN = 5   # the first six run from the wallpaper's first colour to its second, the rest reuse that range


def _rgb(c):
    m = re.search(r"([0-9a-fA-F]{6})", c or "")
    return tuple(int(m[1][i:i + 2], 16) for i in (0, 2, 4)) if m else None


WALLPAPER_USED = [None]


def _light_tone(path):
    """The average of the wallpaper's light pixels, when under 4% of it is properly coloured; else None."""
    import colorsys
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 96, 96, True)
    except Exception:
        return None
    px, n, rs = pb.get_pixels(), pb.get_n_channels(), pb.get_rowstride()
    tot = col = lit = 0
    acc = [0.0, 0.0, 0.0]
    for y in range(pb.get_height()):
        for x in range(pb.get_width()):
            i = y * rs + x * n
            r, g, b = px[i] / 255, px[i + 1] / 255, px[i + 2] / 255
            _, sat, v = colorsys.rgb_to_hsv(r, g, b)
            tot += 1
            if sat >= 0.25 and v >= 0.2:
                col += 1
            if v > 0.6:
                lit += 1
                acc[0] += r; acc[1] += g; acc[2] += b
    if not tot or col / tot >= 0.04 or lit / tot < 0.02:
        return None
    return tuple(round(c / lit * 255) for c in acc)


def wallpaper_accents():
    """(accent, second accent) as (r, g, b), from this setup's current wallpaper; None if unreadable."""
    import core
    import osdetect
    cfg = core.load_config()
    if osdetect.current(cfg) in osdetect.HYPRLAND:
        wp = core.current_wallpaper(cfg)
    else:
        import kde
        wp = kde.plasma_wallpaper()
    if not wp:
        return None
    low = _light_tone(wp)
    pal = None if low else core.palette_from_image(wp)
    WALLPAPER_USED[0] = wp
    if low:  # an almost colourless wallpaper (dark with cream lines): use its light tone, not stray colour fringes
        return low, tuple(round(x * 0.78) for x in low)
    if not pal:
        return None
    a, b = _rgb(pal[0]), _rgb(pal[1])
    if not (a and b):
        return None
    import colorsys
    ha, sa, va = colorsys.rgb_to_hsv(*[x / 255 for x in a])
    hb = colorsys.rgb_to_hsv(*[x / 255 for x in b])[0]
    d = abs(ha - hb)
    if sa > 0.15 and min(d, 1 - d) > 0.12:  # the second colour is a different family (orange wallpaper, blue second): stay close
        b = tuple(round(x * 255) for x in colorsys.hsv_to_rgb((ha + 0.07) % 1.0, sa, va))
    return a, b


def _mix(a, b, t):
    """Blend through hue (shortest way round), so orange to yellow stays warm and never goes through grey."""
    import colorsys
    ha, sa, va = colorsys.rgb_to_hsv(*[x / 255 for x in a])
    hb, sb, vb = colorsys.rgb_to_hsv(*[x / 255 for x in b])
    dh = (hb - ha + 0.5) % 1.0 - 0.5
    r = colorsys.hsv_to_rgb((ha + dh * t) % 1.0, sa + (sb - sa) * t, va + (vb - va) * t)
    return tuple(round(x * 255) for x in r)


def _hex(c):
    return "#%02x%02x%02x" % c


def colours_state():
    try:
        return json.loads(COLOUR_STATE.read_text())
    except (OSError, ValueError):
        return {}


def _ff_recolour(node, code):
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("keyColor", "outputColor") and isinstance(v, str):
                node[k] = code
            else:
                _ff_recolour(v, code)
    elif isinstance(node, list):
        for v in node:
            _ff_recolour(v, code)


def fastfetch_apply_colours(a, b):
    """Key and title colours (and a text logo's colours) from the wallpaper. Skipped without a fastfetch config."""
    if not ff_config_path().exists():
        return False
    cfg = ff_config()
    code = "38;2;%d;%d;%d" % a
    code2 = "38;2;%d;%d;%d" % b
    _backup(ff_config_path())
    _ff_recolour(cfg.get("modules", []), code)
    disp = cfg.setdefault("display", {})
    col = disp.setdefault("color", {})
    col.update({"keys": code, "title": code2, "separator": code2})
    logo = cfg.get("logo")
    if isinstance(logo, dict) and logo.get("type") != "kitty" and not str(logo.get("source", "")).lower().endswith(tuple(IMAGE_EXT)):
        logo["color"] = {"1": code, "2": code2}
    ff_config_path().write_text(json.dumps(cfg, indent=4) + "\n")
    return True


def starship_apply_colours(a, b):
    """A generated palette (the wallpaper's two colours blended across the prompt's segments). Needs a prompt
    style that already uses a palette, like the default one. Returns False if it doesn't."""
    p = starship_config_path()
    if not p.exists():
        return False
    text = p.read_text(errors="replace")
    st = colours_state()
    m = re.search(r"(?m)^palette\s*=\s*['\"]([^'\"]+)['\"]", text)
    if not m:
        return False
    orig = st.get("starship_palette") if m[1] == "hyprsidius" else m[1]
    base = {}
    tm = re.search(r"(?ms)^\[palettes\.%s\]\s*\n(.*?)(?=^\[|\Z)" % re.escape(orig or ""), text)
    for ln in (tm[1] if tm else "").splitlines():
        kv = re.match(r"\s*(\w+)\s*=\s*['\"](#[0-9a-fA-F]{6})['\"]", ln)
        if kv:
            base[kv[1]] = kv[2]
    if not base:
        return False
    for i, k in enumerate(SS_ACCENTS):
        if k in base:
            base[k] = _hex(_mix(a, b, (i % (SS_SPAN + 1)) / SS_SPAN))
    text = re.sub(r"(?ms)^\[palettes\.hyprsidius\]\s*\n.*?(?=^\[|\Z)", "", text).rstrip() + "\n"
    text = re.sub(r"(?m)^palette\s*=.*$", "palette = 'hyprsidius'", text, count=1)
    block = "\n[palettes.hyprsidius]\n" + "".join(f'{k} = "{v}"\n' for k, v in base.items())
    _backup(p)
    p.write_text(text + block)
    st["starship_palette"] = orig
    COLOUR_STATE.parent.mkdir(parents=True, exist_ok=True)
    COLOUR_STATE.write_text(json.dumps(st))
    return True


def sync_colours():
    """Re-colour fastfetch and Starship from the wallpaper. Returns (ok, message)."""
    acc = wallpaper_accents()
    if not acc:
        return False, "Couldn't read the wallpaper's colours"
    done = [n for n, f in (("fastfetch", fastfetch_apply_colours), ("Starship", starship_apply_colours)) if f(*acc)]
    return (True, "Recoloured " + " and ".join(done) + " from " + _hex(acc[0]) + " to " + _hex(acc[1]) + " (" + str(WALLPAPER_USED[0]).rsplit("/", 1)[-1] + ")") if done else (False, "Nothing to recolour: no fastfetch config, and the prompt style has no palette")


def restore_colours():
    """Put Starship back on the palette it had before; fastfetch colours stay until you pick a logo or restore its backup."""
    p, st = starship_config_path(), colours_state()
    if p.exists() and st.get("starship_palette"):
        t = re.sub(r"(?m)^palette\s*=.*$", "palette = '%s'" % st["starship_palette"], p.read_text(errors="replace"), count=1)
        t = re.sub(r"(?ms)^\[palettes\.hyprsidius\]\s*\n.*?(?=^\[|\Z)", "", t).rstrip() + "\n"
        p.write_text(t)


def set_follow_colours(on):
    import core
    cfg = core.load_config()
    cfg["term_colours"] = bool(on)
    core.save_config(cfg)
    import osdetect
    if osdetect.current(cfg) not in osdetect.HYPRLAND:
        import kde
        kde._units(kde.watcher_needed(cfg))
    if on:
        return sync_colours()
    restore_colours()
    return True, "Starship is back on its own colours"
