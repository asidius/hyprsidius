#!/bin/bash
# Hyprsidius: disconnect every USB device for a few seconds, then connect them again, like pulling the
# plugs out and back in (fixes USB audio dongles that come up quiet after a shutdown).
# Runs as root. Usage: usb-replug.sh [seconds]
# Ports with a USB drive on them are left alone, so a USB system disk is never cut off.
secs="${1:-3}"
case "$secs" in ''|*[!0-9]*) secs=3;; esac
SYS="${HS_SYS:-/sys}"; RUN="${HS_RUN:-/run}"   # (test hooks)
[ "$(id -u)" = 0 ] || [ -n "${HS_SYS:-}" ] || { echo "Needs root"; exit 1; }

# never run twice at once, or twice within a minute (login autostart + a click)
exec 9>$RUN/hyprsidius-usb-replug.lock
flock -n 9 || exit 0
last=$RUN/hyprsidius-usb-replug.last
if [ -f "$last" ] && [ $(( $(date +%s) - $(cat "$last" 2>/dev/null || echo 0) )) -lt 20 ]; then exit 0; fi
date +%s > "$last"

has_storage(){ ls -d "$1"/*/host*/target*/*/block >/dev/null 2>&1 || find "$1" -maxdepth 6 -name block -print -quit 2>/dev/null | grep -q .; }

# 1. turn off every root-hub port that has something plugged in (the kernel sees an unplug)
ports=()
for p in $SYS/bus/usb/devices/usb*/*-0:1.0/usb*-port*; do
  [ -w "$p/disable" ] || continue
  bus="${p##*/usb}"; bus="${bus%%-port*}"; n="${p##*-port}"
  dev="$SYS/bus/usb/devices/${bus}-${n}"
  [ -e "$dev" ] || continue                       # nothing plugged in
  if has_storage "$dev"; then echo "skip ${bus}-${n}: a USB drive is on it"; continue; fi
  ports+=("$p")
done

if [ ${#ports[@]} -gt 0 ]; then
  trap 'for p in "${ports[@]}"; do echo 0 > "$p/disable" 2>/dev/null; done' EXIT
  for p in "${ports[@]}"; do echo 1 > "$p/disable"; done
  echo "unplugged ${#ports[@]} port(s) for ${secs}s"
  sleep "$secs"
  for p in "${ports[@]}"; do echo 0 > "$p/disable"; done
  trap - EXIT
  echo "plugged back in"
  exit 0
fi

# 2. older kernels without port 'disable': deauthorise each device instead
devs=()
for d in $SYS/bus/usb/devices/[0-9]*-[0-9]*; do
  [[ "${d##*/}" == *:* ]] && continue
  [ -w "$d/authorized" ] || continue
  [[ "${d##*/}" == *.* ]] && continue             # only devices on root ports; hubs take theirs along
  has_storage "$d" && continue
  devs+=("$d")
done
[ ${#devs[@]} -gt 0 ] || { echo "no USB devices to replug"; exit 0; }
trap 'for d in "${devs[@]}"; do echo 1 > "$d/authorized" 2>/dev/null; done' EXIT
for d in "${devs[@]}"; do echo 0 > "$d/authorized"; done
echo "disconnected ${#devs[@]} device(s) for ${secs}s"
sleep "$secs"
for d in "${devs[@]}"; do echo 1 > "$d/authorized"; done
trap - EXIT
echo "connected again"
