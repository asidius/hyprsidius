"""Terminal page: fastfetch logo and Starship prompt style."""

from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

import terminal as T

esc = GLib.markup_escape_text
SOURCES = ["Ones I already have", "Built-in logo", "A new ASCII or text file", "A new image"]
PROTOCOLS = [("auto", "Automatic"), ("kitty", "Kitty graphics (kitty, ghostty, WezTerm)"),
             ("kitty-direct", "Kitty graphics, direct"), ("sixel", "Sixel (foot, xterm)"),
             ("chafa", "Text blocks, any terminal"), ("iterm", "iTerm2 graphics")]


def _btn(label, cb, style=None):
    b = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
    if style:
        b.add_css_class(style)
    b.connect("clicked", lambda *_: cb())
    return b


def _mono(text, lines=14):
    lab = Gtk.Label(label=text or "(no preview)", xalign=0, selectable=True, margin_top=8, margin_bottom=8,
                    margin_start=12, margin_end=12)
    lab.add_css_class("monospace")
    lab.add_css_class("dim-label" if not text else "body")
    lab.set_wrap(False)
    sc = Gtk.ScrolledWindow(min_content_height=40, max_content_height=lines * 17, propagate_natural_height=True,
                            hscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
    sc.set_child(lab)
    return sc, lab


def _choose(win, title, patterns, cb, mime=None):
    dlg = Gtk.FileDialog(title=title)
    filt = Gtk.FileFilter(name="Files")
    for p in patterns:
        filt.add_pattern(p)
        filt.add_pattern(p.upper())
    if mime:
        filt.add_mime_type(mime)
    store = Gio.ListStore.new(Gtk.FileFilter)
    store.append(filt)
    dlg.set_filters(store)

    def done(d, res):
        try:
            f = d.open_finish(res)
        except GLib.Error:
            return
        if f and f.get_path():
            cb(f.get_path())
    dlg.open(win, None, done)


def _install_row(win, pkg, name, why):
    row = Adw.ActionRow(title=f"{name} isn't installed", subtitle=esc(why))
    row.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))

    def go():
        from core import apps_job
        term = apps_job([{"id": pkg, "name": name, "pkg": pkg}], "install")
        if not term:
            return win.toast("No terminal found. Install kitty or foot.")
        win._job = True
        win.toast(f"Installing {name} in {term}")
    row.add_suffix(_btn("Install", go, "suggested-action"))
    return row


def _try_in_terminal(win, cmd):
    from core import run_in_terminal
    if not run_in_terminal(f"{cmd}; echo; read -r -p 'Press Enter to close. ' _"):
        win.toast("No terminal found. Install kitty or foot.")


