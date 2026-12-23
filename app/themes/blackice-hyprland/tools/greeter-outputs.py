#!/usr/bin/env python3
"""Print [output] lines for greeter.toml from `hyprctl monitors all -j`."""
import json, re, subprocess, sys
try:
    data = json.loads(subprocess.run(["hyprctl", "monitors", "all", "-j"], capture_output=True, text=True, timeout=10).stdout)
except Exception:
    sys.exit(0)                      # no layout info: greeter picks automatic settings
outs = sorted([m for m in data if not m.get("disabled")], key=lambda m: (m.get("x", 0), m.get("y", 0)))
if not outs:
    sys.exit(0)
lay, rr, sc = [], [], []
for m in outs:
    best = 0.0
    for s in m.get("availableModes", []):
        g = re.match(rf'{m["width"]}x{m["height"]}@([\d.]+)Hz', s)
        if g: best = max(best, float(g[1]))
    lay.append(f'{m["name"]}:{m.get("x",0)},{m.get("y",0)}')
    rr.append(f'{m["name"]}:{round(best or float(m.get("refreshRate", 60)))}')
    sc.append(f'{m["name"]}:{float(m.get("scale",1)):g}')
print(f'layout = "{"; ".join(lay)}"')
print(f'refresh_rate = "{"; ".join(rr)}"')
print(f'scales = "{"; ".join(sc)}"')
