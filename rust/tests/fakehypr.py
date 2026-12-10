"""A fake Hyprland control socket, shared by the Python and Rust builds under test."""
import json, os, socket, threading
def serve(runtime, data):
    d = os.path.join(runtime, "hypr", "fake"); os.makedirs(d, exist_ok=True)
    p = os.path.join(d, ".socket.sock")
    if os.path.exists(p): os.unlink(p)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.bind(p); s.listen(64)
    def reply(cmd):
        w = cmd[2:] if cmd.startswith("j/") else cmd
        for k, v in data.items():
            if w == k or w.startswith(k + " "):
                return json.dumps(v) if not isinstance(v, str) else v
        if w.startswith("getoption"):
            return json.dumps(data.get("_opt", {}).get(w.split()[-1], {}))
        return "ok"
    def loop():
        while True:
            c, _ = s.accept()
            try:
                cmd = c.recv(65536).decode()
                c.sendall(reply(cmd).encode())
            finally:
                c.close()
    threading.Thread(target=loop, daemon=True).start()
    return p
