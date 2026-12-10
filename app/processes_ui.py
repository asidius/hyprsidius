"""Programs page (Hyprland setups): what's running, with Close and Force quit. Only loads while the page is
open, and lets go of the list when you leave it."""

import os

from gi.repository import Adw, GLib, Gtk, Pango

from procinfo import app_info, background, human, kill, mem_total, open_apps  # noqa: F401

esc = GLib.markup_escape_text

CSS = """
.proc-hero { padding: 18px 20px; border-radius: 16px;
  background-image: linear-gradient(135deg, alpha(@accent_bg_color, 0.22), alpha(@accent_bg_color, 0.04)); }
.proc-hero .big { font-size: 26pt; font-weight: 800; font-feature-settings: "tnum"; }
.proc-hero .unit { font-size: 12pt; font-weight: 600; opacity: 0.7; }
.proc-hero levelbar trough { min-height: 8px; border-radius: 4px; }
.proc-hero levelbar block { border-radius: 4px; }
.proc-toolbar entry { border-radius: 999px; min-height: 36px; padding: 0 12px; }
.proc-chip { border-radius: 999px; padding: 4px 14px; min-height: 28px; }
.proc-list { border-radius: 14px; }
.proc-list > row { padding: 10px 12px; }
.proc-list > row:hover { background-color: alpha(currentColor, 0.04); }
.proc-name { font-weight: 700; }
.proc-mem { font-weight: 700; font-feature-settings: "tnum"; }
.proc-mem-bar trough { min-height: 4px; border-radius: 2px; }
.proc-mem-bar block { border-radius: 2px; }
.proc-pill { font-size: 8.5pt; font-weight: 700; padding: 1px 8px; border-radius: 999px;
  background-color: alpha(@accent_bg_color, 0.18); color: @accent_color; }
.proc-pill.dim { background-color: alpha(currentColor, 0.08); color: alpha(currentColor, 0.65); }
.proc-icon { -gtk-icon-size: 32px; }
.proc-section { font-weight: 800; font-size: 11pt; margin: 18px 4px 8px 4px; }
"""
_css_done = [False]


def _css():
    if _css_done[0]:
        return
    from gi.repository import Gdk
    p = Gtk.CssProvider()
    p.load_from_string(CSS)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    _css_done[0] = True


