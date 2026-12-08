#!/bin/bash
# Hyprsidius: take USB devices away for a few seconds and bring them back, as close to pulling the plug as the
# hardware allows (fixes USB audio dongles that come up quiet after a shutdown). Runs as root.
# Usage: usb-replug.sh [seconds] [auto|power|controller|ports]
#   power       cut the power to the ports USB audio devices are on (needs uhubctl and a hub that can switch power)
#   controller  reset each USB controller (every device on it re-initialises)
#   ports       turn ports off and on (lightest; the device keeps power)
#   auto        power if possible, else controller, else ports
# Ports and controllers with a USB drive on them are left alone.
secs="${1:-3}"; method="${2:-auto}"
case "$secs" in ''|*[!0-9]*) secs=3;; esac
[ "$(id -u)" = 0 ] && unset HS_SYS HS_RUN       # test hooks are for unprivileged tests only
SYS="${HS_SYS:-/sys}"; RUN="${HS_RUN:-/run}"
[ "$(id -u)" = 0 ] || [ -n "${HS_SYS:-}" ] || { echo "Needs root"; exit 1; }

exec 9>"$RUN/hyprsidius-usb-replug.lock"
flock -n 9 || exit 0
last="$RUN/hyprsidius-usb-replug.last"
if [ -f "$last" ] && [ $(( $(date +%s) - $(cat "$last" 2>/dev/null || echo 0) )) -lt 20 ]; then exit 0; fi
date +%s > "$last"

has_storage(){ find "$1" -maxdepth 8 -name block -print -quit 2>/dev/null | grep -q .; }

# ---- 1. power: uhubctl cycles VBUS on the ports that USB audio devices sit on
power_cycle(){
  command -v uhubctl >/dev/null || return 1
  local done=0 d name hub port
  for d in "$SYS"/bus/usb/devices/[0-9]*-[0-9]*; do
    name="${d##*/}"; [[ "$name" == *:* ]] && continue
    grep -qx 01 "$d"/"$name":*/bInterfaceClass 2>/dev/null || continue     # 01 = audio
    hub="${name%.*}"; port="${name##*.}"
    if [ "$hub" = "$name" ]; then hub="${name%%-*}"; port="${name#*-}"; fi  # on a root port: hub = bus number
    if uhubctl -l "$hub" -p "$port" -a cycle -d "$secs" >/dev/null 2>&1; then
      echo "power cut on $hub port $port for ${secs}s"; done=1
    fi
  done
  [ "$done" = 1 ]
}

# ---- 2. controller: unbind and bind each xHCI controller
controller_reset(){
  local drv="$SYS/bus/pci/drivers/xhci_hcd" c ctrls=()
  [ -d "$drv" ] || return 1
  for c in "$drv"/0000:*; do
    [ -e "$c" ] || continue
    if has_storage "$SYS/bus/pci/devices/${c##*/}/"; then echo "skip controller ${c##*/}: a USB drive is on it"; continue; fi
    ctrls+=("${c##*/}")
  done
  [ ${#ctrls[@]} -gt 0 ] || return 1
  trap 'for c in "${ctrls[@]}"; do echo "$c" > "$drv/bind" 2>/dev/null; done' EXIT
  for c in "${ctrls[@]}"; do echo "$c" > "$drv/unbind"; done
  echo "reset ${#ctrls[@]} USB controller(s), ${secs}s"
  sleep "$secs"
  for c in "${ctrls[@]}"; do echo "$c" > "$drv/bind"; done
  trap - EXIT
  return 0
}

# ---- 3. ports: logical disable / enable
ports_off_on(){
  local p bus n dev ports=()
  for p in "$SYS"/bus/usb/devices/usb*/*-0:1.0/usb*-port*; do
    [ -w "$p/disable" ] || continue
    bus="${p##*/usb}"; bus="${bus%%-port*}"; n="${p##*-port}"
    dev="$SYS/bus/usb/devices/${bus}-${n}"
    [ -e "$dev" ] || continue
    if has_storage "$dev/"; then echo "skip ${bus}-${n}: a USB drive is on it"; continue; fi
    ports+=("$p")
  done
  [ ${#ports[@]} -gt 0 ] || return 1
  trap 'for p in "${ports[@]}"; do echo 0 > "$p/disable" 2>/dev/null; done' EXIT
  for p in "${ports[@]}"; do echo 1 > "$p/disable"; done
  echo "turned off ${#ports[@]} port(s) for ${secs}s"
  sleep "$secs"
  for p in "${ports[@]}"; do echo 0 > "$p/disable"; done
  trap - EXIT
  return 0
}

case "$method" in
  power) power_cycle || { echo "power switching not available here; resetting the controllers instead"; controller_reset || ports_off_on; } ;;
  controller) controller_reset || ports_off_on ;;
  ports) ports_off_on ;;
  *) power_cycle || controller_reset || ports_off_on ;;
esac
echo "done"
