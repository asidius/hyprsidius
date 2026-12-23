//! Bash scripts for the Tweaks page.

pub const HEAD: &str = r####"#!/usr/bin/env bash
# Hyprsidius: CachyOS performance stack on Omarchy.
set -uo pipefail
LOG="$HOME/.cache/hyprsidius/tweaks-$(date +%Y%m%d-%H%M%S).log"
mkdir -p "$(dirname "$LOG")"
exec > >(tee -a "$LOG") 2>&1
FAILS=(); NOTES=()
say(){ printf '\n\033[1;97m:: %s\033[0m\n' "$*"; }
ok(){ printf '\033[1;32m  ok\033[0m %s\n' "$*"; }
warn(){ printf '\033[1;33m  !!\033[0m %s\n' "$*"; FAILS+=("$*"); }
note(){ printf '  -- %s\n' "$*"; NOTES+=("$*"); }   # worth knowing, but nothing failed
# Omarchy blocks "pacman -Syu" style commands unless this is set
PAC(){ sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman "$@"; }
has(){ pacman -Qq "$1" >/dev/null 2>&1; }
inrepo(){ pacman -Si "$1" >/dev/null 2>&1; }
# answers pacman's questions with "yes" (a limited supply, so an unexpected menu can't loop forever)
answer_yes(){ yes 2>/dev/null | head -n 400 | "$@"; local rc=${PIPESTATUS[2]}; return "$rc"; }
# A full update that leaves out whatever would break it, instead of stopping.
# Never leaves out the pieces everything else is built on.
update_all(){
  local out try dep pkg repo new again=0; local extra=() skip=()
  out=$(mktemp)
  for try in $(seq 20); do
    if answer_yes sudo env LC_ALL=C OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -Syyu --overwrite '/usr/share/omarchy/*' "${skip[@]/#/--ignore=}" "${extra[@]}" 2>&1 | tee "$out"; then
      [ "${#skip[@]}" = 0 ] || note "left out of this update, so it could finish: ${skip[*]}"
      rm -f "$out"; return 0
    fi
    new=0
    # "kind package": A = a dependency to take from CachyOS, or else leave out its partner
    while read -r dep pkg; do
      if [ "$dep" != - ] && [ "$dep" != hyprland ]; then
        repo=$(LC_ALL=C pacman -Si "$dep" 2>/dev/null | sed -n 's/^Repository *: *//p' | head -1)
        if [[ "$repo" == cachyos* && " ${extra[*]} " != *" $repo/$dep "* ]]; then extra+=("$repo/$dep"); new=1; continue; fi
      fi
      [ "$pkg" = hyprland ] && pkg=$dep
      [[ "$pkg" =~ ^(-|hyprland|glibc|lib32-glibc|gcc-libs|pacman|systemd|filesystem|linux.*)$ ]] && continue
      [[ " ${skip[*]} " == *" $pkg "* ]] || { skip+=("$pkg"); new=1; printf '  -- leaving out %s\n' "$pkg"; }
    done < <(sed -nE \
        -e "s/^:: installing ([^ ]+) .*breaks dependency '[^']*' required by ([^ ]+).*/\2 \1/p" \
        -e "s/^:: (removing [^ ]+ breaks|unable to satisfy) dependency '[^']*' required by ([^ ]+).*/\2 \2/p" \
        -e 's/^:: (.+)-[^- ]+-[^- ]+ and .+ are in conflict.*/- \1/p' \
        -e 's/^([^ :]+): \/.* exists in filesystem.*/- \1/p' "$out" | sort -u)
    # a download that failed gets one more go
    if [ "$new" = 0 ]; then
      { [ "$again" = 0 ] && grep -qE 'failed retrieving|failed to synchronize' "$out"; } || break
      again=1
    fi
  done
  rm -f "$out"; return 1
}
# The title bar plugin only loads into Omarchy's own build of Hyprland: put that back if
# another build replaced it, with whichever libraries it needs at Omarchy's versions.
keep_omarchy_hyprland(){
  local want have p out try new; local -a set=(omarchy/hyprland)
  want=$(LC_ALL=C pacman -Si omarchy/hyprland 2>/dev/null | sed -n 's/^Version *: *//p')
  have=$(pacman -Q hyprland 2>/dev/null | awk '{print $2}')
  { [ -n "$want" ] && [ -n "$have" ] && [ "$want" != "$have" ]; } || return 0
  say "Putting Omarchy's Hyprland back ($have -> $want)"
  pacman -Si omarchy/omarchy-hyprland-titlebars >/dev/null 2>&1 && set+=(omarchy/omarchy-hyprland-titlebars)
  for p in $(pacman -Qq | grep -E '^(aquamarine|hyprcursor|hyprgraphics|hyprlang|hyprutils|hyprwire)$'); do
    pacman -Si "extra/$p" >/dev/null 2>&1 && set+=("extra/$p")
  done
  out=$(mktemp)
  for try in $(seq 10); do
    if answer_yes sudo env LC_ALL=C OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --overwrite '/usr/share/omarchy/*' "${set[@]}" 2>&1 | tee "$out"; then
      rm -f "$out"; ok "Omarchy's Hyprland is back (title bars work again after a reboot)"; return 0
    fi
    new=0
    # anything else built for the newer libraries goes back to the matching version too
    for p in $(sed -nE "s/^:: installing [^ ]+ .*breaks dependency '[^']*' required by ([^ ]+).*/\1/p" "$out" | sort -u); do
      pacman -Si "extra/$p" >/dev/null 2>&1 && [[ " ${set[*]} " != *" extra/$p "* ]] && { set+=("extra/$p"); new=1; }
    done
    [ "$new" = 1 ] || break
  done
  rm -f "$out"; warn "couldn't put Omarchy's Hyprland back; see the errors at the end"; return 1
}
efi_on(){ [ "$(od -An -t u1 -j4 -N1 "/sys/firmware/efi/efivars/$1-8be4df61-93ca-11d2-aa0d-00e098032b8c" 2>/dev/null | tr -d ' ')" = 1 ]; }
boot_backend(){ omarchy-boot-backend 2>/dev/null; }
# The firmware may start one of Omarchy's own images directly, skipping the Limine menu
limine_first(){
  local lim order rest
  [ "$(boot_backend)" = limine ] || return 0
  lim=$(efibootmgr | sed -n 's/^Boot\([0-9A-F]\{4\}\)\*\? *Limine.*/\1/p' | head -1)
  order=$(efibootmgr | sed -n 's/^BootOrder: //p')
  { [ -n "$lim" ] && [ "${order%%,*}" != "$lim" ]; } || return 0
  rest=$(printf '%s' "$order" | tr , '\n' | grep -v "^$lim$" | paste -sd,)
  if sudo efibootmgr -q --bootorder "$lim${rest:+,$rest}"; then ok "Limine is first in the firmware boot order"; else warn "set Limine first in your BIOS boot order"; fi
}

