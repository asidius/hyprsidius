#!/usr/bin/env python3
"""mvpn GUI (Qt Quick). Talks to mvpnd over /run/mvpn/mvpn.sock; UI lives in qml/Main.qml."""
import configparser
import glob
import itertools
import json
import os
import re
import shlex
import shutil
import socket
import sys
from urllib.parse import unquote

from PySide6.QtCore import QByteArray, QObject, QRunnable, QSize, Qt, QThreadPool, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon

VERSION = "2.6"
HERE = os.path.dirname(os.path.realpath(__file__))
QML_MAIN = os.path.join(HERE, "qml", "Main.qml")
SOCK = "/run/mvpn/mvpn.sock"
CONF_DIR = os.path.expanduser("~/.config/mvpn")
PREFS = os.path.join(CONF_DIR, "gui.json")
AUTOSTART_USER = os.path.expanduser("~/.config/autostart/mvpn-gui.desktop")
AUTOSTART_SYS = "/etc/xdg/autostart/mvpn-gui.desktop"
GREEN, RED, AMBER, GREY = "#22c55e", "#f43f5e", "#f59e0b", "#64748b"

# ---------------- icons (24x24 line icons) ----------------
SHIELD = "M12 3l8 3v6c0 5-3.4 8.4-8 10-4.6-1.6-8-5-8-10V6z"
ICONS = {
    "shield": f'<path d="{SHIELD}"/>',
    "shield-check": f'<path d="{SHIELD}"/><path d="M8.6 12.2l2.4 2.4 4.4-4.8"/>',
    "shield-off": f'<path d="{SHIELD}"/><path d="M9.5 9.5l5 5M14.5 9.5l-5 5"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "sliders": '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/>'
               '<circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
    "split": '<path d="M3 12h6l5-6h7M9 12l5 6h7M18 3l3 3-3 3M18 15l3 3-3 3"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
    "chevron-right": '<path d="M9 6l6 6-6 6"/>',
    "chevron-down": '<path d="M6 9l6 6 6-6"/>',
    "back": '<path d="M15 6l-6 6 6 6"/>',
    "star": '<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"/>',
    "star-filled": '<path fill="{c}" d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "bolt": '<path d="M13 2L4.5 13.5H11L10 22l8.5-11.5H12z"/>',
    "power": '<path d="M12 3v8M6.4 6.6a8 8 0 1 0 11.2 0"/>',
    "refresh": '<path d="M20 12a8 8 0 1 1-2.4-5.7L20 8.5M20 3.5v5h-5"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "check-circle": '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/>',
    "alert": '<path d="M12 3l9.5 17h-19z"/><path d="M12 10v4M12 17.5v.1"/>',
    "down": '<path d="M12 4v15M6 13l6 6 6-6"/>',
    "up": '<path d="M12 20V5M6 11l6-6 6 6"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "lan": '<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/>'
           '<rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-4h12v4"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "laptop": '<rect x="4" y="5" width="16" height="11" rx="1.5"/><path d="M2 19h20"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "file": '<path d="M14 3H6.5A1.5 1.5 0 0 0 5 4.5v15A1.5 1.5 0 0 0 6.5 21h11a1.5 1.5 0 0 0 1.5-1.5V8z"/><path d="M14 3v5h5"/>',
    "eye": '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "eye-off": '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/><path d="M4 4l16 16"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    "external": '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    "logout": '<path d="M15 4h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4M10 8l-4 4 4 4M6 12h10"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    "loader": '<path d="M12 3a9 9 0 1 0 9 9"/>',
    "server": '<rect x="4" y="4" width="16" height="7" rx="1.5"/><rect x="4" y="13" width="16" height="7" rx="1.5"/>'
              '<path d="M8 7.5h.01M8 16.5h.01"/>',
    "pin": '<path d="M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
    "app": '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M9 9h6v6H9z"/>',
    "history": '<path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3v5h5M12 8v4l3 2"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5v.1"/>',
    "wrench": '<path d="M14.7 6.3a4 4 0 0 0 5 5L21 13l-8 8-3-3 8-8M14.7 6.3L13 4.6a4 4 0 0 0-5 5L3 14.6 6.4 18"/>',
}


def svg_bytes(name, color):
    body = ICONS.get(name, ICONS["app"]).replace("{c}", color)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{body}</svg>').encode()


def logo_bytes(color, mark):
    marks = {"ok": "M8.6 12.2l2.4 2.4 4.4-4.8", "x": "M9.5 9.5l5 5M14.5 9.5l-5 5",
             "wait": "M8.5 12.5h.01M12 12.5h.01M15.5 12.5h.01", "lock": "M9.5 11.5v-1.5a2.5 2.5 0 0 1 5 0v1.5M9 11.5h6v4H9z"}
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{SHIELD}" fill="{color}"/>'
            f'<path d="{marks[mark]}" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" '
            f'stroke-linejoin="round"/></svg>').encode()


