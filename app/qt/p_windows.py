"""Windows and Scenes pages."""

import copy
import re

from qt.base import (Page, act, buttons, choice, colour, commit, entry, expander, info, res, sec, spin, switch)

APP_EDIT_INTRO = ("Rules are checked top to bottom and the first one that fits a window is used. Add more rules to "
                  "treat windows with different titles differently.")


def _n(v):
    f = float(v)
    return str(int(f)) if f == int(f) else f"{f:g}"


def rule_summary(r):
    from core import opens_with_rule
    u = "%" if r["size_unit"] == "%" else ""
    bits = []
    if r.get("mode"):
        bits.append({"float": "floats", "tile": "tiles", "fullscreen": "fullscreen", "maximize": "maximized"}[r["mode"]])
    if r["title"]:
        bits.append(f"title has “{r['title']}”")
    if r["size"]:
        bits.append(f"{_n(r['width'])}{u} × {_n(r['height'])}{u}")
    if r["position"] == "center":
        bits.append("centered")
    elif r["position"] == "saved":
        pu = "%" if r["pos_unit"] == "%" else ""
        bits.append(f"{_n(r['x'])}{pu}, {_n(r['y'])}{pu} from {r['anchor'].replace('-', ' ')}")
    if opens_with_rule(r):
        bits.append("on open")
    if str(r["workspace"]).strip():
        bits.append(f"workspace {r['workspace']}")
    if r["profile"]:
        bits.append(f"profile {r['profile']}")
    if r["pin"]:
        bits.append("pinned")
    if not r["enabled"]:
        bits.append("off")
    return ", ".join(bits) or "nothing set"


def _hex_from_rgba(s):
    m = re.match(r"rgba?\(([0-9a-fA-F]{6})([0-9a-fA-F]{2})?\)", s or "")
    return "#" + m[1] + (m[2] or "ff") if m else "#33ccffff"


def _rgba_from_hex(h):
    h = (h or "#33ccff").lstrip("#")
    return f"rgba({h[:6]}{(h[6:8] or 'ff')})"


def _icon(cls):
    from procinfo import app_info
    return app_info(cls)[1] or "application-x-executable"


