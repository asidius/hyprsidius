"""KDE Plasma (CachyOS KDE and Bazzite): Noir Glass 1.6.6, your apps, and window border settings."""

import re
import shlex
import shutil
import subprocess
from pathlib import Path

from core import THEMES_DIR, XDG_CONFIG, load_config, palette_from_image, save_config
from osdetect import BAZZITE

DATA = Path.home() / ".local/share"
KWINRC = XDG_CONFIG / "kwinrc"
R = "Round-Corners"


# ---------------------------------------------------------------- Noir Glass
USER_THEMES = DATA / "hyprsidius" / "user-themes"   # newer Noir Glass zips you load; they win over the bundled one


def _edition(os_key):
    return "noirglass-kde-bazzite" if os_key == BAZZITE else "noirglass-kde-cachy"


def theme_dir(os_key):
    mine = USER_THEMES / _edition(os_key)
    return mine if (mine / "install.sh").exists() else THEMES_DIR / _edition(os_key)


def theme_version(d):
    try:
        m = re.search(r"Noir Glass v?([0-9][0-9.]*)", (Path(d) / "README.md").read_text(errors="replace"))
        return m[1] if m else "?"
    except OSError:
        return "?"


def import_zip(path, os_key):
    """Use a Noir Glass zip you downloaded instead of the bundled version. Returns (ok, message)."""
    import tempfile
    import zipfile
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile):
        return False, "Not a zip file"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for m in z.infolist():
            dest = (root / m.filename).resolve()
            if root not in dest.parents and dest != root:
                return False, "The zip has unsafe paths; not used"
        z.extractall(root)
        inst = sorted(root.rglob("install.sh"), key=lambda p: len(p.parts))
        if not inst or not (inst[0].parent / "kde").is_dir():
            return False, "That zip isn't a Noir Glass KDE theme (no install.sh and kde folder)"
        src = inst[0].parent
        baz = (src / "bash").is_dir() or "Bazzite" in (src / "install.sh").read_text(errors="replace")[:400]
        if baz != (os_key == BAZZITE):
            return False, ("That's the Bazzite edition" if baz else "That's the CachyOS edition") + \
                ", but this PC needs the other one"
        dst = USER_THEMES / _edition(os_key)
        if dst.exists():
            shutil.rmtree(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst)
        for f in list(dst.glob("*.sh")) + list(dst.glob("bin/*")):
            f.chmod(0o755)
    return True, f"Noir Glass {theme_version(dst)} loaded. Press Install to use it"


def drop_import(os_key):
    d = USER_THEMES / _edition(os_key)
    if d.exists():
        shutil.rmtree(d)


def noirglass_installed():
    return (DATA / "aurorae/themes/NoirGlass").is_dir() and (DATA / "plasma/desktoptheme/NoirGlass").is_dir()


def install_noirglass(os_key, panels=True, lock=True, login=True, pkgs=True):
    from core import run_in_terminal
    d = theme_dir(os_key)
    flags = [f for f, on in (("--no-panels", not panels), ("--stock-lock", not lock), ("--no-login", not login),
                             ("--no-pkgs", not pkgs)) if on]
    tail = ("echo; echo 'Bazzite: if packages were layered, reboot, then press Install again in Hyprsidius "
            "to switch the blur and corner effects on.'" if os_key == BAZZITE else "true")
    return run_in_terminal(f"cd {shlex.quote(str(d))} && bash ./install.sh {' '.join(flags)}; {tail}; echo; "
                           "echo 'Log out and back in once.'; read -r -p 'Press Enter to close. ' _")


def uninstall_noirglass(os_key):
    from core import run_in_terminal
    d = theme_dir(os_key)
    return run_in_terminal(f"cd {shlex.quote(str(d))} && bash ./uninstall.sh; echo; "
                           "read -r -p 'Log out and back in. Press Enter to close. ' _")