def render(data, w, h=None):
    h = h or w
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(data)).render(p)
    p.end()
    return pm


def logo_icon(color, mark):
    ic = QIcon()
    for sz in (16, 22, 32, 48, 64, 128, 256):
        ic.addPixmap(render(logo_bytes(color, mark), sz))
    return ic


class SvgProvider(QQuickImageProvider):
    """image://svg/<icon>/<rrggbb>  and  image://svg/logo-<mark>/<rrggbb>"""

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, id_, size, requested):
        name, _, col = id_.partition("/")
        col = "#" + (col or "ffffff")
        w = requested.width() if requested.width() > 0 else 48
        h = requested.height() if requested.height() > 0 else w
        if name.startswith("logo-"):
            return render(logo_bytes(col, name[5:]), w, h)
        return render(svg_bytes(name, col), w, h)


class AppIconProvider(QQuickImageProvider):
    """image://appicon/<theme icon name or absolute path>"""

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, id_, size, requested):
        name = unquote(id_)
        w = requested.width() if requested.width() > 0 else 64
        if name.startswith("/") and os.path.exists(name):
            ic = QIcon(name)
        else:
            ic = QIcon.fromTheme(name) if name else QIcon()
        if ic.isNull():
            return render(svg_bytes("app", "#8b98ae"), w)
        return ic.pixmap(QSize(w, w))


# ---------------- installed applications ----------------
INTERP = {"sh", "bash", "dash", "zsh", "env", "python", "perl"}


def is_shortcut(ex):
    """Game/link shortcuts that just hand a URL to another app (steam steam://rungameid/..,
    xdg-open ..): they'd claim that app's slot in the list under the game's name."""
    return "://" in ex or re.search(r"(^|/)xdg-open\b", ex) is not None


def exec_target(ex, flatpak_id):
    if flatpak_id:
        return "flatpak:" + flatpak_id
    try:
        argv = [a for a in shlex.split(ex) if not re.fullmatch(r"%[a-zA-Z]", a)]
    except ValueError:
        return None
    if argv and os.path.basename(argv[0]) == "env":
        argv = argv[1:]
        while argv and ("=" in argv[0] or argv[0].startswith("-")):
            argv = argv[1:]
    if not argv:
        return None
    if os.path.basename(argv[0]) == "flatpak" and "run" in argv:
        ids = [a for a in argv[argv.index("run") + 1:] if not a.startswith("-")]
        return "flatpak:" + ids[0] if ids else None
    exe = argv[0] if argv[0].startswith("/") else shutil.which(argv[0])
    if not exe or not os.path.exists(exe):
        return None
    exe = os.path.realpath(exe)
    if os.path.basename(exe).rstrip("0123456789.") in INTERP:
        script = next((a for a in argv[1:] if a.startswith("/")), None)
        return os.path.realpath(script) if script else None
    return exe


def scan_apps():
    dirs = [os.path.expanduser("~/.local/share/applications"),
            os.path.expanduser("~/.local/share/flatpak/exports/share/applications"),
            "/var/lib/flatpak/exports/share/applications"]
    dirs += [os.path.join(d, "applications")
             for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if d]
    seen, apps, targets = set(), [], set()
    for d in dirs:
        for f in sorted(glob.glob(os.path.join(d, "*.desktop"))):
            base = os.path.basename(f)
            if base in seen:
                continue
            seen.add(base)
            cp = configparser.RawConfigParser(strict=False, interpolation=None)
            cp.optionxform = str
            try:
                cp.read(f, encoding="utf-8")
                e = cp["Desktop Entry"]
            except Exception:
                continue
            if e.get("Type") != "Application" or e.get("NoDisplay", "").lower() == "true" \
                    or e.get("Hidden", "").lower() == "true":
                continue
            if is_shortcut(e.get("Exec", "")):
                continue
            t = exec_target(e.get("Exec", ""), e.get("X-Flatpak"))
            if not t or t in targets or t.endswith("/mvpn-gui"):
                continue
            targets.add(t)
            apps.append({"name": e.get("Name", base[:-8]), "icon": e.get("Icon", ""), "target": t,
                         "comment": e.get("Comment", "")})
    return sorted(apps, key=lambda a: a["name"].lower())


# ---------------- backend RPC ----------------
def rpc(req, timeout=200):
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        s.connect(SOCK)
        s.sendall((json.dumps(req) + "\n").encode())
        buf = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
        s.close()
        return json.loads(buf or b"{}")
    except (FileNotFoundError, ConnectionRefusedError):
        return {"ok": False, "out": "The mvpn background service isn't running.", "down": True}
    except Exception as e:
        return {"ok": False, "out": str(e)}


