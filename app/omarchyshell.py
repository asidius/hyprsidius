"""Omarchy's shell (Quickshell bar, app launcher, menus, notifications, lock) on CachyOS Hyprland, in place of
Noctalia. Omarchy's own files are cloned from github.com/basecamp/omarchy at a release tag into a folder of
Hyprsidius's (not ~/.local/share/omarchy, so this PC is never mistaken for Omarchy). Quickshell comes from
Omarchy's package repo, added last in pacman.conf so it never overrides CachyOS or Arch packages.
Noctalia is switched off by commenting out its start lines (marked, so switching back restores them)."""

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from core import HYPR_DIR, RULES_FILE, XDG_CONFIG, command, current_wallpaper, load_config, run_in_terminal, save_config
from osdetect import SHELL_COPY as DIR

REPO = "basecamp/omarchy"
FALLBACK_TAG = "v4.6.0"
KEY = "68B3537F39A313B3E574D06777193F152BDBE6A6"
STATE = Path.home() / ".local/state/omarchy"
MARK = "[hyprsidius-off] "
THEMES = ["gruvbox", "tokyo-night", "catppuccin", "everforest", "kanagawa", "nord", "rose-pine", "matte-black",
          "ristretto", "ethereal", "hackerman", "miasma", "flexoki-light", "catppuccin-latte"]


def themes():
    """Themes in the downloaded copy (all of Omarchy's), else the usual ones."""
    have = sorted(p.parent.name for p in (DIR / "themes").glob("*/colors.toml"))
    return [t for t in THEMES if t in have] + [t for t in have if t not in THEMES] if have else THEMES
# Omarchy's own shell keys (bindings/utilities.lua). Your own keybinds in Hyprsidius still win.
BINDS = [("SUPER + SPACE", "Omarchy menu", "omarchy-menu toggle root"),
         ("SUPER + ALT + SPACE", "Apps", "omarchy-shell omarchy.dock apps"),
         ("SUPER + ESCAPE", "System menu", "omarchy-menu toggle system"),
         ("SUPER + K", "Keybindings", "omarchy-menu toggle learn.keybindings"),
         ("SUPER + CTRL + SPACE", "Background switcher", "omarchy-menu toggle background"),
         ("SUPER + SHIFT + CTRL + SPACE", "Theme menu", "omarchy-menu toggle theme"),
         ("SUPER + CTRL + E", "Emojis", "omarchy-shell shell toggle omarchy.emojis"),
         ("SUPER + CTRL + C", "Capture menu", "omarchy-menu toggle capture"),
         ("SUPER + SHIFT + SPACE", "Toggle the bar", "omarchy-toggle-bar"),
         ("SUPER + comma", "Last notification", "omarchy-shell notifications act"),
         ("SUPER + SHIFT + comma", "Dismiss all notifications", "omarchy-shell notifications dismissAll"),
         ("SUPER + SHIFT + ALT + comma", "Notification history", "omarchy-shell notifications showHistory")]
DEPS = ["git", "jq", "socat", "inotify-tools", "brightnessctl", "wl-clipboard", "libnotify", "ffmpegthumbnailer",
        "imagemagick", "grim", "slurp", "hyprpicker", "gum", "python-gobject", "qt6-base", "qt6-declarative",
        "qt6-multimedia", "qt6-svg", "qt6-wayland", "qt6-imageformats", "ttf-jetbrains-mono-nerd",
        "woff2-font-awesome", "fontconfig", "wireplumber"]


def installed():
    return (DIR / "shell" / "shell.qml").exists()


def active(cfg=None):
    return bool((cfg or load_config()).get("omarchy_shell"))


def installed_tag():
    try:
        return subprocess.run(["git", "-C", str(DIR), "describe", "--tags", "--exact-match"], capture_output=True,
                              text=True, timeout=5).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def latest_tag(timeout=6):
    from core import _gh
    try:
        tags = json.loads(_gh(f"https://api.github.com/repos/{REPO}/tags?per_page=50",
                              "application/vnd.github+json", timeout))
        v = lambda s: tuple(int(x) for x in re.findall(r"\d+", s))
        good = sorted((t["name"] for t in tags if re.fullmatch(r"v4\.\d+\.\d+", t["name"])), key=v)
        return good[-1] if good else FALLBACK_TAG
    except Exception:
        return FALLBACK_TAG


def theme_name():
    try:
        return (STATE / "current/theme.name").read_text().strip()
    except OSError:
        return None


def shell_running():
    return subprocess.run(["pgrep", "-f", f"quickshell.*{DIR}/shell"], capture_output=True).returncode == 0


# ---------------------------------------------------------------- Noctalia
def noctalia_packages():
    try:
        out = subprocess.run(["pacman", "-Qq"], capture_output=True, text=True, timeout=10).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return []
    return [p for p in out if "noctalia" in p]


def noctalia_running():
    return subprocess.run(["pgrep", "-f", "noctalia"], capture_output=True).returncode == 0


def _config_files():
    files = [f for f in HYPR_DIR.rglob("*") if f.is_file() and f.suffix in (".lua", ".conf")
             and f != RULES_FILE and "noirglass" not in f.parts]
    return sorted(files)


