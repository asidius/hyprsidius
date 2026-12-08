#!/usr/bin/env python3
"""mvpnd: root service behind the mvpn GUI.

Listens on /run/mvpn/mvpn.sock (one JSON request per connection). Only root and
members of the wheel group may talk to it. All privileged work is delegated to
/usr/local/bin/mvpn so the GUI never needs sudo or a terminal.
"""
import grp
import json
import os
import pwd
import re
import shlex
import socket
import socketserver
import struct
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

VERSION = "2.2"
SOCK_DIR = "/run/mvpn"
SOCK = f"{SOCK_DIR}/mvpn.sock"
ETC = "/etc/mvpn"
MVPN = "/usr/local/bin/mvpn"
IFACE = "mvpn0"
ADMIN_GROUPS = {"wheel"}

lock = threading.Lock()
exit_info = {"data": None, "ts": 0.0, "relay": None}
svc_cache = {"ts": 0.0, "data": {}}
relay_cache = {"mtime": None, "data": []}


def mvpn(args, env=None, timeout=120):
    e = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/bin:/usr/sbin", "LANG": "C.UTF-8"}
    for k in ("HTTPS_PROXY", "https_proxy", "SSL_CERT_FILE", "CURL_CA_BUNDLE"):
        if k in os.environ:
            e[k] = os.environ[k]
    e.update(env or {})
    try:
        p = subprocess.run([MVPN, *args], capture_output=True, text=True, env=e,
                           timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"ok": False, "out": "Timed out", "stdout": ""}
    out = "\n".join(l.removeprefix("mvpn: ") for l in (p.stdout + p.stderr).strip().splitlines())
    return {"ok": p.returncode == 0, "out": out, "stdout": p.stdout}


def kv(path):
    d = {}
    try:
        with open(path) as f:
            for line in f:
                k, sep, v = line.strip().partition("=")
                if sep and k.isidentifier():
                    try:
                        d[k] = (shlex.split(v) or [""])[0]
                    except ValueError:
                        d[k] = v
    except OSError:
        pass
    return d


def lines(path):
    try:
        with open(path) as f:
            return [l.strip() for l in f if l.strip() and not l.lstrip().startswith("#")]
    except OSError:
        return []


def services():
    if time.monotonic() - svc_cache["ts"] > 5:
        def q(*a):
            try:
                return subprocess.run(["systemctl", *a], capture_output=True, text=True, timeout=5).stdout.strip()
            except Exception:
                return ""
        svc_cache["data"] = {
            "autoconnect": q("is-enabled", "mvpn.service") == "enabled",
            "splitd": q("is-active", "mvpn-splitd.service") == "active",
        }
        svc_cache["ts"] = time.monotonic()
    return svc_cache["data"]


def wg_peer():
    try:
        out = subprocess.run(["wg", "show", IFACE, "dump"], capture_output=True, text=True, timeout=5).stdout.splitlines()
        f = out[1].split("\t")
        return {"handshake": int(f[4]), "rx": int(f[5]), "tx": int(f[6])}
    except Exception:
        return {"handshake": 0, "rx": 0, "tx": 0}


CG = "/sys/fs/cgroup"


def cgroup_members(mode):
    """{app name: process count} currently in the split-tunnel group for this mode."""
    out = {}
    try:
        with open(f"{CG}/mvpn-{mode}/cgroup.procs") as f:
            pids = [l.strip() for l in f if l.strip()]
    except OSError:
        return out
    for pid in pids:
        try:
            with open(f"/proc/{pid}/comm") as f:
                name = f.read().strip()
        except OSError:
            continue
        out[name] = out.get(name, 0) + 1
    return out


def active_entries(mode):
    """{list entry: running process count} from the split watcher's state."""
    try:
        with open(f"{SOCK_DIR}/splitd.json") as f:
            tr = json.load(f).get("tracked", {})
    except (OSError, ValueError):
        return {}
    out = {}
    for pid, v in tr.items():
        if v and v[0] == mode and v[1] and os.path.exists(f"/proc/{pid}"):
            out[v[1]] = out.get(v[1], 0) + 1
    return out