class Windows(Page):
    key = "windows"
    live = 3  # windows open and close while you look at the page

    # ---------------------------------------------------------------- list
    def sections(self):
        if self.view:
            return self.editor_sections()
        from core import APP_ID, get_clients, load_config
        cfg = load_config()
        by_cls = {}
        for c in get_clients() or []:
            if c["class"] != APP_ID:
                by_cls.setdefault(c["class"], []).append(c)
        rows = []
        for cls in sorted(by_cls, key=str.lower):
            rows.append(self.app_row(cfg, cls, by_cls[cls]))
        saved = sorted({r["class"] for r in cfg["rules"]} - set(by_cls), key=str.lower)
        out = [sec("Open windows", rows or [info("none", "No windows found")],
                   desc="Pick an app to set its size and position. Tip: float a window, drag it where you want it, "
                        "then use Use current layout, or the Save focused window shortcut."),
               sec("Saved apps (not open)", [self.app_row(cfg, c, []) for c in saved] or [info("none2", "None")]),
               sec("", [entry("add", "Add an app by class name", "", "For example com.discordapp.Discord",
                              apply="Open")])]
        d = cfg["default"]
        en = self.v("def_en", d["enabled"])
        out.append(sec("Other apps", [
            switch("def_en", "Resize other apps too", en),
            spin("def_w", "Width", self.v("def_w", d["width"]), 50, 10000, 10, enabled=en, unit="px"),
            spin("def_h", "Height", self.v("def_h", d["height"]), 50, 10000, 10, enabled=en, unit="px"),
            switch("def_c", "Center on screen", self.v("def_c", d["position"] == "center"), enabled=en)],
            desc="Size for floating apps that have no rules of their own.",
            actions=[act("def_save", "Save", style="primary")]))
        return out

    def app_row(self, cfg, cls, wins):
        rules = [r for r in cfg["rules"] if r["class"] == cls]
        sub = []
        if wins:
            w = wins[0]
            t = (w.get("title") or "").strip()
            if t:
                sub.append(t[:80])
            ws = (w.get("workspace") or {}).get("name", "?")
            line = f"Now {w['size'][0]} × {w['size'][1]}, {'floating' if w.get('floating') else 'tiled'}, workspace {ws}"
            if len(wins) > 1:
                line += f" · {len(wins)} windows"
            sub.append(line)
        tag = f"{len(rules)} rule{'s' if len(rules) != 1 else ''}" if rules else None
        if rules:
            sub.append(rule_summary(rules[0]))
        return info("app:" + cls, cls, "\n".join(sub) or "No rules yet", icon=_icon(cls), nav=True, badge=tag)

    def on_app(self, rid, _v):
        self.open_editor(rid.split(":", 1)[1])
        return res()

    def on_add(self, _rid, v):
        if str(v).strip():
            self.open_editor(str(v).strip())
        return res()

    def on_def_save(self, *_):
        from core import load_config, normalize
        cfg = load_config()
        d = cfg["default"]
        cfg["default"] = normalize({"enabled": self.v("def_en", d["enabled"]), "size": True, "size_unit": "px",
                                    "width": int(self.v("def_w", d["width"])), "height": int(self.v("def_h", d["height"])),
                                    "position": "center" if self.v("def_c", d["position"] == "center") else "none"})
        for k in ("def_en", "def_w", "def_h", "def_c"):
            self.d.pop(k, None)
        return res(commit(cfg, "Saved size for other apps"))

    # ---------------------------------------------------------------- editor (one app's rules)
    def open_editor(self, cls):
        from core import capture, get_clients, load_config, normalize
        wins = [c for c in get_clients() or [] if c.get("class") == cls]
        rules = [copy.deepcopy(r) for r in load_config()["rules"] if r["class"] == cls]
        if not rules:
            base = {"class": cls}
            if wins:
                base.update(capture(wins[0], normalize(base)))
            rules = [normalize(base)]
        self.view = {"cls": cls, "rules": [normalize(r) for r in rules]}

    def _wins(self):
        from core import get_clients
        return [c for c in get_clients() or [] if c.get("class") == self.view["cls"]]

    def editor_sections(self):
        from core import (ANCHOR_LABELS, ANCHORS, MODE_LABELS, MODES, POSITION_LABELS, POSITIONS, UNIT_LABELS,
                          UNITS, load_config)
        cls = self.view["cls"]
        cfg = load_config()
        profiles = [""] + sorted(cfg["profiles"])
        wins = self._wins()
        out = [sec(cls, [info("intro", "Window rules", APP_EDIT_INTRO, icon=_icon(cls))],
                   actions=[act("ed_cancel", "Cancel"), act("ed_save", "Save", style="primary")])]
        if wins:
            out.append(sec("Windows open now", [
                info(f"win:{i}", (w.get("title") or "").strip()[:90] or "(no title)",
                     f"{w['size'][0]} × {w['size'][1]}, {'floating' if w.get('floating') else 'tiled'}",
                     actions=[act(f"winrule:{i}", "Rule for this window")]) for i, w in enumerate(wins)],
                desc="Popups and extra windows (a sign-in window, Steam's settings) belong to the same app. Give one "
                     "its own rule; it goes first so it wins over the app's main rule."))
        for i, r in enumerate(self.view["rules"]):
            p = f"r{i}."
            free = r.get("mode", "") in ("", "float")
            size_on = free and r["size"]
            pos_on = free and r["position"] == "saved"
            pct_s = r["size_unit"] == "%"
            pct_p = r["pos_unit"] == "%"
            acts = []
            if i > 0:
                acts.append(act(f"rup:{i}", icon="go-up-symbolic", tip="Move up (earlier rules win)"))
            acts.append(act(f"rdel:{i}", icon="user-trash-symbolic", tip="Delete rule"))
            rows = [
                switch(p + "enabled", "Enabled", r["enabled"]),
                choice(p + "mode", "Window mode", MODE_LABELS, MODES.index(r.get("mode", "")) if r.get("mode", "") in MODES else 0,
                       "How the window opens. Floating also works on tiled workspaces."),
                choice(p + "profile", "Layout profile", ["All setups"] + profiles[1:],
                       profiles.index(r["profile"]) if r["profile"] in profiles else 0,
                       "Only use this rule with a certain monitor setup"),
                entry(p + "title", "Only if window title contains", r["title"], "Blank for any title"),
                entry(p + "workspace", "Only on workspace", r["workspace"], "Blank for any workspace"),
                switch(p + "on_open", "Apply when it opens", True if r.get("mode") else r["on_open"],
                       "Always on with a window mode" if r.get("mode") else
                       "Place the app as it launches, if it opens floating or on the set workspace",
                       enabled=not r.get("mode")),
                switch(p + "size", "Set size", r["size"], enabled=free),
                choice(p + "size_unit", "Size in", UNIT_LABELS, UNITS.index(r["size_unit"]), enabled=size_on),
                spin(p + "width", "Width", r["width"], 1 if pct_s else 50, 100 if pct_s else 10000, 1 if pct_s else 10,
                     1 if pct_s else 0, enabled=size_on, unit="%" if pct_s else "px"),
                spin(p + "height", "Height", r["height"], 1 if pct_s else 50, 100 if pct_s else 10000, 1 if pct_s else 10,
                     1 if pct_s else 0, enabled=size_on, unit="%" if pct_s else "px"),
                choice(p + "position", "Position", POSITION_LABELS, POSITIONS.index(r["position"]), enabled=free),
                choice(p + "anchor", "Measure from", ANCHOR_LABELS, ANCHORS.index(r["anchor"]),
                       "Which corner of the screen the offsets count from", enabled=pos_on),
                choice(p + "pos_unit", "Offsets in", UNIT_LABELS, UNITS.index(r["pos_unit"]), enabled=pos_on),
                spin(p + "x", "Horizontal offset", r["x"], -100 if pct_p else -10000, 100 if pct_p else 10000,
                     1 if pct_p else 10, 1 if pct_p else 0, enabled=pos_on, unit="%" if pct_p else "px"),
                spin(p + "y", "Vertical offset", r["y"], -100 if pct_p else -10000, 100 if pct_p else 10000,
                     1 if pct_p else 10, 1 if pct_p else 0, enabled=pos_on, unit="%" if pct_p else "px"),
                switch(p + "pin", "Show on all workspaces", r["pin"], "Pins the window", enabled=free),
                spin(p + "opacity", "Opacity", r["opacity"], 0.1, 1.0, 0.05, 2, "1.00 = fully opaque"),
                switch(p + "no_anim", "Turn off animations", r["no_anim"]),
                switch(p + "border", "Custom border", r["border"], "Overrides the border for this app"),
                spin(p + "border_size", "Border size", r["border_size"], 0, 20, 1, enabled=r["border"], unit="px"),
                colour(p + "border_color", "Border colour", _hex_from_rgba(r["border_color"]), enabled=r["border"]),
            ]
            if wins:
                rows.append(buttons(f"rb{i}", [(f"use:{i}", "Use current layout"), (f"test:{i}", "Test")]))
            out.append(sec(f"Rule {i + 1}", rows, desc=rule_summary(r), actions=acts))
        out.append(sec("", [buttons("addrule", [("ed_addrule", "Add rule")])]))
        return out

    def act(self, rid, value):
        if self.view and re.match(r"r\d+\.", rid):
            return self.set_field(rid, value)
        return super().act(rid, value)

    def set_field(self, rid, value):
        from core import ANCHORS, MODES, POSITIONS, UNITS, load_config, normalize
        i, field = rid[1:].split(".", 1)
        r = self.view["rules"][int(i)]
        if field == "mode":
            r["mode"] = MODES[int(value)]
            if r["mode"]:
                r["on_open"] = True
        elif field == "profile":
            profiles = [""] + sorted(load_config()["profiles"])
            r["profile"] = profiles[int(value)]
        elif field in ("size_unit", "pos_unit"):
            new = UNITS[int(value)]
            if new != r[field]:
                mw, mh = self._mon_size()
                a, b = ("width", "height") if field == "size_unit" else ("x", "y")
                if new == "%":
                    r[a], r[b] = round(float(r[a]) / mw * 100, 1), round(float(r[b]) / mh * 100, 1)
                else:
                    r[a], r[b] = round(float(r[a]) * mw / 100), round(float(r[b]) * mh / 100)
                r[field] = new
        elif field == "position":
            r["position"] = POSITIONS[int(value)]
        elif field == "anchor":
            r["anchor"] = ANCHORS[int(value)]
        elif field == "border_color":
            r["border_color"] = _rgba_from_hex(value)
        elif field in ("width", "height", "x", "y"):
            unit = r["size_unit"] if field in ("width", "height") else r["pos_unit"]
            r[field] = round(float(value), 1) if unit == "%" else int(round(float(value)))
        elif field == "opacity":
            r[field] = round(float(value), 2)
        elif field == "border_size":
            r[field] = int(value)
        elif field in ("title", "workspace"):
            r[field] = str(value).strip()
        else:
            r[field] = bool(value)
        self.view["rules"][int(i)] = normalize(r)
        return res()

    def _mon_size(self):
        from core import hypr_json, mon_geom
        mons = hypr_json("monitors") or []
        wins = self._wins()
        c = wins[0] if wins else None
        m = next((m for m in mons if c and m.get("id") == c.get("monitor")), mons[0] if mons else None)
        _, _, mw, mh = mon_geom(m) if m else (0, 0, 1920, 1080)
        return mw, mh

    def _window_for(self, i):
        from core import active_profile, find_client, load_config, rule_matches
        cur = [find_client(w["address"]) for w in self._wins()]
        cur = [c for c in cur if c]
        v = dict(self.view["rules"][i], enabled=True)
        prof = active_profile(load_config())
        return next((c for c in cur if rule_matches(v, c, prof)), cur[0] if cur else None)

    def on_use(self, rid, _v):
        from core import POSITIONS, capture
        i = int(rid.split(":")[1])
        c = self._window_for(i)
        if not c:
            return res("That window has closed")
        r = self.view["rules"][i]
        cap = capture(c, r)
        r.update(monitor=cap["monitor"], width=cap["width"], height=cap["height"], x=cap["x"], y=cap["y"], size=True,
                 position=POSITIONS[POSITIONS.index("saved")])
        return res("Copied the window's layout. Press Save to keep it.")

    def on_test(self, rid, _v):
        from core import apply_rule
        i = int(rid.split(":")[1])
        c = self._window_for(i)
        if not c:
            return res("That window has closed")
        apply_rule(c["address"], self.view["rules"][i], make_float=True, focus=True)
        return res(reload=False)

    def on_winrule(self, rid, _v):
        from core import capture, normalize
        w = self._wins()[int(rid.split(":")[1])]
        cls = self.view["cls"]
        title = (w.get("title") or "").strip()
        parts = [p.strip() for p in re.split(r" [-—–|] ", title) if p.strip()]
        if len(parts) > 1 and cls.split(".")[-1].lower() in parts[-1].lower():
            parts = parts[:-1]  # drop a trailing "- Helium" style app name
        base = normalize({"class": cls, "title": " - ".join(parts) or title, "mode": "float", "on_open": True,
                          "position": "center"})
        base.update(capture(w, base))
        base["position"] = "center"
        self.view["rules"].insert(0, base)
        return res("Added a rule for that window at the top. Adjust it, then press Save.")

    def on_rup(self, rid, _v):
        i = int(rid.split(":")[1])
        rs = self.view["rules"]
        if i > 0:
            rs[i - 1], rs[i] = rs[i], rs[i - 1]
        return res()

    def on_rdel(self, rid, _v):
        self.view["rules"].pop(int(rid.split(":")[1]))
        return res()

    def on_ed_addrule(self, *_):
        from core import capture, normalize
        base = {"class": self.view["cls"]}
        wins = self._wins()
        if wins:
            base.update(capture(wins[0], normalize(base)))
        self.view["rules"].append(normalize(base))
        return res()

    def on_ed_cancel(self, *_):
        self.view = None
        return res()

    def on_ed_save(self, *_):
        from core import load_config
        cls = self.view["cls"]
        cfg = load_config()
        idx = next((i for i, r in enumerate(cfg["rules"]) if r["class"] == cls), len(cfg["rules"]))
        rest = [r for r in cfg["rules"] if r["class"] != cls]
        idx = min(idx, len(rest))
        cfg["rules"] = rest[:idx] + self.view["rules"] + rest[idx:]
        self.view = None
        return res(commit(cfg, f"Saved {cls}"))