echo "Hyprsidius tweaks for Omarchy. Enter your password once; the rest runs on its own."
echo "Log: $LOG"
sudo -v || { echo "No password given. Nothing was changed."; exit 1; }
( while kill -0 $$ 2>/dev/null; do sudo -n true 2>/dev/null; sleep 45; done ) >/dev/null 2>&1 &

if [ ! -f /etc/pacman.conf ] || ! command -v pacman >/dev/null; then echo "This isn't an Arch/Omarchy system."; exit 1; fi
free_g=$(df --output=avail -BG / | tail -1 | tr -dc 0-9)
if [ "${free_g:-0}" -lt 10 ]; then echo "Only ${free_g} GiB free on /. Omarchy needs 10 GiB for updates; free some space first."; exit 1; fi
for i in $(seq 30); do getent hosts archlinux.org >/dev/null && break; [ "$i" = 1 ] && echo "Waiting for the network..."; sleep 2; done
# @bios-check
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
  # a fully updated system first, so stale package lists can't break the steps below
  update_all || note "update before adding the repos didn't finish"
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
  say "Repo order: Omarchy first, then CachyOS, then Arch, multilib on"
  sudo "$HS_BIN" --pacman-order /etc/pacman.conf || warn "could not reorder /etc/pacman.conf"
  say "Updating to CachyOS builds (large download)"
  if update_all; then ok "system updated"; else warn "update stopped; see the errors at the end"; STOP_PKGS=1; fi
  keep_omarchy_hyprland
  command -v omarchy-migrate >/dev/null && { omarchy-migrate || warn "omarchy-migrate reported a problem"; }
  n=$(pacman -Sl cachyos cachyos-znver4 cachyos-core-znver4 cachyos-extra-znver4 2>/dev/null | grep -c '\[installed\]')
  ok "$n installed packages now come from CachyOS"
