"""Per-workspace behaviour: float everything, layout and gaps. Reads what each workspace uses now."""

import re

from core import (DEFAULT_WORKSPACES, HYPR_DIR, RULES_FILE, dispatch_many, get_clients, hypr_json, lua_q,
                  ws_selector, ws_sort_key)

LAYOUTS = ["dwindle", "master", "scrolling", "monocle"]


def _opt(name):
    """A global Hyprland option, e.g. general:layout. Tries both the classic and Lua spellings."""
    for q in (name, name.replace(":", ".")):
        r = hypr_json(f"getoption {q}")
        if isinstance(r, dict) and r:
            for k in ("str", "int", "float", "custom"):
                if k in r and r[k] not in (None, "[[EMPTY]]"):
                    return r[k]
    return None


def _gap(v):
    if isinstance(v, (list, tuple)) and v:
        return int(v[0])
    m = re.match(r"\s*(-?\d+)", str(v if v is not None else ""))
    return int(m[1]) if m else None


def global_defaults():
    return {"layout": str(_opt("general:layout") or "dwindle"),
            "gaps_in": _gap(_opt("general:gaps_in")) if _opt("general:gaps_in") is not None else 5,
            "gaps_out": _gap(_opt("general:gaps_out")) if _opt("general:gaps_out") is not None else 20}


def _rule_for(ws, rules):
    sel = ws_selector(ws)
    for r in rules or []:
        if isinstance(r, dict) and str(r.get("workspaceString", "")).strip() in (str(ws), sel):
            return r
    return {}


def config_float_workspaces():
    """Workspaces your own Hyprland config already floats everything on (best effort)."""
    found = set()
    files = [p for p in HYPR_DIR.rglob("*.lua") if p != RULES_FILE] + list(HYPR_DIR.rglob("*.conf"))
    for p in files:
        try:
            text = p.read_text(errors="replace")
        except OSError:
            continue
        for m in re.finditer(r"(?:window_rule|\brule)\s*\(\s*\{", text):
            chunk = _table(text, m.end())
            mm = re.search(r'match\s*=\s*\{((?:[^{}"]|"(?:[^"\\]|\\.)*")*)\}', chunk)
            ws = re.search(r'workspace\s*=\s*"([^"]+)"', mm[1]) if mm else None
            if ws and re.search(r"\bfloat\s*=\s*true", chunk):
                found.add(ws[1].removeprefix("name:"))
        for line in text.splitlines():  # classic syntax
            if re.match(r"\s*windowrule", line) and re.search(r"\bfloat\b", line):
                ws = re.search(r"(?:match:)?workspace[:\s]+([\w:-]+)", line)
                if ws:
                    found.add(ws[1].removeprefix("name:"))
    return found


def current(ws_list=None):
    """What each workspace does right now: layout, gaps, and whether everything on it floats."""
    g = global_defaults()
    rules = hypr_json("workspacerules")
    cfg_float = config_float_workspaces()
    clients = get_clients()
    names = {(w.get("name") or str(w.get("id"))) for w in hypr_json("workspaces") if (w.get("id") or 0) > 0}
    wss = sorted(set(ws_list or DEFAULT_WORKSPACES) | names, key=ws_sort_key)
    out = {}
    for ws in wss:
        r = _rule_for(ws, rules)
        wins = [c for c in clients if (c.get("workspace") or {}).get("name") == ws
                or str((c.get("workspace") or {}).get("id")) == ws]
        all_float = bool(wins) and all(c.get("floating") for c in wins)
        gi = _gap(r.get("gapsIn")) if r.get("gapsIn") not in (None, []) else None
        go = _gap(r.get("gapsOut")) if r.get("gapsOut") not in (None, []) else None
        out[ws] = {"layout": r.get("layout") or g["layout"], "layout_from_rule": bool(r.get("layout")),
                   "gaps_in": gi if gi is not None and gi >= 0 else g["gaps_in"],
                   "gaps_out": go if go is not None and go >= 0 else g["gaps_out"],
                   "float": ws in cfg_float, "float_source": "config" if ws in cfg_float else "",
                   "looks_floating": all_float, "windows": len(wins)}
    return out, g


def build(wb):
    """Lua for your workspace behaviour. Each option is its own call, so one unsupported option
    can't stop the rest."""
    out = []
    for ws in sorted(wb, key=ws_sort_key):
        b = wb[ws]
        if not b.get("managed"):
            continue
        sel = lua_q(ws_selector(ws))
        if b.get("float"):
            out.append(f"pcall(hl.window_rule, {{ name = {lua_q('hyprsidius-ws-' + ws + '-float')}, "
                       f"match = {{ workspace = {sel} }}, float = true }})")
        elif b.get("tile"):  # your config floats this workspace; tile it instead
            out.append(f"pcall(hl.window_rule, {{ name = {lua_q('hyprsidius-ws-' + ws + '-tile')}, "
                       f"match = {{ workspace = {sel} }}, tile = true }})")
        if b.get("layout") in LAYOUTS:
            out.append(f"pcall(hl.workspace_rule, {{ workspace = {sel}, layout = {lua_q(b['layout'])} }})")
        if b.get("custom_gaps"):
            out.append(f"pcall(hl.workspace_rule, {{ workspace = {sel}, gaps_in = {int(b['gaps_in'])} }})")
            out.append(f"pcall(hl.workspace_rule, {{ workspace = {sel}, gaps_out = {int(b['gaps_out'])} }})")
    return out