# ---------------------------------------------------------------- fastfetch
def fastfetch_group(win):
    g = Adw.PreferencesGroup(title="fastfetch logo",
                             description="The picture beside your system info when you run fastfetch.")
    if not T.have("fastfetch"):
        g.add(_install_row(win, "fastfetch", "fastfetch", "Needed to show a logo in the terminal."))
    cur = Adw.ActionRow(title="In use now", subtitle=esc(T.ff_current_logo()))
    g.add(cur)
    cur_prev, cur_lab = _mono("")
    cur_pic = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, height_request=70, margin_top=6, margin_bottom=6)
    g.add(cur_prev)
    g.add(cur_pic)

    def show_current():
        # files in use are the first entry of "Ones I already have", which previews them; only built-ins need this
        kind, src, _logo = T.ff_current_parts()
        cur_pic.set_visible(False)
        cur_prev.set_visible(kind == "builtin")
        if kind == "builtin":
            cur_lab.set_text(T.ff_preview_builtin(src) or "(install fastfetch to preview)")

    existing = T.ff_existing()
    src = Adw.ComboRow(title="Logo from", model=Gtk.StringList.new(SOURCES))
    src.set_selected(0 if existing else 1)
    g.add(src)

    # ones you already have
    e_row = Adw.ComboRow(title="Your logos and images",
                         model=Gtk.StringList.new([l for l, _p, _k in existing] or ["None found"]))
    g.add(e_row)
    e_prev, e_lab = _mono("")
    e_pic = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, height_request=110, margin_top=6, margin_bottom=6)
    g.add(e_prev)
    g.add(e_pic)

    def show_existing(*_):
        if not existing:
            return
        _l, path, kind = existing[e_row.get_selected()]
        e_pic.set_visible(kind == "image" and src.get_selected() == 0)
        e_prev.set_visible(kind != "image" and src.get_selected() == 0)
        if kind == "image":
            e_pic.set_filename(path)
        else:
            e_lab.set_text(T.ff_preview_file(path) or "(empty file)")
    e_row.connect("notify::selected", show_existing)

    # built-in
    names = T.ff_builtin_logos()
    b_row = Adw.ComboRow(title="Logo", model=Gtk.StringList.new(names), enable_search=True)
    g.add(b_row)
    b_prev, b_lab = _mono("")
    g.add(b_prev)

    def show_builtin(*_):
        if not T.have("fastfetch"):
            return b_lab.set_text("Install fastfetch to preview")
        i = b_row.get_selected()
        txt = T.ff_preview_builtin(names[i]) if names else ""
        b_lab.set_text(txt or "(no preview)")
    b_row.connect("notify::selected", show_builtin)

    # new ascii file
    chosen = {"ascii": "", "image": ""}
    a_row = Adw.ActionRow(title="ASCII or text file", subtitle="Choose a .txt file with your artwork")
    a_row.add_suffix(_btn("Choose…", lambda: _choose(win, "Choose an ASCII art file", ["*.txt", "*.ascii", "*"],
                                                     pick_ascii)))
    g.add(a_row)
    a_prev, a_lab = _mono("")
    g.add(a_prev)

    def pick_ascii(path):
        chosen["ascii"] = path
        a_row.set_subtitle(esc(Path(path).name))
        a_lab.set_text(T.ff_preview_file(path) or "(empty file)")
        update()

    # new image (also used for existing images: the display method applies to both)
    i_row = Adw.ActionRow(title="Image", subtitle="PNG, JPG, WebP or GIF. Needs a terminal that shows pictures")
    i_row.add_suffix(_btn("Choose…", lambda: _choose(win, "Choose an image", ["*.png", "*.jpg", "*.jpeg", "*.webp",
                                                                              "*.gif"], pick_image, "image/*")))
    g.add(i_row)
    proto = Adw.ComboRow(title="Show it with", model=Gtk.StringList.new([l for _, l in PROTOCOLS]))
    width = Adw.SpinRow.new_with_range(8, 120, 2)
    width.set_title("Width")
    width.set_subtitle("Characters")
    width.set_value(28)
    g.add(proto)
    g.add(width)
    pic = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, height_request=140, margin_top=6, margin_bottom=6)
    g.add(pic)
    _k, _s, cur_logo = T.ff_current_parts()
    for i, (key, _l) in enumerate(PROTOCOLS):  # start from what's in use now
        if key == cur_logo.get("type"):
            proto.set_selected(i)
    if cur_logo.get("width"):
        width.set_value(float(cur_logo["width"]))

    def pick_image(path):
        chosen["image"] = path
        i_row.set_subtitle(esc(Path(path).name))
        pic.set_filename(path)
        update()

    def existing_is_image():
        return bool(existing) and existing[e_row.get_selected()][2] == "image"

    def update(*_):
        k = src.get_selected()
        for w in (e_row,):
            w.set_visible(k == 0)
        show_existing()
        for w in (b_row, b_prev):
            w.set_visible(k == 1)
        for w in (a_row, a_prev):
            w.set_visible(k == 2)
        for w in (i_row, pic):
            w.set_visible(k == 3)
        proto.set_visible(k == 3 or (k == 0 and existing_is_image()))
        width.set_visible(proto.get_visible())
        if k != 0:
            e_prev.set_visible(False)
            e_pic.set_visible(False)
        apply_btn.set_sensitive(k == 1 or (k == 0 and bool(existing)) or (k == 2 and bool(chosen["ascii"]))
                                or (k == 3 and bool(chosen["image"])))
    src.connect("notify::selected", update)
    e_row.connect("notify::selected", update)

    def apply():
        k = src.get_selected()
        try:
            if k == 0:
                path = existing[e_row.get_selected()][1]
                if existing_is_image():
                    T.ff_logo_image(path, PROTOCOLS[proto.get_selected()][0], int(width.get_value()))
                else:
                    T.ff_logo_existing(path)
            elif k == 1:
                T.ff_logo_builtin(names[b_row.get_selected()])
            elif k == 2:
                T.ff_logo_ascii(chosen["ascii"])
            else:
                T.ff_logo_image(chosen["image"], PROTOCOLS[proto.get_selected()][0], int(width.get_value()))
        except (OSError, ValueError) as e:
            return win.toast(f"Couldn't apply: {e}")
        cur.set_subtitle(esc(T.ff_current_logo()))
        show_current()
        win.toast("fastfetch logo saved")

    def default():
        try:
            T.ff_write_logo(None)
        except OSError as e:
            return win.toast(f"Couldn't apply: {e}")
        cur.set_subtitle(esc(T.ff_current_logo()))
        show_current()
        win.toast("fastfetch uses its default logo")

    apply_btn = _btn("Use this logo", apply, "suggested-action")
    row = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)
    row.append(_btn("Default logo", default))
    row.append(_btn("Try it in a terminal", lambda: _try_in_terminal(win, "fastfetch")))
    row.append(apply_btn)
    g.add(row)
    update()
    show_builtin()
    show_current()
    return g


