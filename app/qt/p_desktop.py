"""Workspaces, Monitors and Look pages."""

import copy
import re
from pathlib import Path

from qt.base import (Page, act, buttons, choice, colour, commit, confirm, entry, expander, image, info, note, pick,
                     res, row, sec, spin, switch, term_msg)
from qt.p_windows import _hex_from_rgba, _rgba_from_hex

ROTATIONS = ["Normal", "90°", "180°", "270°", "Flipped", "Flipped 90°", "Flipped 180°", "Flipped 270°"]
VRR = ["Off", "On", "Fullscreen only", "Fullscreen games and video"]
MODE_SPECIAL = [("preferred", "Preferred"), ("highres", "Highest resolution"), ("highrr", "Highest refresh rate")]


def ws_label(ws):
    return "“gaming”" if ws == "gaming" else ws


# ================================================================ Workspaces
class Workspaces(Page):
    key = "wsbehave"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.open = set()
        self.pending = {}  # app assignment changes, applied on Save

    def left(self):
        super().left()
        self.pending.clear()

    def _data(self):
        from core import hypr_json, load_config, ws_sort_key
        from wsbehave import current, effective_homes
        cfg = load_config()
        homes = effective_homes(cfg)
        extra = list(cfg["ws_behaviour"]) + list(cfg["workspaces"]["map"]) + [h["workspace"] for h in homes]
        cur, glob = current(extra)
        names = [m["name"] for m in hypr_json("monitors") or [] if not m.get("disabled")]
        return cfg, homes, cur, glob, sorted(cur, key=ws_sort_key), names

    def sections(self):
        from core import DEFAULT_WORKSPACES, noirglass_workspaces, ws_sort_key
        from wsbehave import LAYOUTS, home_key
        cfg, homes, cur, glob, ws_names, mon_names = self._data()
        self._ws_names = ws_names
        self._mons = mon_names
        out = [sec("", [], desc="Each workspace starts from what it does now. Windows dragged onto a float workspace "
                                "float, and tile again when they leave. Applies on Save.",
                   actions=[act("save", "Save", style="primary")])]

        # which monitor each workspace lives on
        if mon_names:
            w = cfg["workspaces"]
            managed = self.v("wm_managed", w["managed"])
            prim = cfg.get("primary_monitor") or mon_names[0]
            start = w["map"] if w["map"] else noirglass_workspaces(prim, mon_names)
            all_ws = sorted(set(DEFAULT_WORKSPACES) | set(w["map"]), key=ws_sort_key)
            self._all_ws = all_ws
            rows = [switch("wm_managed", "Manage workspace placement", managed),
                    switch("wm_block", "Only allow these workspaces", self.v("wm_block", w.get("block", True)),
                           "Blocks any other workspace (like 11, or 6 to 10 from key presses). Windows that land on "
                           "one are sent to their monitor's own workspace at once. Needs the background service.",
                           enabled=managed)]
            for ws in all_ws:
                c = start.get(ws, prim)
                rows.append(choice(f"wm:{ws}", "Workspace " + ws_label(ws), mon_names,
                                   self.v(f"wm:{ws}", mon_names.index(c) if c in mon_names else 0), enabled=managed))
            rows.append(buttons("wmb", [("noir", "Noir Glass layout")]))
            out.append(sec("Which monitor", rows,
                           desc="Choose which monitor each workspace lives on. This overrides the theme, and existing "
                                "workspaces move over as soon as you press Save."))

        rows = []
        layout_opts = [""] + LAYOUTS
        for ws in ws_names:
            c = cur[ws]
            sv = cfg["ws_behaviour"].get(ws, {})
            float_now = sv.get("float", c["float"]) if sv.get("managed") else (c["float"] or c["looks_floating"])
            bits = ["floats everything" + (" (your config)" if c["float_source"] == "config" else "")
                    if float_now else "tiles windows", f"{c['layout']} layout", f"gaps {c['gaps_in']}/{c['gaps_out']}"]
            if c["windows"]:
                bits.append(f"{c['windows']} window{'s' if c['windows'] != 1 else ''} open")
            mine = [h for h in homes if h["workspace"] == ws]
            p = f"w:{ws}:"
            is_open = ws in self.open
            sub = "Now: " + ", ".join(bits) + (" · apps: " + ", ".join(h["label"] for h in mine) if mine else "")
            rows.append(expander(f"wsx:{ws}", "Workspace " + ws_label(ws), sub, is_open, icon="view-grid-symbolic"))
            if not is_open:
                continue
            mode = int(self.v(p + "mode", 1 if float_now else 0))
            own = self.v(p + "own", sv.get("custom_gaps", False))
            fsz = self.v(p + "fsz", sv.get("float_size", bool(float_now)))
            lay_cur = sv.get("layout", c["layout"] if c["layout_from_rule"] else "")
            ind = {"indent": 1}
            rows += [dict(r, **ind) for r in (
                choice(p + "mode", "Windows", ["Tile", "Float everything"], mode),
                switch(p + "back", "Tile again when moved out", self.v(p + "back", sv.get("tile_back", True)),
                       "Windows that floated here go back to tiling on other workspaces", enabled=mode == 1),
                switch(p + "fsz", "Default size for floating windows", fsz,
                       "Windows with no rule of their own open this size, centred. App rules win."),
                spin(p + "fw", "Width", self.v(p + "fw", sv.get("float_w", 60)), 10, 100, 5, enabled=fsz, unit="%"),
                spin(p + "fh", "Height", self.v(p + "fh", sv.get("float_h", 70)), 10, 100, 5, enabled=fsz, unit="%"),
                choice(p + "lay", "Layout", [f"Same as everywhere ({glob['layout']})"] + LAYOUTS,
                       self.v(p + "lay", layout_opts.index(lay_cur) if lay_cur in layout_opts else 0)),
                switch(p + "own", "Own gaps", own),
                spin(p + "gi", "Gaps between windows", self.v(p + "gi", sv.get("gaps_in", c["gaps_in"])), 0, 60, 1,
                     enabled=own, unit="px"),
                spin(p + "go", "Gaps at screen edges", self.v(p + "go", sv.get("gaps_out", c["gaps_out"])), 0, 100, 1,
                     enabled=own, unit="px"))]
            for h in mine:
                k = home_key(h)
                pend = self.pending.get(k)
                removed = bool(pend and pend.get("removed"))
                target = pend["workspace"] if pend and not removed else ws
                sub = ("Removed. Press Save to apply; it will open wherever you start it." if removed else
                       f"Opens here · from {h['source']}" + (" · in the background" if h.get("silent") else "")
                       + (" · changed in Hyprsidius" if h.get("changed") else "")
                       + (" · not saved yet" if pend else ""))
                rows.append(dict(choice(f"home:{k}", h["label"], [ws_label(w) for w in ws_names],
                                        ws_names.index(target) if target in ws_names else 0, sub,
                                        enabled=not removed, icon="application-x-executable-symbolic",
                                        actions=[act(f"homedel:{k}", icon="user-trash-symbolic",
                                                     tip="Stop opening this app here")]), **ind))
            for k, h in self.pending.items():
                if h.get("new") and h["workspace"] == ws:
                    rows.append(info(f"new:{k}", h["label"], "Not saved yet · press Save at the top",
                                     icon="list-add-symbolic", indent=1))
            rows.append(dict(choice(f"addapp:{ws}", "Add an app to open here",
                                    ["Choose an app…"] + [l for l, _ in self._choices()], 0,
                                    "Open apps are listed first"), **ind))
            rows.append(dict(entry(f"addcls:{ws}", "Or type its class name", "", "For example steam", apply="Add"),
                             **ind))
        rows.append(entry("addws", "Add a workspace", "", "A number or a name", apply="Add"))
        out.append(sec("Each workspace", rows))
        return out

    def _choices(self):
        if not hasattr(self, "_ch"):
            from wsbehave import app_choices
            self._ch = app_choices()
        return self._ch

    def on_wsx(self, rid, _v):
        self.open ^= {rid.split(":", 1)[1]}
        self.__dict__.pop("_ch", None)
        return res()

    def on_noir(self, *_):
        from core import load_config, noirglass_workspaces
        names = self._mons
        lay = noirglass_workspaces(load_config().get("primary_monitor") or (names[0] if names else ""), names)
        for ws in self._all_ws:
            if ws in lay and lay[ws] in names:
                self.d[f"wm:{ws}"] = names.index(lay[ws])
        self.d["wm_managed"] = True
        return res("Primary gets 1 and gaming, the other monitor gets 2 to 5. Press Save to apply.")

    def on_home(self, rid, v):
        from wsbehave import effective_homes
        from core import load_config
        k = rid.split(":", 1)[1]
        h = next(h for h in effective_homes(load_config()) if self._hk(h) == k)
        ws = self._ws_names[int(v)]
        self.pending[k] = {"class": h["class"], "title": h["title"], "silent": h.get("silent", False),
                           "workspace": ws, "removed": False}
        return res(f"{h['label']} will open on {ws}. Press Save to apply.")

    def _hk(self, h):
        from wsbehave import home_key
        return home_key(h)

    def on_homedel(self, rid, _v):
        from wsbehave import effective_homes
        from core import load_config
        k = rid.split(":", 1)[1]
        h = next(h for h in effective_homes(load_config()) if self._hk(h) == k)
        self.pending[k] = {"class": h["class"], "title": h["title"], "workspace": h["workspace"],
                           "silent": h.get("silent", False), "removed": True}
        return res()

    def _add_home(self, ws, label, names):
        from wsbehave import class_regex
        h = {"class": class_regex(*names), "title": "", "workspace": ws, "silent": True, "removed": False}
        self.pending[self._hk(h)] = dict(h, new=True, label=label)
        return res(f"{label} will open on workspace {ws} once you press Save")

    def on_addapp(self, rid, v):
        i = int(v)
        if i <= 0:
            return res(reload=False)
        label, names = self._choices()[i - 1]
        return self._add_home(rid.split(":", 1)[1], label.removesuffix(" (open now)"), names)

    def on_addcls(self, rid, v):
        name = str(v).strip()
        return self._add_home(rid.split(":", 1)[1], name, [name]) if name else res(reload=False)

    def on_addws(self, _rid, v):
        from core import load_config, save_config
        name = str(v).strip().removeprefix("name:")
        if name:
            c = load_config()
            c["ws_behaviour"].setdefault(name, {"managed": False})
            save_config(c)
            self.open.add(name)
        return res()

    def on_save(self, *_):
        from core import load_config, place_workspaces, tidy_workspaces
        from wsbehave import LAYOUTS, home_key, move_open_windows
        cfg, homes, cur, glob, ws_names, mon_names = self._data()
        layout_opts = [""] + LAYOUTS
        c = load_config()
        wb = {}
        for ws in ws_names:
            base = dict(cur[ws])
            sv = cfg["ws_behaviour"].get(ws, {})
            if sv.get("managed") and sv.get("float"):
                base["float_source"] = "hyprsidius"
            float_now = sv.get("float", base["float"]) if sv.get("managed") else (base["float"] or base["looks_floating"])
            p = f"w:{ws}:"
            fl = int(self.v(p + "mode", 1 if float_now else 0)) == 1
            v = {"float": fl, "tile_back": bool(self.v(p + "back", sv.get("tile_back", True))),
                 "float_size": bool(self.v(p + "fsz", sv.get("float_size", bool(float_now)))) and fl,
                 "float_w": int(self.v(p + "fw", sv.get("float_w", 60))),
                 "float_h": int(self.v(p + "fh", sv.get("float_h", 70))),
                 "layout": layout_opts[int(self.v(p + "lay", layout_opts.index(sv.get("layout", base["layout"] if base["layout_from_rule"] else "")) if sv.get("layout", base["layout"] if base["layout_from_rule"] else "") in layout_opts else 0))],
                 "custom_gaps": bool(self.v(p + "own", sv.get("custom_gaps", False))),
                 "gaps_in": int(self.v(p + "gi", sv.get("gaps_in", base["gaps_in"]))),
                 "gaps_out": int(self.v(p + "go", sv.get("gaps_out", base["gaps_out"])))}
            was_float = base["float"]
            v["managed"] = bool(v["float"] != was_float or v["layout"] != "" or v["custom_gaps"] or v["float_size"]
                                or (v["float"] and base.get("float_source") == "hyprsidius"))
            v["tile"] = (not v["float"]) and was_float and base.get("float_source") == "config"
            wb[ws] = v
        c["ws_behaviour"] = {ws: v for ws, v in wb.items() if v["managed"]}
        homes_cfg = {home_key(h): h for h in c["app_homes"]}
        for k, h in self.pending.items():
            homes_cfg[k] = {x: y for x, y in h.items() if x not in ("new", "label")}
        c["app_homes"] = list(homes_cfg.values())
        if mon_names:
            w = cfg["workspaces"]
            from core import noirglass_workspaces
            prim = cfg.get("primary_monitor") or mon_names[0]
            start = w["map"] if w["map"] else noirglass_workspaces(prim, mon_names)
            c["workspaces"] = {"managed": bool(self.v("wm_managed", w["managed"])),
                               "block": bool(self.v("wm_block", w.get("block", True))),
                               "map": {ws: mon_names[int(self.v(f"wm:{ws}", mon_names.index(start.get(ws, prim))
                                                                if start.get(ws, prim) in mon_names else 0))]
                                       for ws in self._all_ws}}
        msg = commit(c, "Workspaces applied")
        place_workspaces(load_config())
        move_open_windows([h for h in self.pending.values() if not h.get("removed")])
        n = tidy_workspaces(load_config())
        if n:
            msg += f" · moved {n} window{'s' if n != 1 else ''} from unassigned workspaces"
        self.d.clear()
        self.pending.clear()
        return res(msg)