def build_float_sizes(wb):
    """Default size for windows that open floating on a workspace. Emitted before the app rules, so an
    app's own size rule still wins over it."""
    out = []
    for ws in sorted(wb, key=ws_sort_key):
        b = wb[ws]
        if not b.get("float_size"):
            continue
        w = max(10, min(100, int(b.get("float_w", 60)))) / 100
        h = max(10, min(100, int(b.get("float_h", 70)))) / 100
        out.append(f"pcall(hl.window_rule, {{ name = {lua_q('hyprsidius-ws-' + ws + '-size')}, "
                   f"match = {{ workspace = {lua_q(ws_selector(ws))} }}, "
                   f"size = {{ \"monitor_w*{w:g}\", \"monitor_h*{h:g}\" }}, center = true }})")
    return out


def float_workspaces(cfg):
    return {ws for ws, b in cfg.get("ws_behaviour", {}).items() if b.get("managed") and b.get("float")}


def set_floating(addr, on):
    t = f"address:{addr}"
    if on:
        dispatch_many([(f"setfloating {t}", f'hl.dsp.window.float({{ action = "toggle", window = "{t}" }})')])
    else:
        dispatch_many([(f"settiled {t}", f'hl.dsp.window.float({{ action = "toggle", window = "{t}" }})')])


# ---------------------------------------------------------------- apps assigned to workspaces
def _pretty(regex):
    """'^(discord|vesktop)$' -> 'discord, vesktop'."""
    r = re.sub(r"^\^|\$$", "", (regex or "").removeprefix("(?i)"))
    r = r.strip("()")
    r = r.replace("\\.", ".").replace("[Ss]", "s")
    return ", ".join(p for p in r.split("|") if p) or regex


def _ws_name(v):
    v = str(v).strip()
    silent = v.endswith(" silent")
    v = v.removesuffix(" silent").strip().removeprefix("name:")
    return v, silent


def _table(text, i):
    """The body of a Lua table starting just after its '{', with nested tables and quotes respected."""
    depth, j, q = 1, i, None
    while j < len(text) and depth:
        ch = text[j]
        if q:
            if ch == "\\":
                j += 1
            elif ch == q:
                q = None
        elif ch in "\"'":
            q = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        j += 1
    return text[i:j - 1]


def config_app_homes():
    """Rules in your Hyprland config and theme that send apps to a workspace (best effort)."""
    found = []
    files = [p for p in HYPR_DIR.rglob("*.lua") if p != RULES_FILE]
    for p in files:
        try:
            text = p.read_text(errors="replace")
        except OSError:
            continue
        src = "theme" if "noirglass" in str(p) else "your config"
        for m in re.finditer(r"(?:window_rule|\brule)\s*\(\s*\{", text):
            chunk = _table(text, m.end())
            mm = re.search(r'match\s*=\s*\{((?:[^{}"]|"(?:[^"\\]|\\.)*")*)\}', chunk)
            if not mm:
                continue
            rest = chunk[:mm.start()] + chunk[mm.end():]
            ws = re.search(r'\bworkspace\s*=\s*"([^"]+)"', rest)
            if not ws:
                continue
            cls = re.search(r'class\s*=\s*"((?:[^"\\]|\\.)*)"', mm[1])
            title = re.search(r'title\s*=\s*"((?:[^"\\]|\\.)*)"', mm[1])
            if not cls and not title:
                continue
            name, silent = _ws_name(ws[1])
            found.append({"class": cls[1].replace("\\\\", "\\") if cls else "",
                          "title": title[1].replace("\\\\", "\\") if title else "",
                          "workspace": name, "silent": silent, "source": src,
                          "mode": "float" if re.search(r"\bfloat\s*=\s*true", rest) else ("tile" if re.search(r"\btile\s*=\s*true", rest) else "")})
    return found


def home_key(h):
    return f"{h.get('class', '')}\x00{h.get('title', '')}"