# ---------------------------------------------------------------- apps
# id, name, summary, how to check it's there
KDE_APPS = [
    ("discord", "Discord", "Chat and voice", ["discord", "Discord"], ["com.discordapp.Discord"]),
    ("helium", "Helium", "Chromium-based browser with ad-blocking", ["helium", "helium-browser"], []),
    ("spotify", "Spotify", "Music. spotify-launcher on CachyOS, the Flathub app on Bazzite",
     ["spotify-launcher", "spotify"], ["com.spotify.Client"]),
    ("starship", "Starship", "Shell prompt", ["starship"], []),
    ("kitty", "kitty", "Terminal", ["kitty"], []),
    ("fastfetch", "fastfetch", "System info in the terminal", ["fastfetch"], []),
    ("luciole", "Luciole", "Noctalia's Wayland file manager (Arch repos only; not packaged for Fedora)",
     ["luciole"], []),
]

ARCH_PKGS = {"discord": "discord", "spotify": "spotify-launcher", "starship": "starship", "kitty": "kitty",
             "fastfetch": "fastfetch", "luciole": "luciole"}
ARCH_AUR = {"helium": "helium-browser-bin"}
BAZ_FLATPAK = {"discord": "com.discordapp.Discord", "spotify": "com.spotify.Client"}
BAZ_BREW = {"starship": "starship", "fastfetch": "fastfetch"}
BAZ_LAYER = {"kitty": "kitty", "helium": "helium-bin"}


def app_installed(a):
    _id, _n, _s, bins, flatpaks = a
    if any(shutil.which(b) for b in bins):
        return True
    if any(Path(p).exists() for b in bins for p in (f"/home/linuxbrew/.linuxbrew/bin/{b}",)):
        return True
    if flatpaks and shutil.which("flatpak"):
        try:
            out = subprocess.run(["flatpak", "list", "--app", "--columns=application"], capture_output=True,
                                 text=True, timeout=10).stdout.split()
            return any(f in out for f in flatpaks)
        except Exception:
            pass
    return False


def apps_script(ids, os_key):
    """One bash script that installs the chosen apps the right way for this system."""
    ids = list(ids)
    q = lambda xs: " ".join(shlex.quote(x) for x in xs)
    out = ["set -u", "say(){ printf '\\n\\033[1;97m:: %s\\033[0m\\n' \"$*\"; }",
           "warn(){ printf '\\033[1;33m  !!\\033[0m %s\\n' \"$*\"; }"]
    if os_key == BAZZITE:
        fp = [BAZ_FLATPAK[i] for i in ids if i in BAZ_FLATPAK]
        br = [BAZ_BREW[i] for i in ids if i in BAZ_BREW]
        ly = [BAZ_LAYER[i] for i in ids if i in BAZ_LAYER]
        if fp:
            out += ["say 'Flathub apps'", f"flatpak install -y --user flathub {q(fp)} || warn 'flatpak failed'"]
        if br:
            out += ["say 'Homebrew (no reboot needed)'",
                    'BREW="$(command -v brew || echo /home/linuxbrew/.linuxbrew/bin/brew)"',
                    f'[ -x "$BREW" ] && {{ "$BREW" install {q(br)} || warn "brew failed"; }} || warn "Homebrew missing"']
        if ly:
            if "helium-bin" in ly:
                out += ["say 'Helium repository (COPR imput/helium)'",
                        'FV="$(rpm -E %fedora)"',
                        'f=/etc/yum.repos.d/_copr_imput-helium.repo',
                        '[ -f "$f" ] || { t="$(mktemp)"; curl -fsSL "https://copr.fedorainfracloud.org/coprs/imput/helium/repo/'
                        'fedora-$FV/imput-helium-fedora-$FV.repo" -o "$t" && sudo install -m644 '
                        '"$t" "$f"; rm -f "$t"; }']
            out += ["say 'System packages (rpm-ostree; one reboot to use them)'",
                    f"sudo rpm-ostree install --idempotent --allow-inactive {q(ly)} && "
                    "echo 'Reboot to finish installing these.' || warn 'rpm-ostree failed'"]
        if "luciole" in ids:
            out.append("warn 'Luciole has no Fedora package; skipped. Dolphin is the file manager on KDE.'")
    else:
        repo = [ARCH_PKGS[i] for i in ids if i in ARCH_PKGS]
        aur = [ARCH_AUR[i] for i in ids if i in ARCH_AUR]
        if repo:
            out += ["say 'Official repos'", f"sudo pacman -S --needed --noconfirm {q(repo)} || warn 'pacman failed'"]
        if aur:
            out += ["say 'AUR'",
                    'AUR=""; command -v paru >/dev/null && AUR=paru; [ -z "$AUR" ] && command -v yay >/dev/null && AUR=yay',
                    '[ -z "$AUR" ] && sudo pacman -S --needed --noconfirm paru && AUR=paru',
                    f'[ -n "$AUR" ] && {{ $AUR -S --needed --noconfirm {q(aur)} || warn "AUR install failed"; }} '
                    '|| warn "no AUR helper"']
    out.append("say 'Done'")
    return "\n".join(out)


