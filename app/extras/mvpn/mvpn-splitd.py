#!/usr/bin/env python3
"""mvpn-splitd: Windows-style split tunneling by executable path.

Listens to kernel process events (netlink proc connector) and keeps matching
apps (and everything they start) in the mvpn-exclude / mvpn-include cgroups.

Lists: /etc/mvpn/apps.exclude, /etc/mvpn/apps.include
  /abs/path/binary      exact executable (or script)
  /abs/dir/             everything under that folder
  flatpak:app.id        a Flatpak app

No app restarts needed. Routing is decided by a net_cls class id, which the
kernel re-stamps on every socket a process already has open when it moves
(cgroup v2 only tags a socket once, at creation, which is why running apps used
to stay on the old route). When an app moves in or out while the VPN is up:
  - UDP (voice, games): its conntrack/NAT entries are dropped, so the very next
    packet leaves on the new route with the right source address. Socket stays open.
  - TCP to the internet: aborted (SOCK_DESTROY) so the app reconnects at once;
    a TCP session cannot survive its public IP changing.
  - LAN / loopback connections are left alone.
The cgroup v2 groups are still maintained (status display, fallback when the
kernel has no net_cls). Removed apps are moved back to where they came from.
SIGHUP reloads lists.
"""
import errno
import json
import os
import re
import select
import signal
import socket
import struct
import subprocess
import ipaddress
import glob
import shlex
import shutil
import sys
import time

VERSION = "2.5"
CG = os.environ.get("MVPN_CG", "/sys/fs/cgroup")
_ETC = os.environ.get("MVPN_ETC", "/etc/mvpn")
LISTS = {"exclude": f"{_ETC}/apps.exclude", "include": f"{_ETC}/apps.include"}
CGNAME = {"exclude": "mvpn-exclude", "include": "mvpn-include"}
CLASSID = {"exclude": 0x6d770001, "include": 0x6d780001}   # must match mvpn (EXCL_CLS / INCL_CLS)
NETCLS_MNT = "/run/mvpn-netcls"
VPN_IF = os.environ.get("MVPN_IF", "mvpn0")
LAN_NETS = [ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "224.0.0.0/4",
    "255.255.255.255/32", "127.0.0.0/8",
    "fc00::/7", "fe80::/10", "ff00::/8", "::1/128")]
STATE = os.environ.get("MVPN_STATE", "/run/mvpn/splitd.json")
INTERPRETERS = ("sh", "bash", "dash", "zsh", "fish", "env")
FLATPAK_SCOPE = re.compile(r"app-flatpak-([A-Za-z0-9._-]+?)-\d+\.scope")

NETLINK_CONNECTOR = 11
NETLINK_SOCK_DIAG = 4
CN_IDX_PROC = 1
CN_VAL_PROC = 1
PROC_CN_MCAST_LISTEN = 1
PROC_EVENT_FORK = 0x1
PROC_EVENT_EXEC = 0x2
PROC_EVENT_EXIT = 0x80000000
NLMSG_ERROR, NLMSG_DONE = 2, 3
SOCK_DIAG_BY_FAMILY, SOCK_DESTROY = 20, 21
NLM_F_REQUEST, NLM_F_ACK, NLM_F_DUMP = 0x1, 0x4, 0x300
NLMSG_HDR = struct.Struct("=IHHII")    # len, type, flags, seq, pid
CN_HDR_LEN = 20
SO_RCVBUFFORCE = 33
TCP_LISTEN = 10
ENFORCE_EVERY = 0.05
RESCAN_EVERY = 3.0

rules = {k: (frozenset(), (), frozenset()) for k in LISTS}
byname = {k: {} for k in LISTS}   # app name -> list entry: finds self-updating apps whose real
                                  # binary lives elsewhere (Discord in ~/.config/discord/app-X/,
                                  # Steam in ~/.local/share/Steam/...) even if already running
