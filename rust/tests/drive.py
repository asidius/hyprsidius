"""Drive the Rust window in Xvfb: steps like click:x,y wheel:x,y,n key:name type:text shot:file sleep:s"""
import os, subprocess, sys, time
from Xlib import X, XK, display
from Xlib.ext import xtest
page, osk = sys.argv[1], sys.argv[2]
steps = sys.argv[3:]
src = open("/home/claude/hyprsidius/rust/tests/pagesparity.py").read().split("IGNORE_KEYS")[0]
exec(src)
env = setup(osk)
env.update(HS_DEBUG="1", DISPLAY=":99", SLINT_BACKEND=os.environ.get("BK", "winit-software"))
x = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "1280x860x24"], stderr=subprocess.DEVNULL)
time.sleep(1)
p = subprocess.Popen([RUST, "--page", page], env=env, stderr=open("/tmp/dt/win.err", "w"))
time.sleep(3.5)
d = display.Display(":99")
for w in d.screen().root.query_tree().children:
    a = w.get_attributes()
    if a.map_state == X.IsViewable:
        w.set_input_focus(X.RevertToParent, X.CurrentTime); d.sync()
def move(a, b): xtest.fake_input(d, X.MotionNotify, x=a, y=b); d.sync(); time.sleep(0.05)
def btn(n, down): xtest.fake_input(d, X.ButtonPress if down else X.ButtonRelease, n); d.sync(); time.sleep(0.05)
def key(name, down):
    kc = d.keysym_to_keycode(XK.string_to_keysym(name)); xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, kc); d.sync()
for s in steps:
    k, _, a = s.partition(":")
    if k == "click": a1, b1 = map(int, a.split(",")); move(a1, b1); btn(1, True); btn(1, False); time.sleep(0.5)
    elif k == "drag":
        a1, b1, a2, b2 = map(int, a.split(",")); move(a1, b1); btn(1, True)
        for i in range(1, 11): move(a1 + (a2 - a1) * i // 10, b1 + (b2 - b1) * i // 10)
        btn(1, False); time.sleep(0.6)
    elif k == "wheel":
        a1, b1, n = map(int, a.split(",")); move(a1, b1)
        for _ in range(abs(n)): b = 5 if n > 0 else 4; btn(b, True); btn(b, False); time.sleep(0.03)
        time.sleep(0.5)
    elif k == "key":
        parts = a.split("+")
        for q in parts: key(q, True)
        for q in reversed(parts): key(q, False)
        time.sleep(0.4)
    elif k == "type":
        for ch in a: key(ch, True); key(ch, False); time.sleep(0.02)
        time.sleep(0.4)
    elif k == "shot": subprocess.run(["import", "-window", "root", a], env=env)
    elif k == "sleep": time.sleep(float(a))
p.kill(); x.kill()
err = open("/tmp/dt/win.err").read().replace("Error watching for xdg desktop settings: Failed to connect to address `unix:path=/tmp/audit/pg/run/bus`: No such file or directory (os error 2)\n", "")
print(err[-2000:])
print(open(env["HOME"] + "/.config/hyprsidius/sizes.json").read()[:300] if "cfg" in os.environ else "")
