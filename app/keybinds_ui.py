"""Keybinds page and edit dialog."""

import copy
import os
import re

from gi.repository import Adw, GLib, Gtk

from core import load_config
from keybinds import ACTIONS, conflicts, current_binds, guess_action, lua_action, new_entry, norm, pretty, same

esc = GLib.markup_escape_text

KINDS_EXISTING = [("original", "Keep what it does, use new keys"), ("action", "A Hyprland action"),
                  ("command", "Run a command instead"), ("off", "Turn this keybind off")]
KINDS_NEW = [("command", "Run a command"), ("action", "A Hyprland action")]


def _btn(label, cb, style=None, icon=None, tooltip=None):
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


class BindDialog(Adw.Dialog):
    """Change one keybind. Shows a warning when the keys are already used, with ways to fix it."""

    def __init__(self, win, entry, bind=None):
        super().__init__(title="Keybind", content_width=560, content_height=560)
        self.win, self.bind = win, bind
        self.e = copy.deepcopy(entry)
        self.extra_off = []  # other binds to turn off when saving
        self.binds = current_binds()
        cfg = load_config()
        self.entries = cfg["keybinds"]

        view = Adw.ToolbarView()
        hb = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        hb.pack_start(_btn("Cancel", self.close))
        hb.pack_end(_btn("Save", self.save, "suggested-action"))
        view.add_top_bar(hb)
        page = Adw.PreferencesPage()
        view.set_content(page)
        self.set_child(view)

        g = Adw.PreferencesGroup()
        if self.e["replaces"]:
            what = (bind or {}).get("desc") or self.e["label"] or "Hyprland keybind"
            g.set_title(esc(what))
            g.set_description(esc(f"Currently {pretty(norm(self.e['replaces']))}"))
        else:
            g.set_title("New keybind")
        self.keys = Adw.EntryRow(title="Keys, for example SUPER + SHIFT + T")
        self.keys.set_text(self.e["keys"] or self.e["replaces"])
        self.keys.add_suffix(_btn("", lambda: win.record_into(self.keys), "flat", "input-keyboard-symbolic",
                                  "Record: click, then press the keys"))
        self.keys.connect("changed", lambda *_: self.check())
        g.add(self.keys)

        guess = None
        if self.e["replaces"] and lua_action(self.e["dispatcher"], self.e["arg"]) is None:
            guess = guess_action((bind or {}).get("desc") or self.e["label"])
            if guess:  # Hyprland only says "hl.dispatcher(x)" for Lua binds; the description tells what it does
                self.e["dispatcher"], self.e["arg"] = guess
        movable = bool(self.e["replaces"]) and lua_action(self.e["dispatcher"], self.e["arg"]) is not None
        if self.e["replaces"] and not movable and not guess and not self.e["command"]:
            from keybinds import source_command
            run = re.match(r"Run: (.+)", str((bind or {}).get("desc") or self.e["label"] or ""))
            cmd = source_command(self.e["replaces"], (bind or {}).get("desc")) or (run[1].strip() if run else "")
            if cmd:  # the Lua source says which command it runs (a screenshot tool, say): reuse it
                self.e["command"], self.e["kind"] = cmd, "command"
        self.kinds = [k for k in (KINDS_EXISTING if self.e["replaces"] else KINDS_NEW)
                      if k[0] != "original" or movable]
        self.kind = Adw.ComboRow(title="What it does", model=Gtk.StringList.new([l for _, l in self.kinds]))
        keys_kind = [k for k, _ in self.kinds]
        self.kind.set_selected(keys_kind.index(self.e["kind"]) if self.e["kind"] in keys_kind
                               else keys_kind.index("command") if "command" in keys_kind else 0)
        self.kind.connect("notify::selected", lambda *_: self.check())
        g.add(self.kind)
        if self.e["replaces"] and not movable:
            note = Adw.ActionRow(title="Hyprsidius can't read this action",
                                 subtitle="Pick A Hyprland action and set it again, run a command, or turn it off.",
                                 subtitle_lines=0)
            g.add(note)
        self.act = Adw.ComboRow(title="Action", model=Gtk.StringList.new([a[0] for a in ACTIONS]))
        self.act_arg = Adw.EntryRow(title="Workspace number, or direction")
        d0, a0 = self.e["dispatcher"], self.e["arg"]
        for i, (_l, d, hint) in enumerate(ACTIONS):
            if d == d0 and (hint is None or d != "fullscreen" or str(a0) == hint):
                self.act.set_selected(i)
                break
        self.act_arg.set_text(str(a0) if a0 and d0 in {x[1] for x in ACTIONS} else "")
        g.add(self.act)
        g.add(self.act_arg)
        self.cmd = Adw.EntryRow(title="Command to run, for example kitty")
        self.cmd.set_text(self.e["command"])
        g.add(self.cmd)
        from gi.repository import Gio
        self.apps = sorted((a for a in Gio.AppInfo.get_all() if a.should_show() and a.get_commandline()),
                           key=lambda a: (a.get_display_name() or "").lower())
        self.app_pick = Adw.ComboRow(title="Or pick an app to open",
                                     subtitle="Fills in the exact command its launcher uses",
                                     model=Gtk.StringList.new(["Choose…"] + [a.get_display_name() for a in self.apps]))

        def picked(r, _p):
            i = r.get_selected()
            if i > 0:
                from core import desktop_command
                self.cmd.set_text(desktop_command(self.apps[i - 1]))
        self.app_pick.connect("notify::selected", picked)
        g.add(self.app_pick)
        page.add(g)

        self.warn = Adw.PreferencesGroup(title="These keys are already used")
        self.warn_rows = []
        page.add(self.warn)
        self.act.connect("notify::selected", lambda *_: self.check())
        self.check()

    def current_kind(self):
        return self.kinds[self.kind.get_selected()][0]

    def check(self):
        kind = self.current_kind()
        self.cmd.set_visible(kind == "command")
        self.app_pick.set_visible(kind == "command")
        self.act.set_visible(kind == "action")
        spec = ACTIONS[self.act.get_selected()]
        self.act_arg.set_visible(kind == "action" and spec[2] is not None and spec[1] != "fullscreen")
        if self.act_arg.get_visible():
            self.act_arg.set_title(spec[2])
        self.keys.set_sensitive(kind != "off")
        for r in self.warn_rows:
            self.warn.remove(r)
        self.warn_rows = []
        combo = self.keys.get_text().strip()
        found = []
        if kind != "off" and combo:
            found = [f for f in conflicts(combo, self.binds, self.entries, ignore_combo=self.e["replaces"],
                                          ignore_id=self.e["id"])
                     if not any(same(f["combo"], o) for o in self.extra_off)]
        self.warn.set_visible(bool(found))
        if found:
            self.warn.set_description("Saving makes yours win and the other stops working, unless you move it.")
        for f in found:
            row = Adw.ActionRow(title=esc(pretty(norm(f["combo"]))), subtitle=esc(f["desc"]))
            row.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))
            row.add_suffix(_btn("Turn it off", lambda f=f: self.turn_off(f)))
            row.add_suffix(_btn("Change that one", lambda f=f: self.edit_other(f)))
            self.warn.add(row)
            self.warn_rows.append(row)

    def turn_off(self, f):
        self.extra_off.append(f["combo"])
        self.check()

    def edit_other(self, f):
        """Save nothing here; open the other keybind so it can get new keys first."""
        self.close()
        if f.get("entry"):
            BindDialog(self.win, f["entry"]).present(self.win)
        else:
            b = f["bind"]
            BindDialog(self.win, new_entry(replaces=b["combo"], keys=b["combo"], kind="original",
                                           dispatcher=b["dispatcher"], arg=b["arg"], label=b["desc"]),
                       b).present(self.win)

    def save(self):
        kind = self.current_kind()
        combo = norm(self.keys.get_text().strip())
        if kind != "off" and not combo:
            return self.win.toast("Enter the keys first")
        if kind == "command" and not self.cmd.get_text().strip():
            return self.win.toast("Enter a command to run")
        if kind == "action":
            _l, d, hint = ACTIONS[self.act.get_selected()]
            a = hint if d == "fullscreen" else (self.act_arg.get_text().strip() if hint else "")
            if hint and not a:
                return self.win.toast("Fill in the " + ("workspace" if "orkspace" in hint else "direction"))
            self.e.update(dispatcher=d, arg=a)
            kind = "original"
        self.e.update(kind=kind, keys=combo if kind != "off" else "", command=self.cmd.get_text().strip())
        if not self.e["label"]:
            self.e["label"] = self.e["command"] if kind == "command" else ""
        cfg = load_config()
        entries = [x for x in cfg["keybinds"] if x["id"] != self.e["id"]]
        # an unchanged original with its own action needs no entry
        if not (kind == "original" and self.e["replaces"] and same(self.e["replaces"], combo)):
            entries.append(self.e)
        for c in self.extra_off:
            mine = next((x for x in entries if x is not self.e and x["kind"] != "off" and x["keys"]
                         and same(x["keys"], c)), None)
            if mine:
                entries.remove(mine)
            else:
                b = next((b for b in self.binds if same(b["combo"], c)), {})
                entries.append(new_entry(replaces=norm(c), kind="off", label=b.get("desc", "")))
        cfg["keybinds"] = entries
        self.win.commit(cfg, "Keybinds applied", rebuild=("keybinds",))
        e = dict(self.e)
        GLib.timeout_add(1500, lambda: (verify(self.win, e), False)[1])
        self.close()