class Scenes(Page):
    key = "scenes"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.open = set()

    def sections(self):
        from core import hypr_json, load_config
        cfg = load_config()
        wss = sorted({(w.get("name") or str(w.get("id"))) for w in hypr_json("workspaces") or []
                      if (w.get("id") or 0) > 0}, key=lambda s: (not s.isdigit(), int(s) if s.isdigit() else 0, s))
        a = hypr_json("activeworkspace") or {}
        act_name = a.get("name") or str(a.get("id", ""))
        self._wss = wss or ["1"]
        out = [sec("Save a scene", [
            choice("ws", "Workspace", self._wss, self.v("ws", self._wss.index(act_name) if act_name in self._wss else 0)),
            entry("name", "Scene name", self.v("name", ""), "Workspace and a name, for example Work"),
            buttons("b", [("save", "Save scene", "primary")])],
            desc="A scene remembers every floating window on a workspace. Restoring it moves open apps back into "
                 "place and launches any that are closed.")]
        rows = []
        for name in sorted(cfg["scenes"]):
            s = cfg["scenes"][name]
            k = f"sc:{name}"
            is_open = name in self.open
            rows.append(expander(k, name, f"Workspace {s['workspace']} · {len(s['windows'])} windows", is_open,
                                 icon="view-paged-symbolic",
                                 actions=[act(f"restore:{name}", "Restore", style="primary")]))
            if is_open:
                for j, e in enumerate(s["windows"]):
                    launch = "can relaunch" if e.get("cmd") else "can't relaunch"
                    rows.append(info(f"scw:{name}:{j}", e["class"],
                                     f"{e['width']} × {e['height']} at {e['x']}, {e['y']} on {e.get('monitor') or '?'} · {launch}",
                                     icon=_icon(e["class"]), indent=1))
                rows.append(dict(entry(f"bind:{name}", "Shortcut to restore", self.v(f"bind:{name}", s.get("bind", "")),
                                       "Optional, for example SUPER + ALT + 1", keys=True), indent=1))
                rows.append(dict(buttons(f"scb:{name}", [(f"del:{name}", "Delete", "danger"),
                                                         (f"resave:{name}", "Update from workspace"),
                                                         (f"savebind:{name}", "Save shortcut", "primary")]), indent=1))
        out.append(sec("Scenes", rows or [info("none", "No scenes yet")]))
        return out

    def on_sc(self, rid, _v):
        n = rid.split(":", 1)[1]
        self.open ^= {n}
        return res()

    def on_save(self, *_):
        import actions
        ws = self._wss[int(self.v("ws", 0))]
        name = str(self.v("name", "")).strip() or f"Workspace {ws}"
        n = actions.scene_save(name, ws)
        self.d.pop("name", None)
        from core import load_config
        return res(commit(load_config(), f"Saved scene “{name}” with {n} window{'s' if n != 1 else ''}"))

    def on_restore(self, rid, _v):
        from core import spawn
        n = rid.split(":", 1)[1]
        spawn("--scene-restore", n)
        return res(f"Restoring “{n}”", reload=False)

    def on_savebind(self, rid, _v):
        from core import load_config
        n = rid.split(":", 1)[1]
        c = load_config()
        c["scenes"][n]["bind"] = str(self.v(f"bind:{n}", c["scenes"][n].get("bind", ""))).strip()
        self.d.pop(f"bind:{n}", None)
        return res(commit(c, "Saved shortcut"))

    def on_resave(self, rid, _v):
        import actions
        from core import load_config
        n = rid.split(":", 1)[1]
        actions.scene_save(n, load_config()["scenes"][n]["workspace"])
        return res(commit(load_config(), f"Updated “{n}”"))

    def on_del(self, rid, _v):
        from core import load_config
        n = rid.split(":", 1)[1]
        c = load_config()
        c["scenes"].pop(n, None)
        self.open.discard(n)
        return res(commit(c, f"Deleted “{n}”"))
