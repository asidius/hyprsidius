"""Run the Rust --daemon against a fake Hyprland (control socket logs commands; event socket sends events)."""
import json, os, socket, subprocess, sys, threading, time, tempfile
BIN = sys.argv[1:]
root = tempfile.mkdtemp(); run = os.path.join(root, "run"); home = os.path.join(root, "home")
os.makedirs(os.path.join(run, "hypr", "fake")); os.makedirs(os.path.join(home, ".config/hyprsidius"))
cfg = {"rules": [{"class": "foo", "enabled": True, "mode": "float", "on_open": True, "size": True, "w": 800, "h": 600,
                  "position": "center", "id": "r1"}], "tray": True}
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
    while True:
        c, _ = s.accept(); ev.append(c)
threading.Thread(target=ctl, daemon=True).start(); threading.Thread(target=evsock, daemon=True).start()
time.sleep(0.3)
env = dict(os.environ, HOME=home, XDG_CONFIG_HOME=os.path.join(home, ".config"), XDG_RUNTIME_DIR=run,
           HYPRLAND_INSTANCE_SIGNATURE="fake", HYPRSIDIUS_APP_DIR="/home/claude/hyprsidius/app")
p = subprocess.Popen(BIN + ["--daemon"], env=env)
time.sleep(2)
w = subprocess.Popen(["/usr/bin/python3.12", "/tmp/dt/watcher.py"], stdout=subprocess.PIPE, text=True)
time.sleep(1.5)
pf = lambda n: open(os.path.join(run, n)).read() if os.path.exists(os.path.join(run, n)) else None
print("service pid", pf("hyprsidius.pid"), "tray pid", pf("hyprsidius-tray.pid"), "proc", p.pid)
os.kill(p.pid, 36); time.sleep(1)
print("after service off: alive", p.poll() is None, "service", pf("hyprsidius.pid"), "tray", pf("hyprsidius-tray.pid"))
r = subprocess.run(BIN + ["--daemon"], env=env); time.sleep(1.5)
print("after --daemon again: service", pf("hyprsidius.pid"), "procs", subprocess.run(["pgrep","-fc","hyprsidius --"],capture_output=True,text=True).stdout.strip())
os.kill(p.pid, 38); time.sleep(1)
print("after tray off: alive", p.poll() is None, "tray", pf("hyprsidius-tray.pid"))
os.kill(p.pid, 15); p.wait(3); print("exit", p.returncode); w.kill()