def _comment(f):
    return "--" if f.suffix == ".lua" else "#"


def _is_start_line(line):
    """A single complete statement that starts Noctalia (not a bind, not part of a multi-line block)."""
    s = line.strip()
    if "noctalia" not in s.lower() or s.startswith(("--", "#")):
        return False
    if s.count("(") != s.count(")"):
        return False  # part of a larger statement: commenting one line would break the file
    if "bind" in s.lower() or "ipc" in s.lower():
        return False  # keys calling Noctalia: Hyprsidius frees those keys for Omarchy's instead
    return bool(re.search(r"exec|hyprland\.start|^\s*(qs|quickshell|noctalia)", s))


def noctalia_start_lines():
    found = []
    for f in _config_files():
        try:
            for i, ln in enumerate(f.read_text(errors="replace").splitlines()):
                if _is_start_line(ln):
                    found.append((f, i, ln.strip()))
        except OSError:
            pass
    return found


def noctalia_off():
    """Comment out Noctalia's start lines (a copy of each file is kept once), stop its user services and itself."""
    n = 0
    for f in _config_files():
        try:
            lines = f.read_text(errors="replace").splitlines(keepends=True)
        except OSError:
            continue
        changed = False
        for i, ln in enumerate(lines):
            if _is_start_line(ln):
                lead = ln[:len(ln) - len(ln.lstrip())]
                lines[i] = f"{lead}{_comment(f)} {MARK}{ln.lstrip()}"
                changed = True
                n += 1
        if changed:
            bak = f.with_name(f.name + ".pre-omarchy-shell")
            if not bak.exists():
                shutil.copy2(f, bak)
            f.write_text("".join(lines))
    units = subprocess.run(["systemctl", "--user", "list-unit-files", "--no-legend", "noctalia*"],
                           capture_output=True, text=True).stdout.split()
    for u in [u for u in units if u.startswith("noctalia")]:
        subprocess.run(["systemctl", "--user", "disable", "--now", u], capture_output=True)
        n += 1
    subprocess.run(["pkill", "-f", "noctalia"], capture_output=True)
    return n


