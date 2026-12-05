"""Drag-and-drop monitor layout canvas."""

import math

import cairo  # noqa: F401  (registers cairo for drawing)
from gi.repository import Gtk

SNAP = 0.12  # snap when within 12% of the smaller monitor's size


class Mon:
    def __init__(self, name, x, y, w, h, label):
        self.name, self.x, self.y, self.w, self.h, self.label = name, x, y, w, h, label

    def rect(self):
        return self.x, self.y, self.x + self.w, self.y + self.h


def overlaps(a, b):
    ax1, ay1, ax2, ay2 = a.rect()
    bx1, by1, bx2, by2 = b.rect()
    return ax1 < bx2 - 1 and bx1 < ax2 - 1 and ay1 < by2 - 1 and by1 < ay2 - 1


def touches(a, b):
    """Shares an edge (so the cursor can cross between them)."""
    ax1, ay1, ax2, ay2 = a.rect()
    bx1, by1, bx2, by2 = b.rect()
    vert = (abs(ax2 - bx1) < 2 or abs(bx2 - ax1) < 2) and ay1 < by2 and by1 < ay2
    horiz = (abs(ay2 - by1) < 2 or abs(by2 - ay1) < 2) and ax1 < bx2 and bx1 < ax2
    return vert or horiz


class LayoutCanvas(Gtk.DrawingArea):
    """Monitors drawn to scale. Drag to move; on release a monitor snaps to the nearest edges."""

    def __init__(self, mons, primary, on_change):
        super().__init__(content_height=260, hexpand=True)
        self.mons = mons
        self.primary = primary
        self.on_change = on_change
        self.drag = None
        self.set_draw_func(self.draw)
        g = Gtk.GestureDrag()
        g.connect("drag-begin", self.begin)
        g.connect("drag-update", self.update)
        g.connect("drag-end", self.end)
        self.add_controller(g)
        self.set_cursor_from_name("grab")
        self._view = (1.0, 0.0, 0.0)

    # geometry
    def bounds(self):
        xs = [m.x for m in self.mons] + [m.x + m.w for m in self.mons]
        ys = [m.y for m in self.mons] + [m.y + m.h for m in self.mons]
        return min(xs), min(ys), max(xs), max(ys)

    def view(self, w, h):
        if self.drag:  # keep the scale steady while dragging
            return self._view
        x1, y1, x2, y2 = self.bounds()
        pad = 24
        s = min((w - 2 * pad) / max(1, x2 - x1), (h - 2 * pad) / max(1, y2 - y1))
        ox = (w - (x2 - x1) * s) / 2 - x1 * s
        oy = (h - (y2 - y1) * s) / 2 - y1 * s
        self._view = (s, ox, oy)
        return self._view

    def hit(self, px, py):
        s, ox, oy = self._view
        for m in reversed(self.mons):
            if m.x * s + ox <= px <= (m.x + m.w) * s + ox and m.y * s + oy <= py <= (m.y + m.h) * s + oy:
                return m
        return None

    # drawing
    def draw(self, area, cr, w, h):
        s, ox, oy = self.view(w, h)
        for m in self.mons:
            x, y, mw, mh = m.x * s + ox, m.y * s + oy, m.w * s, m.h * s
            prim = m.name == self.primary
            r = 8
            cr.new_sub_path()
            cr.arc(x + mw - r, y + r, r, -math.pi / 2, 0)
            cr.arc(x + mw - r, y + mh - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + mh - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()
            if prim:
                cr.set_source_rgba(0.21, 0.52, 0.89, 0.85)
            else:
                cr.set_source_rgba(0.5, 0.5, 0.55, 0.45)
            cr.fill_preserve()
            cr.set_line_width(2 if self.drag and self.drag[0] is m else 1)
            cr.set_source_rgba(1, 1, 1, 0.8 if self.drag and self.drag[0] is m else 0.35)
            cr.stroke()
            cr.set_source_rgba(1, 1, 1, 0.95)
            cr.select_font_face("Sans", 0, 1)
            cr.set_font_size(max(11, min(18, mh / 7)))
            title = m.name + ("  ★ primary" if prim else "")
            ext = cr.text_extents(title)
            cr.move_to(x + (mw - ext.width) / 2, y + mh / 2 - 4)
            cr.show_text(title)
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(max(10, min(13, mh / 9)))
            sub = m.label
            ext = cr.text_extents(sub)
            cr.set_source_rgba(1, 1, 1, 0.75)
            cr.move_to(x + (mw - ext.width) / 2, y + mh / 2 + 14)
            cr.show_text(sub)

    # dragging
    def begin(self, g, px, py):
        m = self.hit(px, py)
        if m:
            self.drag = (m, m.x, m.y)
            self.mons.remove(m)
            self.mons.append(m)  # draw on top
            self.set_cursor_from_name("grabbing")

    def update(self, g, dx, dy):
        if not self.drag:
            return
        m, x0, y0 = self.drag
        s = self._view[0]
        m.x, m.y = x0 + dx / s, y0 + dy / s
        self.queue_draw()

    def end(self, g, dx, dy):
        if not self.drag:
            return
        m = self.drag[0]
        self.snap(m)
        self.drag = None
        self.set_cursor_from_name("grab")
        self.normalize()
        self.queue_draw()
        self.on_change()

    def snap(self, m):
        others = [o for o in self.mons if o is not m]
        if not others:
            m.x, m.y = 0, 0
            return
        best = None
        for o in others:
            # candidate spots: each side of o, aligned top / centre / bottom (or left / centre / right)
            ys = [o.y, o.y + (o.h - m.h) / 2, o.y + o.h - m.h]
            xs = [o.x, o.x + (o.w - m.w) / 2, o.x + o.w - m.w]
            cands = [(o.x + o.w, y) for y in ys] + [(o.x - m.w, y) for y in ys]
            cands += [(x, o.y + o.h) for x in xs] + [(x, o.y - m.h) for x in xs]
            for cx, cy in cands:
                test = Mon(m.name, cx, cy, m.w, m.h, "")
                if any(overlaps(test, k) for k in others):
                    continue
                d = math.hypot(cx - m.x, cy - m.y)
                if best is None or d < best[0]:
                    best = (d, cx, cy)
        if best:
            m.x, m.y = best[1], best[2]

    def normalize(self):
        x1, y1, _, _ = self.bounds()
        for m in self.mons:
            m.x, m.y = int(round(m.x - x1)), int(round(m.y - y1))

    # helpers for the buttons
    def line_up(self, align="top"):
        """Place monitors side by side in their current left-to-right order."""
        order = sorted(self.mons, key=lambda m: (m.x, m.y))
        hmax = max(m.h for m in order)
        x = 0
        for m in order:
            m.x = x
            m.y = 0 if align == "top" else (hmax - m.h) / 2 if align == "center" else hmax - m.h
            x += m.w
        self.normalize()
        self.queue_draw()
        self.on_change()

    def swap(self):
        """Reverse the left-to-right order."""
        order = sorted(self.mons, key=lambda m: (m.x, m.y))
        tops = {m.name: m.y for m in order}
        x = 0
        for m in reversed(order):
            m.x, m.y = x, tops[m.name]
            x += m.w
        self.normalize()
        self.queue_draw()
        self.on_change()

    def gaps(self):
        """Monitors not touching any other (the cursor couldn't reach them)."""
        if len(self.mons) < 2:
            return []
        return [m.name for m in self.mons if not any(touches(m, o) for o in self.mons if o is not m)]