def build(win, active):
    """active: the page is on screen. Off screen it's an empty placeholder, so nothing is read or kept.
    While on screen it updates itself every 3 s in place (the filter and scroll position stay)."""
    if not active:
        return Adw.PreferencesPage()
    _css()
    state = {"bg": bool(getattr(win, "_proc_bg", False)), "q": "", "sig": None}
    scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
    clamp = Adw.Clamp(maximum_size=600, margin_top=6, margin_bottom=24, margin_start=22, margin_end=22)
    scroll.set_child(clamp)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    clamp.set_child(box)

    # ---- hero: how much memory is in use
    hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=["proc-hero"])
    top = Gtk.Box(spacing=16)
    left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
    left.append(Gtk.Label(label="MEMORY IN USE", xalign=0, css_classes=["nav-group"]))
    left.append(Gtk.Label(label="✕ asks a program to quit. The red button stops it at once (unsaved work is lost).",
                          xalign=0, wrap=True, css_classes=["dim-label", "caption"], margin_top=4))
    top.append(left)
    num = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
    used_lbl = Gtk.Label(css_classes=["big"])
    unit_lbl = Gtk.Label(css_classes=["unit"], valign=Gtk.Align.BASELINE)
    num.append(used_lbl)
    num.append(unit_lbl)
    top.append(num)
    hero.append(top)
    mem_bar = Gtk.LevelBar(min_value=0, max_value=1)
    mem_bar.remove_offset_value("low")
    mem_bar.remove_offset_value("high")
    mem_bar.remove_offset_value("full")
    hero.append(mem_bar)
    mem_note = Gtk.Label(xalign=0, css_classes=["caption", "dim-label"])
    hero.append(mem_note)
    box.append(hero)

    # ---- toolbar: filter, background toggle, refresh
    bar = Gtk.Box(spacing=8, css_classes=["proc-toolbar"], margin_top=4)
    search = Gtk.SearchEntry(placeholder_text="Filter by name or window title", hexpand=True)
    bgbtn = Gtk.ToggleButton(active=state["bg"], css_classes=["proc-chip"],
                             tooltip_text="Also list your processes without a window, biggest first")
    bgbtn.set_child(Adw.ButtonContent(icon_name="view-list-bullet-symbolic", label="Background"))
    refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Refresh now",
                         css_classes=["circular", "flat"], valign=Gtk.Align.CENTER)
    for w in (search, bgbtn, refresh):
        bar.append(w)
    box.append(bar)

    apps_head = Gtk.Label(xalign=0, css_classes=["proc-section"])
    apps_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list", "proc-list"])
    bg_head = Gtk.Label(xalign=0, css_classes=["proc-section"])
    bg_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list", "proc-list"])
    for w in (apps_head, apps_list, bg_head, bg_list):
        box.append(w)

    def matches(row):
        q = state["q"]
        return not q or q in row.get_name()
    apps_list.set_placeholder(Gtk.Label(label="Nothing open", margin_top=18, margin_bottom=18,
                                        css_classes=["dim-label"]))
    apps_list.set_filter_func(matches)
    bg_list.set_filter_func(matches)
    empty = Adw.StatusPage(icon_name="system-search-symbolic", title="No match", visible=False)
    box.append(empty)

    def confirm_kill(pid, name, force):
        if not force:
            ok, msg = kill(pid, False)
            win.toast(msg)
            GLib.timeout_add(800, lambda: (update(True), False)[1])
            return
        d = Adw.AlertDialog(heading=f"Force quit {name}?", body="It stops at once. Anything unsaved in it is lost.")
        d.add_response("cancel", "Cancel")
        d.add_response("kill", "Force quit")
        d.set_response_appearance("kill", Adw.ResponseAppearance.DESTRUCTIVE)

        def done(dlg, res):
            if dlg.choose_finish(res) == "kill":
                ok, msg = kill(pid, True)
                win.toast(msg)
                GLib.timeout_add(500, lambda: (update(True), False)[1])
        d.choose(win, None, done)

    def make_row(a, total, is_app):
        r = Gtk.ListBoxRow(activatable=False)
        h = Gtk.Box(spacing=14)
        if is_app:
            icon = app_info(a["cls"])[1]
            if icon and icon.startswith("/"):
                img = Gtk.Image.new_from_file(icon)
            else:
                img = Gtk.Image.new_from_icon_name(icon or "application-x-executable-symbolic")
        else:
            img = Gtk.Image.new_from_icon_name("system-run-symbolic")
        img.add_css_class("proc-icon")
        img.set_pixel_size(32)
        img.set_valign(Gtk.Align.CENTER)
        h.append(img)
        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True, valign=Gtk.Align.CENTER)
        mid.append(Gtk.Label(label=a["name"], xalign=0, css_classes=["proc-name"],
                             ellipsize=Pango.EllipsizeMode.END))
        sub = (a["titles"][0] + (f"  +{len(a['titles']) - 1}" if len(a["titles"]) > 1 else "")) if is_app \
            else a["cmd"]
        if sub:
            mid.append(Gtk.Label(label=sub, xalign=0, css_classes=["caption", "dim-label"],
                                 ellipsize=Pango.EllipsizeMode.END, tooltip_text=sub[:400]))
        pills = Gtk.Box(spacing=6, margin_top=2)
        if is_app and a["workspace"]:
            pills.append(Gtk.Label(label=f"Workspace {a['workspace']}", css_classes=["proc-pill"]))
        pills.append(Gtk.Label(label=f"PID {a['pid']}", css_classes=["proc-pill", "dim"]))
        mid.append(pills)
        h.append(mid)
        memb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, valign=Gtk.Align.CENTER, width_request=92)
        memb.append(Gtk.Label(label=human(a["rss"]), xalign=1, css_classes=["proc-mem"]))
        lb = Gtk.LevelBar(min_value=0, max_value=1, value=min(1, a["rss"] / max(total, 1) * 4),
                          css_classes=["proc-mem-bar"], tooltip_text=f"{a['rss'] / max(total, 1):.1%} of memory")
        for o in ("low", "high", "full"):
            lb.remove_offset_value(o)
        memb.append(lb)
        h.append(memb)
        btns = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER, halign=Gtk.Align.END, width_request=82)
        if a["pid"] == os.getpid():
            btns.append(Gtk.Label(label="This app", css_classes=["proc-pill", "dim"]))
        else:
            c = Gtk.Button(icon_name="window-close-symbolic", tooltip_text="Close (asks it to quit)",
                           css_classes=["circular"])
            c.connect("clicked", lambda *_, p=a["pid"], n=a["name"]: confirm_kill(p, n, False))
            f = Gtk.Button(icon_name="process-stop-symbolic", tooltip_text="Force quit (unsaved work is lost)",
                           css_classes=["circular", "destructive-action"])
            f.connect("clicked", lambda *_, p=a["pid"], n=a["name"]: confirm_kill(p, n, True))
            btns.append(c)
            btns.append(f)
        h.append(btns)
        r.set_child(h)
        # what the filter matches, kept in the widget name
        r.set_name(" ".join([a["name"], a.get("cls", ""), *a.get("titles", []), a.get("cmd", "")]).lower()[:600])
        return r

    def fill(lb, items, total, is_app):
        while (c := lb.get_first_child()) is not None:
            lb.remove(c)
        for a in items:
            lb.append(make_row(a, total, is_app))

    def update(force=False, first=False):
        if not first and scroll.get_root() is None:  # page left or replaced: stop
            return False
        total, used = mem_total()
        if total:
            gb = used / 1024 ** 3
            used_lbl.set_label(f"{gb:.1f}")
            unit_lbl.set_label(f"/ {total / 1024 ** 3:.0f} GB")
            mem_bar.set_value(used / total)
            mem_note.set_label(f"{used / total:.0%} of memory in use")
        apps = open_apps()
        bg = background({a["pid"] for a in apps}) if state["bg"] else []
        # rebuild rows only when the set of programs changed; otherwise just memory figures move, so
        # redraw when they changed by more than 5 %
        sig = (tuple((a["pid"], len(a["titles"]), a["titles"][0] if a["titles"] else "", a["rss"] >> 22)
                     for a in apps), tuple((a["pid"], a["rss"] >> 22) for a in bg), state["bg"])
        if force or sig != state["sig"]:
            state["sig"] = sig
            fill(apps_list, apps, total, True)
            fill(bg_list, bg, total, False)
        apps_head.set_label(f"Open apps · {len(apps)}")
        bg_head.set_label(f"Background · {len(bg)}")
        bg_head.set_visible(state["bg"])
        bg_list.set_visible(state["bg"] and bool(bg))
        refilter()
        return True

    def refilter():
        apps_list.invalidate_filter()
        bg_list.invalidate_filter()
        q = state["q"]
        shown = lambda lb: any(matches(r) for r in _rows(lb))
        any_app, any_bg = shown(apps_list), state["bg"] and shown(bg_list)
        apps_list.set_visible(any_app)
        apps_head.set_visible(any_app or not q)
        bg_head.set_visible(state["bg"] and (any_bg or not q))
        empty.set_visible(bool(q) and not any_app and not any_bg)
        if not q and not any_app:
            apps_list.set_visible(True)

    def on_search(*_):
        state["q"] = search.get_text().strip().lower()
        refilter()

    def on_bg(*_):
        state["bg"] = win._proc_bg = bgbtn.get_active()
        update(True)
    search.connect("search-changed", on_search)
    bgbtn.connect("toggled", on_bg)
    refresh.connect("clicked", lambda *_: update(True))
    update(True, first=True)
    GLib.timeout_add_seconds(3, update)
    return scroll


def _rows(lb):
    i, out = 0, []
    while (r := lb.get_row_at_index(i)) is not None:
        out.append(r)
        i += 1
    return out