NAME_SUFFIXES = (".sh", ".bin", ".x86_64", ".x86", ".appimage", ".exe", "-bin", "-launcher", "-wrapper")
SCOPE_APP = re.compile(r"(?:^|/)app-(.+?)(?:@[0-9a-f]+)?(?:-\d+)?\.(?:scope|service)$", re.I)
mtimes = {}
last_check = 0.0
tracked = {}     # tgid -> [kind, entry, root]  (entry = list line that matched, None if unknown;
                 #   root = matched directly rather than inherited from a parent)
learned = {}     # real executable -> [kind, entry]: what a listed launcher script handed off to
prev_entries = None
origin = {}      # tgid -> cgroup the process came from
dirty = False
stuck = set()    # pids that keep falling out of our groups (zombies, sandboxes): don't fight them
replaced = {}
netcls = None    # mount point of the net_cls hierarchy; None if the kernel lacks it
warned_ct = False


def log(msg):
    print(msg, flush=True)


# ---------------- lists ----------------
def load(force=False):
    global last_check
    now = time.monotonic()
    if not force and now - last_check < 1.0:
        return False
    last_check = now
    changed = False
    for kind, path in LISTS.items():
        try:
            m = os.stat(path).st_mtime_ns
        except FileNotFoundError:
            m = None
        if not force and mtimes.get(kind, -1) == m:
            continue
        mtimes[kind] = m
        exact, pref, fp = set(), [], set()
        if m is not None:
            with open(path) as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("flatpak:"):
                        fp.add(line[8:])
                    elif line.startswith("/"):
                        (pref.append(line) if line.endswith("/") else exact.add(line))
        rules[kind] = (frozenset(exact), tuple(pref), frozenset(fp))
        byname[kind] = {}
        for e in sorted(exact):
            n = app_name(e)
            if n and n not in INTERPRETERS and not n.startswith(("python", "perl")):
                byname[kind].setdefault(n, e)
        changed = True
    return changed


def app_name(path):
    """'/usr/share/discord/discord' and '.../app-1.0.172/Discord' -> 'discord'."""
    n = os.path.basename(path.rstrip("/")).lower()
    changed = True
    while changed:
        changed = False
        for suf in NAME_SUFFIXES:
            if n.endswith(suf) and len(n) > len(suf):
                n, changed = n[:-len(suf)], True
    return n


SYSTEM_DIRS = ("/usr/bin/", "/usr/sbin/", "/bin/", "/sbin/", "/usr/lib/", "/usr/libexec/", "/lib/")


def learnable(exe):
    """Only app binaries can be learned from a launcher hand-off. Never interpreters or
    system tools: a launcher running python/systemctl must not pull every python
    program on the machine off the VPN."""
    if not exe or not exe.startswith("/"):
        return False
    base = os.path.basename(exe)
    if base in INTERPRETERS or base.startswith(("python", "perl", "ruby", "node", "lua", "java")):
        return False
    return not exe.startswith(SYSTEM_DIRS)


# ---------------- other desktop apps (no inheritance) ----------------
DESKTOP_DIRS = ["/usr/share/applications", "/usr/local/share/applications",
                "/var/lib/flatpak/exports/share/applications",
                "/home/*/.local/share/applications", "/home/*/.local/share/flatpak/exports/share/applications"]
desktop_apps = set()
desktop_scanned = 0.0


