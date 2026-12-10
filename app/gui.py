"""Hyprsidius settings app (GTK4 + libadwaita)."""

import copy
import os
import sys
import re
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

import actions  # noqa: E402
from core import (ANCHOR_LABELS, ANCHORS, APP_ID, CONFIG_FILE, LUA_CONF, POSITION_LABELS,  # noqa: E402
                  POSITIONS, UNIT_LABELS, UNITS, VERSION, active_profile, apply_rule, capture,
                  conf_file, current_monitor_names, find_client, get_clients, has_autostart,
                  has_rules_include, hypr_json, load_config, mon_geom, normalize, pid_alive,
                  rule_matches, save_config, set_autostart, set_rules_include, spawn, start_daemon,
                  start_tray, stop_daemon, stop_tray, sync_rules, tray_alive, tray_available, THEMES,
                  installed_theme, theme_installed, theme_job, theme_blocked, APPS, app_installed, app_version,
                  app_source, app_job, BACKUP_DIR, set_x11_primary, app_status, place_workspaces,
                  apps_job)

esc = GLib.markup_escape_text
ROTATIONS = ["Normal", "90°", "180°", "270°", "Flipped", "Flipped 90°", "Flipped 180°", "Flipped 270°"]
VRR = ["Off", "On", "Fullscreen only", "Fullscreen games and video"]
MODE_SPECIAL = [("preferred", "Preferred"), ("highres", "Highest resolution"),
                ("highrr", "Highest refresh rate")]


# ---------------------------------------------------------------- widget helpers
def spin(title, value, lo, hi, step=10, digits=0, subtitle=None):
    r = Adw.SpinRow.new_with_range(lo, hi, step)
    r.set_title(title)
    r.set_digits(digits)
    r.set_value(float(value))
    if subtitle:
        r.set_subtitle(subtitle)
    return r


def set_spin_range(r, lo, hi, step, digits):
    adj = r.get_adjustment()
    adj.set_lower(lo)
    adj.set_upper(hi)
    adj.set_step_increment(step)
    r.set_digits(digits)


def _track_handlers():
    """Remember the handlers this app connects, so a replaced page can drop exactly those (GTK's own stay)."""
    from gi.repository import GObject
    if getattr(GObject.Object, "_hs_tracked", False):
        return
    orig, orig_after = GObject.Object.connect, GObject.Object.connect_after

    def wrap(fn):
        def rec(self, *a, **k):
            hid = fn(self, *a, **k)
            try:
                self.__dict__.setdefault("_hs_ids", []).append(hid)
            except Exception:
                pass
            return hid
        return rec
    GObject.Object.connect = wrap(orig)
    GObject.Object.connect_after = wrap(orig_after)
    GObject.Object._hs_tracked = True


_track_handlers()


def dispose_tree(w):
    """Disconnect this app's signal handlers in a page that was just replaced. Handlers that capture their own
    widget make reference cycles Python can't collect through GTK, which kept every old page in memory.
    Only handlers Hyprsidius connected are removed; removing GTK's own made it warn."""
    def drop(o):
        ids = o.__dict__.pop("_hs_ids", None) if hasattr(o, "__dict__") else None
        for hid in ids or ():
            try:
                if o.handler_is_connected(hid):
                    o.disconnect(hid)
            except Exception:
                pass
    stack = [w]
    while stack:
        x = stack.pop()
        drop(x)
        if isinstance(x, Adw.ComboRow) and x.get_model() is not None:
            drop(x.get_model())
        c = x.get_first_child()
        while c is not None:
            stack.append(c)
            c = c.get_next_sibling()


def combo(title, labels, index=0, subtitle=None):
    r = Adw.ComboRow(title=title, model=Gtk.StringList.new([str(l) for l in labels]))
    r.set_selected(max(0, min(index, len(labels) - 1)))
    if subtitle:
        r.set_subtitle(subtitle)
    return r


def switch(title, active, subtitle=None):
    r = Adw.SwitchRow(title=title, active=bool(active))
    if subtitle:
        r.set_subtitle(subtitle)
    return r


def entry(title, text=""):
    r = Adw.EntryRow(title=title)
    r.set_text(str(text or ""))
    return r


def button(label, cb, style=None, icon=None, tooltip=None):
    b = Gtk.Button(valign=Gtk.Align.CENTER)
    if icon:
        b.set_icon_name(icon)
    else:
        b.set_label(label)
    if style:
        b.add_css_class(style)
    if tooltip:
        b.set_tooltip_text(tooltip)
    b.connect("clicked", lambda *_: cb())
    return b


def button_row(*buttons):
    box = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=10, margin_bottom=10,
                  margin_start=12, margin_end=12)
    for b in buttons:
        box.append(b)
    return box


def rgba_from(s):
    c = Gdk.RGBA()
    m = re.match(r"rgba?\(([0-9a-fA-F]{6})([0-9a-fA-F]{2})?\)", s or "")
    if m:
        h = m[1] + (m[2] or "ff")
        c.red, c.green, c.blue, c.alpha = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4, 6))
    else:
        c.parse("#33ccff")
    return c


def rgba_to(c):
    return "rgba(%02x%02x%02x%02x)" % tuple(round(v * 255) for v in (c.red, c.green, c.blue, c.alpha))