# ================================================================ Monitors (with HDR and profiles)
class Monitors(Page):
    key = "monitors"

    def _mons(self):
        from core import hypr_json
        return hypr_json("monitors all") or []

    def _m(self, name, field, saved):
        return self.v(f"m:{name}:{field}", saved)

    def _state(self, m):
        """Saved or current settings of one monitor, before drafts."""
        from core import load_config
        name = m["name"]
        saved = load_config()["monitors"].get(name)
        cur_mode = f"{m.get('width')}x{m.get('height')}@{float(m.get('refreshRate', 60)):.2f}"
        modes = [x.removesuffix("Hz") for x in m.get("availableModes", [])]
        if cur_mode not in modes:
            modes.insert(0, cur_mode)
        if saved and saved["managed"]:
            s = saved
        else:
            s = {"managed": False, "disabled": bool(m.get("disabled")), "mode": cur_mode, "full_range": False,
                 "refresh": 60, "position": f"{m.get('x', 0)}x{m.get('y', 0)}", "scale": m.get("scale", 1),
                 "transform": m.get("transform", 0), "vrr": 1 if m.get("vrr") else 0, "bitdepth": 8}
        keys = [k for k, _ in MODE_SPECIAL] + modes
        labels = [l for _, l in MODE_SPECIAL] + modes
        return s, keys, labels, cur_mode

    def values(self, m):
        name = m["name"]
        s, keys, _labels, cur_mode = self._state(m)
        g = lambda f, d: self._m(name, f, d)
        mk = keys[int(g("mode", keys.index(s["mode"]) if s["mode"] in keys else 0))]
        fix = bool(g("full_range", s["full_range"]))
        if fix and not re.match(r"\d+x\d+", mk):
            mk = cur_mode  # the fix needs an exact resolution
        return {"managed": bool(g("managed", s["managed"])), "disabled": not bool(g("enabled", not s["disabled"])),
                "mode": mk, "full_range": fix, "refresh": int(g("refresh", s["refresh"])),
                "position": str(g("position", s["position"])).strip() or "auto",
                "scale": round(float(g("scale", s["scale"])), 2), "transform": int(g("rot", s["transform"])),
                "vrr": int(g("vrr", s["vrr"])), "bitdepth": 10 if g("ten", int(s["bitdepth"]) == 10) else 8}

    def _size(self, m):
        v = self.values(m)
        res_ = re.match(r"(\d+)x(\d+)", v["mode"])
        w, h = (int(res_[1]), int(res_[2])) if res_ else (m.get("width", 1920), m.get("height", 1080))
        if v["transform"] % 2:
            w, h = h, w
        sc = v["scale"] or 1
        return w / sc, h / sc

    def _pos(self, m):
        v = self.values(m)
        r = re.match(r"\s*(-?\d+)\s*x\s*(-?\d+)", v["position"])
        return (int(r[1]), int(r[2])) if r else (m.get("x", 0), m.get("y", 0))

    def _layout(self, mons):
        import layoutcalc as L
        return [L.Mon(m["name"], *self._pos(m), *self._size(m), "") for m in mons if not m.get("disabled")]

    def sections(self):
        from core import _ipc, load_config, active_profile, current_monitor_names
        cfg = load_config()
        mons = self._mons()
        if not mons:
            raw = " ".join((_ipc("j/monitors all") or "").split())[:300] or "no reply from Hyprland"
            return [sec("", [note("none", "No monitors found", "Hyprland said: " + raw, warn=True)])]
        active = [m for m in mons if not m.get("disabled")]
        names = [m["name"] for m in active]
        import layoutcalc as L
        lay = self._layout(mons)
        prim = self.v("prim", None)
        prim_name = names[int(prim)] if prim is not None and names else (cfg.get("primary_monitor") or "")
        if prim_name not in names:
            prim_name = min(active, key=lambda m: (m.get("x", 0), m.get("y", 0)))["name"] if active else ""
        gaps = L.gaps(lay)
        a = cfg.get("app_scale", {})
        sc_on = self.v("sc_on", a.get("managed", False))
        out = [sec("", [], desc="Applies on Save. If a screen goes blank, wait 15 seconds and the old settings come "
                                "back by themselves.", actions=[act("save", "Save", style="primary")])]
        lrows = [row("canvas", "monitors", mons=[{"name": c.name, "x": c.x, "y": c.y, "w": c.w, "h": c.h,
                                                   "label": f"{int(c.w)} × {int(c.h)}"} for c in lay],
                     primary=prim_name),
                 choice("prim", "Primary monitor", names or ["none"], names.index(prim_name) if prim_name in names else 0),
                 switch("ws1", "Workspace 1 opens on the primary monitor", self.v("ws1", cfg.get("primary_ws1", True))),
                 switch("sc_on", "Set app scaling", sc_on,
                        "GTK and XWayland apps like Steam. Omarchy sets 2, which makes them huge on a 1x monitor. "
                        "Restart the app to see it."),
                 choice("sc_val", "App scale", ["1", "2", "3"], self.v("sc_val", max(0, min(2, int(a.get("value", 1)) - 1))),
                        enabled=sc_on),
                 choice("align", "Line up along", ["Top edges", "Centres", "Bottom edges"], self.v("align", 0))]
        if gaps:
            lrows.append(note("gapwarn", "Gap between screens", ", ".join(gaps) + " doesn't touch another screen, so "
                              "the cursor can't reach it. Drag it next to one.", warn=True))
        lrows.append(buttons("lb", [("swap", "Swap order"), ("lineup", "Line up left to right")]))
        out.append(sec("Layout", lrows, desc="Drag the screens into place. They snap edge to edge, so the cursor can "
                                             "move between them. The primary monitor gets the cursor at login, "
                                             "workspace 1 and the primary role for games and X11 apps."))
        for m in mons:
            name = m["name"]
            s, keys, labels, _c = self._state(m)
            v = self.values(m)
            on = v["managed"]
            desc = " ".join(x for x in (m.get("make"), m.get("model")) if x) or m.get("description", "")
            is_dell = "SE2416H" in (m.get("model", "") + m.get("description", ""))
            p = f"m:{name}:"
            out.append(sec(name, [
                switch(p + "managed", "Manage this monitor", on,
                       "Off: your Hyprland config decides. On: these settings override it."),
                switch(p + "enabled", "Enabled", not v["disabled"], enabled=on),
                choice(p + "mode", "Resolution and refresh rate", labels,
                       self._m(name, "mode", keys.index(s["mode"]) if s["mode"] in keys else 0), enabled=on),
                switch(p + "full_range", "Full-range colour fix", v["full_range"],
                       ("Recommended for this monitor. " if is_dell and name.startswith("HDMI") else "")
                       + "Uses a reduced-blanking timing so the GPU sends full-range colour. Fixes washed-out blacks "
                         "and greys over HDMI.", enabled=on),
                spin(p + "refresh", "Refresh rate for the colour fix", v["refresh"], 24, 240, 1,
                     enabled=on and v["full_range"], unit="Hz"),
                entry(p + "position", "Position", v["position"], "auto, auto-right, or like 1920x0", enabled=on),
                spin(p + "scale", "Scale", v["scale"], 0.5, 4, 0.05, 2, enabled=on),
                choice(p + "rot", "Rotation", ROTATIONS, v["transform"], enabled=on),
                choice(p + "vrr", "Adaptive sync", VRR, v["vrr"], enabled=on),
                switch(p + "ten", "10-bit colour", v["bitdepth"] == 10, enabled=on)], desc=desc))

        # HDR
        from wsbehave import _opt
        h = cfg.get("hdr", {})
        curh = h.get("auto") if h.get("managed") else _opt("render:cm_auto_hdr")
        try:
            curh = int(curh)
        except (TypeError, ValueError):
            curh = 1
        out.append(sec("HDR", [choice("hdr", "Switch to HDR for fullscreen HDR video",
                                      ["Never", "Yes", "Yes, using the monitor's own HDR data"],
                                      self.v("hdr", curh if 0 <= curh <= 2 else 1),
                                      "Your setting from Hyprsidius" if h.get("managed") else "Hyprland's current setting")],
                       desc="Hyprland can switch a monitor into HDR when a fullscreen app plays HDR video. On screens "
                            "with weak HDR this looks washed out and blanks the screen for a moment when switching.",
                       actions=[act("hdr_save", "Save", style="primary")]))

        # profiles
        cur_names = current_monitor_names()
        opts = [""] + sorted(cfg["profiles"])
        out.append(sec("Profiles", [
            info("conn", "Connected monitors", ", ".join(cur_names) or "none"),
            info("activep", "Active profile", active_profile(cfg) or "No matching profile"),
            choice("pmode", "Profile choice", ["Automatic"] + opts[1:],
                   opts.index(cfg["profile_override"]) if cfg["profile_override"] in opts else 0),
            entry("pname", "New profile", "", "Profile name, for example Docked", apply="Create from current setup")]
            + [info(f"prof:{n}", n, ", ".join(cfg["profiles"][n].get("monitors", []))
                    + f" · {sum(1 for r in cfg['rules'] if r['profile'] == n)} rules",
                    actions=[act(f"pdel:{n}", icon="user-trash-symbolic", tip="Delete profile")])
               for n in sorted(cfg["profiles"])],
            desc="A profile is a monitor setup. Rules can be limited to a profile, and the right profile switches on "
                 "by itself when monitors are plugged in or removed."))
        return out

    # ---- layout canvas
    def _apply_layout(self, lay):
        for c in lay:
            self.d[f"m:{c.name}:position"] = f"{int(c.x)}x{int(c.y)}"
            self.d[f"m:{c.name}:managed"] = True

    def on_canvas(self, _rid, v):
        import layoutcalc as L
        lay = self._layout(self._mons())
        m = next((c for c in lay if c.name == v.get("name")), None)
        if m is None:
            return res(reload=False)
        m.x, m.y = float(v["x"]), float(v["y"])
        L.snap(lay, m)
        L.normalize(lay)
        self._apply_layout(lay)
        return res()

    def on_swap(self, *_):
        import layoutcalc as L
        lay = self._layout(self._mons())
        L.swap(lay)
        self._apply_layout(lay)
        return res()

    def on_lineup(self, *_):
        import layoutcalc as L
        lay = self._layout(self._mons())
        L.line_up(lay, ["top", "center", "bottom"][int(self.v("align", 0))])
        self._apply_layout(lay)
        return res()

    # ---- save, with a 15 second "keep these?" countdown
    def on_save(self, *_):
        from core import LUA_CONF, load_config, place_workspaces, set_x11_primary
        cfg = load_config()
        mons = self._mons()
        names = [m["name"] for m in mons if not m.get("disabled")]
        self._old = (copy.deepcopy(cfg["monitors"]), cfg.get("primary_monitor", ""), cfg.get("primary_ws1", True),
                     copy.deepcopy(cfg["workspaces"]))
        prim = self.v("prim", None)
        if prim is not None and names:
            cfg["primary_monitor"] = names[int(prim)]
        cfg["primary_ws1"] = bool(self.v("ws1", cfg.get("primary_ws1", True)))
        a = cfg.get("app_scale", {})
        cfg["app_scale"] = {"managed": bool(self.v("sc_on", a.get("managed", False))),
                            "value": int(self.v("sc_val", max(0, min(2, int(a.get("value", 1)) - 1)))) + 1}
        for m in mons:
            v = self.values(m)
            if v["managed"] or m["name"] in cfg["monitors"]:
                cfg["monitors"][m["name"]] = v
        if not LUA_CONF.exists():
            return res("Monitor settings need a Lua Hyprland config")
        msg = commit(cfg, "Display settings applied")
        set_x11_primary(cfg.get("primary_monitor"))
        place_workspaces(load_config())
        self.d.clear()
        if self._old[0] == cfg["monitors"]:
            return res(msg)
        return confirm("mon_keep", "Keep these display settings?", "Reverting in {n} seconds.", ok="Keep",
                       countdown=15, cancel_id="mon_revert", cancel="Revert")

    def on_mon_keep(self, *_):
        return res("Display settings kept")

    def on_mon_revert(self, *_):
        from core import load_config, set_x11_primary
        c = load_config()
        c["monitors"], c["primary_monitor"], c["primary_ws1"], c["workspaces"] = self._old
        msg = commit(c, "Display settings reverted")
        set_x11_primary(self._old[1])
        return res(msg)

    def on_hdr_save(self, *_):
        from core import load_config
        c = load_config()
        c["hdr"] = {"managed": True, "auto": int(self.v("hdr", 1))}
        self.d.pop("hdr", None)
        return res(commit(c, "HDR setting applied"))

    def on_pmode(self, _rid, v):
        from core import load_config
        c = load_config()
        opts = [""] + sorted(c["profiles"])
        c["profile_override"] = opts[int(v)]
        return res(commit(c, "Profile updated"))

    def on_pname(self, _rid, v):
        from core import current_monitor_names, load_config
        n = str(v).strip()
        if not n:
            return res("Enter a profile name", reload=False)
        names = current_monitor_names()
        c = load_config()
        c["profiles"][n] = {"monitors": names}
        return res(commit(c, f"Created “{n}” for {', '.join(names)}"))

    def on_pdel(self, rid, _v):
        from core import load_config
        n = rid.split(":", 1)[1]
        c = load_config()
        c["profiles"].pop(n, None)
        for r in c["rules"]:
            if r["profile"] == n:
                r["profile"] = ""
        if c["profile_override"] == n:
            c["profile_override"] = ""
        return res(commit(c, f"Deleted “{n}”. Its rules now apply to all setups."))


