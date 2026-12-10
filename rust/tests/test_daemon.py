"""Run the Rust --daemon against a fake Hyprland (control socket logs commands; event socket sends events)."""
import json, os, socket, subprocess, sys, threading, time, tempfile
BIN = sys.argv[1:]
root = tempfile.mkdtemp(); run = os.path.join(root, "run"); home = os.path.join(root, "home")
os.makedirs(os.path.join(run, "hypr", "fake")); os.makedirs(os.path.join(home, ".config/hyprsidius"))
cfg = {"rules": [{"class": "foo", "enabled": True, "mode": "float", "on_open": True, "size": True, "w": 800, "h": 600,
                  "position": "center", "id": "r1"}], "tray": False}
json.dump(cfg, open(os.path.join(home, ".config/hyprsidius/sizes.json"), "w"))
client = {"address": "0xabc", "class": "foo", "title": "Foo", "pid": 1, "floating": True, "fullscreen": False,
          "size": [400, 300], "at": [10, 10], "workspace": {"id": 1, "name": "1"}, "monitor": 0, "pinned": False}
mon = [{"id": 0, "name": "DP-1", "x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 1, "transform": 0,
        "focused": True, "reserved": [0, 0, 0, 0], "activeWorkspace": {"id": 1, "name": "1"}}]
log = []
def ctl():
    p = os.path.join(run, "hypr", "fake", ".socket.sock"); s = socket.socket(socket.AF_UNIX); s.bind(p); s.listen(64)
    while True:
        c, _ = s.accept(); cmd = c.recv(65536).decode(); log.append(cmd)
        w = cmd[2:] if cmd.startswith("j/") else cmd
        out = {"clients": [client], "monitors": mon, "workspaces": [], "activewindow": client, "version": {"tag": "v0.53"}}.get(w.split()[0] if w else "", "ok")
        if w.startswith("getoption"): out = {}
        c.sendall((json.dumps(out) if not isinstance(out, str) else out).encode()); c.close()
ev = []
def evsock():
    p = os.path.join(run, "hypr", "fake", ".socket2.sock"); s = socket.socket(socket.AF_UNIX); s.bind(p); s.listen(4)
    c, _ = s.accept(); ev.append(c)
threading.Thread(target=ctl, daemon=True).start(); threading.Thread(target=evsock, daemon=True).start()
time.sleep(0.3)
env = dict(os.environ, HOME=home, XDG_CONFIG_HOME=os.path.join(home, ".config"), XDG_RUNTIME_DIR=run,
           HYPRLAND_INSTANCE_SIGNATURE="fake", HYPRSIDIUS_APP_DIR="/home/claude/hyprsidius/app")
p = subprocess.Popen(BIN + ["--daemon"], env=env)
time.sleep(1.5)
print("pidfile:", os.path.exists(os.path.join(run, "hyprsidius.pid")))
ev[0].sendall(b"openwindow>>abc,1,foo,Foo\n")
time.sleep(1.0)
hits = [l for l in log if "abc" in l and ("resize" in l or "move" in l or "batch" in l)]
print("dispatches for the window:", len(hits)); print("\n".join(h[:200] for h in hits[:3]))
r = subprocess.run(BIN + ["--daemon"], env=env, capture_output=True, text=True); print("second:", r.stdout.strip())
os.kill(p.pid, 36)  # service off: tray is off too, so the process ends
try: p.wait(3); print("exited", p.returncode, "pidfile:", os.path.exists(os.path.join(run, "hyprsidius.pid")))
except subprocess.TimeoutExpired: print("STILL RUNNING"); p.kill()
print(open(os.path.join(run, "hyprsidius-daemon.log")).read()[-400:] if os.path.exists(os.path.join(run, "hyprsidius-daemon.log")) else "no log")