def scan_desktop_apps():
    """Executables of installed desktop apps. When a bypassed app launches one of these
    (e.g. Discord opening a link starts Firefox), it must NOT inherit the bypass."""
    global desktop_apps, desktop_scanned
    desktop_scanned = time.monotonic()
    out = set()
    for pat in DESKTOP_DIRS:
        for f in glob.glob(os.path.join(pat, "*.desktop")):
            try:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    ex = next((l[5:].strip() for l in fh if l.startswith("Exec=")), "")
                if not ex or "://" in ex:
                    continue
                argv = [a for a in shlex.split(ex) if not a.startswith("%")]
                while argv and (os.path.basename(argv[0]) == "env" or "=" in argv[0] or argv[0].startswith("-")):
                    argv = argv[1:]
                if not argv:
                    continue
                exe = argv[0] if argv[0].startswith("/") else shutil.which(argv[0], path="/usr/local/bin:/usr/bin:/bin")
                if not exe:
                    continue
                exe = os.path.realpath(exe)
                base = os.path.basename(exe)
                if base in INTERPRETERS or base.startswith(("python", "perl")):
                    script = next((a for a in argv[1:] if a.startswith("/")), None)
                    exe = os.path.realpath(script) if script else None
                if exe and os.path.basename(exe) not in ("flatpak", "xdg-open", "gio", "kde-open", "steam-runtime"):
                    out.add(exe)
            except (OSError, ValueError, StopIteration):
                continue
    desktop_apps = out


def other_desktop_app(pid):
    """True if pid is a separately installed desktop app (not on our lists)."""
    if time.monotonic() - desktop_scanned > 60:
        scan_desktop_apps()
    c = candidates(pid)
    if not c or not any(p in desktop_apps for p in c):
        return False
    return classify(pid) is None


def protected(pid, cg):
    """Never move mvpn itself or system services."""
    return pid == os.getpid() or (cg or "").startswith("/system.slice/") or (cg or "") == "/init.scope"


def entries(kind):
    exact, pref, fp = rules[kind]
    return set(exact) | set(pref) | {"flatpak:" + x for x in fp}


# ---------------- process info ----------------
def candidates(pid):
    try:
        exe = os.readlink(f"/proc/{pid}/exe")
    except OSError:
        return []
    if exe.endswith(" (deleted)"):
        exe = exe[:-10]
    out = [exe]
    base = os.path.basename(exe)
    if base in INTERPRETERS or base.startswith(("python", "perl")):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = f.read().split(b"\0")
            if len(argv) > 1 and argv[1].startswith(b"/"):
                out.append(os.path.realpath(os.fsdecode(argv[1])))
        except OSError:
            pass
    return out


def proc_cgroups(pid):
    """(cgroup v2 path, net_cls path) of a process; (None, None) if it is gone."""
    v2 = nc = None
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            for line in f:
                hid, ctl, path = line.rstrip("\n").split(":", 2)
                if hid == "0" and ctl == "":
                    v2 = path
                elif "net_cls" in ctl.split(","):
                    nc = path
    except (OSError, ValueError):
        return None, None
    return v2, nc


def current_cgroup(pid):
    return proc_cgroups(pid)[0]


def setup_netcls():
    """Find or mount the net_cls hierarchy and create our classes. None if unsupported."""
    root = None
    try:
        with open("/proc/self/mounts") as f:
            for line in f:
                parts = line.split()
                if len(parts) > 3 and parts[2] == "cgroup" and "net_cls" in parts[3].split(","):
                    root = parts[1]
                    break
    except OSError:
        pass
    if root is None:
        try:
            os.makedirs(NETCLS_MNT, exist_ok=True)
            r = subprocess.run(["mount", "-t", "cgroup", "-o", "net_cls", "mvpn-netcls", NETCLS_MNT],
                               capture_output=True, text=True, timeout=10)
            if r.returncode != 0:
                log(f"net_cls unavailable ({r.stderr.strip()}); cgroup v2 fallback (apps may need a restart)")
                return None
            root = NETCLS_MNT
        except (OSError, subprocess.SubprocessError) as e:
            log(f"net_cls unavailable ({e}); cgroup v2 fallback")
            return None
    try:
        for kind, name in CGNAME.items():
            os.makedirs(f"{root}/{name}", exist_ok=True)
            with open(f"{root}/{name}/net_cls.classid", "w") as f:
                f.write(str(CLASSID[kind]))
    except OSError as e:
        log(f"net_cls setup failed ({e}); cgroup v2 fallback")
        return None
    return root


