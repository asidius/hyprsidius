#!/usr/bin/env python3
"""Put /etc/pacman.conf's repos in the order CachyOS needs: [options], the [cachyos*] repos, then the rest,
with [multilib] switched on and Omarchy's own repo last (so CachyOS builds win). Run as root.
Usage: pacman_order.py [file]   (prints what changed; the original is copied next to it first)."""

import re
import shutil
import sys
import time


def reorder(text):
    lines = text.split("\n")
    # switch on [multilib] and the Include line right under it
    for i, l in enumerate(lines):
        if re.match(r"^\s*#\s*\[multilib\]\s*$", l):
            lines[i] = "[multilib]"
            for j in range(i + 1, min(i + 4, len(lines))):
                if re.match(r"^\s*#\s*Include\s*=", lines[j]):
                    lines[j] = lines[j].lstrip("# \t")
                    break
                if lines[j].strip() and not lines[j].lstrip().startswith("#"):
                    break
    head, sections, cur = [], [], None
    for l in lines:
        m = re.match(r"^\[([^\]]+)\]\s*$", l)
        if m:
            cur = [m[1], [l]]
            sections.append(cur)
        elif cur is None:
            head.append(l)
        else:
            cur[1].append(l)
    if not sections:
        return text

    def body(s):
        b = list(s[1])
        while len(b) > 1 and not b[-1].strip():
            b.pop()
        return b
    opts = [s for s in sections if s[0] == "options"]
    cachy = [s for s in sections if s[0].startswith("cachyos")]
    omarchy = [s for s in sections if s[0] == "omarchy"]
    rest = [s for s in sections if s not in opts and s not in cachy and s not in omarchy]
    out = list(head)
    while out and not out[-1].strip():
        out.pop()
    for s in opts + cachy + rest + omarchy:
        if out:
            out.append("")
        out += body(s)
    return "\n".join(out).rstrip("\n") + "\n"


def order_of(text):
    return re.findall(r"^\[([^\]]+)\]\s*$", text, re.M)


def main(path="/etc/pacman.conf"):
    old = open(path).read()
    new = reorder(old)
    if new == old:
        print("pacman.conf already in the right order:", " ".join(order_of(old)))
        return 0
    bak = f"{path}.hyprsidius-{time.strftime('%Y%m%d-%H%M%S')}"
    shutil.copy2(path, bak)
    open(path, "w").write(new)
    print("pacman.conf order:", " ".join(order_of(new)), f"(old file: {bak})")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