class ColorButton(Gtk.Button):
    """A colour swatch that opens a picker sized to fit it, palette and custom editor alike."""

    def __init__(self, rgba, title="Choose a colour"):
        super().__init__(valign=Gtk.Align.CENTER, tooltip_text=title)
        self.rgba, self.title = rgba, title
        self.area = Gtk.DrawingArea(content_width=28, content_height=18)
        self.area.set_draw_func(self._draw)
        self.set_child(self.area)
        self.connect("clicked", lambda *_: self.pick())

    def _draw(self, _a, cr, w, h):
        import math

        def rounded():
            r = 4
            cr.new_sub_path()
            for x, y, a in ((w - r, r, -90), (w - r, h - r, 0), (r, h - r, 90), (r, r, 180)):
                cr.arc(x, y, r, math.radians(a), math.radians(a + 90))
            cr.close_path()
        cr.save()
        rounded()
        cr.clip()
        for i in range(0, w, 6):  # checks show through see-through colours
            for j in range(0, h, 6):
                cr.set_source_rgb(*((0.8,) * 3 if (i // 6 + j // 6) % 2 else (0.55,) * 3))
                cr.rectangle(i, j, 6, 6)
                cr.fill()
        c = self.rgba
        cr.set_source_rgba(c.red, c.green, c.blue, c.alpha)
        cr.paint()
        cr.restore()

    def get_rgba(self):
        return self.rgba

    def set_rgba(self, rgba):
        self.rgba = rgba
        self.area.queue_draw()

    def pick(self):
        if getattr(self, "readonly", False):
            return
        dlg = Adw.Dialog(title=self.title, follows_content_size=True)
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        tv.add_top_bar(hb)
        chooser = Gtk.ColorChooserWidget(use_alpha=True, rgba=self.rgba, margin_top=6, margin_bottom=18,
                                         margin_start=18, margin_end=18)
        tv.set_content(chooser)
        dlg.set_child(tv)

        def choose(*_):
            self.set_rgba(chooser.get_rgba())
            dlg.close()
        chooser.connect("color-activated", choose)
        hb.pack_start(button("Cancel", dlg.close))
        hb.pack_end(button("Select", choose, "suggested-action"))
        dlg.present(self)


def color_row(title, value):
    row = Adw.ActionRow(title=title)
    btn = ColorButton(rgba_from(value), title)
    row.add_suffix(btn)
    row.get_value = lambda: rgba_to(btn.get_rgba())
    return row


def app_icon(cls):
    img = None
    cands = [cls, cls.lower(), cls.split(".")[-1].lower()]
    for n in cands:
        try:
            info = Gio.DesktopAppInfo.new(f"{n}.desktop")
        except TypeError:
            info = None
        if info and info.get_icon():
            img = Gtk.Image.new_from_gicon(info.get_icon())
            break
    if not img:
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        name = next((n for n in cands if theme.has_icon(n)), "application-x-executable")
        img = Gtk.Image.new_from_icon_name(name)
    img.set_pixel_size(32)
    return img


def rule_summary(r):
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
    from core import opens_with_rule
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


def _n(v):
    f = float(v)
    return str(int(f)) if f == int(f) else f"{f:g}"


MOD_MASKS = [(Gdk.ModifierType.SUPER_MASK, "SUPER"), (Gdk.ModifierType.CONTROL_MASK, "CTRL"),
             (Gdk.ModifierType.ALT_MASK, "ALT"), (Gdk.ModifierType.SHIFT_MASK, "SHIFT")]
MOD_KEYS = {"Super_L", "Super_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Shift_L", "Shift_R",
            "Meta_L", "Meta_R", "ISO_Level3_Shift", "Hyper_L", "Hyper_R"}


# ---------------------------------------------------------------- rule editor
class RuleEditor:
    """Rows for one rule inside an app dialog."""

    def __init__(self, dialog, rule, index, wins):
        self.d, self.r, self.wins = dialog, normalize(rule), wins
        r = self.r
        cfg = dialog.win.cfg
        self.profiles = [""] + sorted(cfg["profiles"])
        g = self.group = Adw.PreferencesGroup(title=f"Rule {index + 1}",
                                              description=esc(rule_summary(r)))
        hdr = Gtk.Box(spacing=6)
        if index > 0:
            hdr.append(button("", lambda: dialog.move_rule(index, -1), "flat",
                              "go-up-symbolic", "Move up (earlier rules win)"))
        hdr.append(button("", lambda: dialog.remove_rule(index), "flat", "user-trash-symbolic",
                          "Delete rule"))
        g.set_header_suffix(hdr)

        self.enabled = switch("Enabled", r["enabled"])
        self.profile = combo("Layout profile", ["All setups"] + self.profiles[1:],
                             self.profiles.index(r["profile"]) if r["profile"] in self.profiles else 0,
                             "Only use this rule with a certain monitor setup")
        self.title = entry("Only if window title contains (blank for any)", r["title"])
        self.ws = entry("Only on workspace (blank for any)", r["workspace"])
        from core import MODES, MODE_LABELS
        self._modes = MODES
        self.mode = combo("Window mode", MODE_LABELS, MODES.index(r.get("mode", "")) if r.get("mode", "") in MODES else 0,
                          "How the window opens. Floating also works on tiled workspaces.")
        self.on_open = switch("Apply when it opens", r["on_open"],
                              "Place the app as it launches, if it opens floating or on the set workspace")

        self.size = switch("Set size", r["size"])
        self.size_unit = combo("Size in", UNIT_LABELS, UNITS.index(r["size_unit"]))
        self.w = spin("Width", r["width"], 1, 10000)
        self.h = spin("Height", r["height"], 1, 10000)
        self._size_ranges()

        self.pos = combo("Position", POSITION_LABELS, POSITIONS.index(r["position"]))
        self.anchor = combo("Measure from", ANCHOR_LABELS, ANCHORS.index(r["anchor"]),
                            "Which corner of the screen the offsets count from")
        self.pos_unit = combo("Offsets in", UNIT_LABELS, UNITS.index(r["pos_unit"]))
        self.x = spin("Horizontal offset", r["x"], -10000, 10000)
        self.y = spin("Vertical offset", r["y"], -10000, 10000)
        self._pos_ranges()

        self.pin = switch("Show on all workspaces", r["pin"], "Pins the window")
        self.opacity = spin("Opacity", r["opacity"], 0.1, 1.0, 0.05, 2, "1.00 = fully opaque")
        self.no_anim = switch("Turn off animations", r["no_anim"])
        self.border = switch("Custom border", r["border"], "Overrides the border for this app")
        self.border_size = spin("Border size", r["border_size"], 0, 20, 1)
        self.border_color = color_row("Border colour", r["border_color"])

        for row in (self.enabled, self.mode, self.profile, self.title, self.ws, self.on_open, self.size,
                    self.size_unit, self.w, self.h, self.pos, self.anchor, self.pos_unit, self.x,
                    self.y, self.pin, self.opacity, self.no_anim, self.border, self.border_size,
                    self.border_color):
            g.add(row)

        for row in (self.size_unit, self.w, self.h):
            self.size.bind_property("active", row, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        for row in (self.border_size, self.border_color):
            self.border.bind_property("active", row, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        self.pos.connect("notify::selected", lambda *_: self._pos_sensitive())
        self._pos_sensitive()

        def mode_changed(*_):
            m = self._modes[self.mode.get_selected()]
            free = m in ("", "float")
            # a window mode is how it opens, so it always applies on open
            if m:
                self._on_open_user = self._on_open_user if hasattr(self, "_on_open_user") else self.on_open.get_active()
                self.on_open.set_active(True)
                self.on_open.set_sensitive(False)
                self.on_open.set_subtitle("Always on with a window mode")
            else:
                self.on_open.set_sensitive(True)
                if hasattr(self, "_on_open_user"):
                    self.on_open.set_active(self._on_open_user)
                    del self._on_open_user
                self.on_open.set_subtitle("Place the app as it launches, if it opens floating or on the set workspace")
            for row in (self.size, self.pos, self.pin):
                row.set_sensitive(free)
            if free:
                self._pos_sensitive()
                self.size.notify("active")
            else:
                for row in (self.size_unit, self.w, self.h, self.anchor, self.pos_unit, self.x, self.y):
                    row.set_sensitive(False)
        self.mode.connect("notify::selected", mode_changed)
        mode_changed()
        self.size_unit.connect("notify::selected", lambda *_: self._convert_size())
        self.pos_unit.connect("notify::selected", lambda *_: self._convert_pos())
        self._last_size_unit = r["size_unit"]
        self._last_pos_unit = r["pos_unit"]

        if wins:
            g.add(button_row(
                button("Use current layout", self.use_current, tooltip="Copy the open window's size and position"),
                button("Test", self.test, tooltip="Float the window and apply this rule now")))

    # unit handling
    def _mon_size(self):
        mons = hypr_json("monitors")
        c = self.wins[0] if self.wins else None
        m = next((m for m in mons if c and m.get("id") == c.get("monitor")), mons[0] if mons else None)
        _, _, mw, mh = mon_geom(m) if m else (0, 0, 1920, 1080)
        return mw, mh

    def _size_ranges(self):
        if UNITS[self.size_unit.get_selected()] == "%":
            for r in (self.w, self.h):
                set_spin_range(r, 1, 100, 1, 1)
        else:
            for r in (self.w, self.h):
                set_spin_range(r, 50, 10000, 10, 0)

    def _pos_ranges(self):
        if UNITS[self.pos_unit.get_selected()] == "%":
            for r in (self.x, self.y):
                set_spin_range(r, -100, 100, 1, 1)
        else:
            for r in (self.x, self.y):
                set_spin_range(r, -10000, 10000, 10, 0)

    def _convert_size(self):
        new = UNITS[self.size_unit.get_selected()]
        if new == self._last_size_unit:
            return
        mw, mh = self._mon_size()
        w, h = self.w.get_value(), self.h.get_value()
        self._size_ranges()
        if new == "%":
            self.w.set_value(round(w / mw * 100, 1))
            self.h.set_value(round(h / mh * 100, 1))
        else:
            self.w.set_value(round(w * mw / 100))
            self.h.set_value(round(h * mh / 100))
        self._last_size_unit = new

    def _convert_pos(self):
        new = UNITS[self.pos_unit.get_selected()]
        if new == self._last_pos_unit:
            return
        mw, mh = self._mon_size()
        x, y = self.x.get_value(), self.y.get_value()
        self._pos_ranges()
        if new == "%":
            self.x.set_value(round(x / mw * 100, 1))
            self.y.set_value(round(y / mh * 100, 1))
        else:
            self.x.set_value(round(x * mw / 100))
            self.y.set_value(round(y * mh / 100))
        self._last_pos_unit = new

    def _pos_sensitive(self):
        on = POSITIONS[self.pos.get_selected()] == "saved"
        for row in (self.anchor, self.pos_unit, self.x, self.y):
            row.set_sensitive(on)

    def values(self):
        def num(row, unit):
            v = row.get_value()
            return round(v, 1) if unit == "%" else int(round(v))
        su, pu = UNITS[self.size_unit.get_selected()], UNITS[self.pos_unit.get_selected()]
        r = dict(self.r)
        r.update({
            "enabled": self.enabled.get_active(), "profile": self.profiles[self.profile.get_selected()],
            "mode": self._modes[self.mode.get_selected()],
            "title": self.title.get_text().strip(), "workspace": self.ws.get_text().strip(),
            "on_open": self.on_open.get_active(), "size": self.size.get_active(), "size_unit": su,
            "width": num(self.w, su), "height": num(self.h, su),
            "position": POSITIONS[self.pos.get_selected()], "anchor": ANCHORS[self.anchor.get_selected()],
            "pos_unit": pu, "x": num(self.x, pu), "y": num(self.y, pu), "pin": self.pin.get_active(),
            "opacity": round(self.opacity.get_value(), 2), "no_anim": self.no_anim.get_active(),
            "border": self.border.get_active(), "border_size": int(self.border_size.get_value()),
            "border_color": self.border_color.get_value()})
        return normalize(r)

    def _window(self):
        cur = [find_client(w["address"]) for w in self.wins]
        cur = [c for c in cur if c]
        prof = active_profile(self.d.win.cfg)
        v = self.values()
        v["enabled"] = True
        return next((c for c in cur if rule_matches(v, c, prof)), cur[0] if cur else None)

    def use_current(self):
        c = self._window()
        if not c:
            return self.d.win.toast("That window has closed")
        v = self.values()
        cap = capture(c, v)
        self.r["monitor"] = cap["monitor"]
        self.w.set_value(cap["width"])
        self.h.set_value(cap["height"])
        self.x.set_value(cap["x"])
        self.y.set_value(cap["y"])
        self.size.set_active(True)
        self.pos.set_selected(POSITIONS.index("saved"))
        self.d.win.toast("Copied the window's layout. Press Save to keep it.")

    def test(self):
        c = self._window()
        if not c:
            return self.d.win.toast("That window has closed")
        apply_rule(c["address"], self.values(), make_float=True, focus=True)


class AppDialog(Adw.Dialog):
    """Edit every rule for one app. Nothing is kept until Save is pressed."""

    def __init__(self, win, cls, wins):
        super().__init__(title=cls, content_width=620, content_height=760)
        self.win, self.cls, self.wins = win, cls, wins
        self.rules = [copy.deepcopy(r) for r in win.cfg["rules"] if r["class"] == cls]
        if not self.rules:
            base = {"class": cls}
            if wins:
                base.update(capture(wins[0], normalize(base)))
            self.rules = [normalize(base)]
        self.editors = []
        view = Adw.ToolbarView()
        hb = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        hb.pack_start(button("Cancel", self.close))
        hb.pack_end(button("Save", self.save, "suggested-action"))
        view.add_top_bar(hb)
        self.holder = Adw.Bin()
        view.set_content(self.holder)
        self.set_child(view)
        self.build()
        win._app_dialog = self
        self.connect("closed", lambda *_: setattr(win, "_app_dialog", None)
                     if getattr(win, "_app_dialog", None) is self else None)

    def collect(self):
        if self.editors:
            self.rules = [e.values() for e in self.editors]

    def build(self):
        page = Adw.PreferencesPage()
        intro = Adw.PreferencesGroup(
            description="Rules are checked top to bottom and the first one that fits a window is used. "
                        "Add more rules to treat windows with different titles differently.")
        page.add(intro)
        self.live_bin = Adw.Bin()
        lg = Adw.PreferencesGroup()
        lg.add(self.live_bin)
        page.add(lg)
        self.refresh_live()
        self.editors = []
        for i, r in enumerate(self.rules):
            e = RuleEditor(self, r, i, self.wins)
            self.editors.append(e)
            page.add(e.group)
        g = Adw.PreferencesGroup()
        g.add(button_row(button("Add rule", self.add_rule)))
        page.add(g)
        self.holder.set_child(page)

    def refresh_live(self, clients=None):
        """The open windows of this app; refreshed as windows open, close or change title."""
        clients = get_clients() if clients is None else clients
        live = [c for c in clients if c.get("class") == self.cls]
        if not live:
            self.live_bin.set_child(None)
            return
        if live:
            wg = Adw.PreferencesGroup(
                title="Windows open now",
                description="Popups and extra windows (a sign-in window, Steam's settings) belong to the same "
                            "app. Give one its own rule; it goes first so it wins over the app's main rule.")
            for w in live:
                t = (w.get("title") or "").strip() or "(no title)"
                row = Adw.ActionRow(title=esc(t[:90]),
                                    subtitle=f"{w['size'][0]} × {w['size'][1]}, "
                                             f"{'floating' if w.get('floating') else 'tiled'}")
                row.add_suffix(button("Rule for this window", lambda w=w: self.add_window_rule(w)))
                wg.add(row)
            self.live_bin.set_child(wg)

    def add_window_rule(self, w):
        """A rule matched by this window's title, placed first so it beats the app's general rule."""
        self.collect()
        title = (w.get("title") or "").strip()
        parts = [p.strip() for p in re.split(r" [-—–|] ", title) if p.strip()]
        if len(parts) > 1 and self.cls.split(".")[-1].lower() in parts[-1].lower():
            parts = parts[:-1]  # drop a trailing "- Helium" style app name
        base = normalize({"class": self.cls, "title": " - ".join(parts) or title, "mode": "float",
                          "on_open": True, "position": "center"})
        base.update(capture(w, base))
        base["position"] = "center"
        self.rules.insert(0, base)
        self.build()
        self.win.toast("Added a rule for that window at the top. Adjust it, then press Save.")

    def add_rule(self):
        self.collect()
        base = {"class": self.cls}
        if self.wins:
            base.update(capture(self.wins[0], normalize(base)))
        self.rules.append(normalize(base))
        self.build()

    def remove_rule(self, i):
        self.collect()
        self.rules.pop(i)
        self.build()

    def move_rule(self, i, d):
        self.collect()
        j = i + d
        if 0 <= j < len(self.rules):
            self.rules[i], self.rules[j] = self.rules[j], self.rules[i]
        self.build()

    def save(self):
        self.collect()
        cfg = load_config()
        idx = next((i for i, r in enumerate(cfg["rules"]) if r["class"] == self.cls), len(cfg["rules"]))
        rest = [r for r in cfg["rules"] if r["class"] != self.cls]
        idx = min(idx, len(rest))
        cfg["rules"] = rest[:idx] + self.rules + rest[idx:]
        self.win.commit(cfg, f"Saved {self.cls}")
        self.close()


# ---------------------------------------------------------------- app-wide styles
BASE_CSS = (".tray-preview-dark { background: #1e1f22; } "
                              ".tray-preview-light { background: #e9e9e9; } "
                              "row.search-hit, list.boxed-list > row.search-hit, .search-hit "
                              "{ background-image: linear-gradient(alpha(@accent_bg_color, 0.30), alpha(@accent_bg_color, 0.30)); "
                              "box-shadow: inset 0 0 0 2px @accent_bg_color; } "
                              "")


# Hyprsidius's own look over libadwaita: dark-first, soft depth, accent used for light and edges only (never for
# text, so a dark theme accent can't turn text black). Works in light mode too: everything is relative to the
# theme's own text colour.
THEME_CSS = """
/* ---- frame */
headerbar { background: transparent; box-shadow: none; border-bottom: 1px solid alpha(@window_fg_color, 0.06);
  min-height: 50px; }
headerbar .heading { font-weight: 800; letter-spacing: 0.2px; }
.hs-sidebar { background-color: alpha(@window_fg_color, 0.025); border-right: 1px solid alpha(@window_fg_color, 0.06); }
.hs-content { background-image: radial-gradient(ellipse at 100% 0%, alpha(@accent_bg_color, 0.10), transparent 55%); }

/* ---- sidebar */
.sidebar-search { border-radius: 12px; min-height: 36px; background-color: alpha(@window_fg_color, 0.06);
  border: 1px solid alpha(@window_fg_color, 0.06); box-shadow: none; }
.sidebar-search:focus-within { border-color: alpha(@accent_bg_color, 0.7);
  box-shadow: 0 0 0 3px alpha(@accent_bg_color, 0.18); }
list.navigation-sidebar { background: transparent; }
list.navigation-sidebar > row { border-radius: 10px; margin: 1px 10px; padding: 7px 10px; min-height: 0;
  color: alpha(@window_fg_color, 0.72); transition: background-color 150ms ease, color 150ms ease; }
list.navigation-sidebar > row image { color: alpha(@window_fg_color, 0.55); }
list.navigation-sidebar > row:hover { background-color: alpha(@window_fg_color, 0.05); color: @window_fg_color; }
list.navigation-sidebar > row:selected, list.navigation-sidebar > row:selected:hover {
  background-color: transparent; color: @window_fg_color;
  background-image: linear-gradient(90deg, alpha(@accent_bg_color, 0.34), alpha(@accent_bg_color, 0.06));
  box-shadow: inset 3px 0 0 @accent_bg_color; }
list.navigation-sidebar > row:selected label { color: @window_fg_color; font-weight: 700; }
list.navigation-sidebar > row:selected image { color: @window_fg_color; }
.nav-group { font-size: 7.5pt; font-weight: 800; letter-spacing: 1.4px; color: alpha(@window_fg_color, 0.42); }

/* ---- page text */
preferencesgroup > box > box.header .heading, preferencesgroup .header label.heading {
  font-size: 12.5pt; font-weight: 800; letter-spacing: -0.1px; }
preferencesgroup .header label.dim-label { opacity: 0.62; }

/* ---- surfaces */
list.boxed-list, .card {
  border-radius: 16px; background-color: alpha(@window_fg_color, 0.045);
  border: 1px solid alpha(@window_fg_color, 0.07);
  box-shadow: 0 1px 0 alpha(white, 0.03) inset, 0 3px 10px alpha(black, 0.10); }
list.boxed-list > row { background-color: transparent; }
list.boxed-list > row:not(:last-child) { border-bottom: 1px solid alpha(@window_fg_color, 0.06); }
list.boxed-list > row.activatable:hover, list.boxed-list > row.expander > box > list > row:hover {
  background-color: alpha(@window_fg_color, 0.035); }
row.expander list.nested { background-color: alpha(black, 0.12); }

/* ---- controls */
button { border-radius: 10px; font-weight: 600; }
button.circular { border-radius: 999px; }
button.pill { border-radius: 999px; padding: 8px 22px; }
button.suggested-action {
  background-image: linear-gradient(135deg, shade(@accent_bg_color, 1.18), @accent_bg_color);
  box-shadow: 0 6px 18px alpha(@accent_bg_color, 0.32); }
button.suggested-action:hover { background-image: linear-gradient(135deg, shade(@accent_bg_color, 1.3),
  shade(@accent_bg_color, 1.08)); }
button.destructive-action {
  background-image: linear-gradient(135deg, shade(@destructive_bg_color, 1.15), @destructive_bg_color);
  box-shadow: 0 6px 18px alpha(@destructive_bg_color, 0.28); }
button.flat:hover { background-color: alpha(@window_fg_color, 0.07); }
entry, spinbutton, dropdown > button { border-radius: 10px; }
switch { border-radius: 999px; }
switch:checked { background-image: linear-gradient(135deg, shade(@accent_bg_color, 1.15), @accent_bg_color); }
switch > slider { border-radius: 999px; box-shadow: 0 2px 6px alpha(black, 0.3); }
levelbar block.filled { background-image: linear-gradient(90deg, shade(@accent_bg_color, 0.9),
  shade(@accent_bg_color, 1.25)); }
toast { border-radius: 14px; }
popover > contents { border-radius: 14px; }
dialog-host > dialog.alert sheet, window.dialog.alert { border-radius: 20px; }
scrollbar slider { border-radius: 999px; }

/* ---- page header */
.page-head { padding: 24px 22px 8px 22px; }
.page-tile { min-width: 44px; min-height: 44px; border-radius: 14px; color: @accent_fg_color;
  background-image: linear-gradient(135deg, shade(@accent_bg_color, 1.35), shade(@accent_bg_color, 0.85));
  box-shadow: inset 0 1px 0 alpha(white, 0.28), inset 0 -1px 0 alpha(black, 0.15); }
.page-tile image { color: @accent_fg_color; -gtk-icon-size: 22px; }
.page-title { font-size: 19pt; font-weight: 800; letter-spacing: -0.4px; }
.page-sub { opacity: 0.6; }
"""


# ---------------------------------------------------------------- sidebar layout
NAV_GROUPS = ["Desktop", "Input", "Apps and gaming", "System"]
NAV = {  # page key: (icon, group)
    "windows": ("focus-windows-symbolic", "Desktop"),
    "scenes": ("view-paged-symbolic", "Desktop"),
    "wsbehave": ("view-grid-symbolic", "Desktop"),
    "monitors": ("video-display-symbolic", "Desktop"),
    "look": ("preferences-desktop-appearance-symbolic", "Desktop"),
    "omarchyshell": ("user-desktop-symbolic", "Desktop"),
    "noirglass": ("preferences-desktop-appearance-symbolic", "Desktop"),
    "keybinds": ("input-keyboard-symbolic", "Input"),
    "mouse": ("input-mouse-symbolic", "Input"),
    "apps": ("view-app-grid-symbolic", "Apps and gaming"),
    "kdeapps": ("view-app-grid-symbolic", "Apps and gaming"),
    "gaming": ("input-gaming-symbolic", "Apps and gaming"),
    "terminal": ("utilities-terminal-symbolic", "Apps and gaming"),
    "artcraft": ("applications-graphics-symbolic", "Apps and gaming"),
    "power": ("system-shutdown-symbolic", "System"),
    "processes": ("utilities-system-monitor-symbolic", "System"),
    "vpn": ("network-vpn-symbolic", "System"),
    "tweaks": ("applications-engineering-symbolic", "System"),
    "system": ("computer-symbolic", "System"),
    "settings": ("emblem-system-symbolic", "System"),
}

PAGE_DESC = {
    "windows": "Sizes and positions for each app's windows",
    "scenes": "Save how your windows are laid out and bring it back",
    "wsbehave": "How each workspace treats windows, and which apps open where",
    "monitors": "Resolution, refresh rate, scaling and arrangement",
    "look": "Borders, gaps, blur and colours",
    "omarchyshell": "Omarchy's bar, launcher and menus in place of Noctalia",
    "noirglass": "The Noir Glass theme and window borders",
    "keybinds": "Every shortcut, and your own",
    "mouse": "Pointer, scrolling and focus",
    "apps": "Install the apps you use",
    "kdeapps": "Install the apps you use",
    "gaming": "Gaming packages, Proton, MangoHud and launch options",
    "terminal": "kitty, fish, Starship, fastfetch and their colours",
    "artcraft": "Open-source creative apps",
    "power": "Lock, screen off and sleep",
    "processes": "What's running, and closing it",
    "vpn": "mvpn: Mullvad with split tunnelling",
    "tweaks": "Performance repos, schedulers and fixes",
    "system": "Set up this PC, USB replug and your setup",
    "settings": "Hyprsidius itself: tray, updates, backups",
}

NAV_WORDS = {  # extra search words per page, for settings that only appear on some PCs or have other names
    "windows": "float size rules position class",
    "scenes": "layout save restore",
    "wsbehave": "workspace gaming home apps move block",
    "monitors": "display scale scaling resolution refresh rate hz hdr gdk primary vrr",
    "look": "theme colour color border gaps blur rounding opacity animation wallpaper",
    "omarchyshell": "bar launcher quickshell noctalia menu",
    "keybinds": "shortcut hotkey keys screenshot",
    "mouse": "cursor sensitivity focus follow scroll",
    "apps": "install packages",
    "kdeapps": "install packages discord spotify helium",
    "gaming": "steam proton mangohud launch options fsr gamemode",
    "terminal": "fastfetch starship kitty fish prompt colours btop logo",
    "artcraft": "art flatpak pdf",
    "power": "lock idle sleep suspend screen off",
    "processes": "kill task manager running close force quit",
    "vpn": "mullvad mvpn split tunnel",
    "tweaks": "cachyos repo scheduler performance folio cursor undo",
    "system": "usb replug dongle audio tray update setup backup",
    "settings": "tray icon updates autostart glass opacity backup export import",
    "noirglass": "theme kde borders colours wallpaper",
}

# ---------------------------------------------------------------- main window
class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Hyprsidius")
        self.set_default_size(980, 800)
        self.cfg = load_config()
        self._sync = False
        self._recording = None

        self.toasts = Adw.ToastOverlay()
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, hexpand=True)
        sidebar = self._build_sidebar()
        box = Gtk.Box()
        box.append(sidebar)
        self.stack.add_css_class("hs-content")
        box.append(self.stack)

        header = Adw.HeaderBar()
        title = Gtk.Box(spacing=8)
        logo = Gtk.Image.new_from_icon_name("dev.ptdev.Hyprsidius")
        logo.set_pixel_size(22)
        title.append(logo)
        name = Gtk.Label(label="Hyprsidius")
        name.add_css_class("heading")
        title.append(name)
        header.set_title_widget(title)
        header.pack_start(button("", self.refresh_all, "flat", "view-refresh-symbolic", "Refresh"))
        # always-visible update button: checks on click; turns into "Update to x.y" when one is waiting
        self.upd_btn = Gtk.Button(tooltip_text="Check for updates", valign=Gtk.Align.CENTER)
        self.upd_btn.set_child(Adw.ButtonContent(icon_name="software-update-available-symbolic", label="Updates"))
        self.upd_btn.add_css_class("flat")
        self._update_ver = None
        self.upd_btn.connect("clicked", lambda *_: self.restart_app() if getattr(self, "_restart_ready", False)
                             else self.do_update() if self._update_ver else self.check_updates())
        header.pack_start(self.upd_btn)
        self.os_btn = Gtk.Button(tooltip_text="Which setup's pages to show. Click to switch")
        self.os_btn.add_css_class("flat")
        self.os_btn.connect("clicked", lambda *_: self.pick_setup())
        header.pack_end(self.os_btn)
        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.set_content(box)
        self.toasts.set_child(view)
        self.set_content(self.toasts)

        def on_error(kind, val, tb, _old=sys.excepthook):
            import traceback
            try:
                txt = "".join(traceback.format_exception(kind, val, tb))
                (Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "hyprsidius-error.log").write_text(txt)
                GLib.idle_add(lambda: (self.toast(f"Something failed: {val}. Details in $XDG_RUNTIME_DIR/hyprsidius-error.log"),
                                       False)[1])
            except Exception:
                pass
            _old(kind, val, tb)
        sys.excepthook = on_error

        self.pages = {}
        import osdetect
        import sections_ui as SU
        self.os = osdetect.current(self.cfg)
        if self.os in osdetect.HYPRLAND:
            sections = [("windows", "Windows", self.build_windows),
                        ("scenes", "Scenes", self.build_scenes),
                        ("wsbehave", "Workspaces", self.build_wsbehave),
                        ("monitors", "Monitors", self.build_monitors_all),
                        ("look", "Look", self.build_look),
                        ("apps", "Apps", self.build_apps_all),
                        ("gaming", "Gaming", self.build_gaming),
                        ("terminal", "Terminal", self.build_terminal),
                        ("keybinds", "Keybinds", self.build_keybinds),
                        ("mouse", "Mouse and focus", self.build_mouse),
                        ("power", "Power", self.build_power),
                        ("processes", "Programs", self.build_processes),
                        ("vpn", "VPN", lambda: SU.build_vpn(self)),
                        ("artcraft", "ArtCraft", lambda: __import__("artcraft_ui").build_artcraft(self)),
                        ("tweaks", "Tweaks", lambda: SU.build_tweaks(self)),
                        ("system", "System", lambda: SU.build_system(self)),
                        ("settings", "Settings", self.build_settings)]
            if self.os == osdetect.CACHY_HYPR:
                sections.insert(4, ("omarchyshell", "Omarchy bar",
                                    lambda: __import__("omarchyshell_ui").build_omarchy_shell(self)))
        else:  # KDE Plasma: CachyOS KDE or Bazzite
            sections = [("noirglass", "Noir Glass", lambda: SU.build_noirglass(self)),
                        ("kdeapps", "Apps", lambda: SU.build_kde_apps(self))]
            sections.append(("gaming", "Gaming", self.build_gaming))
            if self.os == osdetect.CACHY_KDE:
                sections.append(("vpn", "VPN", lambda: SU.build_vpn(self)))
            sections += [("terminal", "Terminal", self.build_terminal),
                         ("artcraft", "ArtCraft", lambda: __import__("artcraft_ui").build_artcraft(self)),
                         ("tweaks", "Tweaks", lambda: SU.build_tweaks(self)),
                         ("system", "System", lambda: SU.build_system(self))]
        self.set_title(f"Hyprsidius · {osdetect.LABELS[self.os]}")
        self.os_btn.set_label(osdetect.LABELS[self.os] + ("  (manual)" if osdetect.overridden(self.cfg) else ""))
        # pages in the order of their sidebar groups
        order = {g: i for i, g in enumerate(NAV_GROUPS)}
        sections.sort(key=lambda t: order.get(NAV.get(t[0], ("", "System"))[1], 99))
        self.titles = {}
        for key, title, builder in sections:
            holder = Adw.Bin(vexpand=True)
            self.stack.add_titled(self._page_frame(key, title, holder), key, title)
            self.pages[key] = (holder, builder)
            self.titles[key] = title
            self.rebuild(key)
            self._add_nav_row(key, title)
        first = self.nav.get_row_at_index(0)
        if first is not None:
            self.nav.select_row(first)

        # the Programs list is only read while that page is open, and dropped when you leave it
        self._last_page = self.stack.get_visible_child_name()

        def page_changed(*_):
            name = self.stack.get_visible_child_name()
            self._select_nav(name)
            if "processes" in (name, self._last_page) and name != self._last_page:
                self.rebuild("processes")
            self._last_page = name
        self.stack.connect("notify::visible-child-name", page_changed)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)
        self.connect("notify::is-active", self.on_active)
        GLib.timeout_add_seconds(3, lambda: self.sync_switches() or True)
        self.check_updates(quiet=True)
        GLib.timeout_add_seconds(3 * 3600, lambda: self.check_updates(quiet=True) or True)  # while left open
        self.watch_windows()

    # ---- which setup (OS) the pages are for
    def pick_setup(self):
        import osdetect as O
        det, sure, why = O.detect()
        d = Adw.AlertDialog(heading="Show pages for",
                            body=f"Detected: {O.LABELS[det]} ({why}).\nPicking another setup shows its pages so you "
                                 "can look around. Running its installers or tweaks on the wrong system can change "
                                 "or break things. Hyprsidius restarts to switch.")
        d.add_response("cancel", "Cancel")
        for k in O.ORDER:
            d.add_response(k, O.LABELS[k] + (" (detected)" if k == det else ""))
            if k == det:
                d.set_response_appearance(k, Adw.ResponseAppearance.SUGGESTED)
        d.set_close_response("cancel")

        def done(dlg, res):
            r = dlg.choose_finish(res)
            if r in ("cancel", None) or r == self.os:
                return
            from core import relaunch
            c = load_config()
            c["os_override"] = "" if r == det else r
            save_config(c)
            relaunch()
            self.get_application().quit()
        d.choose(self, None, done)

    # ---- updates
    def check_updates(self, quiet=False):
        import threading
        from core import update_available

        def work():
            v = update_available()
            GLib.idle_add(lambda: (self._update_result(v, quiet), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _update_result(self, v, quiet):
        self._update_ver = v or None
        if v:
            self.upd_btn.set_child(Adw.ButtonContent(icon_name="software-update-available-symbolic", label=f"Update to {v}"))
            self.upd_btn.remove_css_class("flat")
            self.upd_btn.add_css_class("suggested-action")
            self.upd_btn.set_tooltip_text("Install the new version (your settings are kept)")
        elif not quiet:
            self.toast(f"You have the latest version ({VERSION})")

    def do_update(self):
        import threading
        from core import update_in_place
        if getattr(self, "_updating", False):
            return
        self._updating = True
        self.upd_btn.set_sensitive(False)
        self.upd_btn.set_child(Adw.ButtonContent(icon_name="content-loading-symbolic", label="Updating…"))

        def work():
            ok, msg = update_in_place()
            GLib.idle_add(lambda: (self._update_done(ok, msg), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _update_done(self, ok, msg):
        from core import run_update, relaunch, latest_version
        self._updating = False
        self.upd_btn.set_sensitive(True)
        if ok is not True:
            self.upd_btn.set_child(Adw.ButtonContent(icon_name="software-update-available-symbolic",
                                                     label=f"Update to {self._update_ver}" if self._update_ver else "Updates"))
        if ok is None:  # new system packages: needs the sudo password, so use a terminal this once
            if not run_update():
                return self.toast("No terminal found. Install kitty or foot.")
            return self.toast("This update needs new packages; enter your password in the terminal")
        if not ok:
            self.upd_btn.set_child(Adw.ButtonContent(icon_name="software-update-available-symbolic", label="Try again"))
            self.upd_btn.set_tooltip_text("The update didn't finish. Your current version still works")
            return self.toast(f"Update failed: {msg}"[:120])
        if getattr(self, "_app_dialog", None) is not None:  # don't throw away an open edit
            self.upd_btn.set_child(Adw.ButtonContent(icon_name="view-refresh-symbolic", label="Restart to finish"))
            self.upd_btn.set_tooltip_text("Updated. Restart Hyprsidius to use the new version")
            self._restart_ready = True
            self.toast("Updated. Close the open dialog, then press Restart to finish")
            return
        self.restart_app()

    def restart_app(self):
        from core import relaunch
        relaunch()
        self.get_application().quit()

    # ---- shared
    def toast(self, msg):
        self.toasts.add_toast(Adw.Toast(title=esc(msg), timeout=3))

    ALIASES = {"themes": "look", "appearance": "look", "defaults": "apps", "profiles": "monitors"}

    # ---- sidebar: grouped pages, and a search over every setting
    def _build_sidebar(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=220, css_classes=["hs-sidebar"])
        self.search = Gtk.SearchEntry(placeholder_text="Search settings  (Ctrl+F)", margin_top=10, margin_bottom=6,
                                      margin_start=10, margin_end=10, css_classes=["sidebar-search"])
        self.search.connect("search-changed", lambda *_: self._run_search())
        self.search.connect("activate", lambda *_: self._open_first_result())
        self.search.connect("stop-search", lambda *_: self.search.set_text(""))
        box.append(self.search)
        self.nav = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, css_classes=["navigation-sidebar"])
        self.nav.set_header_func(self._nav_header)
        self.nav.connect("row-selected", self._nav_selected)
        self.results = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["navigation-sidebar"],
                                   visible=False)
        self.results.connect("row-activated", lambda _l, row: self._open_result(row))
        self.no_results = Gtk.Label(label="Nothing found", css_classes=["dim-label"], margin_top=24, visible=False)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for w in (self.nav, self.results, self.no_results):
            inner.append(w)
        box.append(Gtk.ScrolledWindow(child=inner, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        self._index = None
        self._nav_rows = {}
        return box

    def _page_frame(self, key, title, holder):
        """Page title strip (icon tile, name, one line on what's there) above the page, lined up with the
        page's own column."""
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        head = Gtk.Box(spacing=14, hexpand=True)
        tile = Gtk.Box(css_classes=["page-tile"], valign=Gtk.Align.CENTER, halign=Gtk.Align.START,
                       hexpand=False, vexpand=False, width_request=44, height_request=44)
        img = Gtk.Image.new_from_icon_name(NAV.get(key, ("emblem-system-symbolic", ""))[0])
        img.set_pixel_size(22)
        img.set_halign(Gtk.Align.CENTER)
        img.set_valign(Gtk.Align.CENTER)
        img.set_hexpand(False)
        tile.set_center_widget(img) if hasattr(tile, "set_center_widget") else tile.append(img)
        head.append(tile)
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, spacing=1, hexpand=True)
        txt.append(Gtk.Label(label=title, xalign=0, css_classes=["page-title"]))
        if PAGE_DESC.get(key):
            txt.append(Gtk.Label(label=PAGE_DESC[key], xalign=0, wrap=True, css_classes=["page-sub"]))
        head.append(txt)
        clamp = Adw.Clamp(maximum_size=600, child=head, vexpand=False, css_classes=["page-head"])
        frame.append(clamp)
        frame.append(holder)
        return frame

    def _add_nav_row(self, key, title):
        icon, group = NAV.get(key, ("emblem-system-symbolic", "System"))
        row = Gtk.ListBoxRow()
        b = Gtk.Box(spacing=10, margin_top=2, margin_bottom=2)
        b.append(Gtk.Image.new_from_icon_name(icon))
        b.append(Gtk.Label(label=title, xalign=0))
        row.set_child(b)
        row.set_name(key)  # the page key travels in the widget name (Python attributes on rows don't stick)
        self.nav.append(row)
        self._nav_rows[key] = row

    @staticmethod
    def _nav_header(row, before):
        grp = lambda r: NAV.get(r.get_name(), ("", "System"))[1]
        if before is None or grp(before) != grp(row):
            lbl = Gtk.Label(label=grp(row).upper(), xalign=0, css_classes=["nav-group"],
                            margin_top=6 if before is None else 16, margin_bottom=4, margin_start=20)
            row.set_header(lbl)
        else:
            row.set_header(None)

    def _nav_selected(self, _lb, row):
        if row is not None and self.stack.get_visible_child_name() != row.get_name():
            self.stack.set_visible_child_name(row.get_name())

    def _select_nav(self, key):
        row = self._nav_rows.get(key)
        if row is not None and self.nav.get_selected_row() is not row:
            self.nav.select_row(row)

    def _build_index(self):
        """Every group and row on every page: (text to match, title, where, page key, widget)."""
        import html
        import re
        clean = lambda t: html.unescape(re.sub(r"<[^>]+>", "", t or "")).strip()
        idx = []
        for key, (holder, _b) in self.pages.items():
            page_title = self.titles.get(key, key)
            idx.append((f"{page_title} {NAV_WORDS.get(key, '')}".lower(), page_title, "Page", key, None))
            root = holder.get_child()
            if root is None:
                continue
            stack = [(root, "", "")]
            while stack:
                w, group, exp = stack.pop()
                if isinstance(w, Adw.PreferencesGroup):
                    group, exp = clean(w.get_title()), ""
                    if group:
                        idx.append((f"{group} {clean(w.get_description())}".lower(), group, page_title, key, w))
                elif isinstance(w, Adw.PreferencesRow) and not isinstance(w, Adw.EntryRow):
                    t = clean(w.get_title())
                    sub = clean(w.get_subtitle()) if hasattr(w, "get_subtitle") else ""
                    if t:
                        where = " › ".join(x for x in (page_title, exp or group) if x)
                        idx.append((f"{t} {sub} {group} {exp}".lower(), t, where, key, w))
                    if isinstance(w, Adw.ExpanderRow) and t:
                        exp = t
                if isinstance(w, Gtk.Popover):
                    continue  # menus inside rows: their items aren't settings
                c = w.get_last_child()
                while c is not None:
                    stack.append((c, group, exp))
                    c = c.get_prev_sibling()
        return idx

    def _run_search(self):
        q = self.search.get_text().strip().lower()
        for c in list(self.results):
            self.results.remove(c)
        self._hits = []
        if not q:
            self.results.set_visible(False)
            self.no_results.set_visible(False)
            self.nav.set_visible(True)
            return
        if self._index is None:
            self._index = self._build_index()
        words = q.split()
        hits = []
        seen = set()
        for text, title, where, key, w in self._index:
            if all(x in text for x in words):
                k = (title, where)
                if k in seen:
                    continue
                seen.add(k)
                tl = title.lower()
                rank = 0 if tl.startswith(q) else 1 if q in tl else 2 if all(x in tl for x in words) else 3
                hits.append((rank, len(title), title, where, key, w))
        hits.sort(key=lambda h: (h[0], h[1]))
        for _r, _l, title, where, key, w in hits[:60]:
            row = Gtk.ListBoxRow()
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=3, margin_bottom=3)
            b.append(Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END))
            b.append(Gtk.Label(label=where, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                               css_classes=["caption", "dim-label"]))
            row.set_child(b)
            row.set_tooltip_text(f"{title}\n{where}")
            row.set_name(str(len(self._hits)))
            self._hits.append((key, w))
            self.results.append(row)
        self.nav.set_visible(False)
        self.results.set_visible(bool(hits))
        self.no_results.set_visible(not hits)

    def _open_first_result(self):
        row = self.results.get_row_at_index(0)
        if row is not None and self.results.get_visible():
            self._open_result(row)

    def _open_result(self, row):
        """Show the page, open any section the setting sits in, scroll to it and flash it."""
        key, w = self._hits[int(row.get_name())]
        self.stack.set_visible_child_name(key)
        if w is None:
            return

        def reveal():
            if w.get_root() is None:  # the page was rebuilt since the search: just show the page
                return False
            p = w.get_parent()
            while p is not None:
                if isinstance(p, Adw.ExpanderRow):
                    p.set_expanded(True)
                p = p.get_parent()
            GLib.timeout_add(350, lambda: (scroll_to(), False)[1])  # after any section has finished opening
            return False

        def scroll_to():
            if w.get_root() is None:
                return
            sw = w.get_ancestor(Gtk.ScrolledWindow)
            if sw is not None and sw.get_child() is not None:
                from gi.repository import Graphene
                ok, pt = w.compute_point(sw.get_child(), Graphene.Point())
                if ok:
                    adj = sw.get_vadjustment()
                    adj.set_value(max(0, min(pt.y - 80, adj.get_upper() - adj.get_page_size())))
            if w.get_focusable():
                w.grab_focus()
            w.add_css_class("search-hit")
            GLib.timeout_add(2500, lambda: (w.remove_css_class("search-hit"), False)[1])
        GLib.timeout_add(120, reveal)  # after the page swap, so the scroll lands

    def rebuild(self, key):
        key = self.ALIASES.get(key, key)
        if key not in self.pages:  # that page isn't shown on this setup
            return
        holder, builder = self.pages[key]
        old = holder.get_child()
        holder.set_child(builder())
        self._index = None  # search index is rebuilt on the next search
        if old is not None:
            dispose_tree(old)

    def refresh_all(self):
        self.cfg = load_config()
        for k in self.pages:
            self.rebuild(k)

    def on_active(self, *_):
        if self.props.is_active and not self.get_visible_dialog():
            self.cfg = load_config()
            self.rebuild("windows")
            if getattr(self, "_job", False):  # back from an install window: show the new state
                self._job = False
                for k in ("apps", "look", "kdeapps", "noirglass", "gaming"):
                    self.rebuild(k)

    def commit(self, cfg, msg=None, rebuild=("windows",)):
        """Save settings, regenerate the Hyprland file and reload."""
        save_config(cfg)
        self.cfg = load_config()
        added = False
        if LUA_CONF.exists():
            added = sync_rules(self.cfg, ensure_include=not self.cfg.get("integration_off"))
        if msg:
            self.toast(msg + (" (Hyprland integration turned on)" if added else ""))
        for k in rebuild:
            GLib.idle_add(lambda k=k: (self.rebuild(k), False)[1])

    # ---- key recording for shortcut fields
    def record_into(self, row):
        self._recording = row
        self._grab_keys(True)  # ask Hyprland to leave its own binds alone while keys are being recorded
        self.toast("Press the key combination now")

    def _grab_keys(self, on):
        try:
            surf = self.get_surface()
            if on:
                surf.inhibit_system_shortcuts(None)
            else:
                surf.restore_system_shortcuts()
        except Exception:
            pass

    def on_key(self, ctrl, keyval, keycode, state):
        if not self._recording:
            name = Gdk.keyval_name(keyval) or ""
            if name.lower() == "f" and state & Gdk.ModifierType.CONTROL_MASK:
                self.search.grab_focus()
                return True
            if name == "Escape" and self.search.get_text():
                self.search.set_text("")
                return True
            return False
        name = Gdk.keyval_name(keyval) or ""
        if name in MOD_KEYS:
            return True
        if name == "Escape":
            self._recording = None
            self._grab_keys(False)
            self.toast("Cancelled")
            return True
        mods = [label for mask, label in MOD_MASKS if state & mask]
        key = name.upper() if len(name) == 1 else name
        self._recording.set_text(" + ".join([*mods, key]))
        self._recording = None
        self._grab_keys(False)
        return True

    def shortcut_row(self, title, value):
        row = entry(title, value)
        row.add_suffix(button("", lambda: self.record_into(row), "flat", "input-keyboard-symbolic",
                              "Record a key combination"))
        return row

    # ---- windows page
    def build_windows(self, page=None):
        page = page or Adw.PreferencesPage()
        cfg = self.cfg
        self.open_bin = Adw.Bin()
        holder = Adw.PreferencesGroup()
        holder.add(self.open_bin)
        page.add(holder)
        self.saved_bin = Adw.Bin()
        holder = Adw.PreferencesGroup()
        holder.add(self.saved_bin)
        page.add(holder)
        self.refresh_open_windows()

        g = Adw.PreferencesGroup()
        add = entry("Add an app by class name")
        add.set_show_apply_button(True)
        add.connect("apply", lambda r: r.get_text().strip() and self.open_app(r.get_text().strip(), []))
        g.add(add)
        page.add(g)

        page.add(self.default_group())
        return page

    def refresh_open_windows(self, clients=None):
        by_cls = {}
        for c in (get_clients() if clients is None else clients):
            if c["class"] != APP_ID:
                by_cls.setdefault(c["class"], []).append(c)
        g = Adw.PreferencesGroup(
            title="Open windows",
            description="Pick an app to set its size and position. Tip: float a window, drag it where you "
                        "want it, then use Use current layout, or the Save focused window shortcut.")
        if not by_cls:
            g.add(Adw.ActionRow(title="No windows found"))
        for cls in sorted(by_cls, key=str.lower):
            g.add(self.app_row(cls, by_cls[cls]))
        self.open_bin.set_child(g)
        saved = sorted({r["class"] for r in self.cfg["rules"]} - set(by_cls), key=str.lower)
        sg = Adw.PreferencesGroup(title="Saved apps (not open)")
        for cls in saved:
            sg.add(self.app_row(cls, []))
        if not saved:
            sg.add(Adw.ActionRow(title="None"))
        self.saved_bin.set_child(sg)
        return by_cls

    # ---- live updates from Hyprland's event socket
    def watch_windows(self):
        import os
        import socket
        import threading
        sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
        if not sig:
            return
        path = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "hypr" / sig / ".socket2.sock"
        self._win_pending = False

        def schedule():
            if not self._win_pending:
                self._win_pending = True
                GLib.timeout_add(350, self.on_windows_changed)

        def reader():
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                    s.connect(str(path))
                    for line in s.makefile("r", errors="replace"):
                        if line.split(">>", 1)[0] in ("openwindow", "closewindow", "windowtitlev2",
                                                      "changefloatingmode", "movewindowv2"):
                            GLib.idle_add(lambda: (schedule(), False)[1])
            except OSError:
                pass
        threading.Thread(target=reader, daemon=True).start()

    def on_windows_changed(self):
        self._win_pending = False
        clients = get_clients()
        if getattr(self, "open_bin", None) is not None:
            self.refresh_open_windows(clients)
        dlg = getattr(self, "_app_dialog", None)
        if dlg is not None:
            dlg.refresh_live(clients)
        return False

    def app_row(self, cls, wins):
        rules = [r for r in self.cfg["rules"] if r["class"] == cls]
        row = Adw.ActionRow(title=esc(cls), activatable=True)
        row.add_prefix(app_icon(cls))
        sub = []
        if wins:
            w = wins[0]
            t = (w.get("title") or "").strip()
            if t:
                sub.append(esc(t[:70]))
            ws = (w.get("workspace") or {}).get("name", "?")
            line = (f"Now {w['size'][0]} × {w['size'][1]}, {'floating' if w.get('floating') else 'tiled'}, "
                    f"workspace {esc(str(ws))}")
            if len(wins) > 1:
                line += f" · {len(wins)} windows"
            sub.append(line)
        if rules:
            sub.append(f"<b>{len(rules)} rule{'s' if len(rules) > 1 else ''}:</b> " + esc(rule_summary(rules[0])))
        row.set_subtitle("\n".join(sub) or "No rules yet")
        row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        row.connect("activated", lambda *_: self.open_app(cls, wins))
        return row

    def open_app(self, cls, wins):
        AppDialog(self, cls, wins).present(self)

    def default_group(self):
        d = self.cfg["default"]
        g = Adw.PreferencesGroup(title="Other apps",
                                 description="Size for floating apps that have no rules of their own.")
        en = switch("Resize other apps too", d["enabled"])
        w, h = spin("Width", d["width"], 50, 10000), spin("Height", d["height"], 50, 10000)
        c = switch("Center on screen", d["position"] == "center")
        for r in (en, w, h, c):
            g.add(r)

        def save():
            cfg = load_config()
            cfg["default"] = normalize({"enabled": en.get_active(), "size": True, "size_unit": "px",
                                        "width": int(w.get_value()), "height": int(h.get_value()),
                                        "position": "center" if c.get_active() else "none"})
            self.commit(cfg, "Saved size for other apps", rebuild=())
        g.set_header_suffix(button("Save", save, "suggested-action"))
        return g

    # ---- scenes page
    def build_scenes(self, page=None):
        page = page or Adw.PreferencesPage()
        cfg = self.cfg
        wss = sorted({(w.get("name") or str(w.get("id"))) for w in hypr_json("workspaces")
                      if (w.get("id") or 0) > 0}, key=lambda s: (not s.isdigit(), int(s) if s.isdigit() else 0, s))
        act = (hypr_json("activeworkspace") or {})
        act_name = act.get("name") or str(act.get("id", ""))

        g = Adw.PreferencesGroup(
            title="Save a scene",
            description="A scene remembers every floating window on a workspace. Restoring it moves "
                        "open apps back into place and launches any that are closed.")
        ws_row = combo("Workspace", wss or ["1"], wss.index(act_name) if act_name in wss else 0)
        name_row = entry("Scene name")

        def save():
            ws = (wss or ["1"])[ws_row.get_selected()]
            name = name_row.get_text().strip() or f"Workspace {ws}"
            n = actions.scene_save(name, ws)
            self.cfg = load_config()
            self.commit(self.cfg, f"Saved scene “{name}” with {n} window{'s' if n != 1 else ''}",
                        rebuild=("scenes",))
        g.add(ws_row)
        g.add(name_row)
        g.add(button_row(button("Save scene", save, "suggested-action")))
        page.add(g)

        g = Adw.PreferencesGroup(title="Scenes")
        if not cfg["scenes"]:
            g.add(Adw.ActionRow(title="No scenes yet"))
        for name in sorted(cfg["scenes"]):
            s = cfg["scenes"][name]
            row = Adw.ExpanderRow(title=esc(name),
                                  subtitle=f"Workspace {esc(s['workspace'])} · {len(s['windows'])} windows")
            row.add_suffix(button("Restore", lambda n=name: (spawn("--scene-restore", n),
                                                             self.toast(f"Restoring “{n}”"))))
            for e in s["windows"]:
                launch = "can relaunch" if e.get("cmd") else "can't relaunch"
                row.add_row(Adw.ActionRow(title=esc(e["class"]),
                                          subtitle=esc(f"{e['width']} × {e['height']} at {e['x']}, {e['y']}"
                                                       f" on {e.get('monitor') or '?'} · {launch}")))
            bind = self.shortcut_row("Shortcut to restore (optional)", s.get("bind", ""))
            row.add_row(bind)

            def save_bind(n=name, b=bind):
                c = load_config()
                c["scenes"][n]["bind"] = b.get_text().strip()
                self.commit(c, "Saved shortcut", rebuild=("scenes",))

            def resave(n=name):
                actions.scene_save(n, load_config()["scenes"][n]["workspace"])
                self.commit(load_config(), f"Updated “{n}”", rebuild=("scenes",))

            def delete(n=name):
                c = load_config()
                c["scenes"].pop(n, None)
                self.commit(c, f"Deleted “{n}”", rebuild=("scenes",))
            row.add_row(button_row(button("Delete", delete, "destructive-action"),
                                   button("Update from workspace", resave),
                                   button("Save shortcut", save_bind, "suggested-action")))
            g.add(row)
        page.add(g)
        return page

    # ---- profiles page
    def build_profiles(self, page=None):
        page = page or Adw.PreferencesPage()
        cfg = self.cfg
        names = current_monitor_names()
        g = Adw.PreferencesGroup(
            title="Current setup",
            description="A profile is a monitor setup. Rules can be limited to a profile, and the "
                        "right profile switches on by itself when monitors are plugged in or removed.")
        g.add(Adw.ActionRow(title="Connected monitors", subtitle=esc(", ".join(names) or "none")))
        g.add(Adw.ActionRow(title="Active profile", subtitle=esc(active_profile(cfg) or "No matching profile")))
        opts = [""] + sorted(cfg["profiles"])
        mode = combo("Profile choice", ["Automatic"] + opts[1:],
                     opts.index(cfg["profile_override"]) if cfg["profile_override"] in opts else 0)

        def on_mode(*_):
            c = load_config()
            c["profile_override"] = opts[mode.get_selected()]
            self.commit(c, "Profile updated", rebuild=("profiles",))
        mode.connect("notify::selected", on_mode)
        g.add(mode)
        page.add(g)

        g = Adw.PreferencesGroup(title="New profile")
        name_row = entry("Profile name, for example Docked")

        def create():
            n = name_row.get_text().strip()
            if not n:
                return self.toast("Enter a profile name")
            c = load_config()
            c["profiles"][n] = {"monitors": names}
            self.commit(c, f"Created “{n}” for {', '.join(names)}", rebuild=("profiles",))
        g.add(name_row)
        g.add(button_row(button("Create from current setup", create, "suggested-action")))
        page.add(g)

        g = Adw.PreferencesGroup(title="Profiles")
        if not cfg["profiles"]:
            g.add(Adw.ActionRow(title="No profiles yet"))
        for n in sorted(cfg["profiles"]):
            used = sum(1 for r in cfg["rules"] if r["profile"] == n)
            row = Adw.ActionRow(title=esc(n), subtitle=esc(", ".join(cfg["profiles"][n].get("monitors", []))
                                                           + f" · {used} rule{'s' if used != 1 else ''}"))

            def delete(n=n):
                c = load_config()
                c["profiles"].pop(n, None)
                for r in c["rules"]:
                    if r["profile"] == n:
                        r["profile"] = ""
                if c["profile_override"] == n:
                    c["profile_override"] = ""
                self.commit(c, f"Deleted “{n}”. Its rules now apply to all setups.", rebuild=("profiles",))
            row.add_suffix(button("", delete, "flat", "user-trash-symbolic", "Delete profile"))
            g.add(row)
        page.add(g)
        return page

    # ---- apps page
    def build_apps(self, page=None):
        page = page or Adw.PreferencesPage()
        intro = Adw.PreferencesGroup(
            description="One-click installs. Packages come from the official repos with pacman whenever "
                        "they're there; the AUR is only used for packages the repos don't have.")
        page.add(intro)
        for a in APPS:
            if not a.get("simple"):
                page.add(self.app_group(a))
        g = Adw.PreferencesGroup(title="More apps", description="Install only. Apps you already have, "
                                 "from pacman, the AUR or Flatpak, are marked as installed. Tick several "
                                 "to install them together with one password prompt.")
        self.app_picks = {}
        install_sel = button("Install selected", self.install_selected, "suggested-action")
        install_sel.set_sensitive(False)
        self.install_sel = install_sel
        g.set_header_suffix(install_sel)
        for a in APPS:
            if a.get("simple") and not a.get("gaming"):
                g.add(self.simple_app_row(a))
        page.add(g)
        return page

    def build_processes(self):
        import processes_ui
        return processes_ui.build(self, self.stack.get_visible_child_name() == "processes")

    def build_terminal(self):
        from terminal_ui import build_page
        return build_page(self)

    def build_gaming(self):
        import gaming_ui
        import osdetect
        from core import GAMING_APPS, gpu_vendor, multilib_enabled
        page = Adw.PreferencesPage()
        pacman_os = osdetect.current() != osdetect.BAZZITE  # Bazzite ships Steam and the gaming stack itself
        gpu = gpu_vendor()
        g = Adw.PreferencesGroup(
            title="Gaming packages",
            description="Tick what you want and install it with one password prompt. Official repos first; "
                        "the AUR only for what the repos don't have. Detected graphics card: "
                        + {"nvidia": "NVIDIA", "amd": "AMD", "intel": "Intel"}.get(gpu, "not detected"))
        picks = {}
        btn = button("Install selected", lambda: None, "suggested-action")
        btn.set_sensitive(False)
        g.set_header_suffix(btn)

        def changed(*_):
            n = sum(1 for c in picks.values() if c.get_active())
            btn.set_label(f"Install selected ({n})" if n else "Install selected")
            btn.set_sensitive(n > 0)

        def install():
            from core import apps_job
            chosen = [a for a in GAMING_APPS if a["id"] in picks and picks[a["id"]].get_active()]
            if not chosen:
                return
            if not multilib_enabled():
                return self.toast("Enable [multilib] in /etc/pacman.conf first, then run: sudo pacman -Syu")
            term = apps_job(chosen, "install")
            if not term:
                return self.toast("No terminal found. Install kitty or foot.")
            self._job = True
            self.toast(f"Installing {len(chosen)} package group{'s' if len(chosen) > 1 else ''} in {term}")
        btn.connect("clicked", lambda *_: install())
        for a in GAMING_APPS:
            g.add(self.simple_app_row(a, picks, changed))
        if pacman_os:
            page.add(g)
        gaming_ui.build_groups(self, page)
        from core import MANGOHUD_CONF, write_mangohud_conf
        mg = Adw.PreferencesGroup(title="MangoHud settings",
                                  description="Creates ~/.config/MangoHud/MangoHud.conf with your overlay layout: "
                                              "FPS and frametime, CPU and GPU load and temperature, top centre, "
                                              "180 FPS limit. It targets your discrete GPU.")
        mrow = Adw.ActionRow(title="MangoHud.conf")
        mbtn = button("Create config", lambda: make(), "suggested-action")

        def mstate():
            from core import mangohud_conf_text
            if not MANGOHUD_CONF.exists():
                mrow.set_subtitle("Not found in ~/.config/MangoHud yet")
                mbtn.set_label("Create config")
                mbtn.set_sensitive(True)
                return
            try:
                same = MANGOHUD_CONF.read_text() == mangohud_conf_text()
            except OSError:
                same = False
            if same:
                mrow.set_subtitle("Already there, and it matches this layout")
                mbtn.set_label("Already in place")
                mbtn.set_sensitive(False)
            else:
                mrow.set_subtitle("Already there, with different settings. Replacing it keeps a backup copy")
                mbtn.set_label("Replace with this")
                mbtn.set_sensitive(True)

        def make():
            ok, msg = write_mangohud_conf()
            self.toast(msg)
            mstate()
        mrow.add_suffix(mbtn)
        mstate()
        mg.add(mrow)
        page.add(mg)
        if pacman_os and not multilib_enabled():
            w = Adw.PreferencesGroup()
            row = Adw.ActionRow(title="The multilib repository is off",
                                subtitle="Steam and 32-bit libraries come from it. Uncomment [multilib] and its "
                                         "Include line in /etc/pacman.conf, then run sudo pacman -Syu.")
            row.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))
            w.add(row)
            page.add(w)
        return page

    def _picks_changed(self, *_):
        n = sum(1 for c in self.app_picks.values() if c.get_active())
        self.install_sel.set_label(f"Install selected ({n})" if n else "Install selected")
        self.install_sel.set_sensitive(n > 0)

    def install_selected(self):
        apps = [a for a in APPS if a["id"] in self.app_picks and self.app_picks[a["id"]].get_active()]
        if not apps:
            return
        term = apps_job(apps, "install")
        if not term:
            return self.toast("No terminal found. Install kitty or foot.")
        self._job = True
        self.toast(f"Installing {len(apps)} app{'s' if len(apps) > 1 else ''} in {term}")

    def simple_app_row(self, a, picks=None, changed=None):
        picks = self.app_picks if picks is None else picks
        changed = changed or self._picks_changed
        st = app_status(a)
        row = Adw.ActionRow(title=esc(a["name"]))
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        icon = next((n for n in a.get("icons", []) if theme.has_icon(n)), "application-x-executable")
        img = Gtk.Image.new_from_icon_name(icon)
        img.set_pixel_size(32)
        row.add_prefix(img)

        def go(action):
            term = app_job(a, action)
            if not term:
                return self.toast("No terminal found. Install kitty or foot.")
            self._job = True
            self.toast(f"{a['name']}: follow the steps in {term}")
        if st:
            how = {"pacman": f"package {st['name']} {st['version'] or ''}".strip(),
                   "flatpak": f"Flatpak {st['name']}", "other": st["name"]}[st["via"]]
            row.set_subtitle(esc(f"{a['summary']} · Installed ({how})"))
            done = Gtk.Label(label="Installed", valign=Gtk.Align.CENTER)
            done.add_css_class("dim-label")
            row.add_suffix(done)
            if st["via"] == "pacman":
                row.add_suffix(button("", lambda: go("remove"), "flat", "user-trash-symbolic", "Remove"))
        else:
            where = "official repos" if app_source(a) == "repo" else "AUR"
            row.set_subtitle(esc(f"{a['summary']} · {a['pkg']} from the {where}"))
            pick = Gtk.CheckButton(valign=Gtk.Align.CENTER, tooltip_text="Add to Install selected")
            pick.connect("toggled", changed)
            picks[a["id"]] = pick
            row.add_prefix(pick)
            row.set_activatable_widget(pick)
            row.add_suffix(button("Install", lambda: go("install")))
        return row

    def app_group(self, a):
        inst = app_installed(a)
        g = Adw.PreferencesGroup(title=esc(a["name"]), description=esc(a["summary"]))
        head = Adw.ActionRow(title=esc(a["pkg"]))
        icon = Gtk.Image.new_from_icon_name(a.get("icon", "application-x-executable"))
        icon.set_pixel_size(32)
        head.add_prefix(icon)
        src = app_source(a)
        where = "official repos (pacman)" if src == "repo" else "AUR"
        head.set_subtitle(f"Installed, version {esc(app_version(a) or '?')}" if inst
                          else f"Not installed · will install from the {where}")
        g.add(head)
        if inst and a["id"] == "cachy-update":
            from core import cachy_update_tray_ok, cachy_update_fix_job
            if not cachy_update_tray_ok():
                warn = Adw.ActionRow(title="Clicking its tray icon won't open a terminal",
                                     subtitle="It needs xdg-terminal-exec and a terminal set for it (kitty).")
                warn.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))

                def fix():
                    if not cachy_update_fix_job():
                        return self.toast("No terminal found. Install kitty or foot.")
                    self._job = True
                    self.toast("Fixing in a terminal window")
                warn.add_suffix(button("Fix", fix, "suggested-action"))
                g.add(warn)
        prog = self.cfg["programs"].get(a["id"], {})
        auto = None
        if a.get("autostart"):
            auto = switch(a.get("autostart_label", "Start with Hyprland"), prog.get("autostart", True))
            g.add(auto)

            def on_auto(*_):
                c = load_config()
                c["programs"].setdefault(a["id"], {})["autostart"] = auto.get_active()
                self.commit(c, "Saved", rebuild=())
            auto.connect("notify::active", on_auto)

        def go(action):
            term = app_job(a, action)
            if not term:
                return self.toast("No terminal found. Install kitty or foot.")
            self._job = True
            self.toast(f"{a['name']}: follow the steps in {term}")
        if inst:
            btns = [button("Remove", lambda: go("remove"), "destructive-action")]
            if a.get("run"):
                btns.append(button("Open", lambda: spawn_cmd(a["run"])))
        else:
            btns = [button("Install", lambda: go("install"), "suggested-action")]
        g.add(button_row(*btns))
        return g

    # ---- themes page
    def build_themes(self, page=None):
        page = page or Adw.PreferencesPage()
        for t in THEMES:
            prev = t["dir"] / t["preview"]
            if prev.exists():
                pic = Gtk.Picture.new_for_filename(str(prev))
                pic.set_content_fit(Gtk.ContentFit.COVER)
                pic.set_size_request(-1, 200)
                pic.set_overflow(Gtk.Overflow.HIDDEN)
                pic.add_css_class("card")
                pg = Adw.PreferencesGroup()
                pg.add(pic)
                page.add(pg)
            page.add(self.theme_group(t))
        g = Adw.PreferencesGroup(
            title="Your settings stay on top",
            description="Hyprsidius loads after the theme, so your borders, gaps, window rules, shortcuts "
                        "and monitor settings override the theme's. Change borders on the Borders and gaps "
                        "page at any time, or turn Manage borders and gaps off to go back to the theme's.")
        page.add(g)
        return page

    def theme_group(self, t):
        inst = theme_installed(t)
        g = Adw.PreferencesGroup(title=esc(t["name"]), description=esc(t["summary"]))
        blocked = theme_blocked(t)
        g.add(Adw.ActionRow(title="Status", subtitle="Installed" if inst else ("Not available" if blocked else "Not installed")))
        if blocked and not inst:
            g.add(Adw.ActionRow(title="Can't install here", subtitle=esc(blocked), subtitle_lines=0))
        pkgs = switch("Install and update its packages", True,
                      "Noctalia, Kvantum, kitty, fonts, Luciole and the cursor theme")
        login = switch("Theme the login screen", True)
        apps = switch("Offer to remove unused apps", False, "Asks first, in the install window")
        keep = switch("When removing, keep kitty, GTK and Noctalia files", False)
        for r in (pkgs, login, apps):
            g.add(r)
        if inst:
            g.add(keep)

        def go(action, opts=()):
            if action in ("install", "config") and theme_blocked(t):
                return self.toast("Noir Glass is blocked on Omarchy.")
            term = theme_job(t, action, opts)
            if not term:
                return self.toast("No terminal found. Install kitty or foot.")
            self._job = True
            self.toast(f"{t['name']}: follow the steps in {term}")

        def install():
            opts = []
            if not pkgs.get_active():
                opts.append("--no-pkgs")
            if not login.get_active():
                opts.append("--no-login")
            if not apps.get_active():
                opts.append("--keep-apps")
            go("install", opts)
        ib = button("Reinstall" if inst else "Install", install, "suggested-action")
        if blocked:
            ib.set_sensitive(False)
            ib.set_tooltip_text(blocked)
        btns = [ib]
        if inst:
            btns.insert(0, button("Update for my monitors", lambda: go("config"),
                                  tooltip="Re-detect monitors and workspaces"))
            btns.insert(0, button("Remove", lambda: go("uninstall", ["--keep-theme"] if keep.get_active() else []),
                                  "destructive-action"))
        g.add(button_row(*btns))
        return g

    # ---- appearance page
    def build_appearance(self, page=None):
        page = page or Adw.PreferencesPage()
        a = self.cfg["appearance"]
        theme = installed_theme()
        if theme and not a["enabled"]:
            a = {**a, **theme["border"]}  # start from the theme's look
        g = Adw.PreferencesGroup(
            title="Borders and gaps",
            description=(f"{theme['name']} is installed. Turn this on to use your own borders instead of the "
                         "theme's; turn it off to go back to the theme's. " if theme else "")
            + "Applies on Save and overrides the same settings in your Hyprland config.")
        en = switch("Manage borders and gaps", a["enabled"])
        size = spin("Border size", a["border_size"], 0, 20, 1)
        pal_modes = ["off", "wallpaper"]
        pal = combo("Border colours from", ["The colours I pick", "My wallpaper"],
                    pal_modes.index(a.get("palette")) if a.get("palette") in pal_modes else 0,
                    "Wallpaper follows it when it changes")
        pal_img = {"path": a.get("palette_image") or ""}
        wp_row = Adw.ActionRow(title="Colours", subtitle_lines=1)
        sw = [ColorButton(Gdk.RGBA(), t) for t in ("Active", "Second", "Inactive")]
        for b in sw:
            b.readonly = True
            wp_row.add_suffix(b)
        pick_btn = button(None, lambda: choose_image(), "flat", "document-open-symbolic", "Take colours from another image")
        reset_btn = button(None, lambda: set_image(""), "flat", "edit-undo-symbolic", "Go back to my current wallpaper")
        wp_row.add_suffix(reset_btn)
        wp_row.add_suffix(pick_btn)

        def refresh_pal(*_):
            from core import current_wallpaper, palette_from_image
            tmp = {"appearance": {"palette_image": pal_img["path"]}, "primary_monitor": self.cfg.get("primary_monitor")}
            img = current_wallpaper(tmp)
            res = palette_from_image(img) if img else None
            wp_row.set_subtitle(esc((Path(img).name if img else "No wallpaper found") +
                                    ("" if not pal_img["path"] else "  ·  your pick")))
            for b, c in zip(sw, res or ("rgba(808080ff)",) * 3):
                b.set_rgba(rgba_from(c))
            reset_btn.set_visible(bool(pal_img["path"]))
            if not res and img:
                wp_row.set_subtitle("Couldn't read that image")

        def set_image(path):
            pal_img["path"] = path
            refresh_pal()

        def choose_image():
            dlg = Gtk.FileDialog(title="Choose a wallpaper to take colours from")
            filt = Gtk.FileFilter(name="Images")
            filt.add_mime_type("image/*")
            store = Gio.ListStore.new(Gtk.FileFilter)
            store.append(filt)
            dlg.set_filters(store)

            def done(d, res):
                try:
                    set_image(d.open_finish(res).get_path())
                except GLib.Error:
                    pass
            dlg.open(self, None, done)
        refresh_pal()
        c1 = color_row("Active border colour", a["active"][0])
        grad = switch("Gradient", a["gradient"], "Blend into a second colour")
        c2 = color_row("Second colour", a["active"][1] if len(a["active"]) > 1 else a["active"][0])
        angle = spin("Gradient angle", a["angle"], 0, 360, 15, subtitle="Degrees")
        inactive = color_row("Inactive border colour", a["inactive"])
        rounding = spin("Corner rounding", a["rounding"], 0, 40, 1)
        gin = spin("Gaps between windows", a["gaps_in"], 0, 60, 1)
        gout = spin("Gaps at screen edges", a["gaps_out"], 0, 100, 1)
        rows = (size, pal, wp_row, c1, grad, c2, angle, inactive, rounding, gin, gout)
        g.add(en)
        for r in rows:
            g.add(r)
            en.bind_property("active", r, "sensitive", GObject.BindingFlags.SYNC_CREATE)

        def pal_changed(*_):
            wall = pal_modes[pal.get_selected()] == "wallpaper"
            on = en.get_active()
            wp_row.set_visible(wall)
            c1.set_visible(not wall)
            inactive.set_visible(not wall)
            c2.set_visible(not wall)
            angle.set_sensitive(on and grad.get_active())
        pal.connect("notify::selected", pal_changed)
        grad.connect("notify::active", lambda *_: (c2.set_sensitive(en.get_active() and grad.get_active()),
                                                  angle.set_sensitive(en.get_active() and grad.get_active())))
        pal_changed()

        def save():
            cfg = load_config()
            cfg["appearance"] = {"enabled": en.get_active(), "border_size": int(size.get_value()),
                                 "active": [c1.get_value(), c2.get_value()], "gradient": grad.get_active(),
                                 "angle": int(angle.get_value()), "inactive": inactive.get_value(),
                                 "rounding": int(rounding.get_value()), "gaps_in": int(gin.get_value()),
                                 "gaps_out": int(gout.get_value()),
                                 "palette": pal_modes[pal.get_selected()], "palette_image": pal_img["path"]}
            self.commit(cfg, "Borders and gaps applied", rebuild=())
        g.set_header_suffix(button("Save", save, "suggested-action"))
        page.add(g)
        page.add(self.blur_group())
        return page

    def blur_group(self):
        b = {"managed": False, "enabled": True, "size": 6, "passes": 3, "vibrancy": 0.0, "brightness": 0.75,
             **self.cfg.get("blur", {})}
        g = Adw.PreferencesGroup(
            title="Blur",
            description="Frosted glass behind see-through windows, bars and menus. Applies on Save and "
                        "overrides the theme's blur.")
        managed = switch("Manage blur", b["managed"])
        en = switch("Blur", b["enabled"])
        size = spin("Blur size", b["size"], 1, 20, 1, subtitle="How far each pass spreads")
        passes = spin("Passes", b["passes"], 1, 6, 1, subtitle="More passes is smoother but uses more GPU")
        bright = spin("Brightness", b["brightness"], 0.2, 2.0, 0.05, 2)
        vib = spin("Colour boost", b["vibrancy"], 0, 1, 0.05, 2, "Vibrancy: makes colours behind the glass richer")
        g.add(managed)
        for r in (en, size, passes, bright, vib):
            g.add(r)
            managed.bind_property("active", r, "sensitive", GObject.BindingFlags.SYNC_CREATE)

        def save():
            c = load_config()
            c["blur"] = {"managed": managed.get_active(), "enabled": en.get_active(),
                         "size": int(size.get_value()), "passes": int(passes.get_value()),
                         "brightness": round(bright.get_value(), 2), "vibrancy": round(vib.get_value(), 2)}
            self.commit(c, "Blur applied", rebuild=())
        g.set_header_suffix(button("Save", save, "suggested-action"))
        return g

    # ---- workspaces page
    def build_wsbehave(self, page=None):
        from core import ws_sort_key
        from wsbehave import LAYOUTS, current, effective_homes, home_key, class_regex
        page = page or Adw.PreferencesPage()
        saved_all = self.cfg["ws_behaviour"]
        homes = effective_homes(self.cfg)
        extra = list(saved_all) + list(self.cfg["workspaces"]["map"]) + [h["workspace"] for h in homes]
        cur, glob = current(extra)
        ws_names = sorted(cur, key=ws_sort_key)
        pending = {}  # app assignment changes, applied on Save
        from wsbehave import app_choices, move_open_windows
        choices = app_choices()
        top = Adw.PreferencesGroup(
            title="Workspace behaviour",
            description="How each workspace treats its windows. Each one starts from what it does now. "
                        "Windows dragged onto a float workspace float, and tile again when they leave. "
                        "Applies on Save.")
        editors = {}

        def save():
            c = load_config()
            wb = {}
            for ws, (vals, base) in editors.items():
                v = vals()
                was_float = base["float"]
                managed = (v["float"] != was_float or v["layout"] != "" or v["custom_gaps"] or v["float_size"]
                           or (v["float"] and base.get("float_source") == "hyprsidius"))
                v["tile"] = (not v["float"]) and was_float and base.get("float_source") == "config"
                v["managed"] = managed
                wb[ws] = v
            c["ws_behaviour"] = {ws: v for ws, v in wb.items() if v["managed"]}
            homes_cfg = {home_key(h): h for h in c["app_homes"]}
            for k, h in pending.items():
                homes_cfg[k] = h
            c["app_homes"] = list(homes_cfg.values())
            if getattr(self, "ws_values", None):
                c.update(self.ws_values())
            self.commit(c, "Workspaces applied", rebuild=("wsbehave",))
            place_workspaces(load_config())
            move_open_windows(list(pending.values()))  # apps already open go there now too
            from core import tidy_workspaces
            n = tidy_workspaces(load_config())  # windows on workspaces you didn't assign (like 11) come home
            if n:
                self.toast(f"Moved {n} window{'s' if n != 1 else ''} from unassigned workspaces to their monitor's own")
        top.set_header_suffix(button("Save", save, "suggested-action"))
        page.add(top)
        mon_names = [m["name"] for m in hypr_json("monitors") if not m.get("disabled")]
        if mon_names:
            page.add(self.workspace_group(mon_names))

        g = Adw.PreferencesGroup(title="Each workspace")
        layout_opts = [""] + LAYOUTS
        for ws in sorted(cur, key=ws_sort_key):
            c = cur[ws]
            sv = saved_all.get(ws, {})
            base = dict(c)
            if sv.get("managed") and sv.get("float"):
                base["float_source"] = "hyprsidius"
            float_now = sv.get("float", c["float"]) if sv.get("managed") else (c["float"] or c["looks_floating"])
            bits = ["floats everything" + (" (your config)" if c["float_source"] == "config" else
                                           " (every window here is floating)" if c["looks_floating"] and
                                           not sv.get("managed") and not c["float"] else "")
                    if float_now else "tiles windows",
                    f"{c['layout']} layout", f"gaps {c['gaps_in']}/{c['gaps_out']}"]
            if c["windows"]:
                bits.append(f"{c['windows']} window{'s' if c['windows'] != 1 else ''} open"
                            + (", all floating" if c["looks_floating"] else ""))
            title = "Workspace “gaming”" if ws == "gaming" else f"Workspace {ws}"
            row = Adw.ExpanderRow(title=esc(title), subtitle=esc("Now: " + ", ".join(bits)))
            mode = combo("Windows", ["Tile", "Float everything"], 1 if float_now else 0)
            back = switch("Tile again when moved out", sv.get("tile_back", True),
                          "Windows that floated here go back to tiling on other workspaces")
            lay_cur = sv.get("layout", c["layout"] if c["layout_from_rule"] else "")
            lay = combo("Layout", [f"Same as everywhere ({glob['layout']})"] + LAYOUTS,
                        layout_opts.index(lay_cur) if lay_cur in layout_opts else 0)
            own = switch("Own gaps", sv.get("custom_gaps", False))
            gi = spin("Gaps between windows", sv.get("gaps_in", c["gaps_in"]), 0, 60, 1)
            go = spin("Gaps at screen edges", sv.get("gaps_out", c["gaps_out"]), 0, 100, 1)
            fsz = switch("Default size for floating windows", sv.get("float_size", bool(float_now)),
                         "Windows with no rule of their own open this size, centred. App rules win.")
            fw = spin("Width", sv.get("float_w", 60), 10, 100, 5, subtitle="% of the monitor")
            fh = spin("Height", sv.get("float_h", 70), 10, 100, 5, subtitle="% of the monitor")
            fsz.bind_property("active", fw, "sensitive", GObject.BindingFlags.SYNC_CREATE)
            fsz.bind_property("active", fh, "sensitive", GObject.BindingFlags.SYNC_CREATE)
            for r in (mode, back, fsz, fw, fh, lay, own, gi, go):
                row.add_row(r)
            # apps that open on this workspace
            mine = [h for h in homes if h["workspace"] == ws]
            for h in mine:
                hr = combo(esc(h["label"]), [("“gaming”" if w == "gaming" else w) for w in ws_names],
                           ws_names.index(ws),
                           esc(f"Opens here · from {h['source']}" + (" · in the background" if h.get("silent") else "")
                               + (" · changed in Hyprsidius" if h.get("changed") else "")))
                hr.add_prefix(Gtk.Image.new_from_icon_name("application-x-executable-symbolic"))

                def moved(r, _p, h=h):
                    k = home_key(h)
                    pending[k] = {"class": h["class"], "title": h["title"], "silent": h.get("silent", False),
                                  "workspace": ws_names[r.get_selected()], "removed": False}
                    self.toast(f"{h['label']} will open on {ws_names[r.get_selected()]}. Press Save to apply.")
                hr.connect("notify::selected", moved)

                def removed(h=h, hr=hr):
                    pending[home_key(h)] = {"class": h["class"], "title": h["title"], "workspace": h["workspace"],
                                            "silent": h.get("silent", False), "removed": True}
                    hr.set_sensitive(False)
                    hr.set_subtitle("Removed. Press Save to apply; it will open wherever you start it.")
                hr.add_suffix(button("", removed, "flat", "user-trash-symbolic", "Stop opening this app here"))
                row.add_row(hr)
            labels = ["Choose an app…"] + [l for l, _ in choices]
            pick = combo("Add an app to open here", labels, 0, "Open apps are listed first")
            typed = entry("Or type its class name and press Enter")
            typed.set_show_apply_button(True)

            def add_home(label, names, row=row, ws=ws):
                h = {"class": class_regex(*names), "title": "", "workspace": ws, "silent": True, "removed": False}
                pending[home_key(h)] = h
                nr = Adw.ActionRow(title=esc(label), subtitle="Not saved yet · press Save at the top")
                nr.add_prefix(Gtk.Image.new_from_icon_name("list-add-symbolic"))
                row.add_row(nr)
                self.toast(f"{label} will open on workspace {ws} once you press Save")

            def on_pick(r, _p, add_home=add_home):
                i = r.get_selected()
                if i > 0:
                    label, names = choices[i - 1]
                    add_home(label.removesuffix(" (open now)"), names)
                    GLib.idle_add(lambda: (r.set_selected(0), False)[1])
            pick.connect("notify::selected", on_pick)

            def on_typed(r, *_a, add_home=add_home):
                name = r.get_text().strip()
                if name:
                    add_home(name, [name])
                    r.set_text("")
            typed.connect("apply", on_typed)
            typed.connect("entry-activated", on_typed)
            row.add_row(pick)
            row.add_row(typed)
            if mine:
                row.set_subtitle(row.get_subtitle() + esc(" · apps: " + ", ".join(h["label"] for h in mine)))
            own.bind_property("active", gi, "sensitive", GObject.BindingFlags.SYNC_CREATE)
            own.bind_property("active", go, "sensitive", GObject.BindingFlags.SYNC_CREATE)
            back.set_sensitive(mode.get_selected() == 1)
            mode.connect("notify::selected", lambda m, _p, b=back: b.set_sensitive(m.get_selected() == 1))

            def vals(mode=mode, back=back, lay=lay, own=own, gi=gi, go=go, fsz=fsz, fw=fw, fh=fh):
                return {"float": mode.get_selected() == 1, "tile_back": back.get_active(),
                        "float_size": fsz.get_active() and mode.get_selected() == 1,
                        "float_w": int(fw.get_value()), "float_h": int(fh.get_value()),
                        "layout": layout_opts[lay.get_selected()], "custom_gaps": own.get_active(),
                        "gaps_in": int(gi.get_value()), "gaps_out": int(go.get_value())}
            editors[ws] = (vals, base)
            g.add(row)
        add = entry("Add a workspace by number or name")
        add.set_show_apply_button(True)

        def on_add(r):
            name = r.get_text().strip().removeprefix("name:")
            if name:
                c = load_config()
                c["ws_behaviour"].setdefault(name, {"managed": False})
                save_config(c)
                self.cfg = load_config()
                self.rebuild("wsbehave")
        add.connect("apply", on_add)
        g.add(add)
        page.add(g)
        return page

    # ---- default apps page
    def build_defaults(self):
        from defaults_ui import build_page
        return build_page(self)

    # ---- mouse page
    def build_mouse(self, page=None):
        from mouse import OPTIONS, current
        page = page or Adw.PreferencesPage()
        m = self.cfg["mouse"]
        vals = {**current(), **({k: v for k, v in m.items() if k != "managed"} if m.get("managed") else {})}
        g = Adw.PreferencesGroup(
            title="Mouse and focus",
            description=("Your Hyprsidius settings are in use. " if m.get("managed") else
                         "These are Hyprland's current settings. ") + "Applies on Save.")
        rows = {}
        for key, sec, opt, kind, dflt, label, sub, choices in OPTIONS:
            v = vals.get(key, dflt)
            if kind == "bool":
                r = switch(label, v, sub)
            elif kind == "choice":
                r = combo(label, choices, int(v) if int(v) < len(choices) else 0, sub)
            elif kind == "int":
                r = spin(label, v, choices[0], choices[1], 1, subtitle=sub)
            else:
                r = spin(label, v, choices[0], choices[1], 0.05, 2, sub)
            rows[key] = (r, kind)
            g.add(r)

        def save():
            c = load_config()
            out = {"managed": True}
            for key, (r, kind) in rows.items():
                out[key] = (r.get_active() if kind == "bool" else r.get_selected() if kind == "choice"
                            else int(r.get_value()) if kind == "int" else round(r.get_value(), 2))
            c["mouse"] = out
            self.commit(c, "Mouse and focus applied", rebuild=("mouse",))

        def reset():
            c = load_config()
            c["mouse"] = {"managed": False}
            self.commit(c, "Back to your Hyprland config's mouse settings", rebuild=("mouse",))
        hdr = Gtk.Box(spacing=8)
        if m.get("managed"):
            hdr.append(button("Use Hyprland's", reset, tooltip="Stop overriding; your Hyprland config decides"))
        hdr.append(button("Save", save, "suggested-action"))
        g.set_header_suffix(hdr)
        page.add(g)
        return page

    # ---- combined pages
    def build_look(self):
        page = Adw.PreferencesPage()
        self.build_themes(page)
        self.build_appearance(page)
        page.add(self.glass_group())
        return page

    def build_apps_all(self):
        page = Adw.PreferencesPage()
        self.build_apps(page)
        from defaults_ui import build_page
        build_page(self, page)
        return page

    def build_monitors_all(self):
        page = Adw.PreferencesPage()
        self.build_monitors(page)
        page.add(self.hdr_group())
        self.build_profiles(page)
        return page

    def hdr_group(self):
        from wsbehave import _opt
        h = self.cfg.get("hdr", {})
        cur = h.get("auto") if h.get("managed") else _opt("render:cm_auto_hdr")
        try:
            cur = int(cur)
        except (TypeError, ValueError):
            cur = 1
        g = Adw.PreferencesGroup(
            title="HDR",
            description="Hyprland can switch a monitor into HDR when a fullscreen app plays HDR video. On screens "
                        "with weak HDR this looks washed out and blanks the screen for a moment when switching.")
        row = combo("Switch to HDR for fullscreen HDR video", ["Never", "Yes", "Yes, using the monitor's own HDR data"],
                    cur if 0 <= cur <= 2 else 1,
                    ("Your setting from Hyprsidius" if h.get("managed") else "Hyprland's current setting"))

        def save():
            c = load_config()
            c["hdr"] = {"managed": True, "auto": row.get_selected()}
            self.commit(c, "HDR setting applied", rebuild=())
        g.set_header_suffix(button("Save", save, "suggested-action"))
        g.add(row)
        return g

    def glass_group(self):
        g = Adw.PreferencesGroup(title="Hyprsidius window", description="How this app's own window looks.")
        gmodes = ["theme", "on", "off"]
        gcur = self.cfg.get("glass", "theme")
        self.glass_row = combo("Glass background",
                               ["Follow the theme", "On", "Off"], gmodes.index(gcur) if gcur in gmodes else 0,
                               "See-through window so Hyprland's blur shows behind it. "
                               "Follow the theme turns it on when Noir Glass is installed.")

        def on_glass(*_):
            c = load_config()
            c["glass"] = gmodes[self.glass_row.get_selected()]
            save_config(c)
            apply_glass()
        self.glass_row.connect("notify::selected", on_glass)
        self.glass_amt = spin("Glass opacity", self.cfg.get("glass_opacity", 0.55), 0.15, 0.95, 0.05, 2,
                              "Lower shows more of the blur behind the window")

        def on_amt(*_):
            c = load_config()
            c["glass_opacity"] = round(self.glass_amt.get_value(), 2)
            save_config(c)
            apply_glass()
        self.glass_amt.connect("notify::value", on_amt)
        g.add(self.glass_row)
        g.add(self.glass_amt)
        return g

    # ---- keybinds page
    def build_keybinds(self):
        from keybinds_ui import build_page
        return build_page(self)

    # ---- power page
    def build_power(self, page=None):
        from core import idle_defaults, noctalia_state_overrides, clear_noctalia_state_idle
        page = page or Adw.PreferencesPage()
        d = idle_defaults(self.cfg)
        g = Adw.PreferencesGroup(
            title="Lock and screen",
            description="When to lock and when to turn the screens off after you stop using the computer. "
                        "Noctalia does the locking; Hyprsidius writes its idle settings. Applies on Save.")
        lock_on = switch("Lock automatically", d["lock"]["enabled"])
        lock_min = spin("Lock after", d["lock"]["minutes"], 1, 480, 1, subtitle="Minutes")
        off_on = switch("Turn screens off automatically", d["screen_off"]["enabled"])
        off_min = spin("Turn screens off after", d["screen_off"]["minutes"], 1, 480, 1, subtitle="Minutes")
        sus_on = switch("Sleep automatically", d["suspend"]["enabled"], "Locks first, then suspends")
        sus_min = spin("Sleep after", d["suspend"]["minutes"], 5, 720, 5, subtitle="Minutes")
        fade = spin("Fade before acting", d["fade"], 0, 10, 0.5, 1, "Seconds of dimming first; move the mouse to cancel")
        for r in (lock_on, lock_min, off_on, off_min, sus_on, sus_min, fade):
            g.add(r)
        lock_on.bind_property("active", lock_min, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        off_on.bind_property("active", off_min, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        sus_on.bind_property("active", sus_min, "sensitive", GObject.BindingFlags.SYNC_CREATE)

        def save():
            from core import write_idle
            c = load_config()
            c["idle"] = {"managed": True, "fade": round(fade.get_value(), 1),
                         "lock": {"enabled": lock_on.get_active(), "minutes": int(lock_min.get_value())},
                         "screen_off": {"enabled": off_on.get_active(), "minutes": int(off_min.get_value())},
                         "suspend": {"enabled": sus_on.get_active(), "minutes": int(sus_min.get_value())}}
            save_config(c)
            self.cfg = load_config()
            ok = write_idle(self.cfg)
            self.toast("Lock and screen times saved" if ok else "Couldn't write Noctalia's settings")
            GLib.idle_add(lambda: (self.rebuild("power"), False)[1])
        g.set_header_suffix(button("Save", save, "suggested-action"))
        page.add(g)

        if noctalia_state_overrides():
            w = Adw.PreferencesGroup(
                title="Noctalia's Settings window has its own times",
                description="Idle times changed in Noctalia's Settings window win over these. Use the button "
                            "to clear those so the times above apply. A copy of Noctalia's file is kept.")

            def clear():
                ok = clear_noctalia_state_idle()
                self.toast("Cleared. The times above apply now." if ok else "Couldn't change Noctalia's file")
                self.rebuild("power")
            w.add(button_row(button("Use the times above", clear, "suggested-action")))
            page.add(w)
        return page

    # ---- monitors page
    def build_monitors(self, page=None):
        page = page or Adw.PreferencesPage()
        self.mon_editors = []
        mons = hypr_json("monitors all")
        if not mons:
            g = Adw.PreferencesGroup()
            from core import _ipc
            raw = " ".join((_ipc("j/monitors all") or "").split())[:300] or "no reply from Hyprland"
            g.add(Adw.ActionRow(title="No monitors found", subtitle=esc("Hyprland said: " + raw)))
            page.add(g)
            return page
        top = Adw.PreferencesGroup(
            description="Applies on Save. If a screen goes blank, wait 15 seconds and the old "
                        "settings come back by themselves.")
        top.set_header_suffix(button("Save", self.save_monitors, "suggested-action"))
        page.add(top)
        self.mon_refs = {}
        groups = [self.monitor_group(m) for m in mons]
        page.add(self.layout_group(mons))
        for g in groups:
            page.add(g)
        return page

    def _mon_size(self, name):
        ref = self.mon_refs[name]
        mk = ref["mode_keys"][ref["mode"].get_selected()]
        res = re.match(r"(\d+)x(\d+)", mk)
        w, h = (int(res[1]), int(res[2])) if res else ref["cur"]
        if ref["rot"].get_selected() % 2:
            w, h = h, w
        sc = ref["scale"].get_value() or 1
        return w / sc, h / sc

    def _mon_pos(self, name):
        ref = self.mon_refs[name]
        res = re.match(r"\s*(-?\d+)\s*x\s*(-?\d+)", ref["position"].get_text())
        return (int(res[1]), int(res[2])) if res else ref["cur_pos"]

    def layout_group(self, mons):
        from layout import LayoutCanvas, Mon
        active = [m for m in mons if not m.get("disabled")]
        names = [m["name"] for m in active]
        g = Adw.PreferencesGroup(
            title="Layout",
            description="Drag the screens into place. They snap edge to edge, so the cursor can move "
                        "between them. The primary monitor gets the cursor at login, workspace 1 and "
                        "the primary role for games and X11 apps.")
        cms = []
        for m in active:
            w, h = self._mon_size(m["name"])
            x, y = self._mon_pos(m["name"])
            cms.append(Mon(m["name"], x, y, w, h, f"{int(w)} × {int(h)}"))
        prim = self.cfg.get("primary_monitor") or ""
        if prim not in names:
            prim = min(active, key=lambda m: (m.get("x", 0), m.get("y", 0)))["name"] if active else ""
        warn = Adw.ActionRow(title="Gap between screens")
        warn.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))

        def changed():
            for cm in cms:
                ref = self.mon_refs[cm.name]
                ref["position"].set_text(f"{int(cm.x)}x{int(cm.y)}")
                ref["managed"].set_active(True)
            gaps = canvas.gaps()
            warn.set_visible(bool(gaps))
            warn.set_subtitle(esc(", ".join(gaps) + " doesn't touch another screen, so the cursor "
                                  "can't reach it. Drag it next to one."))

        canvas = LayoutCanvas(cms, prim, changed)
        frame = Gtk.Frame(child=canvas, margin_bottom=12)
        frame.add_css_class("view")
        g.add(frame)

        def resized(*_):
            for cm in cms:
                cm.w, cm.h = self._mon_size(cm.name)
                cm.label = f"{int(cm.w)} × {int(cm.h)}"
            canvas.queue_draw()
        for n in names:
            ref = self.mon_refs[n]
            ref["mode"].connect("notify::selected", resized)
            ref["rot"].connect("notify::selected", resized)
            ref["scale"].connect("notify::value", resized)

        prim_row = combo("Primary monitor", names or ["none"], names.index(prim) if prim in names else 0)

        def on_prim(*_):
            canvas.primary = names[prim_row.get_selected()] if names else ""
            canvas.queue_draw()
        prim_row.connect("notify::selected", on_prim)
        ws1 = switch("Workspace 1 opens on the primary monitor", self.cfg.get("primary_ws1", True))
        align = combo("Line up along", ["Top edges", "Centres", "Bottom edges"])
        a = self.cfg.get("app_scale", {})
        sc_on = switch("Set app scaling", a.get("managed", False),
                       "GTK and XWayland apps like Steam. Omarchy sets 2, which makes them huge on a 1x monitor. "
                       "Restart the app to see it.")
        sc_val = combo("App scale", ["1", "2", "3"], max(0, min(2, int(a.get("value", 1)) - 1)))
        g.add(prim_row)
        g.add(ws1)
        g.add(sc_on)
        g.add(sc_val)
        g.add(align)
        g.add(warn)
        g.add(button_row(
            button("Swap order", canvas.swap, tooltip="Reverse the left-to-right order"),
            button("Line up left to right", lambda: canvas.line_up(["top", "center", "bottom"][align.get_selected()]))))
        warn.set_visible(False)
        gaps = canvas.gaps()
        if gaps:
            changed()
        self.layout_values = lambda: {"primary_monitor": canvas.primary, "primary_ws1": ws1.get_active(),
                                      "app_scale": {"managed": sc_on.get_active(), "value": sc_val.get_selected() + 1}}
        self.current_primary = lambda: canvas.primary
        return g

    def workspace_group(self, names):
        from core import DEFAULT_WORKSPACES, noirglass_workspaces, ws_sort_key
        w = self.cfg["workspaces"]
        g = Adw.PreferencesGroup(
            title="Which monitor",
            description="Choose which monitor each workspace lives on. This overrides the theme, and "
                        "existing workspaces move over as soon as you press Save above.")
        managed = switch("Manage workspace placement", w["managed"])
        g.add(managed)
        lock = switch("Only allow these workspaces", w.get("block", True),
                      "Blocks any other workspace (like 11, or 6 to 10 from key presses). Windows that land on one are "
                      "sent to their monitor's own workspace at once. Needs the background service.")
        managed.bind_property("active", lock, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        g.add(lock)
        all_ws = sorted(set(DEFAULT_WORKSPACES) | set(w["map"]), key=ws_sort_key)
        rows = {}
        prim = self.cfg.get("primary_monitor") or (names[0] if names else "")
        start = w["map"] if w["map"] else noirglass_workspaces(prim, names)
        for ws in all_ws:
            cur = start.get(ws, prim)
            r = combo("Workspace " + ("“gaming”" if ws == "gaming" else ws), names or ["none"],
                      names.index(cur) if cur in names else 0)
            managed.bind_property("active", r, "sensitive", GObject.BindingFlags.SYNC_CREATE)
            rows[ws] = r
            g.add(r)

        def noir():
            lay = noirglass_workspaces(load_config().get("primary_monitor") or (names[0] if names else ""), names)
            for ws, r in rows.items():
                if ws in lay and lay[ws] in names:
                    r.set_selected(names.index(lay[ws]))
            managed.set_active(True)
            self.toast("Primary gets 1 and gaming, the other monitor gets 2 to 5. Press Save to apply.")
        b = button("Noir Glass layout", noir, tooltip="1 and gaming on the primary monitor, 2 to 5 on the other")
        g.add(button_row(b))
        self.ws_values = lambda: {"workspaces": {"managed": managed.get_active(), "block": lock.get_active(),
                                                 "map": {ws: names[r.get_selected()] for ws, r in rows.items()}
                                                 if names else {}}}
        return g

    def monitor_group(self, m):
        name = m["name"]
        saved = self.cfg["monitors"].get(name)
        cur_mode = f"{m.get('width')}x{m.get('height')}@{float(m.get('refreshRate', 60)):.2f}"
        modes = [x.removesuffix("Hz") for x in m.get("availableModes", [])]
        if cur_mode not in modes:
            modes.insert(0, cur_mode)
        if saved and saved["managed"]:
            s = saved
        else:
            s = {"managed": False, "disabled": bool(m.get("disabled")), "mode": cur_mode,
                 "full_range": False, "refresh": 60, "position": f"{m.get('x', 0)}x{m.get('y', 0)}",
                 "scale": m.get("scale", 1), "transform": m.get("transform", 0),
                 "vrr": 1 if m.get("vrr") else 0, "bitdepth": 8}
        mode_keys = [k for k, _ in MODE_SPECIAL] + modes
        mode_labels = [l for _, l in MODE_SPECIAL] + modes
        desc = " ".join(x for x in (m.get("make"), m.get("model")) if x) or m.get("description", "")
        g = Adw.PreferencesGroup(title=esc(name), description=esc(desc))
        managed = switch("Manage this monitor", s["managed"],
                         "Off: your Hyprland config decides. On: these settings override it.")
        enabled = switch("Enabled", not s["disabled"])
        mode = combo("Resolution and refresh rate", mode_labels,
                     mode_keys.index(s["mode"]) if s["mode"] in mode_keys else 0)
        is_dell = "SE2416H" in (m.get("model", "") + m.get("description", ""))
        fix = switch("Full-range colour fix", s["full_range"],
                     ("Recommended for this monitor. " if is_dell and name.startswith("HDMI") else "")
                     + "Uses a reduced-blanking timing so the GPU sends full-range colour. "
                       "Fixes washed-out blacks and greys over HDMI.")
        refresh = spin("Refresh rate for the colour fix", s["refresh"], 24, 240, 1, subtitle="Hz")
        position = entry("Position (auto, auto-right, or like 1920x0)", s["position"])
        scale = spin("Scale", s["scale"], 0.5, 4, 0.05, 2)
        rot = combo("Rotation", ROTATIONS, int(s["transform"]))
        vrr = combo("Adaptive sync", VRR, int(s["vrr"]))
        ten = switch("10-bit colour", int(s["bitdepth"]) == 10)
        rows = (enabled, mode, fix, refresh, position, scale, rot, vrr, ten)
        g.add(managed)
        for r in rows:
            g.add(r)
            managed.bind_property("active", r, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        fix.connect("notify::active", lambda *_: refresh.set_sensitive(managed.get_active() and fix.get_active()))
        refresh.set_sensitive(managed.get_active() and fix.get_active())

        def values():
            mk = mode_keys[mode.get_selected()]
            if fix.get_active() and not re.match(r"\d+x\d+", mk):
                mk = cur_mode  # the fix needs an exact resolution
            return {"managed": managed.get_active(), "disabled": not enabled.get_active(), "mode": mk,
                    "full_range": fix.get_active(), "refresh": int(refresh.get_value()),
                    "position": position.get_text().strip() or "auto", "scale": round(scale.get_value(), 2),
                    "transform": rot.get_selected(), "vrr": vrr.get_selected(),
                    "bitdepth": 10 if ten.get_active() else 8}
        self.mon_editors.append((name, values))
        self.mon_refs[name] = {"managed": managed, "mode": mode, "mode_keys": mode_keys, "rot": rot,
                               "scale": scale, "position": position,
                               "cur": (m.get("width", 1920), m.get("height", 1080)),
                               "cur_pos": (m.get("x", 0), m.get("y", 0))}
        return g

    def save_monitors(self):
        cfg = load_config()
        old = copy.deepcopy(cfg["monitors"])
        old_prim = (cfg.get("primary_monitor", ""), cfg.get("primary_ws1", True))
        old_ws = copy.deepcopy(cfg["workspaces"])
        if getattr(self, "layout_values", None):
            cfg.update(self.layout_values())
        for name, values in self.mon_editors:
            v = values()
            if v["managed"] or name in cfg["monitors"]:
                cfg["monitors"][name] = v
        if not LUA_CONF.exists():
            return self.toast("Monitor settings need a Lua Hyprland config")
        self.commit(cfg, "Display settings applied", rebuild=())
        set_x11_primary(cfg.get("primary_monitor"))
        place_workspaces(load_config())
        if old == cfg["monitors"]:
            return
        dlg = Adw.AlertDialog(heading="Keep these display settings?",
                              body="Reverting in 15 seconds.")
        dlg.add_response("revert", "Revert")
        dlg.add_response("keep", "Keep")
        dlg.set_response_appearance("keep", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("keep")
        dlg.set_close_response("revert")
        left = {"n": 15, "done": False}

        def revert():
            c = load_config()
            c["monitors"] = old
            c["primary_monitor"], c["primary_ws1"] = old_prim
            c["workspaces"] = old_ws
            self.commit(c, "Display settings reverted", rebuild=("monitors",))
            set_x11_primary(old_prim[0])

        def tick():
            if left["done"]:
                return False
            left["n"] -= 1
            if left["n"] <= 0:
                left["done"] = True
                dlg.close()
                revert()
                return False
            dlg.set_body(f"Reverting in {left['n']} seconds.")
            return True

        def on_resp(_d, resp):
            if left["done"]:
                return
            left["done"] = True
            if resp == "keep":
                self.rebuild("monitors")
            else:
                revert()
        dlg.connect("response", on_resp)
        GLib.timeout_add_seconds(1, tick)
        dlg.present(self)

    # ---- settings page
    def build_settings(self, page=None):
        page = page or Adw.PreferencesPage()
        g = Adw.PreferencesGroup(title="Service")
        self.svc_row = switch("Background service", False,
                              "Applies layouts when apps float, move workspace or open")
        self.svc_row.connect("notify::active", self.on_service)
        path = str(conf_file()).replace(str(Path.home()), "~")
        self.auto_row = switch("Start with Hyprland", has_autostart(), esc(f"Adds a startup line to {path}"))
        self.auto_row.connect("notify::active", self.on_autostart)
        self.native_row = switch("Hyprland integration", has_rules_include())
        if LUA_CONF.exists():
            self.native_row.set_subtitle("Needed for instant placement, shortcuts, borders and monitor "
                                         "settings. Adds one line to ~/.config/hypr/hyprland.lua")
        else:
            self.native_row.set_subtitle("Needs a Lua config (Hyprland 0.55+)")
            self.native_row.set_sensitive(False)
        self.native_row.connect("notify::active", self.on_native)
        self.tray_row = switch("Tray icon", bool(self.cfg["tray"]))
        self.tray_ok = None
        self.tray_row.connect("notify::active", self.on_tray)
        from core import TRAY_STYLES, tray_style, tray_icon
        styles = [k for k, _ in TRAY_STYLES]
        self.tray_style = combo("Tray icon style", [l for _, l in TRAY_STYLES],
                                styles.index(tray_style(self.cfg.get("tray_style"))))
        icons_dir = Path(__file__).resolve().parent / "icons"

        # every choice in the dropdown shows its icon, on the kind of bar it's meant for
        def fsetup(_f, li):
            box = Gtk.Box(spacing=10)
            chip = Gtk.Box(css_classes=["card"], valign=Gtk.Align.CENTER, halign=Gtk.Align.START, hexpand=False)
            chip.set_size_request(32, 26)
            chip.append(Gtk.Image(pixel_size=18, margin_start=7, margin_end=7, valign=Gtk.Align.CENTER))
            box.append(chip)
            box.append(Gtk.Label(xalign=0, hexpand=True, ellipsize=3))
            li.set_child(box)

        def fbind(_f, li):
            st = styles[li.get_position()]
            box = li.get_child()
            chip, lab = box.get_first_child(), box.get_last_child()
            png = icons_dir / "tray" / f"{tray_icon(st)}-32.png"
            chip.get_first_child().set_from_file(str(png if png.exists() else icons_dir / f"{tray_icon(st)}.svg"))
            chip.set_css_classes(["card", "tray-preview-light" if st.endswith("dark") else "tray-preview-dark"])
            lab.set_label(li.get_item().get_string())
        fac = Gtk.SignalListItemFactory()
        fac.connect("setup", fsetup)
        fac.connect("bind", fbind)
        self.tray_style.set_list_factory(fac)
        preview = Gtk.Image(pixel_size=24, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True)
        prev_box = Gtk.Box(css_classes=["card"], valign=Gtk.Align.CENTER, halign=Gtk.Align.END, hexpand=False)
        prev_box.set_size_request(40, 36)
        prev_box.append(preview)

        def show_preview():
            st = styles[self.tray_style.get_selected()]
            preview.set_from_file(str(icons_dir / f"{tray_icon(st)}.svg"))
            dark = st.endswith("dark")
            prev_box.set_css_classes(["card"] + (["tray-preview-light"] if dark else ["tray-preview-dark"]))
        show_preview()
        self.tray_style.add_suffix(prev_box)

        def on_style(*_):
            c = load_config()
            c["tray_style"] = styles[self.tray_style.get_selected()]
            save_config(c)  # the tray picks this up within a couple of seconds
            show_preview()
        self.tray_style.connect("notify::selected", on_style)
        self.tray_row.bind_property("active", self.tray_style, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        self.float_row = switch("Open Hyprsidius as a floating window", self.cfg.get("float_self", True),
                                "Centred and floating above your other windows, like Noctalia's settings")

        def on_float(*_):
            if self._sync:
                return
            c = load_config()
            c["float_self"] = self.float_row.get_active()
            save_config(c)
            if LUA_CONF.exists() and has_rules_include():
                sync_rules(c)
            self.toast("Applies the next time Hyprsidius opens")
        self.float_row.connect("notify::active", on_float)
        for r in (self.svc_row, self.auto_row, self.native_row, self.float_row, self.tray_row, self.tray_style):
            g.add(r)
        page.add(g)
        page.add(self.tray_commands_group())

        b = self.cfg["binds"]
        g = Adw.PreferencesGroup(
            title="Shortcuts",
            description="Click the keyboard button and press a combination, or type one like "
                        "SUPER + ALT + S. Leave a field empty to turn that shortcut off.")
        s1 = self.shortcut_row("Save focused window layout", b["save_active"])
        s2 = self.shortcut_row("Restore focused window layout", b["apply_active"])
        s3 = self.shortcut_row("Save current workspace as a scene", b["scene_save"])
        for r in (s1, s2, s3):
            g.add(r)

        def save():
            cfg = load_config()
            cfg["binds"] = {"save_active": s1.get_text().strip(), "apply_active": s2.get_text().strip(),
                            "scene_save": s3.get_text().strip()}
            self.commit(cfg, "Shortcuts saved", rebuild=())
        g.set_header_suffix(button("Save", save, "suggested-action"))
        page.add(g)

        bg = Adw.PreferencesGroup(
            title="Back up and restore",
            description="Export everything Hyprsidius manages (window rules, scenes, monitors, workspaces, "
                        "keybinds, looks, power, mouse) plus your default apps to one file, then import it on "
                        "another setup. Importing keeps a backup of what it replaces.")
        bg.add(button_row(button("Import…", self.do_import), button("Export…", self.do_export, "suggested-action")))
        page.add(bg)

        g = Adw.PreferencesGroup(title="About")
        about = Adw.ActionRow(title="Hyprsidius", subtitle=f"Version {VERSION} · github.com/asidius/hyprsidius")
        about.add_suffix(button("Check for updates", lambda: self.check_updates()))
        g.add(about)
        g.add(Adw.ActionRow(title="Settings file",
                            subtitle=esc(str(CONFIG_FILE).replace(str(Path.home()), "~"))))
        n = len(list(BACKUP_DIR.glob("sizes-*.json"))) if BACKUP_DIR.exists() else 0
        g.add(Adw.ActionRow(title="Settings backups",
                            subtitle=esc(f"{n} kept in {str(BACKUP_DIR).replace(str(Path.home()), '~')}, "
                                         "made before every upgrade")))
        page.add(g)
        self.sync_switches()
        return page

    def tray_commands_group(self):
        g = Adw.PreferencesGroup(
            title="Tray menu commands",
            description="Your own commands at the top of the tray icon's right-click menu. Commands that use "
                        "sudo or print output should run in a terminal.")
        g.set_header_suffix(button("Add", lambda: self.edit_tray_command(None), "suggested-action"))
        cmds = self.cfg.get("tray_commands", [])
        if not cmds:
            g.add(Adw.ActionRow(title="No commands yet"))
        for i, c in enumerate(cmds):
            row = Adw.ActionRow(title=GLib.markup_escape_text(c.get("name") or c["command"]),
                                subtitle=GLib.markup_escape_text(c["command"] + ("  · in a terminal" if c.get("terminal", True) else "")))
            row.add_suffix(button(None, lambda i=i: self.edit_tray_command(i), "flat", "document-edit-symbolic", "Edit"))
            row.add_suffix(button(None, lambda i=i: self.remove_tray_command(i), "flat", "user-trash-symbolic", "Remove"))
            g.add(row)
        return g

    def remove_tray_command(self, i):
        c = load_config()
        del c["tray_commands"][i]
        save_config(c)
        self.cfg = c
        self.rebuild("settings")
        self.toast("Removed from the tray menu")

    def edit_tray_command(self, i):
        cur = self.cfg["tray_commands"][i] if i is not None else {"name": "", "command": "", "terminal": True}
        dlg = Adw.Dialog(title="Tray menu command", content_width=480)
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        tv.add_top_bar(hb)
        grp = Adw.PreferencesGroup(margin_top=12, margin_bottom=18, margin_start=18, margin_end=18)
        name = entry("Menu label", cur.get("name"))
        cmd = entry("Command", cur.get("command"))
        term = switch("Run in a terminal", cur.get("terminal", True), "Needed for sudo password prompts")
        for r in (name, cmd, term):
            grp.add(r)
        tv.set_content(grp)
        dlg.set_child(tv)

        def save():
            if not cmd.get_text().strip():
                return self.toast("Enter a command")
            c = load_config()
            item = {"name": name.get_text().strip(), "command": cmd.get_text().strip(), "terminal": term.get_active()}
            if i is None:
                c["tray_commands"].append(item)
            else:
                c["tray_commands"][i] = item
            save_config(c)  # the tray picks this up within a couple of seconds
            self.cfg = c
            dlg.close()
            self.rebuild("settings")
            self.toast("Saved to the tray menu")
        hb.pack_start(button("Cancel", dlg.close))
        hb.pack_end(button("Save", save, "suggested-action"))
        dlg.present(self)

    def do_export(self):
        import datetime
        dlg = Gtk.FileDialog(title="Export Hyprsidius settings",
                             initial_name=f"hyprsidius-settings-{datetime.date.today()}.json")

        def done(d, res):
            try:
                f = d.save_finish(res)
            except GLib.Error:
                return
            from core import export_bundle
            try:
                export_bundle(f.get_path())
                self.toast(f"Exported to {f.get_basename()}")
            except OSError as e:
                self.toast(f"Couldn't export: {e.strerror}")
        dlg.save(self, None, done)

    def do_import(self):
        dlg = Gtk.FileDialog(title="Import Hyprsidius settings")
        filt = Gtk.FileFilter(name="Hyprsidius settings")
        filt.add_pattern("*.json")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(filt)
        dlg.set_filters(store)

        def done(d, res):
            try:
                f = d.open_finish(res)
            except GLib.Error:
                return
            from core import import_bundle
            try:
                s = import_bundle(f.get_path())
            except (OSError, ValueError) as e:
                return self.toast(f"Couldn't import: {getattr(e, 'strerror', None) or e}")
            self.commit(load_config(), None, rebuild=())
            self.refresh_all()
            msg = (f"Imported {s['rules']} window rules, {s['scenes']} scenes, {s['keybinds']} keybinds and "
                   f"{s['defaults']} default apps")
            if s["skipped_apps"]:
                msg += f" · not installed here: {', '.join(x.removesuffix('.desktop') for x in s['skipped_apps'][:4])}"
            self.toast(msg)
        dlg.open(self, None, done)

    def sync_switches(self):
        if not hasattr(self, "svc_row"):
            return
        self._sync = True
        running = bool(pid_alive())
        self.svc_row.set_active(running)
        self.svc_row.set_subtitle("Running" if running else "Stopped")
        self.tray_row.set_active(bool(tray_alive()) or bool(load_config()["tray"]))
        self._sync = False

    def _revert(self, row):
        self._sync = True
        row.set_active(not row.get_active())
        self._sync = False

    def on_service(self, row, _):
        if self._sync:
            return
        start_daemon() if row.get_active() else stop_daemon()
        GLib.timeout_add(700, lambda: (self.sync_switches(), False)[1])

    def on_autostart(self, row, _):
        if self._sync:
            return
        try:
            set_autostart(row.get_active())
            self.toast("Starts with Hyprland" if row.get_active() else "Won't start with Hyprland")
        except OSError as e:
            self.toast(f"Could not edit {conf_file().name}: {e.strerror}")
            self._revert(row)

    def on_native(self, row, _):
        if self._sync:
            return
        try:
            set_rules_include(row.get_active())
            c = load_config()
            c["integration_off"] = not row.get_active()
            save_config(c)
            self.toast("Hyprland integration on" if row.get_active() else "Hyprland integration off")
        except OSError as e:
            self.toast(f"Could not edit hyprland.lua: {e.strerror}")
            self._revert(row)

    def on_tray(self, row, _):
        if self._sync:
            return
        on = row.get_active()
        if on:
            if self.tray_ok is None:
                self.tray_ok = tray_available()
            if not self.tray_ok:
                self.tray_ok = None
                self.toast("Your bar isn't showing a tray. Add Noctalia's Tray widget to the bar, then try again.")
                return self._revert(row)
        c = load_config()
        c["tray"] = on
        save_config(c)
        start_tray() if on else stop_tray()


_GLASS = {"provider": None}


def glass_wanted(cfg=None):
    mode = (cfg or load_config()).get("glass", "theme")
    if mode == "on":
        return True
    if mode == "off":
        return False
    return installed_theme() is not None  # follow the theme: glass when Noir Glass is installed


def glass_css(a):
    """Glass colours at a chosen strength: lower = more see-through, so more of the blur shows."""
    a = max(0.15, min(0.95, float(a)))
    c = lambda x: f"rgba(10, 10, 11, {x:.2f})"
    return (":root {\n"
            f"  --window-bg-color: {c(a)};\n  --view-bg-color: {c(a * 0.7)};\n"
            f"  --headerbar-bg-color: {c(a * 0.45)};\n  --headerbar-backdrop-color: {c(a * 0.45)};\n"
            f"  --sidebar-bg-color: {c(a * 0.45)};\n  --sidebar-backdrop-color: {c(a * 0.45)};\n"
            f"  --secondary-sidebar-bg-color: {c(a * 0.45)};\n  --card-bg-color: rgba(255, 255, 255, 0.05);\n"
            f"  --dialog-bg-color: rgba(12, 12, 13, {min(0.95, a + 0.25):.2f});\n"
            f"  --popover-bg-color: rgba(14, 14, 15, {min(0.95, a + 0.3):.2f});\n}}\n"
            f"@define-color window_bg_color {c(a)};\n@define-color view_bg_color {c(a * 0.7)};\n"
            f"@define-color headerbar_bg_color {c(a * 0.45)};\n@define-color sidebar_bg_color {c(a * 0.45)};\n"
            "stacksidebar, stacksidebar list, list.navigation-sidebar { background: transparent; }\n"
            # GTK 4.24+ tells the compositor exactly where to blur (ext-background-effect). Without a
            # backdrop blur in the CSS it reports "nowhere", and Hyprland then skips blur for the window.
            "window.background, window.dialog, popover > contents { backdrop-filter: blur(20px); }\n")


def omarchy_css():
    """Rounded corners inside the app on Omarchy (cards, lists, buttons). The window itself is left to Hyprland."""
    return ".card, list.boxed-list, .boxed-list { border-radius: 12px; }\n"


def apply_omarchy_style():
    from core import is_omarchy
    if not is_omarchy():
        return
    prov = Gtk.CssProvider()
    prov.load_from_string(omarchy_css())
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                              Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)


def apply_glass():
    """Turn the see-through (blurred by Hyprland) look on or off, live."""
    disp = Gdk.Display.get_default()
    if _GLASS["provider"]:
        Gtk.StyleContext.remove_provider_for_display(disp, _GLASS["provider"])
        _GLASS["provider"] = None
    if glass_wanted():
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        prov = Gtk.CssProvider()
        prov.load_from_string(glass_css(load_config().get("glass_opacity", 0.55)))
        Gtk.StyleContext.add_provider_for_display(disp, prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        _GLASS["provider"] = prov
    else:
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.DEFAULT)


def fix_dark_accent():
    """Some themes (Omarchy's Matte Black, for one) make the accent nearly black, which leaves highlights,
    switches and buttons invisible on a dark window. Then a soft light accent is used instead."""
    import warnings
    lbl = Gtk.Label()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # StyleContext is deprecated, but it's the only way to read a theme colour
        ok, col = lbl.get_style_context().lookup_color("accent_bg_color")
        okw, win = lbl.get_style_context().lookup_color("window_bg_color")
    if not ok:
        return
    lum = lambda c: 0.2126 * c.red + 0.7152 * c.green + 0.0722 * c.blue
    if abs(lum(col) - (lum(win) if okw else 0.12)) > 0.18:
        return  # stands out from the window: fine
    light = lum(win) < 0.5 if okw else True
    acc, fg = ("#e6e6e6", "#111111") if light else ("#2b2b2b", "#ffffff")
    prov = Gtk.CssProvider()
    prov.load_from_string(f"@define-color accent_bg_color {acc}; @define-color accent_color {acc}; "
                          f"@define-color accent_fg_color {fg};")
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                              Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 3)


def spawn_cmd(cmd):
    import subprocess
    subprocess.Popen(["bash", "-c", cmd], start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_gui():
    app = Adw.Application(application_id=APP_ID)

    def setup(_a):
        icons = Path(__file__).resolve().parent / "icons"
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(str(icons))
        Gtk.Window.set_default_icon_name("dev.ptdev.Hyprsidius")
        base = Gtk.CssProvider()
        base.load_from_string(BASE_CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), base,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        apply_glass()
        apply_omarchy_style()
        look = Gtk.CssProvider()
        look.load_from_string(THEME_CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), look,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2)
        fix_dark_accent()
    app.connect("startup", setup)
    app.connect("activate", lambda a: (a.props.active_window or Window(a)).present())
    return app.run(None)
