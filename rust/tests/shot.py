"""Open the Rust window on a page in Xvfb (fake Hyprland, test config) and save a screenshot."""
import os, subprocess, sys, time
sys.path.insert(0, "/home/claude/hyprsidius/rust/tests")
sys.argv = [sys.argv[0]] + sys.argv[1:]
page = sys.argv[1] if len(sys.argv) > 1 else "windows"
out = sys.argv[2] if len(sys.argv) > 2 else f"/tmp/dt/{page}.png"
osk = sys.argv[3] if len(sys.argv) > 3 else "cachyos-hyprland"
backend = os.environ.get("BK", "winit-software")
src = open("/home/claude/hyprsidius/rust/tests/pagesparity.py").read().split("IGNORE_KEYS")[0]
exec(src)
env = setup(osk)
env.update(DISPLAY=":99", SLINT_BACKEND=backend)
env.pop("WAYLAND_DISPLAY", None)
x = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "1280x860x24"], stderr=subprocess.DEVNULL)
time.sleep(1)
p = subprocess.Popen([RUST, "--page", page], env=env, stderr=open("/tmp/dt/win.err", "w"))
time.sleep(float(os.environ.get("WAIT", "4")))
for k in os.environ.get("KEYS", "").split(","):
    if k: subprocess.run(["xdotool", "key", k], env=env); time.sleep(0.6)
subprocess.run(["import", "-window", "root", out], env=env)
p.kill(); x.kill()
print(open("/tmp/dt/win.err").read()[-1500:])
