"""One-click CachyOS performance stack for Omarchy (the cachyos-on-omarchy guide, without the kernel steps).
Builds one bash script: asks for the password once, keeps sudo alive, runs every step on its own and
prints a summary. Each step checks first, so running it again only does what's missing."""

import shlex
from pathlib import Path

from core import APP_DIR

# (key, title, what it does)
TWEAKS = [
    ("repos", "CachyOS repositories",
     "Adds CachyOS's optimised repos (znver4 on your Ryzen), puts them above Arch and Omarchy's repo, switches on "
     "multilib, then updates so packages come from CachyOS builds."),
    ("gaming", "Gaming meta packages",
     "cachyos-gaming-meta (Proton, 32-bit Mesa/Vulkan, gamescope, umu, MangoHud) and proton-cachyos-slr."),
    ("scheduler", "Schedulers (sched-ext)",
     "scx-scheds and scx-tools, plus scx_loader so game-performance can switch to gaming mode."),
    ("perf", "CachyOS system tuning",
     "cachyos-settings (sysctl, I/O schedulers, hugepages, game-performance), power-profiles-daemon, "
     "ananicy-cpp with rules, systemd-oomd. Turns off tlp or tuned if running."),
    ("swap", "zram swap, zswap off",
     "Compressed RAM swap above any swapfile (kept for hibernation), as CachyOS does. Stops "
     "swappiness 150 from pushing game memory to disk."),
    ("shader", "12 GB shader cache", "MESA_SHADER_CACHE_MAX_SIZE=12G in ~/.config/environment.d/gaming.conf."),
    ("vrr", "VRR for fullscreen games, no tearing",
     "misc.vrr = 3 and allow_tearing = false in ~/.config/hypr/looknfeel.lua, matching CachyOS."),
]
DEFAULT_ON = {k for k, _t, _d in TWEAKS}
SCHED_MODES = [("none", "None: BORE, like stock CachyOS (recommended)"),
               ("lavd", "scx_lavd all the time (auto power, performance while gaming)")]


def script_path():
    p = Path.home() / ".cache" / "hyprsidius" / "omarchy-tweaks.sh"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


HEAD = r'''#!/usr/bin/env bash
# Hyprsidius: CachyOS performance stack on Omarchy. No kernel or boot changes.
set -uo pipefail
LOG="$HOME/.cache/hyprsidius/tweaks-$(date +%Y%m%d-%H%M%S).log"
mkdir -p "$(dirname "$LOG")"
exec > >(tee -a "$LOG") 2>&1
FAILS=()
say(){ printf '\n\033[1;97m:: %s\033[0m\n' "$*"; }
ok(){ printf '\033[1;32m  ok\033[0m %s\n' "$*"; }
warn(){ printf '\033[1;33m  !!\033[0m %s\n' "$*"; FAILS+=("$*"); }
# Omarchy blocks "pacman -Syu" style commands unless this is set
PAC(){ sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman "$@"; }
has(){ pacman -Qq "$1" >/dev/null 2>&1; }
inrepo(){ pacman -Si "$1" >/dev/null 2>&1; }
# answers pacman's questions with "yes" (a limited supply, so an unexpected menu can't loop forever)
answer_yes(){ yes 2>/dev/null | head -n 400 | "$@"; local rc=${PIPESTATUS[2]}; return "$rc"; }

echo "Hyprsidius tweaks for Omarchy. Enter your password once; the rest runs on its own."
echo "Log: $LOG"
sudo -v || { echo "No password given. Nothing was changed."; exit 1; }
( while kill -0 $$ 2>/dev/null; do sudo -n true 2>/dev/null; sleep 45; done ) &

if [ ! -f /etc/pacman.conf ] || ! command -v pacman >/dev/null; then echo "This isn't an Arch/Omarchy system."; exit 1; fi
free_g=$(df --output=avail -BG / | tail -1 | tr -dc 0-9)
if [ "${free_g:-0}" -lt 10 ]; then echo "Only ${free_g} GiB free on /. Omarchy needs 10 GiB for updates; free some space first."; exit 1; fi
if command -v snapper >/dev/null; then
  say "Snapshot before changes"
  sudo snapper -c root create -d "hyprsidius tweaks $(date +%F)" && ok "snapshot made (Limine > Snapshots to roll back)" || warn "snapshot failed"
fi
STOP_PKGS=0
'''