def flatpak_id(pid):
    """App ID of a Flatpak process, read from its sandbox; falls back to the systemd scope name."""
    try:
        with open(f"/proc/{pid}/root/.flatpak-info") as f:
            for line in f:
                if line.startswith("name="):
                    return line[5:].strip()
    except OSError:
        pass
    m = FLATPAK_SCOPE.search(current_cgroup(pid) or "")
    return m.group(1) if m else ""


def parent(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return int(f.read().rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return 0


def classify(pid):
    """Return (kind, matching entry) or None."""
    c = candidates(pid)
    if not c:
        return None
    fpid = None
    for p in c:
        lk = learned.get(p) if learnable(p) else None
        if lk and lk[1] in entries(lk[0]):
            return lk[0], lk[1]
    for kind in ("exclude", "include"):
        exact, pref, fp = rules[kind]
        for p in c:
            if p in exact:
                return kind, p
            for d in pref:
                if p.startswith(d):
                    return kind, d
        if fp:
            if fpid is None:
                fpid = flatpak_id(pid)
            if fpid in fp:
                return kind, "flatpak:" + fpid
    # same app, different file: match the program name, or the desktop's app scope name
    names = [app_name(p) for p in c]
    m = SCOPE_APP.search(current_cgroup(pid) or "")
    if m:    # app-discord-4030.scope, app-Hyprland-steam@x.service (launcher prefix optional)
        body = m.group(1)
        names += [app_name(body)] + ([app_name(body.split("-", 1)[1])] if "-" in body else [])
    for kind in ("exclude", "include"):
        for n in names:
            e = byname[kind].get(n)
            if e:
                return kind, e
    return None


def ours(cg):
    return cg is not None and any(cg == "/" + n or cg.startswith("/" + n + "/") for n in CGNAME.values())


# ---------------- connection reset (no app restart needed) ----------------
def socket_inodes(pid):
    inodes = set()
    try:
        for fd in os.listdir(f"/proc/{pid}/fd"):
            try:
                link = os.readlink(f"/proc/{pid}/fd/{fd}")
            except OSError:
                continue
            if link.startswith("socket:["):
                inodes.add(int(link[8:-1]))
    except OSError:
        pass
    return inodes


def diag_dump(family, proto):
    s = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM, NETLINK_SOCK_DIAG)
    try:
        req = struct.pack("=BBBBI", family, proto, 0, 0, 0xFFFFFFFF) + b"\0" * 48
        s.send(NLMSG_HDR.pack(NLMSG_HDR.size + len(req), SOCK_DIAG_BY_FAMILY, NLM_F_REQUEST | NLM_F_DUMP, 1, 0) + req)
        while True:
            data = s.recv(1 << 17)
            off = 0
            while off + NLMSG_HDR.size <= len(data):
                ln, typ = NLMSG_HDR.unpack_from(data, off)[:2]
                if typ in (NLMSG_DONE, NLMSG_ERROR) or ln < NLMSG_HDR.size:
                    return
                body = data[off + NLMSG_HDR.size: off + ln]
                if len(body) >= 72:
                    state = body[1]
                    sockid = body[4:52]
                    inode = struct.unpack_from("=I", body, 68)[0]
                    yield state, sockid, inode
                off += (ln + 3) & ~3
    finally:
        s.close()


def diag_destroy(family, proto, sockid):
    s = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM, NETLINK_SOCK_DIAG)
    try:
        req = struct.pack("=BBBBI", family, proto, 0, 0, 0xFFFFFFFF) + sockid
        s.send(NLMSG_HDR.pack(NLMSG_HDR.size + len(req), SOCK_DESTROY, NLM_F_REQUEST | NLM_F_ACK, 1, 0) + req)
        data = s.recv(4096)
        if NLMSG_HDR.unpack_from(data, 0)[1] == NLMSG_ERROR:
            return struct.unpack_from("=i", data, NLMSG_HDR.size)[0] == 0
        return True
    except OSError:
        return False
    finally:
        s.close()


