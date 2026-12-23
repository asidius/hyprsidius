//! Bash scripts for the Tweaks page, the same text as the Python version (generated from it once).

pub const HEAD: &str = r####"#!/usr/bin/env bash
# Hyprsidius: CachyOS performance stack on Omarchy.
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
say "Basic tools"
for p in curl tar efibootmgr pciutils; do
  has "$p" || PAC -S --needed --noconfirm "$p" >/dev/null || warn "couldn't install $p"
done
"####;
pub const STEP_REPOS: &str = r####"
say "CachyOS repositories"
if grep -q '^\[cachyos' /etc/pacman.conf; then
  ok "already added"
else
  has tealdeer && { PAC -Rns --noconfirm tealdeer && ok "removed tealdeer (conflicts with CachyOS's tldr)"; }
  tmp=$(mktemp -d)
  if (cd "$tmp" && curl -fsSLO https://mirror.cachyos.org/cachyos-repo.tar.xz && tar xf cachyos-repo.tar.xz \
      && cd cachyos-repo && answer_yes sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 ./cachyos-repo.sh); then
    ok "repos added"
  else
    warn "adding the CachyOS repos failed; package steps skipped"; STOP_PKGS=1
  fi
  rm -rf "$tmp"
fi
if [ "$STOP_PKGS" = 0 ]; then
  say "Repo order: CachyOS first, multilib on, Omarchy's repo last"
  sudo "$HS_BIN" --pacman-order /etc/pacman.conf || warn "could not reorder /etc/pacman.conf"
  say "Updating to CachyOS builds (large download)"
  if answer_yes PAC -Syu --overwrite '/usr/share/omarchy/*'; then ok "system updated"; else warn "update stopped; run 'omarchy update' to see why"; STOP_PKGS=1; fi
  command -v omarchy-migrate >/dev/null && { omarchy-migrate || warn "omarchy-migrate reported a problem"; }
  n=$(pacman -Sl cachyos cachyos-znver4 cachyos-core-znver4 cachyos-extra-znver4 2>/dev/null | grep -c '\[installed\]')
  ok "$n installed packages now come from CachyOS"
fi
"####;
pub const STEP_GAMING: &str = r####"
if [ "$STOP_PKGS" = 0 ]; then
  say "Gaming packages"
  pk=(cachyos-gaming-meta)
  for p in proton-cachyos-slr proton-cachyos; do inrepo "$p" && { pk+=("$p"); break; }; done
  if inrepo cachyos-gaming-meta; then
    PAC -S --needed --noconfirm "${pk[@]}" && ok "${pk[*]}" || warn "gaming packages failed"
  else warn "cachyos-gaming-meta not found (are the CachyOS repos added?)"; fi
fi
say "Steam, graphics drivers, MangoHud"
if grep -q '^\[multilib\]' /etc/pacman.conf; then
  PAC -S --needed --noconfirm "${HS_GAME_PKGS[@]}" && ok "${HS_GAME_PKGS[*]}" || warn "Steam packages failed"
else warn "multilib is off: tick CachyOS repositories and run again"; fi
"####;
pub const STEP_SCHEDULER: &str = r####"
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
"####;
pub const STEP_PERF: &str = r####"
if [ "$STOP_PKGS" = 0 ]; then
  say "CachyOS system tuning"
  for s in tlp tuned; do systemctl is-active -q "$s" 2>/dev/null && { sudo systemctl disable --now "$s" && ok "turned off $s (clashes with power-profiles-daemon)"; }; done
  pk=(cachyos-settings power-profiles-daemon ananicy-cpp)
  inrepo cachyos-ananicy-rules && pk+=(cachyos-ananicy-rules)
  PAC -S --needed --noconfirm "${pk[@]}" && ok "${pk[*]}" || warn "tuning packages failed (a file clash with Omarchy? see the log)"
  for s in power-profiles-daemon ananicy-cpp systemd-oomd; do
    sudo systemctl enable --now "$s" >/dev/null 2>&1 && ok "$s running" || warn "$s didn't start"
  done