lat_cache = {"ts": 0.0, "data": {}}
WG_MARK = 0x6d76


def latency():
    """Ping one server per city (outside the tunnel) -> {location: ms}."""
    if time.time() - lat_cache["ts"] < 300 and lat_cache["data"]:
        return {"ok": True, "data": lat_cache["data"]}
    r = relays()
    if not r["ok"]:
        return r
    per = {}
    for rl in r["data"]:
        if rl.get("ip"):
            per.setdefault(rl["location"], rl["ip"])

    def ping(item):
        loc, ip = item
        try:
            p = subprocess.run(["ping", "-n", "-q", "-c", "2", "-i", "0.2", "-W", "1", "-m", str(WG_MARK), ip],
                               capture_output=True, text=True, timeout=5)
            m = re.search(r"= [\d.]+/([\d.]+)/", p.stdout)
            return loc, round(float(m.group(1))) if m else None
        except Exception:
            return loc, None
    with ThreadPoolExecutor(32) as ex:
        res = dict(ex.map(ping, per.items()))
    data = {k: v for k, v in res.items() if v is not None}
    lat_cache.update(ts=time.time(), data=data)
    return {"ok": True, "data": data}


def fetch_exit(cgroup=None):
    def join():
        if cgroup:
            with open(f"{CG}/{cgroup}/cgroup.procs", "w") as f:
                f.write(str(os.getpid()))
    try:
        p = subprocess.run(["curl", "-s", "--max-time", "8", "--noproxy", "*", "https://am.i.mullvad.net/json"],
                           capture_output=True, text=True, timeout=12, preexec_fn=join)
        d = json.loads(p.stdout)
        return {"ip": d.get("ip"), "mullvad": bool(d.get("mullvad_exit_ip")), "country": d.get("country")}
    except Exception:
        return {"ip": None, "mullvad": None, "country": None}


def split_test():
    mode = kv(f"{ETC}/settings").get("MODE", "exclude")
    if not os.path.exists(f"/sys/class/net/{IFACE}"):
        return {"ok": False, "out": "Connect the VPN first, then run the test."}
    os.makedirs(f"{CG}/mvpn-{mode}", exist_ok=True)
    listed = fetch_exit(f"mvpn-{mode}")
    normal = fetch_exit(None)
    return {"ok": True, "data": {"mode": mode, "listed": listed, "normal": normal}}


def run(cmd, timeout=10):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (p.stdout + p.stderr).strip()
    except Exception as e:
        return f"({e})"


def mask(ip):
    if not ip:
        return ip
    return re.sub(r"\.\d+$", ".x", ip) if "." in ip else re.sub(r":[0-9a-f]*$", ":x", ip)