def is_loopback(family, sockid):
    dst = sockid[20:36]
    if family == socket.AF_INET:
        return dst[0] == 127
    return dst == b"\0" * 15 + b"\1" or dst[:12] == b"\0" * 10 + b"\xff\xff" and dst[12] == 127


def reset_connections(pid):
    """Abort the process's open network connections so it reconnects on its new route."""
    inodes = socket_inodes(pid)
    if not inodes:
        return 0
    n = 0
    for family in (socket.AF_INET, socket.AF_INET6):
        for proto in (socket.IPPROTO_TCP, socket.IPPROTO_UDP):
            try:
                victims = [(st, sid) for st, sid, ino in diag_dump(family, proto) if ino in inodes]
            except OSError:
                continue
            for st, sid in victims:
                if proto == socket.IPPROTO_TCP and st == TCP_LISTEN:
                    continue
                if is_loopback(family, sid):
                    continue
                if diag_destroy(family, proto, sid):
                    n += 1
    return n


def vpn_up():
    try:
        socket.if_nametoindex(VPN_IF)
        return True
    except OSError:
        return False


def addr_of(family, raw):
    if family == socket.AF_INET:
        return ipaddress.IPv4Address(raw[:4])
    a = ipaddress.IPv6Address(raw[:16])
    return a.ipv4_mapped or a


def is_lan(a):
    return any(a in n for n in LAN_NETS if n.version == a.version)


def ct_delete(proto, sport, dport, families):
    """Drop conntrack entries of one socket so its next packet is NATed for the new route."""
    global warned_ct
    for fam in families:
        cmd = ["conntrack", "-D", "-f", fam, "-p", proto, "--orig-port-src", str(sport)]
        if dport:
            cmd += ["--orig-port-dst", str(dport)]
        try:
            subprocess.run(cmd, capture_output=True, timeout=5)
        except FileNotFoundError:
            if not warned_ct:
                warned_ct = True
                log("conntrack not installed: live UDP switching disabled (pacman -S conntrack-tools)")
            return
        except subprocess.SubprocessError:
            pass


def switch_connections(pid):
    """A process just changed route. Make its existing traffic follow without a restart."""
    if not vpn_up():
        return 0, 0     # VPN off: everything is on the normal connection anyway
    inodes = socket_inodes(pid)
    if not inodes:
        return 0, 0
    nt = nu = 0
    for family in (socket.AF_INET, socket.AF_INET6):
        fams = ["ipv4"] if family == socket.AF_INET else ["ipv4", "ipv6"]
        for proto in (socket.IPPROTO_TCP, socket.IPPROTO_UDP):
            try:
                socks = [(st, sid) for st, sid, ino in diag_dump(family, proto) if ino in inodes]
            except OSError:
                continue
            for st, sid in socks:
                sport, dport = struct.unpack_from("!HH", sid, 0)
                dst = addr_of(family, sid[20:36])
                connected = not dst.is_unspecified
                if connected and is_lan(dst):
                    continue
                if proto == socket.IPPROTO_TCP:
                    if st == TCP_LISTEN or not connected:
                        continue
                    if diag_destroy(family, proto, sid):
                        nt += 1
                else:
                    ct_delete("udp", sport, dport if connected else 0, fams)
                    nu += 1
    return nt, nu


def netcls_move(pid, kind):
    """Put pid in our net_cls class (kind) or back to the root (kind None). True if it moved."""
    want = "/" + CGNAME[kind] if kind else "/"
    have = proc_cgroups(pid)[1]
    if have is None or have == want:
        return False
    with open(f"{netcls}{want if kind else ''}/cgroup.procs", "w") as f:
        f.write(str(pid))
    return True


def switched_msg(n):
    nt, nu = n
    parts = ([f"{nt} TCP reconnected"] if nt else []) + ([f"{nu} UDP rerouted live"] if nu else [])
    return (", " + ", ".join(parts)) if parts else ""


# ---------------- placement ----------------
def move(pid, cg_path):
    with open(f"{CG}{cg_path}/cgroup.procs", "w") as f:
        f.write(str(pid))