fi
"####;
pub const STEP_SWAP: &str = r####"
say "Swap: zram as CachyOS sets it, zswap off (applies at reboot)"
has zram-generator || PAC -S --needed --noconfirm zram-generator >/dev/null || warn "couldn't install zram-generator"
sudo mkdir -p /etc/systemd/zram-generator.conf.d /etc/sysctl.d
printf '# hyprsidius-tweaks\n[zram0]\ncompression-algorithm = zstd\nzram-size = ram\nswap-priority = 100\nfs-type = swap\n' \
  | sudo tee /etc/systemd/zram-generator.conf.d/99-hyprsidius.conf >/dev/null && ok "zram: RAM-sized, zstd" || warn "zram config failed"
# named to sort after Omarchy's own sysctl files, which would otherwise win
printf '# hyprsidius-tweaks\nvm.swappiness = 150\nvm.page-cluster = 0\n' \
  | sudo tee /etc/sysctl.d/zz-z-hyprsidius.conf >/dev/null && ok "swappiness 150" || warn "sysctl config failed"
echo 'w- /sys/module/zswap/parameters/enabled - - - - N' | sudo tee /etc/tmpfiles.d/hyprsidius-zswap.conf >/dev/null && ok "zswap off at boot"
"####;
pub const STEP_SHADER: &str = r####"
say "Shader cache"
mkdir -p "$HOME/.config/environment.d"
f="$HOME/.config/environment.d/gaming.conf"
if grep -q '^MESA_SHADER_CACHE_MAX_SIZE=' "$f" 2>/dev/null; then sed -i 's/^MESA_SHADER_CACHE_MAX_SIZE=.*/MESA_SHADER_CACHE_MAX_SIZE=12G/' "$f"
else echo 'MESA_SHADER_CACHE_MAX_SIZE=12G' >> "$f"; fi
ok "12G (after your next login)"
"####;
pub const STEP_VRR: &str = r####"
say "VRR and tearing"
f="$HOME/.config/hypr/looknfeel.lua"
if [ -f "$f" ] && grep -q 'hyprsidius-tweaks-vrr' "$f"; then ok "already set"
elif [ -d "$HOME/.config/hypr" ]; then
  printf '\n-- hyprsidius-tweaks-vrr: match the CachyOS baseline\nhl.config({\n  general = { allow_tearing = false },\n  misc = { vrr = 3 },  -- 3 = fullscreen games and video only\n})\n' >> "$f"
  ok "vrr 3, no tearing (Hyprland reloads on save)"
else warn "no ~/.config/hypr folder"; fi
"####;
pub const STEP_KERNEL: &str = r####"
say "CachyOS kernel"
secure=$(od -An -t u1 -j4 -N1 /sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c 2>/dev/null | tr -d ' ')
kset=$(command -v omarchy-kernel); kcmd=$(command -v omarchy-boot-cmdline); kbuild=$(command -v omarchy-boot-rebuild)
if [ "$STOP_PKGS" != 0 ]; then warn "kernel skipped: CachyOS repos aren't ready"
elif [ "$secure" = 1 ] && [ "$("$(command -v omarchy-boot-backend)" 2>/dev/null)" != limine ]; then warn "kernel skipped: Secure Boot is on and only trusts Omarchy's kernel here"
elif [ -z "$kset" ] || [ -z "$kcmd" ] || [ -z "$kbuild" ]; then warn "kernel skipped: update Omarchy first (omarchy update)"
elif PAC -S --needed --noconfirm linux-cachyos linux-cachyos-headers; then
  sudo "$kcmd" set hyprsidius-cachyos nowatchdog zswap.enabled=0 || warn "kernel options not set"
  sudo "$kbuild" || warn "boot image rebuild reported a problem"
  if sudo "$kset" set linux-cachyos; then ok "linux-cachyos is the default (Omarchy's kernel stays in the boot menu)"
  else warn "couldn't make linux-cachyos the default"; fi
  # Older installs: the firmware may start Omarchy's kernel directly, skipping the Limine menu
  if command -v limine >/dev/null && [ "$("$(command -v omarchy-boot-backend)" 2>/dev/null)" = limine ]; then
    lim=$(efibootmgr | sed -n 's/^Boot\([0-9A-F]\{4\}\)\*\? *Limine.*/\1/p' | head -1)
    order=$(efibootmgr | sed -n 's/^BootOrder: //p')
    if [ -n "$lim" ] && [ "${order%%,*}" != "$lim" ]; then
      rest=$(printf '%s' "$order" | tr , '\n' | grep -v "^$lim$" | paste -sd,)
      sudo efibootmgr -q --bootorder "$lim,$rest" && ok "Limine is first in the firmware boot order" || warn "set Limine first in your BIOS"
    fi
  fi
