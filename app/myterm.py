"""'My terminal setup': your kitty, fish, Starship, fastfetch and btop look, saved from one PC and applied on
any other (Omarchy, CachyOS, Bazzite). The configs that ship with Hyprsidius are PT Dev's own; logos and
pictures aren't in the public repo, so 'Save this PC's setup' (or an exported file) carries those."""

import shlex
import shutil
import tarfile
import time
from pathlib import Path

from core import APP_DIR, CONFIG_DIR, XDG_CONFIG

BUNDLED = APP_DIR / "themes" / "my-terminal" / "config"
SAVED = CONFIG_DIR / "terminal-profile" / "config"
BACKUPS = CONFIG_DIR / "terminal-backups"
FONT = "SpaceMono Nerd Font"
# what makes up the setup, relative to ~/.config (folders are copied whole)
PARTS = ["fish/config.fish", "fish/conf.d", "fish/functions", "starship.toml", "kitty", "fastfetch",
         "btop/btop.conf", "btop/themes"]
SKIP_SUFFIX = (".hyprsidius-bak", ".bak", "~")


def source():
    """Your saved profile if there is one, else the one bundled with Hyprsidius."""
    return SAVED if SAVED.exists() and any(SAVED.iterdir()) else BUNDLED


def describe():
    if source() == SAVED:
        try:
            when = time.strftime("%d %b %Y, %H:%M", time.localtime((SAVED.parent / "saved").stat().st_mtime))
        except OSError:
            when = "earlier"
        return f"Saved from a PC on {when} (includes your logos and pictures)"
    return "Your setup as built into Hyprsidius (no logo pictures: save or import to bring those)"


def _copy_tree(src, dst):
    """Copy a file or folder, following links (Omarchy links its themes) and skipping backups."""
    if src.is_dir():
        for f in src.rglob("*"):
            if f.is_file() and not f.name.endswith(SKIP_SUFFIX):
                out = dst / f.relative_to(src)
                out.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copyfile(f, out)  # reads through links
                except OSError:
                    pass
    elif src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)


def save_from_this_pc():
    """Copy this PC's terminal files into Hyprsidius's saved profile. Returns (ok, message)."""
    if SAVED.exists():
        shutil.rmtree(SAVED)
    SAVED.mkdir(parents=True)
    n = 0
    for part in PARTS:
        src = XDG_CONFIG / part
        if src.exists():
            _copy_tree(src, SAVED / part)
            n += 1
    (SAVED.parent / "saved").write_text(time.strftime("%Y-%m-%d %H:%M:%S\n"))
    return (True, "Saved this PC's terminal setup") if n else (False, "No terminal configs found on this PC")


def export(path):
    src = source()
    with tarfile.open(path, "w:gz") as t:
        t.add(src, arcname="config")
    return True, f"Exported to {Path(path).name}"


def import_file(path):
    """Load an exported setup. Only plain files and folders inside it are used."""
    try:
        t = tarfile.open(path, "r:*")
    except (OSError, tarfile.TarError):
        return False, "Not a Hyprsidius terminal setup file"
    with t:
        members = [m for m in t.getmembers() if (m.isfile() or m.isdir()) and m.name.startswith("config")
                   and ".." not in Path(m.name).parts and not Path(m.name).is_absolute()]
        if not any(m.isfile() for m in members):
            return False, "That file has no terminal setup in it"
        if SAVED.exists():
            shutil.rmtree(SAVED)
        SAVED.parent.mkdir(parents=True, exist_ok=True)
        t.extractall(SAVED.parent, members=members, filter="data")
    (SAVED.parent / "saved").write_text(time.strftime("%Y-%m-%d %H:%M:%S\n"))
    return True, "Setup loaded. Press Apply to use it on this PC"


def fixup():
    """After copying: make the setup work on this PC (missing fish, logo, btop theme)."""
    import re
    k = XDG_CONFIG / "kitty" / "kitty.conf"
    if k.exists():
        t = k.read_text()
        fish = shutil.which("fish") or ("/home/linuxbrew/.linuxbrew/bin/fish"
                                        if Path("/home/linuxbrew/.linuxbrew/bin/fish").exists() else None)
        t = re.sub(r"(?m)^shell\s+\S+.*$", f"shell {fish}" if fish else "shell .", t)
        k.write_text(t)
    ff = XDG_CONFIG / "fastfetch" / "config.jsonc"
    if ff.exists():
        from terminal import ff_config, ff_write_logo
        logo = ff_config().get("logo")
        src = logo.get("source") if isinstance(logo, dict) else None
        if src and ("/" in src or "." in src) and not Path(src).expanduser().exists():
            ff_write_logo(None)  # picture not on this PC: use the distro logo
    b = XDG_CONFIG / "btop" / "btop.conf"
    if b.exists():
        t = b.read_text()
        m = re.search(r'(?m)^color_theme\s*=\s*"([^"]*)"', t)
        if m and m[1] not in ("Default", "TTY") and not (XDG_CONFIG / "btop" / "themes" / f"{m[1]}.theme").exists():
            b.write_text(t.replace(m[0], 'color_theme = "Default"'))