def verify(win, e):
    """After Hyprland reloads, check its keybind list matches what was set; say what's wrong if not."""
    from core import config_errors
    binds = [b for b in current_binds() if not b["submap"]]
    errs = config_errors()
    tail = (" · Hyprland reports: " + errs[0]) if errs else ""
    if e["kind"] == "off":
        left = [b for b in binds if same(b["combo"], e["replaces"])]
        msg = None if not left else f"{pretty(e['replaces'])} still runs {left[0]['desc']}"
    else:
        mine = [b for b in binds if same(b["combo"], e["keys"])]
        msg = None if mine else f"Hyprland doesn't list {e['keys']} yet"
        if mine and e["kind"] == "command" and e["command"]:
            want = os.path.basename(e["command"].split()[0])
            others = [b["desc"] for b in mine if want not in str(b["arg"])]
            if len(others) == len(mine):
                msg = f"{e['keys']} still runs {others[0]}"
            elif others:
                msg = f"{e['keys']} runs yours but also still {others[0]}"
    if msg:
        win.toast(msg + tail)
        win.rebuild("keybinds")
    else:
        win.toast(f"Checked: Hyprland now uses {e['keys'] or e['replaces']} as you set it")


def build_page(win):
    page = Adw.PreferencesPage()
    cfg = win.cfg
    entries = cfg["keybinds"]
    binds = current_binds()
    from core import config_errors
    errs = config_errors()
    if errs:
        eg = Adw.PreferencesGroup(title="Hyprland reports config problems",
                                  description="These can stop keybinds and other settings from applying.")
        for line in errs[:8]:
            r = Adw.ActionRow(title=esc(line))
            r.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))
            eg.add(r)
        page.add(eg)

    g = Adw.PreferencesGroup(
        title="Your changes",
        description="Yours always win: Hyprsidius loads last and frees each key before binding it.")
    g.set_header_suffix(_btn("Add keybind", lambda: BindDialog(win, new_entry()).present(win), "suggested-action"))
    if not entries:
        g.add(Adw.ActionRow(title="No changes yet", subtitle="Pick any keybind below to change it, or add a new one."))
    for e in entries:
        if e["kind"] == "off":
            title, sub = f"{e['replaces']}  (off)", e["label"] or "Turned off"
        elif e["replaces"] and not same(e["replaces"], e["keys"]):
            title, sub = e["keys"], f"{e['label'] or e['command']} · moved from {e['replaces']}"
        else:
            title, sub = e["keys"], e["label"] or e["command"]
        row = Adw.ActionRow(title=esc(title), subtitle=esc(sub))
        row.add_suffix(_btn("", lambda e=e: BindDialog(win, e).present(win), "flat", "document-edit-symbolic", "Edit"))

        def undo(e=e):
            c = load_config()
            c["keybinds"] = [x for x in c["keybinds"] if x["id"] != e["id"]]
            win.commit(c, "Change removed. The original keybind is back.", rebuild=("keybinds",))
        row.add_suffix(_btn("", undo, "flat", "edit-undo-symbolic", "Undo this change"))
        g.add(row)
    page.add(g)

    allg = Adw.PreferencesGroup(title="All keybinds",
                                description="Everything Hyprland has bound right now, from your config, the "
                                            "theme and CachyOS. Click one to change it.")
    search = Gtk.SearchEntry(placeholder_text="Search keys or actions", hexpand=True)
    sg = Adw.PreferencesGroup()
    sg.add(search)
    rows = []
    if not binds:
        allg.add(Adw.ActionRow(title="Couldn't read Hyprland's keybinds"))
    for b in sorted(binds, key=lambda b: (b["submap"], norm(b["combo"]))):
        title = pretty(norm(b["combo"])) + (f"  ({b['submap']} submap)" if b["submap"] else "")
        row = Adw.ActionRow(title=esc(title), subtitle=esc(b["desc"]), activatable=True)
        row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        mine = next((e for e in entries if e["kind"] != "off" and e["keys"] and same(e["keys"], b["combo"])), None)
        if mine:
            row.add_prefix(Gtk.Image.new_from_icon_name("starred-symbolic"))

        def open_bind(_r, b=b, mine=mine):
            if mine:
                BindDialog(win, mine).present(win)
            else:
                BindDialog(win, new_entry(replaces=b["combo"], keys=b["combo"], kind="original",
                                          dispatcher=b["dispatcher"], arg=b["arg"], label=b["desc"]),
                           b).present(win)
        row.connect("activated", open_bind)
        rows.append((row, (title + " " + b["desc"]).lower()))
        allg.add(row)

    def filt(*_):
        q = search.get_text().lower().strip()
        for row, text in rows:
            row.set_visible(not q or all(w in text for w in q.split()))
    search.connect("search-changed", filt)
    page.add(sg)
    page.add(allg)
    return page
