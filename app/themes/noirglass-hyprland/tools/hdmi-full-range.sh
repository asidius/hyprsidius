#!/usr/bin/env bash
# Full-range colour on an HDMI monitor with an AMD GPU (Noir Glass Shell).
#
# Why: amdgpu sends limited-range RGB (grey blacks) to HDMI monitors on TV timings such as 1080p60, because the
# monitor's EDID has an HDMI/CEA extension block. Hyprland worked around it with a custom modeline; Umbriel has no
# modelines, and the Dell rejects other timings. So this gives the kernel a copy of the monitor's own EDID with the
# CEA extension removed: the monitor is then driven like DVI - same 1920x1080@60, full-range RGB (no HDMI audio).
#
#   hdmi-full-range.sh --test     try it live, nothing saved (lost on reboot)
#   hdmi-full-range.sh            make it permanent (firmware file, initramfs, kernel option) and apply live
#   hdmi-full-range.sh --undo     remove everything, back to the monitor's own EDID
# Optional last argument: connector (default HDMI-A-1).
set -uo pipefail
ACT=persist; case "${1:-}" in --test) ACT=test; shift;; --undo) ACT=undo; shift;; esac
CON="${1:-HDMI-A-1}"
NAME="noirglass-$CON.bin"; FW="/usr/lib/firmware/edid/$NAME"; PARAM="drm.edid_firmware=$CON:edid/$NAME"
TMP="$(mktemp)"; trap 'rm -f "$TMP"' EXIT
say(){ printf '\033[1;97m::\033[0m %s\n' "$*"; }
warn(){ printf '\033[1;33m!!\033[0m %s\n' "$*"; }

# ---- kernel command line helpers (Limine, systemd-boot/sdboot-manage, GRUB, UKI)
cmdline_edit() {   # $1 = add|remove ; removes old video=<con> entries from earlier versions of this script too
  local add="$1" changed=0
  if [ -f /etc/default/limine ]; then
    sudo cp -n /etc/default/limine /etc/default/limine.pre-noirglass
    sudo sed -i -e '/noirglass-hdmi/d' -e "/^KERNEL_CMDLINE.*video=$CON:/d" -e "/^KERNEL_CMDLINE.*drm.edid_firmware=$CON:/d" /etc/default/limine
    [ "$add" = add ] && printf '%s\n' "# noirglass-hdmi (tools/hdmi-full-range.sh)" "KERNEL_CMDLINE[default]+=\" $PARAM\"" | sudo tee -a /etc/default/limine >/dev/null
    changed=limine
  elif [ -f /etc/sdboot-manage.conf ]; then
    sudo cp -n /etc/sdboot-manage.conf /etc/sdboot-manage.conf.pre-noirglass
    sudo sed -i -E "/^LINUX_OPTIONS=/{s# ?(video|drm\.edid_firmware)=$CON:[^ \"]*##g}" /etc/sdboot-manage.conf
    [ "$add" = add ] && sudo sed -i -E "s#^(LINUX_OPTIONS=\"[^\"]*)\"#\1 $PARAM\"#" /etc/sdboot-manage.conf
    changed=sdboot
  elif [ -f /etc/default/grub ]; then
    sudo cp -n /etc/default/grub /etc/default/grub.pre-noirglass
    sudo sed -i -E "/^GRUB_CMDLINE_LINUX_DEFAULT=/{s# ?(video|drm\.edid_firmware)=$CON:[^ \"']*##g}" /etc/default/grub
    [ "$add" = add ] && sudo sed -i -E "s#^(GRUB_CMDLINE_LINUX_DEFAULT=[\"'][^\"']*)([\"'])#\1 $PARAM\2#" /etc/default/grub
    changed=grub
  fi
  if [ -f /etc/kernel/cmdline ]; then
    sudo cp -n /etc/kernel/cmdline /etc/kernel/cmdline.pre-noirglass
    local t; t="$(sed -E "s# ?(video|drm\.edid_firmware)=$CON:[^ ]*##g" /etc/kernel/cmdline)"
    [ "$add" = add ] && t="$t $PARAM"
    echo "$t" | sudo tee /etc/kernel/cmdline >/dev/null
  fi
  [ "$changed" = 0 ] && [ ! -f /etc/kernel/cmdline ] && warn "No known bootloader config - add '$PARAM' to the kernel command line yourself"
  # rebuild initramfs (it has to carry the EDID file, amdgpu loads before the root filesystem) and boot entries
  say "Rebuilding initramfs and boot entries"
  if command -v limine-mkinitcpio >/dev/null; then sudo limine-mkinitcpio
  elif command -v mkinitcpio >/dev/null; then sudo mkinitcpio -P >/dev/null; fi
  case "$changed" in
    limine) command -v limine-update >/dev/null && sudo limine-update ;;
    sdboot) sudo sdboot-manage gen ;;
    grub)   sudo grub-mkconfig -o /boot/grub/grub.cfg ;;
  esac
}