def apply_script(os_key):
    """One bash script: install fish, Starship, fastfetch, kitty and the font, back up the current files,
    copy the setup in and adjust it to this PC."""
    from osdetect import BAZZITE, pkg_manager
    src = source()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bk = BACKUPS / stamp
    bin_ = Path.home() / ".local/bin/hyprsidius"
    hs = shlex.quote(str(bin_)) if bin_.exists() else f"python3 {shlex.quote(str(APP_DIR / 'main.py'))}"
    q = shlex.quote
    pm = pkg_manager()
    out = ["set -u", "say(){ printf '\\n\\033[1;97m:: %s\\033[0m\\n' \"$*\"; }",
           "warn(){ printf '\\033[1;33m  !!\\033[0m %s\\n' \"$*\"; }"]
    out.append("say 'Programs and font'")
    if pm == "pacman":
        out.append("sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm fish starship fastfetch "
                   "kitty btop ttf-space-mono-nerd || warn 'some packages failed'")
    else:
        if os_key == BAZZITE or pm == "rpm-ostree":
            out += ['BREW="$(command -v brew || echo /home/linuxbrew/.linuxbrew/bin/brew)"',
                    '[ -x "$BREW" ] && { for p in fish starship fastfetch btop; do command -v $p >/dev/null || "$BREW" install $p; done; } '
                    '|| warn "Homebrew missing: install fish, starship, fastfetch yourself"',
                    "command -v kitty >/dev/null || warn 'kitty is missing: install it from the Apps page (needs a reboot on Bazzite)'"]
        elif pm == "dnf":
            out.append("sudo dnf install -y fish starship fastfetch kitty btop || warn 'some packages failed'")
        out += [f'fc-list | grep -qi {q(FONT)} || {{ d="$HOME/.local/share/fonts/NerdFonts/SpaceMono"; mkdir -p "$d"; '
                't="$(mktemp)"; curl -fsSL https://github.com/ryanoasis/nerd-fonts/releases/latest/download/SpaceMono.tar.xz '
                '-o "$t" && tar -xJf "$t" -C "$d" && fc-cache -f "$d" >/dev/null; rm -f "$t"; }']
    out += ["say 'Backing up your current files'", f"mkdir -p {q(str(bk))}"]
    for part in PARTS:
        p = XDG_CONFIG / part
        out.append(f"[ -e {q(str(p))} ] && mkdir -p {q(str((bk / part).parent))} && cp -rL {q(str(p))} {q(str(bk / part))}")
    noir = XDG_CONFIG / "fish/conf.d/noirglass.fish"
    out += [f"echo '  kept in {bk}'",
            "say 'Applying your setup'",
            # Noir Glass's fish file prints its own fastfetch and colours: yours replaces it (it's in the backup)
            f"rm -f {q(str(noir))}",
            f"cp -r --remove-destination {q(str(src))}/. {q(str(XDG_CONFIG))}/",
            f"{hs} --myterm-fixup || warn 'adjusting for this PC failed'",
            "command -v fish >/dev/null && fish -c 'set -U fish_greeting \"\"' 2>/dev/null",
            f"{hs} --mangohud-conf >/dev/null 2>&1",
            "say 'Done. Open a new kitty window to see it.'"]
    return "\n".join(out) + "\n"


def apply(os_key):
    from core import run_in_terminal
    p = Path.home() / ".cache/hyprsidius/my-terminal.sh"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(apply_script(os_key))
    return run_in_terminal(f"bash {shlex.quote(str(p))}; echo; read -r -p 'Press Enter to close. ' _")


def latest_backup():
    try:
        return sorted(p for p in BACKUPS.iterdir() if p.is_dir())[-1]
    except (OSError, IndexError):
        return None


def restore_backup():
    b = latest_backup()
    if not b:
        return False, "No backup yet"
    for f in b.rglob("*"):
        if f.is_file():
            dst = XDG_CONFIG / f.relative_to(b)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dst)
    return True, f"Put back the files from {b.name}"