STEPS = {
    "repos": r'''
say "CachyOS repositories"
if grep -q '^\[cachyos' /etc/pacman.conf; then
  ok "already added"
else
  has tealdeer && { PAC -Rns --noconfirm tealdeer && ok "removed tealdeer (conflicts with CachyOS's tldr)"; }
  # a fully updated system first, so stale package lists can't break the steps below
  answer_yes PAC -Syu --overwrite '/usr/share/omarchy/*' || note "update before adding the repos didn't finish"
  # the signing key: try the other port if the usual one is blocked
  for ks in hkp://keyserver.ubuntu.com:80 hkps://keyserver.ubuntu.com; do
    sudo pacman-key --list-keys F3B607488DB35A47 >/dev/null 2>&1 && break
    sudo pacman-key --recv-keys F3B607488DB35A47 --keyserver "$ks"
  done
  tmp=$(mktemp -d)
  # their script ends in its own "pacman -Syu", which can't get past Omarchy's files: drop it, the update below does it
  (cd "$tmp" && curl -fsSLO https://mirror.cachyos.org/cachyos-repo.tar.xz && tar xf cachyos-repo.tar.xz && cd cachyos-repo \
    && sed -i -e '/^[[:space:]]*pacman -Syu[[:space:]]*$/d' \
       -e 's/^\([[:space:]]*\)\(pacman-key --recv-keys .*\)$/\1pacman-key --list-keys F3B607488DB35A47 >\/dev\/null 2>\&1 || \2/' cachyos-repo.sh \
    && answer_yes sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 ./cachyos-repo.sh)
  if grep -q '^\[cachyos' /etc/pacman.conf; then
    ok "repos added"
  else
    warn "adding the CachyOS repos failed; package steps skipped"; STOP_PKGS=1
  fi
  rm -rf "$tmp"
fi
if [ "$STOP_PKGS" = 0 ]; then
  say "Repo order: CachyOS first, multilib on, Omarchy's repo last"
  sudo python3 "$HS_APP/pacman_order.py" /etc/pacman.conf || warn "could not reorder /etc/pacman.conf"
  say "Updating to CachyOS builds (large download)"
  # if a CachyOS library is newer than the program installed here needs, take that program from CachyOS too
  out=$(mktemp); extra=(); updated=0
  for try in 1 2 3 4 5; do
    if answer_yes PAC -Syu --overwrite '/usr/share/omarchy/*' "${extra[@]}" 2>&1 | tee "$out"; then updated=1; break; fi
    new=0
    while read -r dep; do
      repo=$(LC_ALL=C pacman -Si "$dep" 2>/dev/null | sed -n 's/^Repository *: *//p' | head -1)
      [[ "$repo" == cachyos* ]] || continue
      [[ " ${extra[*]} " == *" $repo/$dep "* ]] || { extra+=("$repo/$dep"); new=1; }
    done < <(sed -nE "s/.*(breaks dependency|unable to satisfy dependency) '[^']*' required by ([^ ]+).*/\2/p" "$out" | sort -u)
    [ "$new" = 1 ] || break
    printf '  -- trying again with matching builds: %s\n' "${extra[*]}"
  done
  rm -f "$out"
  if [ "$updated" = 1 ]; then ok "system updated"; else warn "update stopped; see the errors at the end"; STOP_PKGS=1; fi
  command -v omarchy-migrate >/dev/null && { omarchy-migrate || warn "omarchy-migrate reported a problem"; }
  n=$(pacman -Sl cachyos cachyos-znver4 cachyos-core-znver4 cachyos-extra-znver4 2>/dev/null | grep -c '\[installed\]')
  ok "$n installed packages now come from CachyOS"
fi
''',
    "gaming": r'''
if [ "$STOP_PKGS" = 0 ]; then
  say "Gaming packages"
  pk=(cachyos-gaming-meta)
  for p in proton-cachyos-slr proton-cachyos; do inrepo "$p" && { pk+=("$p"); break; }; done
  if inrepo cachyos-gaming-meta; then
    PAC -S --needed --noconfirm "${pk[@]}" && ok "${pk[*]}" || warn "gaming packages failed"
  else warn "cachyos-gaming-meta not found (are the CachyOS repos added?)"; fi
fi
''',
    "scheduler": r'''
if [ "$STOP_PKGS" = 0 ]; then
  say "sched-ext schedulers"
  PAC -S --needed --noconfirm scx-scheds scx-tools && ok "scx-scheds, scx-tools" || warn "scx packages failed"
  sudo mkdir -p /etc/scx_loader
  if [ "$HS_SCHED" = lavd ]; then
    printf '# hyprsidius-tweaks\ndefault_sched = "scx_lavd"\ndefault_mode = "Auto"\n\n[scheds.scx_lavd]\nauto_mode = ["--autopower"]\ngaming_mode = ["--performance"]\n' \
      | sudo tee /etc/scx_loader/config.toml >/dev/null
    ok "scx_lavd runs all the time"
  else
    printf '# hyprsidius-tweaks\n# No default scheduler: BORE, like stock CachyOS. game-performance can still switch modes.\ndefault_mode = "Auto"\n\n[scheds.scx_lavd]\nauto_mode = ["--autopower"]\ngaming_mode = ["--performance"]\n' \
      | sudo tee /etc/scx_loader/config.toml >/dev/null
    ok "no default scheduler (BORE)"
  fi
  sudo systemctl enable --now scx_loader.service >/dev/null 2>&1 && ok "scx_loader running" || warn "scx_loader didn't start"
fi
''',
    "perf": r'''
if [ "$STOP_PKGS" = 0 ]; then
  say "CachyOS system tuning"
  for s in tlp tuned; do systemctl is-active -q "$s" 2>/dev/null && { sudo systemctl disable --now "$s" && ok "turned off $s (clashes with power-profiles-daemon)"; }; done
  pk=(cachyos-settings ananicy-cpp)
  # Omarchy ships its own build of power-profiles-daemon, which clashes with the stock one
  pacman -T power-profiles-daemon >/dev/null 2>&1 || pk+=(power-profiles-daemon)
  inrepo cachyos-ananicy-rules && pk+=(cachyos-ananicy-rules)
  PAC -S --needed --noconfirm "${pk[@]}" && ok "${pk[*]}" || warn "tuning packages failed (a file clash with Omarchy? see the log)"
  for s in power-profiles-daemon ananicy-cpp systemd-oomd; do
    sudo systemctl enable --now "$s" >/dev/null 2>&1 && ok "$s running" || warn "$s didn't start"
  done
fi
''',
    "swap": r'''
say "Swap: zram, zswap off"
if swapon --show=NAME --noheadings | grep -q zram; then
  ok "zram already in use"
elif [ "$STOP_PKGS" = 0 ]; then
  PAC -S --needed --noconfirm zram-generator >/dev/null && ok "zram-generator"
  if [ ! -f /usr/lib/systemd/zram-generator.conf ] && [ ! -f /etc/systemd/zram-generator.conf ]; then
    printf '# hyprsidius-tweaks\n[zram0]\ncompression-algorithm = zstd\nzram-size = ram\nswap-priority = 100\nfs-type = swap\n' \
      | sudo tee /etc/systemd/zram-generator.conf >/dev/null
  fi
  sudo systemctl daemon-reload
  sudo systemctl start systemd-zram-setup@zram0.service && ok "zram0 on" || warn "zram didn't start"
fi
echo 'w- /sys/module/zswap/parameters/enabled - - - - N' | sudo tee /etc/tmpfiles.d/hyprsidius-zswap.conf >/dev/null
echo N | sudo tee /sys/module/zswap/parameters/enabled >/dev/null 2>&1 && ok "zswap off (and at every boot)"
swapon --show
''',
    "shader": r'''
say "Shader cache"
mkdir -p "$HOME/.config/environment.d"
f="$HOME/.config/environment.d/gaming.conf"
if grep -q '^MESA_SHADER_CACHE_MAX_SIZE=' "$f" 2>/dev/null; then sed -i 's/^MESA_SHADER_CACHE_MAX_SIZE=.*/MESA_SHADER_CACHE_MAX_SIZE=12G/' "$f"
else echo 'MESA_SHADER_CACHE_MAX_SIZE=12G' >> "$f"; fi
ok "12G (after your next login)"
''',
    "vrr": r'''
say "VRR and tearing"
f="$HOME/.config/hypr/looknfeel.lua"
if [ -f "$f" ] && grep -q 'hyprsidius-tweaks-vrr' "$f"; then ok "already set"
elif [ -d "$HOME/.config/hypr" ]; then
  printf '\n-- hyprsidius-tweaks-vrr: match the CachyOS baseline\nhl.config({\n  general = { allow_tearing = false },\n  misc = { vrr = 3 },  -- 3 = fullscreen games and video only\n})\n' >> "$f"
  ok "vrr 3, no tearing (Hyprland reloads on save)"
else warn "no ~/.config/hypr folder"; fi
''',
}