else warn "kernel packages failed"; fi
"####;
pub const STEP_EAC: &str = r####"
say "Easy Anti-Cheat kernel (linux-cachyos-eac)"
backend=$("$(command -v omarchy-boot-backend)" 2>/dev/null)
setup_mode=$(od -An -t u1 -j4 -N1 /sys/firmware/efi/efivars/SetupMode-8be4df61-93ca-11d2-aa0d-00e098032b8c 2>/dev/null | tr -d ' ')
if [ "$STOP_PKGS" != 0 ]; then warn "EAC skipped: CachyOS repos aren't ready"
elif [ "$backend" != limine ]; then warn "EAC skipped: it needs the Limine boot loader, this PC uses ${backend:-an unknown one}"
elif ! pacman -Qq linux-cachyos >/dev/null 2>&1; then warn "EAC skipped: tick the CachyOS kernel too"
elif PAC -S --needed --noconfirm cachyos-settings limine-mkinitcpio-hook && command -v eac-setup >/dev/null; then
  # EAC rejects unified kernel images, which Omarchy turns on. /etc/default/limine wins over Omarchy's drop-in.
  sudo cp -n /etc/default/limine /etc/default/limine.pre-eac 2>/dev/null
  sudo sed -i '/^[[:space:]]*ENABLE_UKI=/d' /etc/default/limine 2>/dev/null
  printf '\nENABLE_UKI=no\n' | sudo tee -a /etc/default/limine >/dev/null
  if sudo limine-mkinitcpio; then
    echo "  eac-setup asks before it touches Secure Boot keys."
    [ "$setup_mode" = 1 ] || echo "  The BIOS isn't in Setup Mode, so it may stop and tell you to clear the keys first."
    if sudo env EAC_BOOT_MANAGER=limine OMARCHY_ALLOW_DIRECT_PACMAN=1 eac-setup; then
      ok "EAC kernel set up; linux-cachyos stays the default"; EAC_DONE=1
    else warn "EAC setup not finished: follow eac-setup's message above, then press Set up under Fortnite"; fi
  else warn "boot entries didn't rebuild, so EAC setup wasn't started. Don't reboot before fixing this"; fi
