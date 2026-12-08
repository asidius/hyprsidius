#!/bin/bash
# Hyprsidius: replug USB as root, then restart the audio system so it picks the dongle up fresh, keeping
# your volume. Usage: usb-replug-user.sh <seconds> <method> <restart-audio 0|1> <root command...>
secs="${1:-3}"; method="${2:-auto}"; audio="${3:-1}"; shift 3
vol=""
command -v wpctl >/dev/null && vol="$(wpctl get-volume @DEFAULT_AUDIO_SINK@ 2>/dev/null | awk '{print $2}')"
"$@" "$secs" "$method" || exit $?
[ "$audio" = 1 ] || exit 0
sleep 2
systemctl --user restart wireplumber pipewire pipewire-pulse 2>/dev/null
sleep 2
[ -n "$vol" ] && wpctl set-volume @DEFAULT_AUDIO_SINK@ "$vol" 2>/dev/null
exit 0
