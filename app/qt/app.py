"""Hyprsidius, Qt Quick front end. hyprsidius --qt"""

import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QUrl, Signal, Slot, Property
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap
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


class Icons(QQuickImageProvider):
    """image://icon/<theme name or file path>?<#colour> — symbolic icons are tinted to the colour given."""

    def __init__(self):
        super().__init__(QQuickImageProvider.Pixmap)

    def requestPixmap(self, ident, size, requested):
        name, _, colour = ident.partition("?")
        w = requested.width() if requested.width() > 0 else 32
        h = requested.height() if requested.height() > 0 else w
        icon = QIcon(name) if name.startswith("/") else QIcon.fromTheme(name)
        if icon.isNull() and not name.endswith("-symbolic") and not name.startswith("/"):
            icon = QIcon.fromTheme(name + "-symbolic")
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
    toast = Signal(str)
    pageDirty = Signal(str)

    def __init__(self):
        super().__init__()
        self.cfg = core.load_config()
        self.os = osdetect.current(self.cfg)
        self._theme = colours()
        self._pages = {}
        keys = P.page_keys(self.os)
        order = {g: i for i, g in enumerate(NAV_GROUPS)}
        keys.sort(key=lambda k: order.get(NAV.get(k, ("", "System"))[1], 99))
        self._nav = [{"key": k, "title": P.TITLES.get(k, k), "icon": NAV.get(k, ("emblem-system-symbolic",))[0],
                      "group": NAV.get(k, ("", "System"))[1], "desc": PAGE_DESC.get(k, ""),
                      "ready": k in P.REGISTRY} for k in keys]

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
        return osdetect.LABELS[self.os]

    @Property(str, constant=True)
    def version(self):
        return core.VERSION

    @Slot(str, result="QVariantList")
    def sections(self, key):
        try:
            return self.page(key).sections()
        except Exception as e:  # a page that fails shows why instead of going blank
            return [{"title": "", "rows": [{"id": "err", "type": "info", "title": "This page failed to load",
                                            "subtitle": str(e)}]}]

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

    @Slot(str, result=int)
    def live(self, key):
        return self.page(key).live

    @Slot(str, str, "QVariant")
    def act(self, key, row_id, value):
        try:
            msg, reload = self.page(key).act(row_id, value)
        except Exception as e:
            msg, reload = f"Failed: {e}", False
        if msg:
            self.toast.emit(msg)
        if reload:
            self.pageDirty.emit(key)

    @Slot(str, result="QVariantList")
    def search(self, q):
        q = q.strip().lower()
        if not q:
            return []
        words, hits = q.split(), []
        for n in self._nav:
            k = n["key"]
            text = f"{n['title']} {NAV_WORDS.get(k, '')} {n['desc']}".lower()
            if all(w in text for w in words):
                hits.append((0 if n["title"].lower().startswith(q) else 2, n["title"], "Page", k, ""))
            if not n["ready"]:
                continue
            try:
                secs = self.page(k).search_rows()
            except Exception:
                secs = []
            for sec in secs:
                for r in sec.get("rows", []):
                    if r.get("type") == "process":
                        continue  # running programs aren't settings
                    t = r.get("title", "")
                    text = f"{t} {r.get('subtitle', '')} {sec.get('title', '')}".lower()
                    if t and all(w in text for w in words):
                        rank = 0 if t.lower().startswith(q) else 1 if q in t.lower() else 3
                        where = n["title"] + (f" › {sec['title']}" if sec.get("title") else "")
                        hits.append((rank, t, where, k, r.get("id", "")))
        hits.sort(key=lambda h: (h[0], len(h[1])))
        return [{"title": t, "where": w, "key": k, "row": r} for _, t, w, k, r in hits[:60]]


def run(argv):
    # Hyprsidius draws its own controls: the desktop's Qt style (Kvantum, qt6ct, Breeze) must not restyle them
    os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
    os.environ.pop("QT_QUICK_CONTROLS_CONF", None)
    from PySide6.QtQuickControls2 import QQuickStyle
    QQuickStyle.setStyle("Basic")
    app = QGuiApplication(argv)
    app.setApplicationName("Hyprsidius")
    app.setDesktopFileName("dev.ptdev.Hyprsidius")
    QIcon.setFallbackSearchPaths(QIcon.fallbackSearchPaths() + [str(ICONS)])
    app.setWindowIcon(QIcon(str(ICONS / "hyprsidius.svg")))
    engine = QQmlApplicationEngine()
    engine.addImageProvider("icon", Icons())
    bridge = Bridge()
    engine.rootContext().setContextProperty("hs", bridge)
    engine.load(QUrl.fromLocalFile(str(HERE / "qml" / "Main.qml")))
    if not engine.rootObjects():
        return 1
    return app.exec()


if __name__ == "__main__":
    sys.exit(run(sys.argv))