else warn "EAC packages failed (cachyos-settings 1.4.4 or newer is needed)"; fi
"####;
pub const TAIL: &str = r####"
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
if [ ${#FAILS[@]} -eq 0 ]; then printf '\n\033[1;32mAll done.\033[0m\n'
else printf '\n\033[1;33m%d step(s) need a look:\033[0m\n' "${#FAILS[@]}"; printf '  - %s\n' "${FAILS[@]}"; fi
echo "Log: $LOG"
if [ "${HS_NO_REBOOT:-0}" != 1 ]; then
  echo
  echo "One reboot applies everything."
  if [ ${#FAILS[@]} -eq 0 ]; then
    if [ "${EAC_DONE:-0}" = 1 ] && [ "$(od -An -t u1 -j4 -N1 /sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c 2>/dev/null | tr -d ' ')" != 1 ]; then
      echo "Turn Secure Boot ON in the BIOS. Fortnite: run 'sudo eac-setup boot' (or 'Reboot into Easy Anti-Cheat' in the app menu)."
      read -r -p "Reboot into the BIOS now? [y/N] " a; [[ "$a" == [yY]* ]] && systemctl reboot --firmware-setup
    else
      read -r -p "Reboot now? [y/N] " a; [[ "$a" == [yY]* ]] && systemctl reboot
    fi
  else echo "Fix the items above first, then reboot."; fi
fi
"####;
pub const UNDO: &str = r####"#!/usr/bin/env bash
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

say "CachyOS kernel"
if pacman -Qq linux-cachyos >/dev/null 2>&1; then
  kset=$(command -v omarchy-kernel)
  if [ -n "$kset" ] && sudo "$kset" set linux-omarchy; then
    sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -R --noconfirm linux-cachyos linux-cachyos-headers && ok "removed, linux-omarchy is the default"
    c=$(command -v omarchy-boot-cmdline); [ -n "$c" ] && sudo "$c" unset hyprsidius-cachyos
    b=$(command -v omarchy-boot-rebuild); [ -n "$b" ] && sudo "$b"
  else warn "couldn't switch to linux-omarchy, so the CachyOS kernel was kept"; fi
else ok "not installed"; fi
pacman -Qq linux-cachyos-eac >/dev/null 2>&1 && warn "the EAC kernel and Secure Boot keys are left in place. If Omarchy won't boot, turn Secure Boot off in the BIOS"

say "Scheduler"
sudo systemctl disable --now scx_loader.service >/dev/null 2>&1 && ok "scx_loader off (back to BORE)"
grep -q hyprsidius-tweaks /etc/scx_loader/config.toml 2>/dev/null && sudo rm -f /etc/scx_loader/config.toml

say "Shader cache"
f="$HOME/.config/environment.d/gaming.conf"
[ -f "$f" ] && sed -i '/^MESA_SHADER_CACHE_MAX_SIZE=12G$/d' "$f" && ok "removed"
[ -f "$f" ] && [ ! -s "$f" ] && rm -f "$f"

say "zram and zswap"
sudo rm -f /etc/tmpfiles.d/hyprsidius-zswap.conf && ok "zswap setting removed (default again after reboot)"
sudo rm -f /etc/systemd/zram-generator.conf.d/99-hyprsidius.conf /etc/sysctl.d/zz-z-hyprsidius.conf && ok "zram and swappiness back to Omarchy's (after reboot)"
if grep -q hyprsidius-tweaks /etc/systemd/zram-generator.conf 2>/dev/null; then
  sudo rm -f /etc/systemd/zram-generator.conf && sudo systemctl daemon-reload && ok "zram config removed (gone after reboot)"
fi

say "VRR and tearing"
f="$HOME/.config/hypr/looknfeel.lua"
if [ -f "$f" ] && grep -q hyprsidius-tweaks-vrr "$f"; then
  "$HS_BIN" --strip-vrr "$f"
  ok "removed from looknfeel.lua"
fi

say "Services"
sudo systemctl disable --now ananicy-cpp >/dev/null 2>&1 && ok "ananicy-cpp off"
"####;
pub const UNDO_REPOS: &str = r####"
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
"####;
pub const UNDO_TAIL: &str = r####"
echo
echo "Installed packages (cachyos-settings, gaming-meta, ...) stay; remove them with pacman if you want."
echo "Reboot to finish. Log: $LOG"
"####;
/// CachyOS: the official eac-setup from cachyos-settings installs linux-cachyos-eac and everything it needs.
pub const EAC_CACHY: &str = r####"#!/usr/bin/env bash
set -uo pipefail
echo "Sets up linux-cachyos-eac for Fortnite and other Easy Anti-Cheat v2 games."
echo "Needs UEFI, TPM 2.0 and IOMMU on. It may ask you to put Secure Boot in Setup Mode in the BIOS;"
echo "after that, run this again. Your normal kernel stays the default."
sudo pacman -Syu --needed cachyos-settings || exit 1
command -v eac-setup >/dev/null || { echo "eac-setup is missing: cachyos-settings 1.4.4 or newer is needed."; exit 1; }
sudo eac-setup
"####;