TAIL = r'''
say "Check"
printf '  kernel      %s\n' "$(uname -r)"
printf '  power       %s\n' "$(powerprofilesctl get 2>/dev/null || echo n/a)"
printf '  swappiness  %s\n' "$(sysctl -n vm.swappiness)"
printf '  zswap       %s\n' "$(cat /sys/module/zswap/parameters/enabled 2>/dev/null)"
printf '  nvme sched  %s\n' "$(cat /sys/block/nvme0n1/queue/scheduler 2>/dev/null || echo n/a)"
printf '  hugepages   %s\n' "$(cat /sys/kernel/mm/transparent_hugepage/enabled 2>/dev/null)"
command -v scxctl >/dev/null && printf '  scheduler   %s\n' "$(scxctl get 2>/dev/null || echo none)"
echo
echo "Steam launch option for each game (sets performance mode while it runs):"
echo "    game-performance %command%"
echo "Reboot once so the I/O scheduler, hugepages and environment changes apply."
if [ ${#FAILS[@]} -eq 0 ]; then printf '\n\033[1;32mAll done.\033[0m\n'
else printf '\n\033[1;33m%d step(s) need a look:\033[0m\n' "${#FAILS[@]}"; printf '  - %s\n' "${FAILS[@]}"; fi
if [ ${#FAILS[@]} -ne 0 ]; then
  sleep 1
  ERRS=$(grep -aE '^(error|==> ERROR|curl:|gpg:)|: error:|failed to |exists in filesystem|breaks dependency|are in conflict' "$LOG" | grep -v 'failed retrieving file' | tail -n 12)
  [ -z "$ERRS" ] || printf '\nErrors:\n%s\n' "$ERRS"
  if command -v wl-copy >/dev/null; then
    printf '%s\n' "${FAILS[@]}" "$ERRS" | wl-copy && echo "(Copied to the clipboard: just paste it.)"
  fi
fi
echo "Log: $LOG"
'''