# ---------------------------------------------------------------- Starship
def starship_group(win):
    g = Adw.PreferencesGroup(title="Starship prompt",
                             description="Pick a ready-made style, or use your own starship.toml. "
                                         "A copy of your current file is kept before anything changes.")
    if not T.have("starship"):
        g.add(_install_row(win, "starship", "Starship", "Needed for the prompt styles."))
    cur = Adw.ActionRow(title="In use now", subtitle=esc(T.starship_current()))
    g.add(cur)
    if T.have("starship"):
        for sh, rc in T.starship_missing_shells():
            warn = Adw.ActionRow(title=f"{sh} doesn't start Starship",
                                 subtitle=esc(f"Only needed if you use {sh}. Adds the start-up line to {rc}"),
                                 subtitle_lines=0)
            warn.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))

            def add(sh=sh, warn=warn):
                ok, msg = T.starship_add_to_shell(sh)
                win.toast(msg)
                if ok:
                    warn.set_visible(False)
            warn.add_suffix(_btn(f"Add to {sh}", add, "suggested-action"))
            g.add(warn)

    presets = T.starship_presets()
    state = {"name": presets[0] if presets else ""}
    # one row per style, with a sample prompt (good and failed command) under its name
    labels = {}
    first = None
    for name in presets:
        row = Gtk.ListBoxRow(activatable=True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=8, margin_bottom=8,
                      margin_start=12, margin_end=12)
        head = Gtk.Box(spacing=10)
        chk = Gtk.CheckButton()
        if first is None:
            first = chk
            chk.set_active(True)
        else:
            chk.set_group(first)
        chk.connect("toggled", lambda c, n=name: c.get_active() and state.update(name=n))
        title = Gtk.Label(label=name, xalign=0, hexpand=True)
        title.add_css_class("heading")
        head.append(chk)
        head.append(title)
        note = T.STARSHIP_NOTES.get(name)
        if note:
            nl = Gtk.Label(label=note, xalign=1)
            nl.add_css_class("dim-label")
            nl.add_css_class("caption")
            head.append(nl)
        prev = Gtk.Label(label="…", xalign=0, use_markup=True, selectable=False)
        prev.add_css_class("monospace")
        labels[name] = prev
        box.append(head)
        box.append(prev)
        row.set_child(box)
        row.connect("activate", lambda _r, c=chk: c.set_active(True))
        g.add(row)

    def load_previews():
        for name in presets:
            markup = T.starship_preview(name)
            GLib.idle_add(lambda n=name, m=markup: (labels[n].set_markup(m) if m else
                                                     labels[n].set_text("(preview needs Starship installed)"),
                                                     False)[1])
    import threading
    threading.Thread(target=load_previews, daemon=True).start()

    def use_preset():
        ok, msg = T.starship_apply_preset(state["name"])
        win.toast(msg)
        cur.set_subtitle(esc(T.starship_current()))

    def use_file(path):
        ok, msg = T.starship_apply_file(path)
        win.toast(msg)
        cur.set_subtitle(esc(T.starship_current()))
    row = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)
    row.append(_btn("Use my own file…", lambda: _choose(win, "Choose a starship.toml", ["*.toml"], use_file)))
    row.append(_btn("Try it in a terminal", lambda: _try_in_terminal(win, "$SHELL -i")))
    row.append(_btn("Use this style", use_preset, "suggested-action"))
    g.add(row)
    return g


