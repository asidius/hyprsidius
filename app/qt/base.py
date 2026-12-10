"""Building blocks for Qt pages: rows, sections, results, and the Page base class.

A page returns sections of plain dicts; QML draws each row by its "type". When a control changes, QML calls
act(row_id, value); the page updates its draft values or runs the action and returns a result dict:
  toast: message · reload: redraw the page (default on) · confirm: {title, body, ok, id, value, danger, countdown,
  timeout_id} · pick: {id, title, filters, save, name, folder} · copy: text to the clipboard · open_url: url ·
  goto: page key · relaunch: restart Hyprsidius"""

from pathlib import Path

HOME = str(Path.home())


def tilde(p):
    return str(p).replace(HOME, "~")


# ---------------------------------------------------------------- rows
def row(rid, rtype, title="", subtitle="", **kw):
    r = {"id": rid, "type": rtype, "title": str(title or ""), "subtitle": str(subtitle or "")}
    r.update({k: v for k, v in kw.items() if v is not None})
    return r


def info(rid, title, subtitle="", value=None, icon=None, actions=None, **kw):
    return row(rid, "info", title, subtitle, value=value, icon=icon, actions=actions, **kw)


def note(rid, title, subtitle="", warn=False, actions=None):
    return row(rid, "info", title, subtitle, icon="dialog-warning-symbolic" if warn else "dialog-information-symbolic",
               tone="warn" if warn else "note", actions=actions)


def switch(rid, title, value, subtitle="", enabled=True, **kw):
    return row(rid, "switch", title, subtitle, value=bool(value), enabled=enabled, **kw)


def spin(rid, title, value, lo, hi, step=1, digits=0, subtitle="", enabled=True, unit=None):
    return row(rid, "spin", title, subtitle, value=float(value), min=float(lo), max=float(hi), step=float(step),
               digits=int(digits), enabled=enabled, unit=unit)


def choice(rid, title, options, index=0, subtitle="", enabled=True, icon=None, actions=None):
    options = [str(o) for o in options] or ["None"]
    return row(rid, "choice", title, subtitle, options=options, index=max(0, min(int(index), len(options) - 1)),
               enabled=enabled, icon=icon, actions=actions)


def entry(rid, title, value="", placeholder="", subtitle="", enabled=True, apply=None, keys=False):
    """Text field. apply: label of a button that sends the text (also sent on Enter); without it the text is
    sent as you type. keys: adds a Record button that fills in a key combination."""
    return row(rid, "entry", title, subtitle, value=str(value or ""), placeholder=placeholder, enabled=enabled,
               apply=apply, keys=keys)


def button(rid, title, label, subtitle="", style=None, enabled=True, icon=None):
    return row(rid, "button", title, subtitle, label=label, style=style, enabled=enabled, icon=icon)


def buttons(rid, items):
    """A bar of buttons: items are (id, label, style) or dicts."""
    out = []
    for it in items:
        if it is None:
            continue
        if isinstance(it, dict):
            out.append(it)
        else:
            out.append({"id": it[0], "label": it[1], "style": it[2] if len(it) > 2 else None,
                        "enabled": it[3] if len(it) > 3 else True})
    return row(rid, "buttons", items=out)


def act(aid, label=None, icon=None, style=None, tip=None, enabled=True):
    """A small button at the end of a row."""
    return {"id": aid, "label": label, "icon": icon, "style": style, "tip": tip, "enabled": enabled}


def check(rid, title, value, subtitle="", enabled=True, icon=None, actions=None):
    return row(rid, "check", title, subtitle, value=bool(value), enabled=enabled, icon=icon, actions=actions)


def option(rid, title, selected, preview="", note_text=None):
    """One choice of several (radio), with an optional rich-text preview under it."""
    return row(rid, "option", title, value=bool(selected), preview=preview, note=note_text)


def colour(rid, title, value, subtitle="", enabled=True, alpha=True):
    """value: #rrggbb or #rrggbbaa"""
    return row(rid, "colour", title, subtitle, value=value, enabled=enabled, alpha=alpha)


def mono(rid, text, rich=False, height=None):
    return row(rid, "mono", value=text, rich=rich, height=height)