def build_script(selected, sched="none"):
    sel = [k for k, _t, _d in TWEAKS if k in selected]
    out = [HEAD, f"HS_APP={shlex.quote(str(APP_DIR))}", f"HS_SCHED={shlex.quote(sched)}"]
    if "repos" not in sel:  # later package steps still need the repos to be there
        out.append(r'''grep -q '^\[cachyos' /etc/pacman.conf || { echo "CachyOS repos aren't added: package steps skipped."; STOP_PKGS=1; }''')
    out += [STEPS[k] for k in sel]
    out.append(TAIL)
    return "\n".join(out)


def run(selected, sched="none"):
    """Write the script and start it in a terminal. Returns the terminal's name or None."""
    from core import run_in_terminal
    p = script_path()
    p.write_text(build_script(selected, sched))
    p.chmod(0o755)
    return run_in_terminal(f"bash {shlex.quote(str(p))}; echo; read -r -p 'Press Enter to close. ' _")


UNDO = r"""#!/usr/bin/env bash
# Hyprsidius: undo the Omarchy tweaks (the guide's rollback, without kernel steps).
set -uo pipefail
LOG="$HOME/.cache/hyprsidius/tweaks-undo-$(date +%Y%m%d-%H%M%S).log"
mkdir -p "$(dirname "$LOG")"
exec > >(tee -a "$LOG") 2>&1
say(){ printf '\n\033[1;97m:: %s\033[0m\n' "$*"; }
ok(){ printf '\033[1;32m  ok\033[0m %s\n' "$*"; }
warn(){ printf '\033[1;33m  !!\033[0m %s\n' "$*"; }
PAC(){ sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman "$@"; }
answer_yes(){ yes 2>/dev/null | head -n 400 | "$@"; local rc=${PIPESTATUS[2]}; return "$rc"; }
echo "Undo Hyprsidius tweaks. Enter your password once."
sudo -v || { echo "No password given. Nothing was changed."; exit 1; }
( while kill -0 $$ 2>/dev/null; do sudo -n true 2>/dev/null; sleep 45; done ) &
command -v snapper >/dev/null && sudo snapper -c root create -d "hyprsidius before undo $(date +%F)" >/dev/null && ok "snapshot made"

say "Scheduler"
sudo systemctl disable --now scx_loader.service >/dev/null 2>&1 && ok "scx_loader off (back to BORE)"
grep -q hyprsidius-tweaks /etc/scx_loader/config.toml 2>/dev/null && sudo rm -f /etc/scx_loader/config.toml

say "Shader cache"
f="$HOME/.config/environment.d/gaming.conf"
[ -f "$f" ] && sed -i '/^MESA_SHADER_CACHE_MAX_SIZE=12G$/d' "$f" && ok "removed"
[ -f "$f" ] && [ ! -s "$f" ] && rm -f "$f"

say "zram and zswap"
sudo rm -f /etc/tmpfiles.d/hyprsidius-zswap.conf && ok "zswap setting removed (default again after reboot)"
if grep -q hyprsidius-tweaks /etc/systemd/zram-generator.conf 2>/dev/null; then
  sudo rm -f /etc/systemd/zram-generator.conf && sudo systemctl daemon-reload && ok "zram config removed (gone after reboot)"
fi

say "VRR and tearing"
f="$HOME/.config/hypr/looknfeel.lua"
if [ -f "$f" ] && grep -q hyprsidius-tweaks-vrr "$f"; then
  python3 - "$f" <<'PY'
import re, sys
p = sys.argv[1]; t = open(p).read()
t = re.sub(r"\n*-- hyprsidius-tweaks-vrr:.*?\n\}\)\n", "\n", t, flags=re.S)
open(p, "w").write(t)
PY
  ok "removed from looknfeel.lua"
fi

say "Services"
sudo systemctl disable --now ananicy-cpp >/dev/null 2>&1 && ok "ananicy-cpp off"
"""

