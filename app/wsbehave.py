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
        for m in re.finditer(r"window_rule\s*\(\s*\{", text):
            chunk = text[m.end():m.end() + 500].split("})", 1)[0]
            ws = re.search(r'workspace\s*=\s*"([^"]+)"', chunk)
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


def float_workspaces(cfg):
    return {ws for ws, b in cfg.get("ws_behaviour", {}).items() if b.get("managed") and b.get("float")}


def set_floating(addr, on):
    t = f"address:{addr}"
    if on:
        dispatch_many([(f"setfloating {t}", f'hl.dsp.window.float({{ action = "toggle", window = "{t}" }})')])
    else:
        dispatch_many([(f"settiled {t}", f'hl.dsp.window.float({{ action = "toggle", window = "{t}" }})')])