def place(pid, kind, entry, why="", root=False):
    """Ensure pid is in our cgroups. Returns False if the process is gone."""
    global dirty
    target = "/" + CGNAME[kind]
    cur = current_cgroup(pid)
    if cur is None or pid in stuck:
        return False
    if protected(pid, origin.get(pid, cur) if ours(cur) else cur):
        if pid in tracked:
            release(pid)
        return False
    old = tracked.get(pid)
    tracked[pid] = [kind, entry, root or bool(old and old[2] and old[1] == entry)]
    rerouted = False
    if netcls:
        try:
            rerouted = netcls_move(pid, kind)
        except OSError as e:
            if e.errno == errno.ESRCH:
                tracked.pop(pid, None)
                return False
            log(f"net_cls move failed pid {pid}: {e}")
    v2moved = False
    if not (cur == target or cur.startswith(target + "/")):
        try:
            move(pid, target)
            v2moved = True
        except OSError as e:
            if e.errno == errno.ESRCH:
                tracked.pop(pid, None)
                return False
            log(f"move failed pid {pid}: {e}")
        if v2moved and not ours(cur):
            origin[pid] = cur
    if not (rerouted or v2moved):
        return True
    dirty = True
    if rerouted:
        replaced[pid] = replaced.get(pid, 0) + 1
        if replaced[pid] > 5:
            stuck.add(pid)
            tracked.pop(pid, None)
            log(f"pid {pid} won't stay in its group (exiting or sandboxed); leaving it alone")
            return False
    if netcls:
        # only a net_cls change alters routing; desktop scope shuffles (v2) do not
        if not rerouted:
            return True
        extra = switched_msg(switch_connections(pid))
    else:
        n = reset_connections(pid)
        extra = f", reset {n} connections" if n else ""
    log(f"{kind}: pid {pid} {why}{(candidates(pid) or ['?'])[0]} (was {cur}){extra}")
    return True


def release(pid):
    """Return a removed app to where it came from."""
    global dirty
    tracked.pop(pid, None)
    back = origin.pop(pid, None)
    if current_cgroup(pid) is None:
        return
    rerouted = False
    if netcls:
        try:
            rerouted = netcls_move(pid, None)
        except OSError:
            pass
    went = "?"
    for dest in (back, "/user.slice", ""):
        if dest is None:
            continue
        if dest and not os.path.isdir(f"{CG}{dest}"):
            continue
        try:
            move(pid, dest)
            went = dest or "/"
            break
        except OSError:
            continue
    dirty = True
    if netcls:
        extra = switched_msg(switch_connections(pid)) if rerouted else ""
    else:
        n = reset_connections(pid)
        extra = f", reset {n} connections" if n else ""
    log(f"released pid {pid} -> {went}{extra}")


def tracked_ancestor(pid):
    """Nearest parent we placed: helpers an app started before it was listed
    (steamwebhelper, Discord's zygotes) follow the app."""
    p, hops = parent(pid), 0
    while p > 1 and hops < 32:
        t = tracked.get(p)
        if t:
            return t
        p, hops = parent(p), hops + 1
    return None


def handle(pid, exec_event=False):
    global dirty
    r = classify(pid)
    if r:
        place(pid, r[0], r[1], root=True)
        return
    t = tracked.get(pid)
    if t is None:
        a = tracked_ancestor(pid)
        if a and not other_desktop_app(pid):
            place(pid, a[0], a[1])
            return
    if exec_event and t and not t[2] and other_desktop_app(pid):
        # a bypassed app started a different desktop app (browser from a link, etc.)
        log(f"{t[0]}: {candidates(pid)[0]} was started by {t[1]} but isn't on the list: keeping it on the default route")
        release(pid)
        return
    if exec_event and t and t[2] and t[1] in entries(t[0]):
        # a listed launcher (e.g. /usr/bin/discord script) just exec'd the real app: remember it
        exe = (candidates(pid) or [None])[0]
        if learnable(exe) and learned.get(exe) != [t[0], t[1]]:
            learned[exe] = [t[0], t[1]]
            dirty = True
            log(f"{t[0]}: learned {exe} belongs to {t[1]}")


