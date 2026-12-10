"""Hyprsidius window (Qt Quick)."""

import os
import sys
import threading
import traceback
from pathlib import Path

from PySide6.QtCore import Property, QObject, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickImageProvider

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core  # noqa: E402
import osdetect  # noqa: E402
from navmeta import NAV, NAV_GROUPS, NAV_WORDS, PAGE_DESC  # noqa: E402
from qt import pages as P  # noqa: E402
from qt.theme import colours  # noqa: E402

HERE = Path(__file__).resolve().parent
ICONS = HERE.parent / "icons"
START_PAGE = None  # main.py --page <key>


class Icons(QQuickImageProvider):
    """image://icon/<name|name2|…|file path>?<#colour>: the first icon the theme has; symbolic ones are tinted."""

    def __init__(self):
        super().__init__(QQuickImageProvider.Pixmap)
        # without a desktop Qt theme plugin (plain Hyprland) Qt knows no icon theme: use one that's installed
        if not QIcon.hasThemeIcon("go-next-symbolic"):
            dirs = [str(Path.home() / ".local/share/icons")] + [
                d.rstrip("/") + "/icons" for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")]
            QIcon.setThemeSearchPaths(QIcon.themeSearchPaths() + [d for d in dirs + ["/usr/share/icons"]
                                                                  if os.path.isdir(d)])
            for name in ("Adwaita", "Papirus-Dark", "Papirus", "breeze-dark", "breeze", "Yaru"):
                if any(Path(d, name).is_dir() for d in QIcon.themeSearchPaths()):
                    QIcon.setThemeName(name)
                    if QIcon.hasThemeIcon("go-next-symbolic"):
                        break
            QIcon.setFallbackThemeName("hicolor")

    def requestPixmap(self, ident, size, requested):
        from urllib.parse import unquote
        names, _, colour = unquote(ident).partition("?")
        w = requested.width() if requested.width() > 0 else 32
        h = requested.height() if requested.height() > 0 else w
        icon, name = QIcon(), ""
        for name in names.split("|"):
            if name.startswith("/"):
                icon = QIcon(name) if os.path.exists(name) else QIcon()
            else:
                for n in (name, name + "-symbolic") if not name.endswith("-symbolic") else (name,):
                    icon = QIcon.fromTheme(n) if QIcon.hasThemeIcon(n) else QIcon()
                    if not icon.isNull():
                        name = n
                        break
            if not icon.isNull():
                break
        if icon.isNull() and not names.endswith("-symbolic") and not names.startswith("/"):
            icon = QIcon.fromTheme("application-x-executable")  # an app with no icon of its own
        pm = icon.pixmap(QSize(w, h)) if not icon.isNull() else QPixmap(w, h)
        if icon.isNull():
            pm.fill(Qt.transparent)
        elif colour and name.endswith("-symbolic"):
            p = QPainter(pm)
            p.setCompositionMode(QPainter.CompositionMode_SourceIn)
            p.fillRect(pm.rect(), QColor(colour))
            p.end()
        if size is not None:
            size.setWidth(pm.width())
            size.setHeight(pm.height())
        return pm


class Bridge(QObject):
    """What QML talks to, and the ctx pages get: toast, dirty, later, bg, job, restyle, check_updates."""
    toastSig = Signal(str)
    pageDirty = Signal(str)       # "" = every page
    ask = Signal("QVariantMap")   # a question: {page, id, title, body, ok, danger, value, countdown, cancel_id, …}
    pickFile = Signal("QVariantMap")
    goPage = Signal(str)
    styleChanged = Signal()
    updateChanged = Signal()
    raiseWindow = Signal()
    renderChanged = Signal()
    _done = Signal(object)  # background work finished: a callable, run on the main thread

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.cfg = core.load_config()
        self.os = osdetect.current(self.cfg)
        self._theme = colours()
        self._pages = {}
        self._jobs = False
        self._search = None   # {key: sections} while a search is being typed
        self._upd = {"ver": None, "busy": False, "restart": False}
        self._done.connect(self._run_done, Qt.QueuedConnection)
        keys = P.page_keys(self.os)
        order = {g: i for i, g in enumerate(NAV_GROUPS)}
        keys.sort(key=lambda k: order.get(NAV.get(k, ("", "System"))[1], 99))
        self._nav = [{"key": k, "title": P.TITLES.get(k, k), "icon": NAV.get(k, ("emblem-system-symbolic",))[0],
                      "group": NAV.get(k, ("", "System"))[1], "desc": PAGE_DESC.get(k, "")} for k in keys]
        self._timers = set()
        self._render = "starting…"

    # ---------------------------------------------------------------- what draws the window (Ctrl+Shift+D)
    @Property(str, notify=renderChanged)
    def renderInfo(self):
        return self._render

    def watch_render(self, win):
        from PySide6.QtQuick import QSGRendererInterface
        api = win.rendererInterface().graphicsApi() if win.rendererInterface() else None
        names = {QSGRendererInterface.Software: "Software (CPU only)", QSGRendererInterface.OpenGL: "OpenGL",
                 QSGRendererInterface.Vulkan: "Vulkan"}
        self._render = names.get(api, str(api))
        if api == QSGRendererInterface.OpenGL:
            def gl():   # runs on the render thread, where the GL context is current
                try:
                    from PySide6.QtGui import QOpenGLContext
                    f = QOpenGLContext.currentContext().functions()
                    self._render = f"OpenGL · {f.glGetString(0x1F01)} · {f.glGetString(0x1F00)}"
                except Exception as e:
                    self._render = f"OpenGL · {e}"
                self.renderChanged.emit()
            done = []

            def once():
                if not done:
                    done.append(1)
                    gl()
            win.beforeRendering.connect(once, Qt.DirectConnection)
        loop = os.environ.get("QSG_RENDER_LOOP") or ""
        self._render += f" · {QGuiApplication.platformName()}" + (f" · loop {loop}" if loop else "")
        self.renderChanged.emit()

    # ---------------------------------------------------------------- ctx for pages
    def toast(self, msg):
        if msg:
            self.toastSig.emit(str(msg))

    def dirty(self, key=None):
        self.pageDirty.emit(key or "")

    def later(self, ms, fn):
        t = QTimer(self)
        t.setSingleShot(True)
        self._timers.add(t)

        def fire():
            self._timers.discard(t)
            t.deleteLater()
            try:
                fn()
            except Exception as e:
                self.toast(f"Failed: {e}")
        t.timeout.connect(fire)
        t.start(ms)

    def bg(self, work, done):
        """Run work() in a thread, then done(result) on the main thread."""
        def run():
            try:
                r = work()
            except Exception as e:  # report on the main thread
                r = e
            self._done.emit(lambda: self.toast(f"Failed: {r}") if isinstance(r, Exception) else done(r))
        threading.Thread(target=run, daemon=True).start()

    def _run_done(self, cb):
        try:
            cb()
        except Exception as e:
            self._log(e)
            self.toast(f"Failed: {e}")

    def job(self):
        """A terminal job started: refresh the page when the window gets focus back."""
        self._jobs = True

    def restyle(self):
        self.styleChanged.emit()

    # ---------------------------------------------------------------- pages
    def page(self, key):
        if key not in self._pages:
            self._pages[key] = P.make(key, self)
        return self._pages[key]

    @Property("QVariantMap", constant=True)
    def theme(self):
        return self._theme

    @Property("QVariantList", constant=True)
    def nav(self):
        return self._nav

    @Property(str, constant=True)
    def osLabel(self):
        return osdetect.LABELS[self.os] + ("  (manual)" if osdetect.overridden(self.cfg) else "")

    @Property(str, constant=True)
    def version(self):
        return core.VERSION

    @Property(str, constant=True)
    def startPage(self):
        return START_PAGE or ""

    @Property(str, constant=True)
    def monoFont(self):
        from PySide6.QtGui import QFontDatabase
        fams = set(QFontDatabase.families())
        return next((f for f in ("JetBrainsMono Nerd Font", "JetBrains Mono", "CaskaydiaMono Nerd Font",
                                 "Fira Code", "DejaVu Sans Mono") if f in fams), "monospace")

    @Property(str, constant=True)
    def uiFont(self):
        from PySide6.QtGui import QFontDatabase
        fams = set(QFontDatabase.families())
        return next((f for f in ("Inter", "Inter Variable", "Geist", "SF Pro Display", "Noto Sans",
                                 "Cantarell") if f in fams), "sans-serif")

    # glass: see-through window so Hyprland's blur shows behind it
    @Property(float, notify=styleChanged)
    def glass(self):
        c = core.load_config()
        mode = c.get("glass", "theme")
        on = mode == "on" or (mode == "theme" and core.installed_theme() is not None)
        return max(0.15, min(0.95, float(c.get("glass_opacity", 0.55)))) if on else 1.0

    @Slot(result=str)
    def memInfo(self):
        from procinfo import _pss, mem_parts
        m = mem_parts()
        mb = lambda b: f"{b / 2**20:.0f}"
        return (f"memory {mb(m['total'])} MB resident = own {mb(m['own'])} · libraries {mb(m['libraries'])} · "
                f"graphics {mb(m['graphics'])} · fair share {mb(_pss(os.getpid()))} MB")

    @Slot(str, result="QVariantList")
    def sections(self, key):
        try:
            return self.page(key).sections()
        except Exception as e:  # a page that fails shows why instead of going blank
            self._log(e)
            return [{"title": "", "desc": "", "actions": [], "rows": [
                {"id": "err", "type": "info", "tone": "warn", "icon": "dialog-warning-symbolic",
                 "title": "This page failed to load", "subtitle": f"{e} · details in $XDG_RUNTIME_DIR/hyprsidius-error.log"}]}]

    @Slot(str, result=int)
    def live(self, key):
        return self.page(key).live if any(n["key"] == key for n in self._nav) else 0

    @Slot(str)
    def left(self, key):
        if key in self._pages:
            self._pages[key].left()
        self.later(400, trim)

    @Slot(result=bool)
    def takeJobs(self):
        j, self._jobs = self._jobs, False
        return j

    @Slot(str, str, "QVariant")
    def act(self, key, row_id, value):
        if key == "__app__":
            return self.app_act(row_id, value)
        try:
            r = self.page(key).act(row_id, value)
        except Exception as e:
            self._log(e)
            r = {"toast": f"Failed: {e}", "reload": True}
        self.result(key, r or {})

    def result(self, key, r):
        if isinstance(r, tuple):  # (toast, reload)
            r = {"toast": r[0], "reload": r[1]}
        self.toast(r.get("toast"))
        if r.get("copy"):
            QGuiApplication.clipboard().setText(r["copy"])
        if r.get("open_url"):
            QDesktopServices.openUrl(QUrl(r["open_url"]))
        if r.get("confirm"):
            self.ask.emit(dict(r["confirm"], page=key))
        if r.get("pick"):
            self.pickFile.emit(dict(r["pick"], page=key))
        if r.get("goto"):
            self.goPage.emit(r["goto"])
        if r.get("relaunch"):
            core.relaunch()
            self.app.quit()
            return
        self.pageDirty.emit(key)  # controls always show what the page says now

    def _log(self, e):
        try:
            txt = "".join(traceback.format_exception(type(e), e, e.__traceback__))
            (core.RUNTIME / "hyprsidius-error.log").write_text(txt)
        except Exception:
            pass

    # ---------------------------------------------------------------- search
    @Slot(str, result="QVariantList")
    def search(self, q):
        q = q.strip().lower()
        if not q:
            self._search = None
            return []
        if self._search is None:  # read each page once per search, not once per keystroke
            self._search = {}
            for n in self._nav:
                try:
                    self._search[n["key"]] = self.page(n["key"]).search_rows()
                except Exception:
                    self._search[n["key"]] = []
        words, hits = q.split(), []
        for n in self._nav:
            k = n["key"]
            text = f"{n['title']} {NAV_WORDS.get(k, '')} {n['desc']}".lower()
            if all(w in text for w in words):
                hits.append((0 if n["title"].lower().startswith(q) else 2, n["title"], "Page", k, ""))
            for sec in self._search.get(k, []):
                for r in sec.get("rows", []):
                    if r.get("type") in ("process", "mono", "image", "buttons"):
                        continue
                    t = r.get("title", "")
                    text = f"{t} {r.get('subtitle', '')} {sec.get('title', '')}".lower()
                    if t and all(w in text for w in words):
                        rank = 0 if t.lower().startswith(q) else 1 if q in t.lower() else 3
                        where = n["title"] + (f" › {sec['title']}" if sec.get("title") else "")
                        hits.append((rank, t, where, k, r.get("id", "")))
        hits.sort(key=lambda h: (h[0], len(h[1])))
        seen, out = set(), []
        for _, t, w, k, r in hits:
            if (k, r, t) not in seen:
                seen.add((k, r, t))
                out.append({"title": t, "where": w, "key": k, "row": r})
        return out[:60]

    # ---------------------------------------------------------------- header: updates and which setup
    @Property(str, notify=updateChanged)
    def updateLabel(self):
        u = self._upd
        return ("Updating…" if u["busy"] else "Restart to finish" if u["restart"]
                else f"Update to {u['ver']}" if u["ver"] else "Updates")

    @Property(bool, notify=updateChanged)
    def updateReady(self):
        return bool(self._upd["ver"] or self._upd["restart"])

    def check_updates(self, quiet=True):
        def done(v):
            self._upd["ver"] = v or None
            self.updateChanged.emit()
            if not v and not quiet:
                self.toast(f"You have the latest version ({core.VERSION})")
        self.bg(core.update_available, done)

    @Slot()
    def updateClicked(self):
        u = self._upd
        if u["busy"]:
            return
        if u["restart"]:
            core.relaunch()
            self.app.quit()
            return
        if not u["ver"]:
            return self.check_updates(False)
        u["busy"] = True
        self.updateChanged.emit()

        def done(r):
            ok, msg = r
            u["busy"] = False
            self.updateChanged.emit()
            if ok is None:  # new system packages: needs the sudo password, so use a terminal this once
                return self.toast("This update needs new packages; enter your password in the terminal"
                                  if core.run_update() else "No terminal found. Install kitty or foot.")
            if not ok:
                return self.toast(f"Update failed: {msg}"[:120])
            core.relaunch()
            self.app.quit()
        self.bg(core.update_in_place, done)

    @Slot()
    def pickSetup(self):
        det, _sure, why = osdetect.detect()
        self.ask.emit({"page": "__app__", "id": "setup", "title": "Show pages for",
                       "body": f"Detected: {osdetect.LABELS[det]} ({why}).\nPicking another setup shows its pages so "
                               "you can look around. Running its installers or tweaks on the wrong system can change "
                               "or break things. Hyprsidius restarts to switch.",
                       "ok": "", "danger": False, "value": "", "countdown": 0, "cancel_id": None, "cancel": "Cancel",
                       "choices": [{"value": k, "label": osdetect.LABELS[k] + (" (detected)" if k == det else "")}
                                   for k in osdetect.ORDER]})

    def app_act(self, rid, value):
        if rid == "setup" and value and value != self.os:
            det = osdetect.detect()[0]
            c = core.load_config()
            c["os_override"] = "" if value == det else value
            core.save_config(c)
            core.relaunch()
            self.app.quit()


def _single_instance(bridge):
    """One window: a second launch raises the first one and exits."""
    name = f"hyprsidius-{os.getuid()}"
    s = QLocalSocket()
    s.connectToServer(name)
    if s.waitForConnected(300):
        s.write(b"raise")
        s.waitForBytesWritten(300)
        s.disconnectFromServer()
        return None
    QLocalServer.removeServer(name)
    srv = QLocalServer()
    srv.listen(name)
    srv.newConnection.connect(lambda: (srv.nextPendingConnection().deleteLater(), bridge.raiseWindow.emit()))
    return srv


def _lean_malloc():
    """glibc keeps freed memory for reuse: per-thread arenas, and big buffers (decoded pictures) on the heap
    once the mmap threshold has crept up. Fewer arenas and a fixed threshold give it back to the system."""
    try:
        import ctypes
        libc = ctypes.CDLL("libc.so.6")
        libc.mallopt(-8, 2)            # M_ARENA_MAX
        libc.mallopt(-3, 256 * 1024)   # M_MMAP_THRESHOLD: big buffers are mapped, and unmapped when freed
        return libc
    except (OSError, AttributeError):
        return None


LIBC = None


def trim():
    """Hand freed memory back to the system (after leaving a page)."""
    if LIBC is not None:
        try:
            LIBC.malloc_trim(0)
        except Exception:
            pass


def run(argv, start_page=None):
    global START_PAGE, LIBC
    START_PAGE = start_page
    LIBC = _lean_malloc()
    # Hyprsidius draws its own controls: the desktop's Qt style (Kvantum, qt6ct, Breeze) must not restyle them
    os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
    os.environ.pop("QT_QUICK_CONTROLS_CONF", None)
    from PySide6.QtQuickControls2 import QQuickStyle
    QQuickStyle.setStyle("Basic")
    from PySide6.QtQuick import QQuickWindow
    QQuickWindow.setDefaultAlphaBuffer(True)  # glass: see-through window for Hyprland's blur
    app = QGuiApplication(argv)
    app.setApplicationName("Hyprsidius")
    app.setDesktopFileName(core.APP_ID)
    QIcon.setFallbackSearchPaths(QIcon.fallbackSearchPaths() + [str(ICONS)])
    app.setWindowIcon(QIcon(str(ICONS / "hyprsidius.svg")))
    bridge = Bridge(app)
    srv = _single_instance(bridge)
    if srv is None:
        return 0

    def on_error(kind, val, tb, _old=sys.excepthook):
        try:
            (core.RUNTIME / "hyprsidius-error.log").write_text("".join(traceback.format_exception(kind, val, tb)))
            bridge.toast(f"Something failed: {val}. Details in $XDG_RUNTIME_DIR/hyprsidius-error.log")
        except Exception:
            pass
        _old(kind, val, tb)
    sys.excepthook = on_error
    engine = QQmlApplicationEngine()
    engine.addImageProvider("icon", Icons())
    engine.rootContext().setContextProperty("hs", bridge)
    engine.load(QUrl.fromLocalFile(str(HERE / "qml" / "Main.qml")))
    if not engine.rootObjects():
        return 1
    root = engine.rootObjects()[0]

    def watch():   # once the first frame is drawn, the renderer can be asked what it is
        try:
            root.frameSwapped.disconnect(watch)
            bridge.watch_render(root)
        except Exception as e:
            bridge._render = f"unknown ({e})"
            bridge.renderChanged.emit()
    root.frameSwapped.connect(watch)
    bridge.check_updates(True)
    upd = QTimer()
    upd.timeout.connect(lambda: bridge.check_updates(True))
    upd.start(3 * 3600 * 1000)  # while left open
    r = app.exec()
    srv.close()
    del engine  # before the bridge it uses, so nothing reads a closed bridge on the way out
    return r


if __name__ == "__main__":
    sys.exit(run(sys.argv))