class Job(QRunnable):
    def __init__(self, req, done, timeout=200):
        super().__init__()
        self.req, self.done, self.timeout = req, done, timeout

    def run(self):
        r = rpc(self.req, self.timeout)
        try:
            self.done(r)
        except RuntimeError:     # app quitting
            pass


class Backend(QObject):
    status = Signal(str)            # JSON {ok, data|out}
    result = Signal(str, str)       # request id, JSON response
    showWindow = Signal()
    quitNow = Signal()

    def __init__(self):
        super().__init__()
        self._ids = itertools.count(1)
        self._polling = False
        self._apps = None
        self.last = None
        self.quitting = False
        self.timer = QTimer(self, interval=1000, timeout=self.poll)
        self.timer.start()
        QTimer.singleShot(0, self.poll)
        # opening the app starts the services (socket activation) and restores the VPN
        # if it was connected when the app was last closed
        QThreadPool.globalInstance().start(Job({"op": "resume"}, lambda r: None))

    def poll(self):
        if self._polling or self.quitting:     # don't wake the services back up while quitting
            return
        self._polling = True

        def done(r):
            self._polling = False
            self.last = r
            self.status.emit(json.dumps(r))
        QThreadPool.globalInstance().start(Job({"op": "status"}, done))

    @Slot(str, str, result=str)
    def call(self, op, args):
        rid = str(next(self._ids))
        if self.quitting:
            return rid
        req = json.loads(args or "{}")
        req["op"] = op
        QThreadPool.globalInstance().start(Job(req, lambda r: self.result.emit(rid, json.dumps(r))))
        if op not in ("status", "relays", "latency", "account", "devices", "diagnostics", "split_test"):
            QTimer.singleShot(300, self.poll)
        return rid

    def call_py(self, op, **kw):
        if self.quitting:
            return
        QThreadPool.globalInstance().start(Job({"op": op, **kw}, lambda r: None))
        QTimer.singleShot(300, self.poll)

    @Slot()
    def quitAll(self):
        """Close / Quit: disconnect the VPN, stop mvpn's services, then exit."""
        if self.quitting:
            return
        self.quitting = True
        self.timer.stop()
        QThreadPool.globalInstance().start(Job({"op": "shutdown"}, lambda r: self.quitNow.emit(), timeout=90))
        QTimer.singleShot(95000, self.quitNow.emit)    # never hang on exit

    @Slot(result=str)
    def installedApps(self):
        if self._apps is None:
            self._apps = scan_apps()
        return json.dumps(self._apps)

    @Slot(result=str)
    def prefs(self):
        try:
            with open(PREFS) as f:
                return f.read()
        except OSError:
            return "{}"

    @Slot(str)
    def savePrefs(self, data):
        os.makedirs(CONF_DIR, exist_ok=True)
        with open(PREFS + ".tmp", "w") as f:
            f.write(data)
        os.replace(PREFS + ".tmp", PREFS)

    @Slot(result=bool)
    def autostart(self):
        path = AUTOSTART_USER if os.path.exists(AUTOSTART_USER) else AUTOSTART_SYS
        try:
            with open(path) as f:
                return "Hidden=true" not in f.read()
        except OSError:
            return False

    @Slot(bool)
    def setAutostart(self, on):
        os.makedirs(os.path.dirname(AUTOSTART_USER), exist_ok=True)
        with open(AUTOSTART_USER, "w") as f:
            f.write("[Desktop Entry]\nType=Application\nName=mvpn\nExec=mvpn-gui --tray\nIcon=mvpn\n"
                    f"X-GNOME-Autostart-enabled={'true' if on else 'false'}\nHidden={'false' if on else 'true'}\n")

    @Slot(str)
    def copyText(self, text):
        QApplication.clipboard().setText(text)

    @Slot(str)
    def openUrl(self, url):
        QDesktopServices.openUrl(QUrl(url))

    @Slot(result=str)
    def pickFile(self):
        f, _ = QFileDialog.getOpenFileName(None, "Choose a program", "/usr/bin")
        return os.path.realpath(f) if f else ""

    @Slot(result=str)
    def pickFolder(self):
        d = QFileDialog.getExistingDirectory(None, "Choose a folder", os.path.expanduser("~"))
        return os.path.realpath(d).rstrip("/") + "/" if d else ""

    @Slot(str, str, result=str)
    def saveText(self, name, text):
        path = os.path.expanduser(f"~/{name}")
        try:
            with open(path, "w") as f:
                f.write(text)
            return path
        except OSError:
            return ""

    @Slot(result=str)
    def version(self):
        return VERSION

    @Slot(result=bool)
    def trayAvailable(self):
        return QSystemTrayIcon.isSystemTrayAvailable()