fi
"####;
pub const STEP_GAMING: &str = r####"
# drivers first, so pacman never has to guess a Vulkan driver
say "Steam, graphics drivers, MangoHud"
if [ "$STOP_PKGS" != 0 ]; then warn "Steam skipped until the system update works"
elif grep -q '^\[multilib\]' /etc/pacman.conf; then
  PAC -S --needed --noconfirm "${HS_GAME_PKGS[@]}" && ok "${HS_GAME_PKGS[*]}" || warn "Steam packages failed"
else warn "multilib is off: tick CachyOS repositories and run again"; fi
if [ "$STOP_PKGS" = 0 ]; then
  say "Gaming packages"
  pk=(cachyos-gaming-meta)
  for p in proton-cachyos-slr proton-cachyos; do inrepo "$p" && { pk+=("$p"); break; }; done
  if inrepo cachyos-gaming-meta; then
    PAC -S --needed --noconfirm "${pk[@]}" && ok "${pk[*]}" || warn "gaming packages failed"
  else warn "cachyos-gaming-meta not found (are the CachyOS repos added?)"; fi
fi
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
  pk=(cachyos-settings ananicy-cpp)
  # Omarchy ships its own build of power-profiles-daemon, which clashes with the stock one
  pacman -T power-profiles-daemon >/dev/null 2>&1 || pk+=(power-profiles-daemon)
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
/// Used when the repos step isn't ticked: never install a kernel against stale package lists.
pub const SYNC: &str = r####"
if [ "$STOP_PKGS" = 0 ]; then
  say "System update (a kernel needs current packages)"
  if update_all; then ok "system updated"; else warn "update stopped; run 'omarchy update' to see why"; STOP_PKGS=1; fi
fi
"####;
pub const STEP_KERNEL: &str = r####"
say "CachyOS kernel"
kset=$(command -v omarchy-kernel); kcmd=$(command -v omarchy-boot-cmdline); kbuild=$(command -v omarchy-boot-rebuild)
if [ "$STOP_PKGS" != 0 ]; then warn "kernel skipped: CachyOS repos aren't ready"
elif efi_on SecureBoot && [ "$(boot_backend)" != limine ]; then warn "kernel skipped: Secure Boot is on and only trusts Omarchy's kernel here"
elif [ -z "$kset" ] || [ -z "$kcmd" ] || [ -z "$kbuild" ]; then warn "kernel skipped: update Omarchy first (omarchy update)"
elif PAC -S --needed --noconfirm linux-cachyos linux-cachyos-headers; then
  sudo "$kcmd" set hyprsidius-cachyos nowatchdog zswap.enabled=0 || warn "kernel options not set"
  sudo "$kbuild" || warn "boot image rebuild reported a problem"
  if sudo "$kset" set linux-cachyos; then ok "linux-cachyos is the default (Omarchy's kernel stays in the boot menu)"
  else warn "couldn't make linux-cachyos the default"; fi
  limine_first
