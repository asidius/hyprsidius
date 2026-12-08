#!/bin/bash
# Hyprsidius: replug USB as root, then have the audio system pick the dongle up fresh, keeping your volume,
# your default output and input, and every app's audio (Discord, games, browsers) on them.
# Only WirePlumber restarts: restarting PipeWire itself cut apps' audio connections, and apps like Discord
# don't reconnect until they're restarted.
# Usage: usb-replug-user.sh <seconds> <method> <restart-audio 0|1> <root command...>
secs="${1:-3}"; method="${2:-auto}"; audio="${3:-1}"; shift 3
vol=""; sink=""; src=""
command -v wpctl >/dev/null && vol="$(wpctl get-volume @DEFAULT_AUDIO_SINK@ 2>/dev/null | awk '{print $2}')"
if command -v pactl >/dev/null; then
  sink="$(pactl get-default-sink 2>/dev/null)"; src="$(pactl get-default-source 2>/dev/null)"
fi
"$@" "$secs" "$method" || exit $?
[ "$audio" = 1 ] || exit 0
sleep 2
systemctl --user restart wireplumber 2>/dev/null
# wait for the dongle to show up again (up to 10 s)
for _ in $(seq 20); do
  [ -z "$sink" ] || pactl list short sinks 2>/dev/null | grep -q "	$sink	" && break
  sleep 0.5
done
if command -v pactl >/dev/null; then
  [ -n "$sink" ] && pactl set-default-sink "$sink" 2>/dev/null
  [ -n "$src" ] && pactl set-default-source "$src" 2>/dev/null
  # apps that fell back to another device while the dongle was gone: move them back
  [ -n "$sink" ] && pactl list short sink-inputs 2>/dev/null | cut -f1 | while read -r id; do
    pactl move-sink-input "$id" "$sink" 2>/dev/null; done
  [ -n "$src" ] && pactl list short source-outputs 2>/dev/null | cut -f1 | while read -r id; do
    pactl move-source-output "$id" "$src" 2>/dev/null; done
fi
[ -n "$vol" ] && wpctl set-volume @DEFAULT_AUDIO_SINK@ "$vol" 2>/dev/null
exit 0