def install_apps(ids, os_key):
    from core import run_in_terminal
    p = Path.home() / ".cache/hyprsidius/kde-apps.sh"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(apps_script(ids, os_key))
    return run_in_terminal(f"bash {shlex.quote(str(p))}; echo; read -r -p 'Press Enter to close. ' _")


# ---------------------------------------------------------------- borders (KDE Rounded Corners effect)
BORDER_DEFAULTS = {"active_color": "#a0a0a6", "active_alpha": 230, "active_width": 2,
                   "inactive_color": "#ffffff", "inactive_alpha": 28, "inactive_width": 1,
                   "radius": 12, "follow_wallpaper": False}
KEYS = {"active_color": "OutlineColor", "active_alpha": "ActiveOutlineAlpha", "active_width": "OutlineThickness",
        "inactive_color": "InactiveOutlineColor", "inactive_alpha": "InactiveOutlineAlpha",
        "inactive_width": "InactiveOutlineThickness"}


def _read_group(path, group):
    vals, cur = {}, None
    try:
        for line in Path(path).read_text(errors="replace").splitlines():
            m = re.match(r"^\[(.+)\]$", line.strip())
            if m:
                cur = m[1]
            elif cur == group and "=" in line:
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip()
    except OSError:
        pass
    return vals


def _hex(rgb):
    try:
        r, g, b = (int(x) for x in rgb.split(",")[:3])
        return "#%02x%02x%02x" % (r, g, b)
    except ValueError:
        return None


def _rgb(hexs):
    h = hexs.lstrip("#")
    return ",".join(str(int(h[i:i + 2], 16)) for i in (0, 2, 4))


def borders_current():
    """What kwinrc says now, falling back to Noir Glass's values."""
    v = _read_group(KWINRC, R)
    cfg = load_config().get("kde_borders", {})
    out = dict(BORDER_DEFAULTS)
    out.update({k: cfg[k] for k in cfg if k in out})
    for k, key in KEYS.items():
        if key in v:
            out[k] = _hex(v[key]) if k.endswith("color") else int(float(v[key]))
            if out[k] is None:
                out[k] = BORDER_DEFAULTS[k]
    if "Size" in v:
        out["radius"] = int(float(v["Size"]))
    return out


def _kw(key, value):
    subprocess.run(["kwriteconfig6", "--file", "kwinrc", "--group", R, "--key", key, str(value)], check=False)


def reconfigure_kwin():
    for cmd in (["gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", "/KWin",
                 "--method", "org.kde.KWin.reconfigure"],
                ["qdbus6", "org.kde.KWin", "/KWin", "reconfigure"], ["qdbus-qt6", "org.kde.KWin", "/KWin", "reconfigure"]):
        if shutil.which(cmd[0]) and subprocess.run(cmd, capture_output=True).returncode == 0:
            return True
    return False


def apply_borders(b):
    """Write the border settings to KWin and reload it. Returns (ok, message)."""
    if not shutil.which("kwriteconfig6"):
        return False, "kwriteconfig6 not found (is this KDE Plasma 6?)"
    _kw("ActiveOutlineUseCustom", "true")
    _kw("InactiveOutlineUseCustom", "true")
    for k, key in KEYS.items():
        _kw(key, _rgb(b[k]) if k.endswith("color") else int(b[k]))
    _kw("Size", int(b["radius"]))
    _kw("InactiveCornerRadius", int(b["radius"]))
    subprocess.run(["kwriteconfig6", "--file", "kwinrc", "--group", "Plugins", "--key",
                    "kwin4_effect_shapecornersEnabled", "true"], check=False)
    cfg = load_config()
    cfg["kde_borders"] = dict(b)
    save_config(cfg)
    ok = reconfigure_kwin()
    return True, "Borders updated" if ok else "Saved. Log out and in to see it (KWin didn't answer)"