def diagnostics():
    st = status()
    mode = st["mode"]
    entries = st["apps"][mode]
    out = [f"mvpn diagnostics  daemon={VERSION}  {time.strftime('%Y-%m-%d %H:%M:%S')}",
           "splitd file: " + run(["grep", "-m1", "-o", "VERSION = .*", "/usr/local/lib/mvpn/mvpn-splitd.py"]),
           "kernel: " + run(["uname", "-r"]),
           "desktop launcher env: " + run(["sh", "-c", "loginctl show-session $(loginctl list-sessions --no-legend | awk 'NR==1{print $1}') -p Type -p Desktop 2>/dev/null"]),
           f"connected={st['connected']} mode={mode} lockdown={st['lockdown']} lan={st['lan']} relay={st.get('relay')}",
           "services: " + run(["systemctl", "is-active", "mvpnd", "mvpn-splitd", "mvpn-watchdog.timer"]).replace("\n", " "),
           "", "== app list (" + mode + ")"] + entries
    out += ["", "== processes matching listed apps (pid, cgroup, exe)"]
    keys = []
    for e in entries:
        if e.startswith("flatpak:"):
            keys.append(e[8:].lower())
        else:
            keys.append(os.path.basename(e.rstrip("/")).lower())
    keys += ["discord"]
    for d in sorted(os.listdir("/proc"), key=lambda x: int(x) if x.isdigit() else 0):
        if not d.isdigit():
            continue
        try:
            exe = os.readlink(f"/proc/{d}/exe")
            with open(f"/proc/{d}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode(errors="replace")[:160]
            with open(f"/proc/{d}/cgroup") as f:
                lines = f.read().splitlines()
            cg = [l[3:] for l in lines if l.startswith("0::")][0]
            nc = [l.split(":", 2)[2] for l in lines if "net_cls" in l.split(":")[1].split(",")]
            cg += "  net_cls=" + (nc[0] if nc else "-")
        except Exception:
            continue
        hay = (exe + " " + cmd).lower()
        if any(k and k in hay for k in keys):
            out.append(f"{d:>7}  {cg}  {exe}  | {cmd}")
    out += ["", "== sockets of those apps (ss --cgroup)"]
    ss = run(["ss", "-tuanpe", "--cgroup"], timeout=15).splitlines()
    out += [l for l in ss if any(k and k in l.lower() for k in keys)][:60] or ["(none)"]
    out += ["", "== mvpn group members"] + [f"{k}: {v}" for k, v in st.get("active", {}).items()]
    out += ["", "== splitd log", run(["journalctl", "-u", "mvpn-splitd", "-n", "60", "--no-pager", "-o", "short-iso"])]
    out += ["", "== ip rule", run(["ip", "rule"]), "", "== ip -6 rule", run(["ip", "-6", "rule"])]
    out += ["", "== route table 51820", run(["ip", "route", "show", "table", "51820"])]
    out += ["", "== sysctl", run(["sysctl", "net.ipv4.conf.all.src_valid_mark", "net.ipv4.conf.all.rp_filter",
                                  "net.ipv4.conf.default.rp_filter"])]
    out += ["", "== nft mvpn", run(["nft", "list", "table", "inet", "mvpn"])]
    out += ["", "== other firewalls", run(["sh", "-c", "nft list tables; systemctl is-active firewalld ufw nftables 2>/dev/null"])]
    if st["connected"]:
        t = split_test()["data"]
        for k in ("listed", "normal"):
            t[k]["ip"] = t[k]["ip"] if t[k].get("mullvad") else mask(t[k].get("ip"))
        out += ["", "== split test", json.dumps(t)]
    return "\n".join(out)


def relay_state():
    try:
        with open(f"{ETC}/state") as f:
            host, loc, ip = f.read().strip().split("|")
        return {"hostname": host, "location": loc, "ip": ip}
    except Exception:
        return None


def status():
    s = kv(f"{ETC}/settings")
    dev = kv(f"{ETC}/device")
    connected = os.path.exists(f"/sys/class/net/{IFACE}")
    st = {
        "logged_in": bool(dev.get("DEVICE_ID")),
        "device": dev.get("DEVICE_NAME", ""),
        "device_id": dev.get("DEVICE_ID", ""),
        "connected": connected,
        "mode": s.get("MODE", "exclude"),
        "lockdown": s.get("LOCKDOWN", "off") == "on",
        "lan": s.get("LAN", "on") == "on",
        "relay_filter": s.get("RELAY", ""),
        "apps": {m: lines(f"{ETC}/apps.{m}") for m in ("exclude", "include")},
        "split": lines(f"{ETC}/split.list"),
        "busy": lock.locked(),
        "active": cgroup_members(s.get("MODE", "exclude")),
        "active_entries": active_entries(s.get("MODE", "exclude")),
        "since": 0,
        "relay": None, "exit": None, "handshake": 0, "rx": 0, "tx": 0,
        "now": time.time(),
    }
    st.update(services())
    if connected:
        st["relay"] = relay_state()
        try:
            st["since"] = os.stat(f"{ETC}/state").st_mtime
        except OSError:
            pass
        st.update(wg_peer())
        if st["relay"] and exit_info["relay"] == st["relay"]["hostname"]:
            st["exit"] = exit_info["data"]
    return st


def exit_loop():
    """Verify the real exit IP through the tunnel (shown in the GUI)."""
    while True:
        time.sleep(3)
        r = relay_state() if os.path.exists(f"/sys/class/net/{IFACE}") else None
        if not r:
            exit_info.update(data=None, relay=None)
            continue
        if exit_info["relay"] == r["hostname"] and time.time() - exit_info["ts"] < 60:
            continue
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open("https://am.i.mullvad.net/json", timeout=8) as resp:
                d = json.load(resp)
            exit_info.update(relay=r["hostname"], ts=time.time(), data={
                k: d.get(k) for k in ("ip", "country", "city", "mullvad_exit_ip", "mullvad_exit_ip_hostname")})
        except Exception:
            pass


def relays():
    p = f"{ETC}/relays.json"
    try:
        m = os.stat(p).st_mtime
    except OSError:
        m = None
    if m is None or m != relay_cache["mtime"] or not relay_cache["data"]:
        r = mvpn(["_relays"])
        if not r["ok"]:
            return {"ok": False, "out": r["out"]}
        try:
            relay_cache["data"] = json.loads(r["stdout"])
            relay_cache["mtime"] = os.stat(p).st_mtime
        except (ValueError, OSError) as e:
            return {"ok": False, "out": f"relay list unreadable: {e}"}
    return {"ok": True, "data": relay_cache["data"]}


def json_out(r):
    if not r["ok"]:
        return r
    try:
        return {"ok": True, "data": json.loads(r["stdout"])}
    except ValueError:
        return {"ok": False, "out": r["out"] or "bad response from Mullvad"}


def digits(v):
    v = re.sub(r"\D", "", str(v or ""))
    if len(v) != 16:
        raise ValueError("Account number must be 16 digits")
    return v


def handle(req):
    op = req.get("op")
    if op == "status":
        return {"ok": True, "data": status()}
    if op == "relays":
        return relays()
    if op == "latency":
        if req.get("force"):
            lat_cache["ts"] = 0
        return latency()
    if op == "diagnostics":
        return {"ok": True, "data": diagnostics()}
    if op == "split_test":
        return split_test()
    if op == "account":
        return json_out(mvpn(["_account"], timeout=30))
    if op == "devices":
        env = {"MVPN_ACCOUNT": digits(req["account"])} if req.get("account") else {}
        return json_out(mvpn(["_devices"], env=env, timeout=30))

    if op == "shutdown":
        return shutdown()
    if op == "resume":
        return resume()

    # mutating operations: one at a time
    if not lock.acquire(timeout=180):
        return {"ok": False, "out": "Busy, try again"}
    try:
        if op == "login":
            return mvpn(["login"], env={"MVPN_ACCOUNT": digits(req.get("account"))})
        if op == "revoke":
            env = {"MVPN_ACCOUNT": digits(req["account"])} if req.get("account") else {}
            return mvpn(["_revoke", str(req.get("id", ""))], env=env)
        if op == "logout":
            return mvpn(["logout"])
        if op == "connect":
            f = str(req.get("filter", ""))
            if not re.fullmatch(r"[a-z0-9-]*", f):
                raise ValueError("bad location")
            return mvpn(["connect", f])
        if op == "disconnect":
            return mvpn(["disconnect"])
        if op == "update":
            relay_cache["data"] = []
            return mvpn(["update"])
        if op == "set":
            key, val = req.get("key"), req.get("value")
            allowed = {"mode": ("exclude", "include"), "lockdown": ("on", "off"),
                       "lan": ("on", "off"), "autoconnect": ("on", "off")}
            if key not in allowed or val not in allowed[key]:
                raise ValueError("bad setting")
            svc_cache["ts"] = 0
            return mvpn([key, val])
        if op in ("app_add", "app_del"):
            v = str(req.get("value", ""))
            if not (v.startswith("/") or re.fullmatch(r"flatpak:[A-Za-z0-9._-]+", v)):
                raise ValueError("bad app path")
            return mvpn(["app", "add" if op == "app_add" else "del", v])
        if op in ("split_add", "split_del"):
            v = str(req.get("value", "")).strip()
            if not re.fullmatch(r"[A-Za-z0-9.:/-]+", v) or v.startswith("-"):
                raise ValueError("bad address")
            return mvpn(["split", "add" if op == "split_add" else "del", v])
        return {"ok": False, "out": f"unknown op {op}"}
    finally:
        lock.release()


RESUME = f"{ETC}/resume"


def systemctl(*a, timeout=60):
    try:
        subprocess.run(["systemctl", *a], capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        pass


def shutdown():
    """App closed: disconnect, then stop mvpnd and with it the split watcher and
    health check. Remembers whether the VPN was on so opening the app restores it."""
    if not lock.acquire(timeout=60):
        return {"ok": False, "out": "Busy, try again"}
    try:
        was = os.path.exists(f"/sys/class/net/{IFACE}")
        if was:
            with open(RESUME, "w") as f:
                f.write("1\n")
        else:
            try:
                os.unlink(RESUME)
            except FileNotFoundError:
                pass
        systemctl("stop", "mvpn.service")
        r = mvpn(["disconnect"]) if os.path.exists(f"/sys/class/net/{IFACE}") else {"ok": True, "out": ""}
    finally:
        lock.release()

    def stop_self():
        time.sleep(0.5)          # let the reply reach the app first
        systemctl("stop", "--no-block", "mvpnd.service")
    threading.Thread(target=stop_self, daemon=True).start()
    return {"ok": True, "out": r.get("out", ""), "was_connected": was}


def resume():
    """App opened: reconnect if the VPN was on when it was last closed."""
    if not os.path.exists(RESUME):
        return {"ok": True, "resumed": False}
    try:
        os.unlink(RESUME)
    except OSError:
        pass
    if os.path.exists(f"/sys/class/net/{IFACE}"):
        return {"ok": True, "resumed": False}
    if not lock.acquire(timeout=60):
        return {"ok": False, "out": "Busy, try again"}
    try:
        r = mvpn(["connect"])
    finally:
        lock.release()
    return {"ok": r["ok"], "out": r["out"], "resumed": True}


def allowed(uid):
    if uid == 0:
        return True
    try:
        pw = pwd.getpwuid(uid)
        names = set()
        for g in os.getgrouplist(pw.pw_name, pw.pw_gid):
            try:
                names.add(grp.getgrgid(g).gr_name)
            except KeyError:
                pass
        return bool(names & ADMIN_GROUPS)
    except KeyError:
        return False


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        cred = self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        _, uid, _ = struct.unpack("3i", cred)
        if not allowed(uid):
            resp = {"ok": False, "out": "Permission denied: your user must be in the 'wheel' group"}
        else:
            try:
                resp = handle(json.loads(self.rfile.readline(65536) or b"{}"))
            except Exception as e:
                resp = {"ok": False, "out": str(e)}
        self.wfile.write((json.dumps(resp) + "\n").encode())


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def main():
    os.makedirs(SOCK_DIR, mode=0o755, exist_ok=True)
    if os.environ.get("LISTEN_FDS") == "1" and os.environ.get("LISTEN_PID") == str(os.getpid()):
        # socket-activated: systemd owns /run/mvpn/mvpn.sock and hands us fd 3
        srv = Server(SOCK, Handler, bind_and_activate=False)
        srv.socket.close()
        srv.socket = socket.socket(fileno=3)
    else:
        try:
            os.unlink(SOCK)
        except FileNotFoundError:
            pass
        srv = Server(SOCK, Handler)
        os.chmod(SOCK, 0o666)   # access is enforced per-request via SO_PEERCRED
    # make sure the split watcher and health check run alongside us
    systemctl("start", "--no-block", "mvpn-splitd.service", "mvpn-watchdog.timer")
    threading.Thread(target=exit_loop, daemon=True).start()
    print("mvpnd listening", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