# ---- live override through debugfs (no reboot)
live() {   # $1 = file to load, or "reset"
  sudo sh -c '
    found=0
    for d in /sys/kernel/debug/dri/*/'"$CON"'; do
      [ -e "$d/edid_override" ] || continue; found=1
      if [ "$1" = reset ]; then echo reset > "$d/edid_override"; else cat "$1" > "$d/edid_override"; fi
      [ -e "$d/trigger_hotplug" ] && echo 1 > "$d/trigger_hotplug"
    done
    [ $found = 1 ]' sh "$1" || warn "live switch unavailable (debugfs) - reboot to apply"
}

# ---- Umbriel: undo the 59 Hz experiment from earlier versions; the monitor runs its normal 1920x1080@60
U="${XDG_CONFIG_HOME:-$HOME/.config}/umbriel/config.toml"
[ -f "$U" ] && sed -i -E 's/^mode = "1920x1080@59[0-9.]*".*/mode = "1920x1080@60"/' "$U"

if [ "$ACT" = undo ]; then
  say "Removing the EDID override for $CON"
  sudo rm -f "$FW" /etc/mkinitcpio.conf.d/noirglass-edid.conf
  cmdline_edit remove
  live reset
  say "Done. Reboot to be sure."; exit 0
fi

# ---- build the EDID: the monitor's own base block, CEA/HDMI extension dropped, checksum fixed
SRC="$(command ls /sys/class/drm/card*-"$CON"/edid 2>/dev/null | head -1)"
[ -n "$SRC" ] || { warn "No EDID found for $CON (is it connected?)"; exit 1; }   # sysfs reports size 0, python checks the content
python3 - "$SRC" "$TMP" <<'PY' || exit 1
import sys
d = open(sys.argv[1], "rb").read()
if len(d) < 128 or d[:8] != bytes([0, 255, 255, 255, 255, 255, 255, 0]):
    sys.exit("!! not a valid EDID")
b = bytearray(d[:128])
print(f":: monitor EDID: {len(d)} bytes, {d[126]} extension block(s) -> keeping the 128-byte base block")
b[126] = 0
b[127] = (256 - sum(b[:127]) % 256) % 256
open(sys.argv[2], "wb").write(bytes(b))
PY

if [ "$ACT" = test ]; then
  say "Applying live (until reboot). The HDMI monitor blinks once."
  live "$TMP"
  say "Look at the blacks now. Permanent: run again without --test. Back: hdmi-full-range.sh --undo"
  exit 0
fi

say "Installing $FW"
sudo install -Dm644 "$TMP" "$FW"
sudo install -d /etc/mkinitcpio.conf.d
echo "FILES+=($FW)   # Noir Glass: HDMI full-range EDID" | sudo tee /etc/mkinitcpio.conf.d/noirglass-edid.conf >/dev/null
cmdline_edit add
live "$FW"
say "Done. Full-range now; after reboot the kernel loads it itself ($PARAM)."
