#!/usr/bin/env python3
"""Black ICE: Noir Glass (KDE) redrawn in the teal and near-black palette. Run from the repo root."""
import os, re, shutil
from PIL import Image, ImageOps

# grey level -> palette colour; anything between is blended
RAMP = [(0, "000000"), (4, "010405"), (9, "04090a"), (15, "080f10"), (23, "0f1617"), (33, "192426"),
        (45, "202d2f"), (60, "2b3b3e"), (90, "4a5d60"), (143, "829194"), (229, "e4ebeb"), (255, "ffffff")]
NAMED = {"f5bde6": "a9a6d8", "f5a97f": "f0a27a", "eed49f": "efc27a", "ed8796": "ff7d88", "a6da95": "8ed9a0",
         "8bd5ca": "6ec8cc", "8aadf4": "78aecb", "d26a6a": "ff7d88", "d6b97a": "efc27a", "8fbf8f": "8ed9a0"}
ACCENT, HOVER, BASE = (110, 200, 204), (74, 130, 134), (1, 4, 5)

def rgb(h): return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

def tint(c):
    named = NAMED.get("%02x%02x%02x" % c)
    if named: return rgb(named)
    if max(c) - min(c) > 16: return c          # real colours stay
    v = sum(c) / 3
    for (a, ha), (b, hb) in zip(RAMP, RAMP[1:]):
        if v <= b:
            t = (v - a) / (b - a)
            return tuple(round(x + (y - x) * t) for x, y in zip(rgb(ha), rgb(hb)))
    return c

def recolour(text):
    text = re.sub(r"#([0-9a-fA-F]{8}|[0-9a-fA-F]{6})(?![0-9a-fA-F])",
                  lambda m: "#%s%02x%02x%02x" % ((m[1][:2] if len(m[1]) == 8 and False else "",) + tint(rgb(m[1][:6].lower()))) + m[1][6:], text)
    def triple(m, sep=","): return m[1] + sep.join(map(str, tint((int(m[2]), int(m[3]), int(m[4])))))
    text = re.sub(r"(rgba?\()([0-9a-fA-F]{6})(?=[0-9a-fA-F]{2}\)|\))", lambda m: m[1] + "%02x%02x%02x" % tint(rgb(m[2].lower())), text)
    text = re.sub(r"(rgba?\(\s*)(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", triple, text)
    text = re.sub(r"([34]8;2;)(\d+);(\d+);(\d+)", lambda m: triple(m, ";"), text)
    text = re.sub(r"(?m)^([\w. \-]+=\s*|.*--key \w*Color )(\d{1,3}),(\d{1,3}),(\d{1,3})(?=\s*$)", triple, text)
    return text

def rename(s):
    return s.replace("NOIRGLASS", "BLACKICE").replace("NoirGlass", "BlackICE").replace("Noir Glass", "Black ICE").replace("noirglass", "blackice")

def accents(text):
    """The colour scheme: focus, links and selection take the accent."""
    out, section = [], ""
    for line in text.split("\n"):
        if line.startswith("["): section = line
        key = line.split("=")[0]
        if key in ("DecorationFocus", "ForegroundLink"): line = "%s=%d,%d,%d" % ((key,) + ACCENT)
        if key == "DecorationHover": line = "%s=%d,%d,%d" % ((key,) + HOVER)
        if section == "[Colors:Selection]":
            if key in ("BackgroundNormal", "BackgroundAlternate"): line = "%s=%d,%d,%d" % ((key,) + ACCENT)
            elif key.startswith("Foreground"): line = "%s=%d,%d,%d" % ((key,) + BASE)
        out.append(line)
    return "\n".join(out)

PALETTE = {"primary": "#6ec8cc", "secondary": "#93dde0", "tertiary": "#3f8f96", "error": "#ff7d88", "outline_variant": "#202d2f"}

def shell(name, text):
    """Noctalia and Hyprland: the accent marks what is on or focused."""
    if name == "BlackICE.json":
        for k, c in PALETTE.items():
            text = re.sub(r'("%s": )"#\w+"' % k, r'\g<1>"%s"' % c, text)
    if name.endswith((".toml", ".in")):
        text = re.sub(r'(?m)^(\s*focused_color\s*=\s*)"#\w+"', r'\g<1>"#6ec8cc"', text)
        text = re.sub(r'(?m)^(\s*primary\s*=\s*)"#\w+"', r'\g<1>"#6ec8cc"', text)
    if name in ("look.lua", "init.lua"):
        text = re.sub(r'(\bactive_border = )"[^"]*"', r'\g<1>"rgba(6ec8ccb3)"', text)
        text = re.sub(r'(inactive_border = )"[^"]*"', r'\g<1>"rgba(cde1e41f)"', text)
    return text

for ed in ("kde-cachy", "kde-bazzite", "hyprland"):
    src, dst = f"app/themes/noirglass-{ed}", f"app/themes/blackice-{ed}"
    shutil.rmtree(dst, ignore_errors=True)
    for root, _, files in os.walk(src):
        for name in files:
            p = os.path.join(root, name)
            q = os.path.join(dst, rename(os.path.relpath(p, src)))
            os.makedirs(os.path.dirname(q), exist_ok=True)
            if name.endswith(".png"):
                if "wallpaper" in root:
                    im = Image.open(p).convert("L")
                    ImageOps.colorize(im, "#010405", "#e4ebeb", mid="#3f6468", midpoint=110).save(q)
                else:
                    shutil.copy2(p, q)
                continue
            try:
                text = open(p, encoding="utf-8", newline="").read()
            except UnicodeDecodeError:
                shutil.copy2(p, q); continue
            if name != "LICENSE":
                text = recolour(rename(text))
                if ed == "hyprland": text = shell(os.path.basename(q), text)
                if name.endswith(".colors"): text = accents(text)
                if name.endswith(".kvconfig"):
                    text = re.sub(r"(?m)^(highlight\.color|link\.color)=.*$", r"\1=#6ec8cc", text)
                    text = re.sub(r"(?m)^highlight\.text\.color=.*$", "highlight.text.color=#010405", text)
                if name == "install.sh":
                    text = re.sub(r"(--key OutlineColor )\S+", r"\g<1>110,200,204", text)
                    text = re.sub(r"(--key InactiveOutlineColor )\S+", r"\g<1>205,225,228", text)
                    text = text.replace("--key Saturation 0", "--key Saturation 60")
            open(q, "w", encoding="utf-8", newline="").write(text)
            shutil.copymode(p, q)