UNDO_REPOS = r"""
say "CachyOS repos (back to Arch builds)"
if grep -q '^\[cachyos' /etc/pacman.conf; then
  tmp=$(mktemp -d)
  if (cd "$tmp" && curl -fsSLO https://mirror.cachyos.org/cachyos-repo.tar.xz && tar xf cachyos-repo.tar.xz \
      && cd cachyos-repo && answer_yes sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 ./cachyos-repo.sh --remove); then
    ok "repos removed"
    answer_yes PAC -Syuu && ok "packages back to Arch builds" || warn "downgrade stopped: run 'omarchy update'"
    command -v omarchy-migrate >/dev/null && omarchy-migrate
  else warn "removing the repos failed"; fi
  rm -rf "$tmp"
else ok "not added"; fi
"""

UNDO_TAIL = r"""
echo
echo "Installed packages (cachyos-settings, gaming-meta, ...) stay; remove them with pacman if you want."
echo "Reboot to finish. Log: $LOG"
"""


def run_undo(remove_repos=False):
    from core import run_in_terminal
    p = Path.home() / ".cache" / "hyprsidius" / "omarchy-tweaks-undo.sh"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(UNDO + (UNDO_REPOS if remove_repos else "") + UNDO_TAIL)
    p.chmod(0o755)
    return run_in_terminal(f"bash {shlex.quote(str(p))}; echo; read -r -p 'Press Enter to close. ' _")