def enforce():
    """Desktops (KDE/GNOME) and flatpak move freshly launched apps into their own
    systemd scope right after start, which would undo our move. Put them back."""
    for pid, (kind, entry, root) in list(tracked.items()):
        if not place(pid, kind, entry, "re-placed ", root):
            tracked.pop(pid, None)
            origin.pop(pid, None)


def resolve(pid):
    """Which list entry keeps this process in a split-tunnel group? Checks the process
    itself, then its parents (children of a listed app inherit its route)."""
    cur = {k: entries(k) for k in LISTS}
    p, hops = pid, 0
    while p > 1 and hops < 64:
        r = classify(p)
        if r:
            return tuple(r)
        t = tracked.get(p)
        if p != pid and t and t[1] and t[1] in cur[t[0]]:
            return t[0], t[1]
        p, hops = parent(p), hops + 1
    return None


def reconcile():
    """After a list change or restart: re-check every process in our groups.
    Processes of a removed entry go back to the VPN-default route; processes we
    can't identify are only released if something was actually removed."""
    global prev_entries, dirty
    cur = {k: entries(k) for k in LISTS}
    prev = prev_entries if prev_entries is not None else cur
    removed = {k: prev.get(k, set()) - cur[k] for k in LISTS}
    for pid, (kind, entry, root) in sorted(tracked.items()):
        if entry is not None and entry in cur[kind]:
            continue
        r = resolve(pid)
        if r:
            place(pid, r[0], r[1], root=root)
        elif entry is None and not removed[kind]:
            continue
        else:
            release(pid)
    prev_entries = cur
    dirty = True


def rescan():
    live = set()
    for d in os.listdir("/proc"):
        if d.isdigit():
            live.add(int(d))
            handle(int(d))
    # exit events can be lost under load (event overflow): drop state for pids that are gone
    for table in (tracked, origin, replaced):
        for pid in [p for p in table if p not in live]:
            table.pop(pid, None)
    stuck.intersection_update(live)


def audit():
    """After a restart/update: anything we hold that neither matches a list entry
    itself nor descends from something that does goes back to the VPN default."""
    for pid in list(tracked):
        p, hops, ok = pid, 0, False
        while p > 1 and hops < 64:
            if classify(p):
                ok = True
                break
            p, hops = parent(p), hops + 1
        if not ok or protected(pid, origin.get(pid) or "/user.slice"):
            release(pid)


def seed():
    """Restore tracking after a restart."""
    global prev_entries
    try:
        with open(STATE) as f:
            st = json.load(f)
        saved_t = {int(k): (v + [False])[:3] for k, v in st.get("tracked", {}).items() if v}
        saved_o = {int(k): v for k, v in st.get("origin", {}).items()}
        learned.update({k: v for k, v in st.get("learned", {}).items() if learnable(k)})
        if "entries" in st:
            prev_entries = {k: set(v) for k, v in st["entries"].items()}
    except (OSError, ValueError):
        saved_t, saved_o = {}, {}
    for kind, name in CGNAME.items():
        try:
            with open(f"{CG}/{name}/cgroup.procs") as f:
                for line in f:
                    pid = int(line)
                    t = saved_t.get(pid)
                    tracked[pid] = t if t and t[0] == kind else [kind, None, False]
                    if pid in saved_o:
                        origin[pid] = saved_o[pid]
        except OSError:
            pass
        if netcls:   # also anything left in our net_cls classes (e.g. after a crash)
            try:
                with open(f"{netcls}/{name}/cgroup.procs") as f:
                    for line in f:
                        pid = int(line)
                        if pid not in tracked:
                            tracked[pid] = [kind, None, False]
            except OSError:
                pass


