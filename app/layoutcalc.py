"""Monitor layout maths: snapping a dragged monitor to its neighbours, lining up, swapping, finding gaps.
Pure Python, used by the Qt Monitors page."""

import math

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


def bounds(mons):
    xs = [m.x for m in mons] + [m.x + m.w for m in mons]
    ys = [m.y for m in mons] + [m.y + m.h for m in mons]
    return min(xs), min(ys), max(xs), max(ys)


def snap(mons, m):
    others = [o for o in mons if o is not m]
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


def normalize(mons):
    x1, y1, _, _ = bounds(mons)
    for m in mons:
        m.x, m.y = int(round(m.x - x1)), int(round(m.y - y1))


def line_up(mons, align="top"):
    """Side by side in their current left-to-right order."""
    order = sorted(mons, key=lambda m: (m.x, m.y))
    hmax = max(m.h for m in order)
    x = 0
    for m in order:
        m.x = x
        m.y = 0 if align == "top" else (hmax - m.h) / 2 if align == "center" else hmax - m.h
        x += m.w
    normalize(mons)


def swap(mons):
    """Reverse the left-to-right order."""
    order = sorted(mons, key=lambda m: (m.x, m.y))
    tops = {m.name: m.y for m in order}
    x = 0
    for m in reversed(order):
        m.x, m.y = x, tops[m.name]
        x += m.w
    normalize(mons)


def gaps(mons):
    """Monitors not touching any other (the cursor couldn't reach them)."""
    if len(mons) < 2:
        return []
    return [m.name for m in mons if not any(touches(m, o) for o in mons if o is not m)]