else warn "kernel packages failed"; fi
"####;
/// Omarchy only: reasons the EAC kernel can't be used at all.
pub const EAC_PRE: &str = r####"
EAC_SKIP=""
if [ "$(boot_backend)" != limine ]; then
  b=$(boot_backend); EAC_SKIP="Easy Anti-Cheat kernel skipped: it needs the Limine boot loader, this PC uses ${b:-another one}"
elif grep -q '\.snapshots' /proc/cmdline; then EAC_SKIP="Easy Anti-Cheat kernel skipped: this is a snapshot, start your normal system first"; fi
"####;
/// Runs before anything is changed. Rebooting into the BIOS saves the setup, so the next login carries on by itself.
/// Exit code 75: rebooting, stop whatever called this.
pub const BIOS_CHECK: &str = r####"
if [ -z "$EAC_SKIP" ]; then
  say "Easy Anti-Cheat: checking the BIOS settings first"
  todo=()
  [ "$(cat /sys/class/tpm/tpm0/tpm_version_major 2>/dev/null)" = 2 ] || todo+=("Turn on TPM 2.0 (AMD fTPM / Intel PTT)")
  { compgen -G '/sys/firmware/acpi/tables/IVRS*' || compgen -G '/sys/firmware/acpi/tables/DMAR*'; } >/dev/null || todo+=("Turn on IOMMU (AMD-Vi / VT-d)")
  if ! efi_on SetupMode && ! sudo test -f /var/lib/sbctl/keys/KEK/KEK.key; then
    todo+=("Turn Secure Boot off and delete its keys, so it is in Setup Mode (Windows with BitLocker: save your recovery key first)")
  fi
  if [ ${#todo[@]} -gt 0 ]; then
    echo "  Fortnite's kernel needs these BIOS settings before it can be set up (take a photo):"
    printf '    - %s\n' "${todo[@]}"
    echo "  Nothing has been changed yet. If you reboot into the BIOS, this setup opens again by itself after you log in."
    read -r -p "  Reboot into the BIOS now? N carries on without Fortnite's kernel. [y/N] " a
    if [[ "$a" == [yY]* ]]; then
      "$HS_BIN" --resume-arm ${HS_RESUME:-$HS_WHAT} || echo "  Couldn't save the setup: start it again yourself after the BIOS."
      systemctl reboot --firmware-setup && exit 75
      warn "couldn't reboot into the BIOS"
    fi
    EAC_SKIP="Easy Anti-Cheat kernel skipped: change the BIOS settings listed at the start, then press Set up under Fortnite"
  else ok "ready. Near the end it asks before it adds its Secure Boot keys"; fi
fi
"$HS_BIN" --resume-clear
[ -z "$EAC_SKIP" ] || echo "  $EAC_SKIP"
"####;
pub const STEP_EAC: &str = r####"
say "Easy Anti-Cheat kernel (linux-cachyos-eac)"
uki=/etc/limine-entry-tool.d/zz-hyprsidius-eac.conf
esp=$(sudo bootctl --print-esp-path 2>/dev/null); esp=${esp:-/boot}
free_m=$(sudo df --output=avail -BM "$esp" 2>/dev/null | tail -1 | tr -dc 0-9)
if [ -n "$EAC_SKIP" ]; then note "$EAC_SKIP"
elif [ "$STOP_PKGS" != 0 ]; then warn "EAC skipped: CachyOS repos aren't ready"
elif [ "${free_m:-0}" -lt 600 ]; then warn "EAC skipped: only ${free_m:-0} MiB free on $esp, it needs about 600"
elif PAC -S --needed --noconfirm cachyos-settings limine-mkinitcpio-hook sbctl sbsigntools tpm2-tools efibootmgr cachyos-eac-signing-key && command -v eac-setup >/dev/null; then
  # EAC rejects unified kernel images, which Omarchy turns on. Same kind of override Omarchy ships for the DGX Spark.
  sudo touch /etc/default/limine
  sudo sed -i '/^[[:space:]]*ENABLE_UKI[[:space:]]*=/d' /etc/default/limine
  printf '# hyprsidius-tweaks: Easy Anti-Cheat does not accept unified kernel images\nENABLE_UKI=no\n' | sudo tee "$uki" >/dev/null
  if sudo "$(command -v omarchy-boot-rebuild)" && sudo sh -c 'ls "$1/$(cat /etc/machine-id)"/*/vmlinuz' _ "$esp" >/dev/null 2>&1; then
    limine_first
    if sudo env EAC_BOOT_MANAGER=limine OMARCHY_ALLOW_DIRECT_PACMAN=1 eac-setup; then ok "EAC kernel set up, your default kernel is unchanged"; EAC_DONE=1
    else warn "EAC setup not finished: follow its message above, then press Set up under Fortnite"; fi
  else
    sudo rm -f "$uki"
    if sudo "$(command -v omarchy-boot-rebuild)"; then warn "EAC skipped: the boot entries didn't rebuild, so they were put back as they were"
    else warn "the boot entries didn't rebuild. DON'T REBOOT: run 'sudo omarchy-boot-rebuild' and check its message"; fi
  fi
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
[ ${#NOTES[@]} -eq 0 ] || { printf '\nSkipped:\n'; printf '  - %s\n' "${NOTES[@]}"; }
if [ ${#FAILS[@]} -ne 0 ]; then
  sleep 1
  ERRS=$(grep -aE '^(error|==> ERROR|curl:|gpg:)|: error:|failed to |exists in filesystem|breaks dependency|are in conflict' "$LOG" | grep -v 'failed retrieving file' | tail -n 12)
  [ -z "$ERRS" ] || printf '\nErrors:\n%s\n' "$ERRS"
  if command -v wl-copy >/dev/null; then
    printf '%s\n' "${FAILS[@]}" "$ERRS" | wl-copy && echo "(Copied to the clipboard: just paste it.)"
  fi
fi
echo "Log: $LOG"
bios=0
if [ "${EAC_DONE:-0}" = 1 ] && ! efi_on SecureBoot; then
  bios=1
  echo
  echo "Last step for Fortnite: turn Secure Boot ON in the BIOS. Don't restore the factory keys."
  grep -qi micro-star /sys/class/dmi/id/board_vendor 2>/dev/null && echo "MSI board: set Image Execution Policy to Deny Execute for every device type."
fi
[ "${EAC_DONE:-0}" = 1 ] && echo "To play: 'Reboot into Easy Anti-Cheat' in the app menu, or 'sudo eac-setup boot'. A normal reboot goes back to your default kernel."
if [ "${HS_NO_REBOOT:-0}" != 1 ]; then
  echo
  if [ ${#FAILS[@]} -ne 0 ]; then echo "Fix the items above first, then reboot once."
  elif [ "$bios" = 1 ]; then
    read -r -p "One reboot applies everything. Reboot into the BIOS now? [y/N] " a; [[ "$a" == [yY]* ]] && systemctl reboot --firmware-setup
  else
    read -r -p "One reboot applies everything. Reboot now? [y/N] " a; [[ "$a" == [yY]* ]] && systemctl reboot
  fi
fi
[ ${#FAILS[@]} -eq 0 ]
"####;
pub const UNDO: &str = r####"#!/usr/bin/env bash
# Hyprsidius: undo the Omarchy tweaks (the guide's rollback).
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
( while kill -0 $$ 2>/dev/null; do sudo -n true 2>/dev/null; sleep 45; done ) >/dev/null 2>&1 &
command -v snapper >/dev/null && sudo snapper -c root create -d "hyprsidius before undo $(date +%F)" >/dev/null && ok "snapshot made"

say "CachyOS kernel"
rebuild=0
if pacman -Qq linux-cachyos >/dev/null 2>&1; then
  back=""; for k in linux-omarchy linux; do pacman -Qq "$k" >/dev/null 2>&1 && { back=$k; break; }; done
  kset=$(command -v omarchy-kernel)
  if [ -n "$kset" ] && [ -n "$back" ] && sudo "$kset" set "$back"; then
    pk=(linux-cachyos); pacman -Qq linux-cachyos-headers >/dev/null 2>&1 && pk+=(linux-cachyos-headers)
    PAC -R --noconfirm "${pk[@]}" && ok "removed, $back is the default" || warn "couldn't remove linux-cachyos ($back is the default)"
    c=$(command -v omarchy-boot-cmdline); [ -n "$c" ] && sudo "$c" unset hyprsidius-cachyos
    rebuild=1
  else warn "couldn't switch to Omarchy's kernel, so the CachyOS kernel was kept"; fi
else ok "not installed"; fi
if pacman -Qq linux-cachyos-eac >/dev/null 2>&1; then
  warn "the EAC kernel and its Secure Boot keys are left in place"
elif [ -f /etc/limine-entry-tool.d/zz-hyprsidius-eac.conf ]; then
  sudo rm -f /etc/limine-entry-tool.d/zz-hyprsidius-eac.conf && ok "boot images back to Omarchy's format"; rebuild=1
fi
b=$(command -v omarchy-boot-rebuild)
if [ "$rebuild" = 1 ] && [ -n "$b" ]; then sudo "$b" || warn "the boot entries didn't rebuild. Don't reboot before 'sudo omarchy-boot-rebuild' works"; fi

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
sudo sed -i '/^# hyprsidius: current Arch multilib/,+1d' /etc/pacman.conf
echo "Installed packages (cachyos-settings, gaming-meta, ...) stay; remove them with pacman if you want."
echo "Reboot to finish. Log: $LOG"
"####;
/// CachyOS: the official eac-setup from cachyos-settings installs linux-cachyos-eac and everything it needs.
pub const EAC_CACHY: &str = r####"#!/usr/bin/env bash
set -uo pipefail
say(){ printf '\n\033[1;97m:: %s\033[0m\n' "$*"; }
ok(){ printf '\033[1;32m  ok\033[0m %s\n' "$*"; }
warn(){ printf '\033[1;33m  !!\033[0m %s\n' "$*"; }
efi_on(){ [ "$(od -An -t u1 -j4 -N1 "/sys/firmware/efi/efivars/$1-8be4df61-93ca-11d2-aa0d-00e098032b8c" 2>/dev/null | tr -d ' ')" = 1 ]; }
echo "Sets up linux-cachyos-eac for Fortnite and other Easy Anti-Cheat v2 games. Your normal kernel stays the default."
sudo -v || { echo "No password given. Nothing was changed."; exit 1; }
EAC_SKIP=""
# @bios-check
[ -z "$EAC_SKIP" ] || exit 1
for i in $(seq 30); do getent hosts archlinux.org >/dev/null && break; [ "$i" = 1 ] && echo "Waiting for the network..."; sleep 2; done
sudo pacman -Syu --needed cachyos-settings || exit 1
command -v eac-setup >/dev/null || { echo "eac-setup is missing: cachyos-settings 1.4.4 or newer is needed."; exit 1; }
sudo eac-setup || exit 1
if ! efi_on SecureBoot; then
  echo; echo "Last step: turn Secure Boot ON in the BIOS. Don't restore the factory keys."
  grep -qi micro-star /sys/class/dmi/id/board_vendor 2>/dev/null && echo "MSI board: set Image Execution Policy to Deny Execute for every device type."
  read -r -p "Reboot into the BIOS now? [y/N] " a; [[ "$a" == [yY]* ]] && systemctl reboot --firmware-setup
fi
"####;