def save():
    global dirty
    if not dirty:
        return
    dirty = False
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE + ".tmp", "w") as f:
            json.dump({"tracked": tracked, "origin": origin, "learned": learned,
                       "entries": {k: sorted(entries(k)) for k in LISTS}}, f)
        os.replace(STATE + ".tmp", STATE)
    except OSError:
        pass


# ---------------- events ----------------
def open_netlink():
    s = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM, NETLINK_CONNECTOR)
    try:
        s.setsockopt(socket.SOL_SOCKET, SO_RCVBUFFORCE, 16 * 1024 * 1024)
    except OSError:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 16 * 1024 * 1024)
    s.bind((0, CN_IDX_PROC))
    payload = struct.pack("=I", PROC_CN_MCAST_LISTEN)
    cn = struct.pack("=IIIIHH", CN_IDX_PROC, CN_VAL_PROC, 0, 0, len(payload), 0) + payload
    s.sendto(NLMSG_HDR.pack(NLMSG_HDR.size + len(cn), NLMSG_DONE, 0, 0, 0) + cn, (0, 0))
    return s


hup = False


def on_hup(*_):
    global hup
    hup = True


def main():
    global hup, netcls
    if os.geteuid() != 0:
        sys.exit("mvpn-splitd must run as root")
    for name in CGNAME.values():
        os.makedirs(f"{CG}/{name}", exist_ok=True)
    netcls = setup_netcls()
    signal.signal(signal.SIGHUP, on_hup)
    load(force=True)
    s = open_netlink()          # subscribe before scan: no exec slips between
    seed()
    audit()
    reconcile()
    rescan()
    log(f"mvpn-splitd {VERSION} watching (" + (f"live switching via net_cls at {netcls}" if netcls else "cgroup v2 fallback") + ")")
    base = NLMSG_HDR.size + CN_HDR_LEN
    next_enforce = next_rescan = next_save = time.monotonic()
    while True:
        now = time.monotonic()
        if hup:
            hup = False
            load(force=True)
            reconcile()
            rescan()
            log("reloaded")
        if now >= next_enforce:
            enforce()
            next_enforce = now + ENFORCE_EVERY
        if now >= next_rescan:
            if load():
                reconcile()
            rescan()
            next_rescan = now + RESCAN_EVERY
        if now >= next_save:
            save()
            next_save = now + 1.0
        try:
            ready, _, _ = select.select([s], [], [], ENFORCE_EVERY)
        except InterruptedError:
            continue
        if not ready:
            continue
        try:
            data = s.recv(1 << 16)
        except OSError as e:
            if e.errno == errno.ENOBUFS:
                log("event overflow, rescanning")
                rescan()
                continue
            raise
        off = 0
        while off + NLMSG_HDR.size <= len(data):
            ln = NLMSG_HDR.unpack_from(data, off)[0]
            if ln < NLMSG_HDR.size:
                break
            ev, end = off + base, off + ln
            if ev + 24 <= end:
                what = struct.unpack_from("=I", data, ev)[0]
                # proc_event: what u32, cpu u32, ts u64, then event data
                if what == PROC_EVENT_EXEC:
                    handle(struct.unpack_from("=I", data, ev + 20)[0], exec_event=True)
                elif what == PROC_EVENT_FORK and ev + 32 <= end:
                    ptgid, cpid, ctgid = struct.unpack_from("=III", data, ev + 20)
                    if cpid == ctgid and ptgid in tracked:
                        if ptgid in origin:
                            origin[ctgid] = origin[ptgid]
                        place(ctgid, tracked[ptgid][0], tracked[ptgid][1])
                elif what == PROC_EVENT_EXIT:
                    pid, tgid = struct.unpack_from("=II", data, ev + 16)
                    if pid == tgid:
                        stuck.discard(tgid)
                        replaced.pop(tgid, None)
                        origin.pop(tgid, None)
                        if tracked.pop(tgid, None) is not None:
                            globals()["dirty"] = True
            off += (ln + 3) & ~3


if __name__ == "__main__":
    main()
