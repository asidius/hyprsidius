"""'Set up this PC': everything Hyprsidius can install for this setup, in the right order, in one terminal
with one password prompt."""

import shlex
from pathlib import Path

import osdetect as O
from core import APP_DIR

STEPS = {  # key: (title, summary)
    "tweaks": ("Omarchy tweaks", "The CachyOS performance stack from the Tweaks page"),
    "apps": ("Your apps", "Discord, Helium, Spotify, Starship, kitty, fastfetch, Luciole (where available)"),
    "steam": ("Steam and graphics libraries", "Steam, 32-bit Vulkan and your GPU's drivers from the official repos"),
    "proton": ("Proton-CachyOS", "Plus ProtonPlus to manage other versions"),
    "mangohud": ("MangoHud config", "Your overlay layout, aimed at the discrete GPU"),
    "terminal": ("Your terminal setup", "kitty, fish, Starship and fastfetch the way you have them. After Noir Glass, so yours wins"),
    "noirglass": ("Noir Glass for KDE", "Theme, panels, lock and login screen. Last, because it needs a logout"),
}
PLAN = {
    O.OMARCHY: ["tweaks", "steam", "proton", "mangohud", "terminal"],
    O.CACHY_HYPR: ["steam", "proton", "mangohud", "terminal"],
    O.CACHY_KDE: ["apps", "steam", "proton", "mangohud", "noirglass", "terminal"],
    O.BAZZITE: ["apps", "proton", "mangohud", "noirglass", "terminal"],
}


def steps_for(os_key):
    return [(k, *STEPS[k]) for k in PLAN.get(os_key, [])]


def _steam_cmd():
    from core import GAMING_APPS
    pk = []
    for a in GAMING_APPS:
        if a["id"] in ("g-steam", "g-vulkan32", "g-gpu"):
            pk += [a["pkg"], *a.get("extra_pkgs", [])]
    q = " ".join(shlex.quote(p) for p in pk)
    return ("if grep -q '^\\[multilib\\]' /etc/pacman.conf; then "
            f"sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm {q}; "
            "else echo 'multilib is off: switch it on in /etc/pacman.conf'; false; fi")


def build_script(os_key, keys):
    import kde
    import tweaks
    from gaming_ui import proton_script
    bin_ = Path.home() / ".local/bin/hyprsidius"
    hs = shlex.quote(str(bin_)) if bin_.exists() else f"python3 {shlex.quote(str(APP_DIR / 'main.py'))}"
    out = ["#!/usr/bin/env bash", "set -u",
           "say(){ printf '\\n\\033[1;97m== %s ==\\033[0m\\n' \"$*\"; }",
           "warn(){ printf '\\033[1;33m  !!\\033[0m %s\\n' \"$*\"; FAILS+=(\"$*\"); }", "FAILS=()",
           f"echo 'Setting up this PC for {O.LABELS[os_key]}. Enter your password once.'",
           "sudo -v || { echo 'No password given. Nothing was changed.'; exit 1; }",
           "( while kill -0 $$ 2>/dev/null; do sudo -n true 2>/dev/null; sleep 45; done ) &"]
    cache = Path.home() / ".cache/hyprsidius"
    cache.mkdir(parents=True, exist_ok=True)
    for k in [k for k in PLAN.get(os_key, []) if k in keys]:
        out.append(f"say {shlex.quote(STEPS[k][0])}")
        if k == "tweaks":
            p = cache / "omarchy-tweaks.sh"
            p.write_text(tweaks.build_script(tweaks.DEFAULT_ON, "none"))
            out.append(f"bash {shlex.quote(str(p))} || warn 'tweaks reported problems (see their summary above)'")
        elif k == "apps":
            ids = [a[0] for a in kde.KDE_APPS if not (a[0] == "luciole" and os_key == O.BAZZITE)]
            p = cache / "kde-apps.sh"
            p.write_text(kde.apps_script(ids, os_key))
            out.append(f"bash {shlex.quote(str(p))} || warn 'some apps failed'")
        elif k == "steam":
            out.append(f"{{ {_steam_cmd()}; }} || warn 'Steam packages failed'")
        elif k == "proton":
            cmd = proton_script(os_key)
            if not cmd:  # Omarchy: the repos come from the tweaks step just before
                cmd = ("p=proton-cachyos-slr; pacman -Si $p >/dev/null 2>&1 || p=proton-cachyos; "
                       "sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm $p protonplus")
            out.append(f"{{ {cmd}; }} || warn 'Proton-CachyOS failed'")
        elif k == "mangohud":
            out.append(f"{hs} --mangohud-conf || warn 'MangoHud config failed'")
        elif k == "terminal":
            import myterm
            p = cache / "my-terminal.sh"
            p.write_text(myterm.apply_script(os_key))
            out.append(f"bash {shlex.quote(str(p))} || warn 'terminal setup reported problems'")
        elif k == "noirglass":
            out.append(f"(cd {shlex.quote(str(kde.theme_dir(os_key)))} && bash ./install.sh) || warn 'Noir Glass reported problems'")
    tail = ["echo",
            "if [ ${#FAILS[@]} -eq 0 ]; then printf '\\033[1;32mAll done.\\033[0m\\n'; "
            "else printf '\\033[1;33m%d step(s) need a look:\\033[0m\\n' \"${#FAILS[@]}\"; printf '  - %s\\n' \"${FAILS[@]}\"; fi"]
    if os_key == O.BAZZITE:
        tail.append("echo 'Bazzite: reboot, then run Set up this PC again (or Noir Glass > Install) to finish layered packages.'")
    elif "noirglass" in keys:
        tail.append("echo 'Log out and back in for Noir Glass.'")
    else:
        tail.append("echo 'Reboot once so every change applies.'")
    return "\n".join(out + tail) + "\n"


def run(os_key, keys):
    from core import run_in_terminal
    p = Path.home() / ".cache/hyprsidius/new-pc.sh"
    p.write_text(build_script(os_key, keys))
    p.chmod(0o755)
    return run_in_terminal(f"bash {shlex.quote(str(p))}; echo; read -r -p 'Press Enter to close. ' _")
