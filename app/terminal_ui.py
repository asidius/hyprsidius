"""Terminal page: fastfetch logo and Starship prompt style."""

from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

import terminal as T

esc = GLib.markup_escape_text
SOURCES = ["Built-in logo", "My own ASCII or text file", "My own image"]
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
    src = Adw.ComboRow(title="Logo from", model=Gtk.StringList.new(SOURCES))
    g.add(src)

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

    # ascii file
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

    # image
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

    def pick_image(path):
        chosen["image"] = path
        i_row.set_subtitle(esc(Path(path).name))
        pic.set_filename(path)
        update()

    def update(*_):
        k = src.get_selected()
        for w in (b_row, b_prev):
            w.set_visible(k == 0)
        for w in (a_row, a_prev):
            w.set_visible(k == 1)
        for w in (i_row, proto, width, pic):
            w.set_visible(k == 2)
        apply_btn.set_sensitive(k == 0 or (k == 1 and bool(chosen["ascii"])) or (k == 2 and bool(chosen["image"])))
    src.connect("notify::selected", update)

    def apply():
        k = src.get_selected()
        try:
            if k == 0:
                T.ff_logo_builtin(names[b_row.get_selected()])
            elif k == 1:
                T.ff_logo_ascii(chosen["ascii"])
            else:
                T.ff_logo_image(chosen["image"], PROTOCOLS[proto.get_selected()][0], int(width.get_value()))
        except (OSError, ValueError) as e:
            return win.toast(f"Couldn't apply: {e}")
        cur.set_subtitle(esc(T.ff_current_logo()))
        win.toast("fastfetch logo saved")

    def default():
        try:
            T.ff_write_logo(None)
        except OSError as e:
            return win.toast(f"Couldn't apply: {e}")
        cur.set_subtitle(esc(T.ff_current_logo()))
        win.toast("fastfetch uses its default logo")

    apply_btn = _btn("Use this logo", apply, "suggested-action")
    row = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)
    row.append(_btn("Default logo", default))
    row.append(_btn("Try it in a terminal", lambda: _try_in_terminal(win, "fastfetch")))
    row.append(apply_btn)
    g.add(row)
    update()
    show_builtin()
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
    if T.have("starship") and not T.starship_in_shell():
        warn = Adw.ActionRow(title="Starship isn't started by your shell",
                             subtitle="Add  starship init fish | source  to ~/.config/fish/config.fish "
                                      "(bash: eval \"$(starship init bash)\" in ~/.bashrc)",
                             subtitle_lines=0)
        warn.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
        g.add(warn)
    presets = T.starship_presets()
    pr = Adw.ComboRow(title="Ready-made style", model=Gtk.StringList.new(presets), enable_search=True)
    note = lambda *_: pr.set_subtitle(T.STARSHIP_NOTES.get(presets[pr.get_selected()], ""))
    pr.connect("notify::selected", note)
    note()
    g.add(pr)

    def use_preset():
        ok, msg = T.starship_apply_preset(presets[pr.get_selected()])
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


def build_page(win, page=None):
    page = page or Adw.PreferencesPage()
    page.add(fastfetch_group(win))
    page.add(starship_group(win))
    return page