def plasma_wallpaper():
    """The desktop wallpaper's image file from Plasma's config, or None."""
    for f in sorted(XDG_CONFIG.glob("plasma-*-appletsrc")):
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        for m in re.finditer(r"^Image=(.+)$", text, re.M):
            p = m[1].strip()
            p = re.sub(r"^file://", "", p)
            path = Path(p).expanduser()
            if path.is_dir():  # a wallpaper package: take its biggest image
                imgs = sorted((x for x in path.glob("contents/images*/*") if x.is_file()),
                              key=lambda x: x.stat().st_size, reverse=True)
                if imgs:
                    return str(imgs[0])
            elif path.is_file():
                return str(path)
    return None


def _to_hex(rgba):
    m = re.match(r"rgba\(([0-9a-f]{6})", rgba or "")
    return "#" + m[1] if m else None


def borders_from_wallpaper(b=None):
    """The current borders with colours taken from the wallpaper. None if it can't be read."""
    wp = plasma_wallpaper()
    pal = palette_from_image(wp) if wp else None
    if not pal:
        return None
    b = dict(b or borders_current())
    b["active_color"] = _to_hex(pal[0]) or b["active_color"]
    b["inactive_color"] = _to_hex(pal[2]) or b["inactive_color"]
    return b


# follow the wallpaper: a systemd user path unit watches Plasma's config and re-colours the borders
UNIT_DIR = XDG_CONFIG / "systemd/user"
PATH_UNIT = UNIT_DIR / "hyprsidius-kde-borders.path"
SVC_UNIT = UNIT_DIR / "hyprsidius-kde-borders.service"


def _units(on):
    run = lambda *a: subprocess.run(["systemctl", "--user", *a], capture_output=True)
    if not on:
        run("disable", "--now", PATH_UNIT.name)
        PATH_UNIT.unlink(missing_ok=True)
        SVC_UNIT.unlink(missing_ok=True)
        run("daemon-reload")
        return
    UNIT_DIR.mkdir(parents=True, exist_ok=True)
    watch = "\n".join(f"PathChanged={f}" for f in
                      (sorted(XDG_CONFIG.glob("plasma-*-appletsrc")) or [XDG_CONFIG / "plasma-org.kde.plasma.desktop-appletsrc"]))
    PATH_UNIT.write_text(f"[Unit]\nDescription=Hyprsidius: colours follow the KDE wallpaper\n\n"
                         f"[Path]\n{watch}\n\n[Install]\nWantedBy=default.target\n")
    SVC_UNIT.write_text(f"[Unit]\nDescription=Hyprsidius: colours from the wallpaper\n\n[Service]\n"
                        f"Type=oneshot\nExecStartPre=/bin/sleep 1\n"
                        f"ExecStart={Path.home() / '.local/bin/hyprsidius'} --kde-borders-sync\n")
    run("daemon-reload")
    run("enable", "--now", PATH_UNIT.name)


def watcher_needed(cfg=None):
    cfg = cfg or load_config()
    return bool(cfg.get("kde_borders", {}).get("follow_wallpaper") or cfg.get("term_colours"))


def set_follow_wallpaper(on):
    cfg = load_config()
    b = dict(BORDER_DEFAULTS, **cfg.get("kde_borders", {}))
    b["follow_wallpaper"] = bool(on)
    cfg["kde_borders"] = b
    save_config(cfg)
    _units(watcher_needed(cfg))
    if not on:
        return True, "Borders keep the colours you set"
    return sync_from_wallpaper()


def sync_from_wallpaper():
    b = borders_from_wallpaper()
    if not b:
        return False, "Couldn't read the wallpaper's colours"
    b["follow_wallpaper"] = load_config().get("kde_borders", {}).get("follow_wallpaper", False)
    return apply_borders(b)