def effective_homes(cfg):
    """All app assignments: from config/theme, with your Hyprsidius changes applied on top."""
    mine = {home_key(h): h for h in cfg.get("app_homes", [])}
    out, seen = [], set()
    for h in config_app_homes():
        k = home_key(h)
        if k in seen:
            continue
        seen.add(k)
        if k in mine:
            m = mine[k]
            if m.get("removed"):
                continue
            h = {**h, "workspace": m["workspace"], "silent": m.get("silent", h["silent"]), "changed": True}
        out.append(h)
    for k, m in mine.items():
        if k not in seen and not m.get("removed"):
            out.append({**m, "source": "Hyprsidius"})
    for h in out:
        h["label"] = _pretty(h["class"]) if h["class"] else f"title {_pretty(h['title'])}"
        if h["class"] and h["title"]:
            h["label"] += f" ({_pretty(h['title'])})"
    return out


def class_regex(*names):
    """Case-insensitive, full-match regex for one or more app class names."""
    alts = []
    for n in names:
        n = (n or "").strip()
        if n and n.lower() not in [a.lower() for a in alts]:
            alts.append(n)
    return "(?i)^(" + "|".join(re.escape(a) for a in alts) + ")$"


def app_choices():
    """Apps to offer: open windows first (their exact class), then installed apps.
    Each entry: (label, [class names that app's windows may use])."""
    out, seen = [], set()
    for c in get_clients():
        cls = c.get("class", "")
        if cls and cls.lower() not in seen:
            seen.add(cls.lower())
            out.append((f"{cls} (open now)", [cls]))
    try:
        from gi.repository import Gio
        apps = sorted(Gio.AppInfo.get_all(), key=lambda a: (a.get_display_name() or "").lower())
        for a in apps:
            if not a.should_show():
                continue
            stem = (a.get_id() or "").removesuffix(".desktop")
            wm = a.get_string("StartupWMClass") if hasattr(a, "get_string") else None
            names = [n for n in (wm, stem, stem.split(".")[-1]) if n]
            if not names or any(n.lower() in seen for n in names):
                continue
            seen.update(n.lower() for n in names)
            out.append((a.get_display_name() or stem, names))
    except Exception:
        pass
    return out


def class_matches(regex, cls):
    try:
        return re.fullmatch(regex.removeprefix("(?i)"), cls or "", re.I if regex.startswith("(?i)") else 0) is not None
    except re.error:
        return False


def move_open_windows(homes):
    """Send windows that are already open to their newly assigned workspace."""
    pairs = []
    for c in get_clients():
        for h in homes:
            if h.get("removed") or not h.get("class"):
                continue
            if class_matches(h["class"], c.get("class")):
                t = f"address:{c['address']}"
                sel = ws_selector(h["workspace"])
                pairs.append((f"movetoworkspacesilent {sel},{t}",
                              f'hl.dsp.window.move({{ workspace = {lua_q(sel)}, window = "{t}" }})'))
                break
    if pairs:
        dispatch_many(pairs)


def build_homes(homes):
    out = []
    for h in homes:
        m = []
        if h.get("class"):
            m.append(f"class = {lua_q(h['class'])}")
        if h.get("title"):
            m.append(f"title = {lua_q(h['title'])}")
        if not m:
            continue
        ws = "unset" if h.get("removed") else ws_selector(h["workspace"]) + (" silent" if h.get("silent") else "")
        import hashlib
        rid = hashlib.md5(home_key(h).encode()).hexdigest()[:8]
        out.append(f"pcall(hl.window_rule, {{ name = {lua_q(f'hyprsidius-home-{rid}')}, match = {{ {', '.join(m)} }}, "
                   f"workspace = {lua_q(ws)} }})")
    return out


def build_home_states(cfg, rules):
    """Windows read their rules once, while still on the workspace you are looking at, then an app home moves
    them. So an app homed on a tiled workspace but opened from a floating one used to open floating (and
    huge). This sets the open state from the workspace the app is going to. Skipped when the app has its
    own float/tile setting."""
    floats = float_workspaces(cfg) | set(config_float_workspaces())
    if not floats:
        return []
    fsel = {ws_selector(w) for w in floats}
    own = [r["class"] for r in rules if r.get("enabled") and r.get("class") and (r.get("mode") or str(r.get("workspace", "")).strip())]
    out = []
    for h in effective_homes(cfg):
        if h.get("removed") or h.get("mode") or not h.get("workspace"):
            continue
        if h.get("class") and any(_safe_search(h["class"], c) for c in own):
            continue
        m = []
        if h.get("class"):
            m.append(f"class = {lua_q(h['class'])}")
        if h.get("title"):
            m.append(f"title = {lua_q(h['title'])}")
        if not m:
            continue
        state = "float" if ws_selector(h["workspace"]) in fsel else "tile"
        import hashlib
        rid = hashlib.md5(home_key(h).encode()).hexdigest()[:8]
        out.append(f"pcall(hl.window_rule, {{ name = {lua_q(f'hyprsidius-homestate-{rid}')}, match = {{ {', '.join(m)} }}, "
                   f"{state} = true }})")
    return out


def _safe_search(pattern, text):
    try:
        return re.search(pattern, text) is not None
    except re.error:
        return False