# ---------------- tray ----------------
def vpn_state(st):
    if not st:
        return "down"
    if not st.get("logged_in"):
        return "blocked" if st.get("lockdown") else "unsecured"
    if st.get("connected"):
        hs = st.get("handshake") or 0
        return "secure" if hs and st["now"] - hs < 180 else "connecting"
    return "blocked" if st.get("lockdown") else "unsecured"


LOOK = {"secure": (GREEN, "ok", "Protected"), "connecting": (AMBER, "wait", "Connecting..."),
        "blocked": (AMBER, "lock", "Internet blocked (lockdown)"), "unsecured": (RED, "x", "Not protected"),
        "down": (GREY, "x", "Service not running")}


class Tray(QObject):
    def __init__(self, win, backend):
        super().__init__()
        self.win, self.backend, self.state, self.st = win, backend, None, None
        self.shown = None     # (state, label, toggle text, toggle enabled) currently on screen
        self.icons = {k: logo_icon(v[0], v[1]) for k, v in LOOK.items()}
        self.tray = QSystemTrayIcon(self.icons["down"])
        m = QMenu()
        self.a_status = QAction("mvpn", m)
        self.a_status.setEnabled(False)
        self.a_toggle = QAction("Connect", m)
        self.a_toggle.triggered.connect(self.toggle)
        a_open = QAction("Open mvpn", m)
        a_open.triggered.connect(self.show)
        a_quit = QAction("Quit mvpn (disconnects VPN)", m)
        a_quit.triggered.connect(lambda: (self.win.hide(), self.tray.hide(), backend.quitAll()))
        for a in (self.a_status, None, self.a_toggle, a_open, None, a_quit):
            m.addSeparator() if a is None else m.addAction(a)
        self.menu = m
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda r: self.toggle_window() if r == QSystemTrayIcon.Trigger else None)
        self.tray.show()
        backend.status.connect(self.update)
        backend.showWindow.connect(self.show)

    def update(self, js):
        r = json.loads(js)
        self.st = r.get("data") if r.get("ok") else None
        state = vpn_state(self.st)
        col, mark, label = LOOK[state]
        want = (state, label, "Disconnect" if self.st and self.st.get("connected") else "Connect",
                bool(self.st and self.st.get("logged_in")))
        if want != self.shown:
            # only touch the tray when something visible changed: every setIcon is re-sent
            # to the desktop (and on some desktops written to a temp file), so doing it
            # every second made memory grow
            if not self.shown or want[0] != self.shown[0]:
                self.tray.setIcon(self.icons[state])
                self.win.setIcon(self.icons[state])
            self.tray.setToolTip(f"mvpn - {label}")
            self.a_status.setText(label)
            self.a_toggle.setText(want[2])
            self.a_toggle.setEnabled(want[3])
            self.shown = want
        if self.state and state != self.state and not self.win.isVisible():
            if state == "secure" or (self.state == "secure" and state in ("unsecured", "blocked")):
                self.tray.showMessage("mvpn", label, self.icons[state], 4000)
        self.state = state

    def toggle(self):
        if self.st and self.st.get("connected"):
            self.backend.call_py("disconnect")
        else:
            self.backend.call_py("connect", filter=(self.st or {}).get("relay_filter", ""))

    def show(self):
        self.win.show()
        self.win.raise_()
        self.win.requestActivate()

    def toggle_window(self):
        self.win.hide() if self.win.isVisible() else self.show()


# ---------------- entry ----------------
def main():
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    app = QApplication(sys.argv)
    app.setApplicationName("mvpn")
    app.setDesktopFileName("mvpn")
    app.setQuitOnLastWindowClosed(False)
    QQuickStyle.setStyle("Basic")

    key = f"mvpn-gui-{os.getuid()}"
    probe = QLocalSocket()
    probe.connectToServer(key)
    if probe.waitForConnected(300):
        probe.write(b"show")
        probe.waitForBytesWritten(300)
        return 0
    QLocalServer.removeServer(key)
    server = QLocalServer()
    server.listen(key)

    backend = Backend()
    engine = QQmlApplicationEngine()
    engine.addImageProvider("svg", SvgProvider())
    engine.addImageProvider("appicon", AppIconProvider())
    engine.rootContext().setContextProperty("backend", backend)
    engine.load(QUrl.fromLocalFile(QML_MAIN))
    if not engine.rootObjects():
        return 1
    win = engine.rootObjects()[0]
    tray = Tray(win, backend)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), tray.show()))
    if "--tray" not in sys.argv or not QSystemTrayIcon.isSystemTrayAvailable():
        tray.show()
    backend.quitNow.connect(app.quit)
    app._keep = (engine, tray, server, backend)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