def noctalia_on():
    """Undo noctalia_off: uncomment the marked lines and start Noctalia again if it's installed."""
    for f in _config_files():
        try:
            t = f.read_text(errors="replace")
        except OSError:
            continue
        pat = re.compile(r"(?m)^(\s*)(?:--|#) " + re.escape(MARK))
        if pat.search(t):
            f.write_text(pat.sub(r"\1", t))
    if noctalia_packages() and not noctalia_running():
        exe = shutil.which("noctalia-shell")
        cmd = [exe] if exe else ["qs", "-c", "noctalia-shell"]
        try:
            subprocess.Popen(cmd, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError:
            pass


# ---------------------------------------------------------------- Hyprland lines (in Hyprsidius's rules file)
def lua_lines(cfg):
    if not cfg.get("omarchy_shell") or not installed():
        return []
    from core import lua_q
    d = str(DIR)
    out = ["-- Omarchy's shell (bar, launcher, menus) in place of Noctalia",
           f"pcall(hl.env, \"OMARCHY_PATH\", {lua_q(d)})",
           "pcall(function()",
           "  local p = os.getenv(\"PATH\") or \"/usr/local/bin:/usr/bin\"",
           f"  if not p:find({lua_q(d + '/bin')}, 1, true) then hl.env(\"PATH\", {lua_q(d + '/bin:')} .. p) end",
           "end)",
           f"pcall(hl.on, \"hyprland.start\", function() hl.exec_cmd({lua_q(launch_cmd())}) end)"]
    for key, desc, cmd in BINDS:
        full = f"env OMARCHY_PATH={shlex.quote(d)} PATH={shlex.quote(d + '/bin')}:$PATH {cmd}"
        out.append(f"hs_try({lua_q('free ' + key)}, hl.unbind, {lua_q(key)})")
        out.append(f"hs_try({lua_q('Omarchy shell ' + key)}, hl.bind, {lua_q(key)}, "
                   f"hl.dsp.exec_cmd({lua_q(full)}), {{ description = {lua_q(desc)} }})")
    return out + [""]


def launch_cmd():
    d = shlex.quote(str(DIR))
    return f"env OMARCHY_PATH={d} PATH={d}/bin:$PATH {d}/bin/omarchy-launch-shell"


# ---------------------------------------------------------------- install / switch / remove (terminal scripts)
def _seed_theme(theme):
    """colors.toml is all the shell needs from a theme; the wallpaper you have now becomes its background."""
    cur = STATE / "current"
    cur.mkdir(parents=True, exist_ok=True)
    src = DIR / "themes" / theme
    if not (src / "colors.toml").exists():
        return False
    dst = cur / "theme"
    if dst.is_symlink() or dst.is_file():
        dst.unlink()
    elif dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    (cur / "theme.name").write_text(theme + "\n")
    wp = current_wallpaper()
    bgs = dst / "backgrounds"
    bgs.mkdir(exist_ok=True)
    if wp:
        for img in sorted(Path(wp).parent.iterdir()):
            if img.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and not (bgs / img.name).exists():
                (bgs / img.name).symlink_to(img)
        link = cur / "background"
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(wp)
    return True


def set_theme(theme):
    ok = _seed_theme(theme)
    if ok and shell_running():  # the shell reads colors.toml live; a restart makes every part pick it up
        d = shlex.quote(str(DIR))
        subprocess.Popen(["bash", "-c", f"env OMARCHY_PATH={d} PATH={d}/bin:$PATH {d}/bin/omarchy-restart-shell"],
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return ok


def install_script(tag, theme):
    d = shlex.quote(str(DIR))
    deps = " ".join(DEPS)
    return f"""set -o pipefail
step() {{ printf '\\n\\e[1;36m== %s\\e[0m\\n' "$1"; }}
fail() {{ printf '\\n\\e[1;31m%s\\e[0m\\n' "$1"; read -r -p 'Press Enter to close. ' _; exit 1; }}
step "Packages from the official repos"
have=""; for p in {deps}; do pacman -Si "$p" >/dev/null 2>&1 && have="$have $p"; done
sudo pacman -S --needed --noconfirm $have || fail "Installing packages failed"
step "Omarchy's files ({tag})"
mkdir -p "$(dirname {d})"
if [ -d {d}/.git ]; then
  git -C {d} fetch --depth 1 origin tag {tag} && git -C {d} checkout -q {tag} || fail "Updating Omarchy's files failed"
else
  git clone -q --depth 1 --branch {tag} https://github.com/{REPO} {d} || fail "Downloading Omarchy's files failed"
fi
step "Quickshell from Omarchy's package repo (added last, so it never overrides CachyOS or Arch packages)"
if ! grep -q '^\\[omarchy\\]' /etc/pacman.conf; then
  sudo pacman-key --add {d}/default/pacman/keys/{KEY}.asc && sudo pacman-key --lsign-key {KEY} || fail "Adding Omarchy's signing key failed"
  sudo cp /etc/pacman.conf /etc/pacman.conf.pre-omarchy-shell
  printf '\\n[omarchy]\\nServer = https://pkgs.omarchy.org/stable/$arch\\n' | sudo tee -a /etc/pacman.conf >/dev/null
fi
sudo pacman -Syu --needed --noconfirm omarchy/quickshell || fail "Installing Quickshell failed"
step "Theme, Hyprland lines, Noctalia off"
{command("--omarchy-shell-on", theme)} || fail "Switching over failed"
step "Starting Omarchy's bar"
if pgrep -f 'quickshell.*omarchy-shell/shell' >/dev/null; then
  env OMARCHY_PATH={d} PATH={d}/bin:$PATH {d}/bin/omarchy-restart-shell >/dev/null 2>&1
else
  setsid -f bash -c {shlex.quote(launch_cmd())} >/dev/null 2>&1 < /dev/null
fi
sleep 2
pgrep -f 'quickshell.*omarchy-shell/shell' >/dev/null && echo "Running. SUPER+SPACE opens the menu, SUPER+ALT+SPACE the apps." \\
  || echo "It didn't start. Run: {launch_cmd()}   to see why."
echo; read -r -p 'Done. Press Enter to close. ' _
"""


def install(tag, theme):
    return run_in_terminal(install_script(tag, theme))


def switch_on(theme):
    """Called by the install script once files are in place."""
    if not installed():
        return False, "Omarchy's shell isn't downloaded"
    if not theme_name() or theme:
        _seed_theme(theme or "gruvbox")
    cfg = load_config()
    cfg["omarchy_shell"] = True
    save_config(cfg)
    n = noctalia_off()
    _rewrite_rules()
    return True, f"Switched; {n} Noctalia start line(s)/service(s) turned off"


def switch_off():
    """Back to Noctalia: stop Omarchy's shell, drop its Hyprland lines, restore Noctalia's start lines."""
    cfg = load_config()
    cfg["omarchy_shell"] = False
    save_config(cfg)
    _rewrite_rules()
    subprocess.run(["pkill", "-f", f"quickshell.*{DIR}/shell"], capture_output=True)
    subprocess.run(["pkill", "-f", f"{DIR}/bin/omarchy-launch-shell"], capture_output=True)
    noctalia_on()
    return True, "Back on Noctalia" if noctalia_packages() else "Omarchy's bar stopped (Noctalia isn't installed)"


def _rewrite_rules():
    from core import active_profile, reload_hyprland, write_rules
    cfg = load_config()
    if write_rules(cfg, active_profile(cfg)):
        reload_hyprland()


def remove_noctalia():
    pk = noctalia_packages()
    if not pk:
        return None
    return run_in_terminal(f"sudo pacman -Rns {' '.join(map(shlex.quote, pk))}; echo; "
                           "read -r -p 'Press Enter to close. ' _")


def uninstall():
    switch_off()
    shutil.rmtree(DIR, ignore_errors=True)
    return True, "Omarchy's shell removed. Quickshell and the [omarchy] repo line stay (pacman.conf.pre-omarchy-shell has the old file)"