def thumb(path, height):
    """A small copy of a picture, made once and kept in ~/.cache/hyprsidius: decoding a 2560 × 1440 wallpaper
    every time a page opens costs memory the app then keeps."""
    import hashlib
    import os
    p = Path(path)
    try:
        st = p.stat()
        out = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "hyprsidius" / "thumbs" / (
            hashlib.sha1(f"{p}:{st.st_mtime_ns}:{height}".encode()).hexdigest()[:16] + ".png")
        if out.exists():
            return str(out)
        from PySide6.QtGui import QImageReader
        r = QImageReader(str(p))
        size = r.size()
        if not size.isValid() or size.height() <= height:
            return str(p)
        r.setScaledSize(size.scaled(size.width() * height // size.height(), height, Qt_keep()))
        img = r.read()
        if img.isNull():
            return str(p)
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(out))
        return str(out)
    except Exception:
        return str(path)


def Qt_keep():
    from PySide6.QtCore import Qt
    return Qt.KeepAspectRatio


def image(rid, path, height=180):
    return row(rid, "image", value=thumb(path, height * 2), height=height)


def expander(rid, title, subtitle, open_, icon=None, actions=None):
    return row(rid, "expander", title, subtitle, value=bool(open_), icon=icon, actions=actions)


def sec(title, rows, desc=None, actions=None):
    return {"title": title or "", "desc": desc or "", "rows": [r for r in rows if r], "actions": actions or []}


# ---------------------------------------------------------------- results
def res(toast=None, reload=True, **kw):
    r = {"reload": reload}
    if toast:
        r["toast"] = toast
    r.update(kw)
    return r


def confirm(cid, title, body, ok="OK", danger=False, value="", countdown=0, cancel_id=None, cancel="Cancel",
            choices=None):
    """A question. ok sends cid; Cancel sends cancel_id (if given). countdown: seconds before Cancel happens by
    itself. choices: [(value, label)] buttons instead of OK, each sending cid with its value."""
    return res(reload=False, confirm={"id": cid, "title": title, "body": body, "ok": ok, "danger": danger,
                                      "value": value, "countdown": countdown, "cancel_id": cancel_id,
                                      "cancel": cancel, "choices": [{"value": v, "label": l} for v, l in (choices or [])]})


def pick(pid, title, filters=None, save=False, name="", folder=None):
    return res(reload=False, pick={"id": pid, "title": title, "filters": filters or [], "save": save,
                                   "name": name, "folder": folder or str(Path.home())})


def term_msg(term, doing):
    return f"{doing} in {term}" if term else "No terminal found. Install kitty or foot."


# ---------------------------------------------------------------- page
class Page:
    key = ""
    live = 0  # seconds between refreshes while the page is shown (0: only when something changes)

    def __init__(self, ctx):
        self.ctx = ctx
        self.d = {}        # draft values of controls, kept until saved or the page is left
        self.view = None   # a sub-view (editing one item), or None

    # drafts: a control's value is its draft once you've touched it, else what's saved
    def v(self, rid, saved):
        return self.d.get(rid, saved)

    def sections(self):
        return []

    def search_rows(self):
        return self.sections()

    def act(self, rid, value):
        h = getattr(self, "on_" + rid.split(":", 1)[0].replace("-", "_"), None)
        if h:
            return h(rid, value)
        self.d[rid] = value
        return res()

    def left(self):
        """The page was left: drop drafts and sub-views, so coming back shows what's saved."""
        self.d.clear()
        self.view = None


def commit(cfg, msg=None):
    """Save settings, regenerate Hyprsidius's Hyprland rules and reload. Returns the toast text."""
    from core import LUA_CONF, load_config, save_config, sync_rules
    save_config(cfg)
    added = False
    c = load_config()
    if LUA_CONF.exists():
        added = sync_rules(c, ensure_include=not c.get("integration_off"))
    if msg:
        return msg + (" (Hyprland integration turned on)" if added else "")
    return None


def pango_to_html(markup):
    """Starship previews come as Pango markup; Qt's rich text wants HTML."""
    import re
    s = re.sub(r'<span\s+([^>]*)>', lambda m: "<span style=\"" + ";".join(
        f"{'color' if k == 'foreground' else 'background-color' if k == 'background' else 'font-weight' if k == 'weight' else k}:{v}"
        for k, v in re.findall(r'(\w+)="([^"]*)"', m[1])) + "\">", markup)
    return "<pre style=\"margin:0\">" + s + "</pre>"