# ================================================================ Look: theme, borders and gaps, blur
class Look(Page):
    key = "look"

    def sections(self):
        from core import THEMES, current_wallpaper, installed_theme, load_config, palette_from_image
        cfg = load_config()
        out = []
        self._themes = list(THEMES)
        for i, t in enumerate(THEMES):
            out += self.theme_sections(i, t)
        a = cfg["appearance"]
        theme = installed_theme()
        if theme and not a["enabled"]:
            a = {**a, **theme["border"]}  # start from the theme's look
        en = self.v("en", a["enabled"])
        wall = int(self.v("pal", 1 if a.get("palette") == "wallpaper" else 0)) == 1
        grad = self.v("grad", a["gradient"])
        img = self.v("pal_img", a.get("palette_image") or "")
        rows = [switch("en", "Manage borders and gaps", en),
                spin("size", "Border size", self.v("size", a["border_size"]), 0, 20, 1, enabled=en, unit="px"),
                choice("pal", "Border colours from", ["The colours I pick", "My wallpaper"], 1 if wall else 0,
                       "Wallpaper follows it when it changes", enabled=en)]
        if wall:
            wp = current_wallpaper({"appearance": {"palette_image": img}, "primary_monitor": cfg.get("primary_monitor")})
            pal = palette_from_image(wp) if wp else None
            rows.append(row("swatch", "swatches", "Colours",
                            (Path(wp).name if wp else "No wallpaper found") + ("  ·  your pick" if img else "")
                            if (pal or not wp) else "Couldn't read that image",
                            value=[_hex_from_rgba(c) for c in (pal or ())], enabled=en,
                            actions=[act("pal_reset", icon="edit-undo-symbolic", tip="Go back to my current wallpaper")]
                            * bool(img) + [act("pal_pick", icon="document-open-symbolic",
                                               tip="Take colours from another image")]))
        else:
            act0 = a["active"]
            rows += [colour("c1", "Active border colour", self.v("c1", _hex_from_rgba(act0[0])), enabled=en),
                     switch("grad", "Gradient", grad, "Blend into a second colour", enabled=en),
                     colour("c2", "Second colour", self.v("c2", _hex_from_rgba(act0[1] if len(act0) > 1 else act0[0])),
                            enabled=en and grad),
                     spin("angle", "Gradient angle", self.v("angle", a["angle"]), 0, 360, 15, enabled=en and grad,
                          unit="°"),
                     colour("inact", "Inactive border colour", self.v("inact", _hex_from_rgba(a["inactive"])), enabled=en)]
        rows += [spin("round", "Corner rounding", self.v("round", a["rounding"]), 0, 40, 1, enabled=en, unit="px"),
                 spin("gin", "Gaps between windows", self.v("gin", a["gaps_in"]), 0, 60, 1, enabled=en, unit="px"),
                 spin("gout", "Gaps at screen edges", self.v("gout", a["gaps_out"]), 0, 100, 1, enabled=en, unit="px")]
        out.append(sec("Borders and gaps", rows,
                       desc=(f"{theme['name']} is installed. Turn this on to use your own borders instead of the "
                             "theme's; turn it off to go back to the theme's. " if theme else "")
                       + "Applies on Save and overrides the same settings in your Hyprland config.",
                       actions=[act("app_save", "Save", style="primary")]))
        b = {"managed": False, "enabled": True, "size": 6, "passes": 3, "vibrancy": 0.0, "brightness": 0.75,
             **cfg.get("blur", {})}
        bm = self.v("b_managed", b["managed"])
        out.append(sec("Blur", [
            switch("b_managed", "Manage blur", bm),
            switch("b_en", "Blur", self.v("b_en", b["enabled"]), enabled=bm),
            spin("b_size", "Blur size", self.v("b_size", b["size"]), 1, 20, 1, subtitle="How far each pass spreads", enabled=bm),
            spin("b_passes", "Passes", self.v("b_passes", b["passes"]), 1, 6, 1,
                 subtitle="More passes is smoother but uses more GPU", enabled=bm),
            spin("b_bright", "Brightness", self.v("b_bright", b["brightness"]), 0.2, 2.0, 0.05, 2, enabled=bm),
            spin("b_vib", "Colour boost", self.v("b_vib", b["vibrancy"]), 0, 1, 0.05, 2,
                 "Vibrancy: makes colours behind the glass richer", enabled=bm)],
            desc="Frosted glass behind see-through windows, bars and menus. Applies on Save and overrides the "
                 "theme's blur.", actions=[act("blur_save", "Save", style="primary")]))
        return out

    def theme_sections(self, i, t):
        from core import theme_blocked, theme_installed
        inst = theme_installed(t)
        blocked = theme_blocked(t)
        prev = t["dir"] / t["preview"]
        rows = []
        if prev.exists():
            rows.append(image("prev", prev, 200))
        rows.append(info("status", "Status", "Installed" if inst else ("Not available" if blocked else "Not installed")))
        if blocked and not inst:
            rows.append(note("blocked", "Can't install here", blocked, warn=True))
        rows += [switch(f"t_pkgs:{i}", "Install and update its packages", self.v(f"t_pkgs:{i}", True),
                        "Noctalia, Kvantum, kitty, fonts, Luciole and the cursor theme"),
                 switch(f"t_login:{i}", "Theme the login screen", self.v(f"t_login:{i}", True)),
                 switch(f"t_apps:{i}", "Offer to remove unused apps", self.v(f"t_apps:{i}", False),
                        "Asks first, in the install window")]
        if inst:
            rows.append(switch(f"t_keep:{i}", "When removing, keep kitty, GTK and Noctalia files", self.v(f"t_keep:{i}", False)))
        bar = []
        if inst:
            bar += [(f"t_remove:{i}", "Remove", "danger"), (f"t_config:{i}", "Update for my monitors")]
        bar.append((f"t_install:{i}", "Reinstall" if inst else "Install", "primary", not blocked))
        rows.append(buttons("tb", bar))
        return [sec(t["name"], rows, desc=t["summary"])]

    def _theme_go(self, rid, action, opts=()):
        from core import theme_blocked, theme_job
        t = self._themes[int(rid.split(":")[1])]
        if action in ("install", "config") and theme_blocked(t):
            return res("Noir Glass is blocked on Omarchy.", reload=False)
        term = theme_job(t, action, opts)
        self.ctx.job()
        return res(term_msg(term, f"{t['name']}: follow the steps"), reload=False)

    def on_t_install(self, rid, _v):
        i = rid.split(":")[1]
        opts = []
        if not self.v(f"t_pkgs:{i}", True):
            opts.append("--no-pkgs")
        if not self.v(f"t_login:{i}", True):
            opts.append("--no-login")
        if not self.v(f"t_apps:{i}", False):
            opts.append("--keep-apps")
        return self._theme_go(rid, "install", opts)

    def on_t_config(self, rid, _v):
        return self._theme_go(rid, "config")

    def on_t_remove(self, rid, _v):
        i = rid.split(":")[1]
        return self._theme_go(rid, "uninstall", ["--keep-theme"] if self.v(f"t_keep:{i}", False) else [])

    def on_pal_pick(self, *_):
        return pick("pal_img", "Choose a wallpaper to take colours from",
                    ["Images (*.png *.jpg *.jpeg *.webp *.gif *.bmp)"], folder=str(Path.home() / "Pictures"))

    def on_pal_reset(self, *_):
        self.d["pal_img"] = ""
        return res()

    def on_app_save(self, *_):
        from core import installed_theme, load_config
        cfg = load_config()
        a = cfg["appearance"]
        theme = installed_theme()
        if theme and not a["enabled"]:
            a = {**a, **theme["border"]}
        act0 = a["active"]
        cfg["appearance"] = {
            "enabled": bool(self.v("en", a["enabled"])), "border_size": int(self.v("size", a["border_size"])),
            "active": [_rgba_from_hex(self.v("c1", _hex_from_rgba(act0[0]))),
                       _rgba_from_hex(self.v("c2", _hex_from_rgba(act0[1] if len(act0) > 1 else act0[0])))],
            "gradient": bool(self.v("grad", a["gradient"])), "angle": int(self.v("angle", a["angle"])),
            "inactive": _rgba_from_hex(self.v("inact", _hex_from_rgba(a["inactive"]))),
            "rounding": int(self.v("round", a["rounding"])), "gaps_in": int(self.v("gin", a["gaps_in"])),
            "gaps_out": int(self.v("gout", a["gaps_out"])),
            "palette": "wallpaper" if int(self.v("pal", 1 if a.get("palette") == "wallpaper" else 0)) == 1 else "off",
            "palette_image": self.v("pal_img", a.get("palette_image") or "")}
        for k in ("en", "size", "pal", "pal_img", "c1", "c2", "grad", "angle", "inact", "round", "gin", "gout"):
            self.d.pop(k, None)
        return res(commit(cfg, "Borders and gaps applied"))

    def on_blur_save(self, *_):
        from core import load_config
        c = load_config()
        b = {"managed": False, "enabled": True, "size": 6, "passes": 3, "vibrancy": 0.0, "brightness": 0.75,
             **c.get("blur", {})}
        c["blur"] = {"managed": bool(self.v("b_managed", b["managed"])), "enabled": bool(self.v("b_en", b["enabled"])),
                     "size": int(self.v("b_size", b["size"])), "passes": int(self.v("b_passes", b["passes"])),
                     "brightness": round(float(self.v("b_bright", b["brightness"])), 2),
                     "vibrancy": round(float(self.v("b_vib", b["vibrancy"])), 2)}
        for k in list(self.d):
            if k.startswith("b_"):
                self.d.pop(k)
        return res(commit(c, "Blur applied"))


def glass_section(page):
    from core import load_config
    c = load_config()
    gmodes = ["theme", "on", "off"]
    g = c.get("glass", "theme")
    return sec("Hyprsidius window", [
        choice("glass", "Glass background", ["Follow the theme", "On", "Off"], gmodes.index(g) if g in gmodes else 0,
               "See-through window so Hyprland's blur shows behind it. Follow the theme turns it on when Noir Glass "
               "is installed."),
        spin("glass_amt", "Glass opacity", c.get("glass_opacity", 0.55), 0.15, 0.95, 0.05, 2,
             "Lower shows more of the blur behind the window")], desc="How this app's own window looks.")


def on_glass(page, rid, v):
    from core import load_config, save_config
    c = load_config()
    if rid == "glass":
        c["glass"] = ["theme", "on", "off"][int(v)]
    else:
        c["glass_opacity"] = round(float(v), 2)
    save_config(c)
    page.ctx.restyle()
    return res(reload=False)


Look.on_glass = on_glass
Look.on_glass_amt = on_glass
_look_sections = Look.sections
Look.sections = lambda self: _look_sections(self) + [glass_section(self)]