def myterm_group(win):
    import myterm as M
    from osdetect import current
    g = Adw.PreferencesGroup(title="My terminal setup",
                             description="Your kitty, fish, Starship, fastfetch and btop look, on any PC: SpaceMono "
                                         "Nerd Font, 80% blurred kitty, Catppuccin powerline prompt, fastfetch boxes. "
                                         "Your current files are backed up before anything changes.")
    src = Adw.ActionRow(title="Setup", subtitle=esc(M.describe()), subtitle_lines=0)
    g.add(src)

    def apply():
        t = M.apply(current())
        win.toast(f"Applying in {t}" if t else "No terminal found")

    def save():
        ok, msg = M.save_from_this_pc()
        win.toast(msg)
        src.set_subtitle(esc(M.describe()))

    def do_export():
        dlg = Gtk.FileDialog(title="Export terminal setup", initial_name="hyprsidius-terminal.tgz")

        def done(d, res):
            try:
                f = d.save_finish(res)
            except GLib.Error:
                return
            ok, msg = M.export(f.get_path())
            win.toast(msg)
        dlg.save(win, None, done)

    def do_import(path):
        ok, msg = M.import_file(path)
        win.toast(msg)
        src.set_subtitle(esc(M.describe()))

    def undo():
        ok, msg = M.restore_backup()
        win.toast(msg + (". Open a new terminal" if ok else ""))
    row = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)
    row.append(_btn("Save this PC's setup", save))
    row.append(_btn("Export…", do_export))
    row.append(_btn("Import…", lambda: _choose(win, "Choose a terminal setup file", ["*.tgz", "*.tar.gz"], do_import)))
    g.add(row)
    row2 = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_bottom=10, margin_start=12, margin_end=12)
    row2.append(_btn("Put my old files back", undo))
    row2.append(_btn("Apply to this PC", apply, "suggested-action"))
    g.add(row2)
    return g


def colours_group(win):
    import threading
    g = Adw.PreferencesGroup(title="Colours",
                             description="Fastfetch and Starship take their colours from your wallpaper and change "
                                         "when the wallpaper does. Turning it off puts Starship back as it was.")
    row = Adw.SwitchRow(title="Follow the wallpaper", active=bool(win.cfg.get("term_colours")),
                        subtitle="Recolours fastfetch's keys and logo text, and Starship's prompt segments")
    busy = {"on": False}

    def changed(r, _p):
        if busy["on"]:
            return
        busy["on"] = True
        want = r.get_active()

        def work():
            res = T.set_follow_colours(want)
            GLib.idle_add(lambda: (done(*res), False)[1])

        def done(ok, msg):
            busy["on"] = False
            win.cfg["term_colours"] = want and ok
            if want and not ok:
                r.set_active(False)
            win.toast(msg)
        threading.Thread(target=work, daemon=True).start()
    row.connect("notify::active", changed)
    g.add(row)
    now = Adw.ActionRow(title="Recolour now", subtitle="Uses the current wallpaper once")

    def go():
        ok, msg = T.sync_colours()
        win.toast(msg)
    now.add_suffix(_btn("Recolour", go))
    g.add(now)
    return g


def build_page(win, page=None):
    page = page or Adw.PreferencesPage()
    page.add(colours_group(win))
    page.add(myterm_group(win))
    page.add(fastfetch_group(win))
    page.add(starship_group(win))
    return page
