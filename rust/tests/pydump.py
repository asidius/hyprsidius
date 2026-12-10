"""Python twin of `hyprsidius --dump-page`: print a page's sections, then for each `id=json` action the result and
the page after it, as JSON lines."""
import json, sys, os
sys.path.insert(0, "/home/claude/hyprsidius/app")
from qt import pages as P

class Ctx:
    def __init__(self): self.toasts = []
    def toast(self, m):
        if m: self.toasts.append(str(m))
    def dirty(self, k=None): pass
    def later(self, ms, fn): fn() if os.environ.get("HS_WAIT") else None
    def bg(self, work, done):
        if os.environ.get("HS_WAIT"): done(work())
    def job(self): pass
    def restyle(self): pass
    def check_updates(self, quiet=True): pass

key, acts = sys.argv[1], sys.argv[2:]
ctx = Ctx()
p = P.make(key, ctx)
def secs():
    return p.sections()
print(json.dumps(secs()))
for a in acts:
    rid, _, val = a.partition("=")
    try: v = json.loads(val) if val else ""
    except ValueError: v = val
    r = p.act(rid, v) or {}
    if isinstance(r, tuple): r = {"toast": r[0], "reload": r[1]}
    if r.get("toast"): ctx.toasts.append(r["toast"])
    print(json.dumps({"result": r, "toasts": ctx.toasts}))
    ctx.toasts = []
    print(json.dumps(secs()))
