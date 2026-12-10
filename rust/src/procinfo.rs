//! What's running: open apps (from Hyprland), background processes, memory, and stopping them.

use crate::config::gs;
use crate::ipc;
use crate::misc::desktop_entries;
use crate::py;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::path::Path;
use std::sync::OnceLock;

const PAGE: u64 = 4096;
pub const PROTECTED: [&str; 41] = ["Hyprland", "hyprland", "Xwayland", "systemd", "dbus-daemon", "dbus-broker", "dbus-broker-lau",
    "pipewire", "pipewire-pulse", "wireplumber", "quickshell", "qs", "uwsm", "hyprpolkitagent", "xdg-desktop-portal",
    "xdg-desktop-portal-hyprland", "xdg-desktop-portal-gtk", "gnome-keyring-daemon", "polkit-gnome-authentication-agent-1",
    "sddm", "login", "sh", "bash", "fish", "zsh", "(sd-pam)", "at-spi-bus-launcher", "at-spi2-registryd", "gvfsd", "kwalletd6",
    "elephant", "walker", "hypridle", "swayosd-server", "mako", "waybar", "noctalia", "noctalia-shell", "kwin_wayland", "plasmashell", "ksmserver"];

pub fn rss(pid: i64) -> u64 {
    std::fs::read_to_string(format!("/proc/{}/statm", pid)).ok().and_then(|t| t.split_whitespace().nth(1)?.parse::<u64>().ok()).map(|p| p * PAGE).unwrap_or(0)
}

/// A process's fair share of memory (shared libraries and graphics split between the programs using them).
pub fn pss(pid: i64) -> u64 {
    if let Ok(t) = std::fs::read_to_string(format!("/proc/{}/smaps_rollup", pid)) {
        for ln in t.lines() {
            if let Some(v) = ln.strip_prefix("Pss:") { if let Some(k) = v.split_whitespace().next().and_then(|x| x.parse::<u64>().ok()) { return k * 1024; } }
        }
    }
    rss(pid)
}

/// Where this process's memory goes: (own, libraries, graphics) resident bytes.
pub fn mem_parts(pid: &str) -> (u64, u64, u64) {
    let (mut own, mut libs, mut gfx) = (0, 0, 0);
    let mut kind = 0;
    if let Ok(t) = std::fs::read_to_string(format!("/proc/{}/smaps", pid)) {
        for ln in t.lines() {
            let f: Vec<&str> = ln.split_whitespace().collect();
            if f.is_empty() { continue; }
            if f[0].contains('-') && f.len() >= 5 && !f[0].ends_with(':') {
                let path = f.get(5).copied().unwrap_or("");
                kind = if path.starts_with("/dev/dri") || path.contains("drm") || path.contains("i915") || path.contains("amdgpu") { 2 }
                       else if path.starts_with('/') && path.contains(".so") { 1 } else { 0 };
            } else if f[0] == "Rss:" {
                let b = f.get(1).and_then(|x| x.parse::<u64>().ok()).unwrap_or(0) * 1024;
                match kind { 1 => libs += b, 2 => gfx += b, _ => own += b }
            }
        }
    }
    (own, libs, gfx)
}

pub fn comm(pid: i64) -> String { std::fs::read_to_string(format!("/proc/{}/comm", pid)).map(|s| s.trim().to_string()).unwrap_or_default() }
pub fn cmdline(pid: i64) -> String {
    std::fs::read(format!("/proc/{}/cmdline", pid)).map(|b| String::from_utf8_lossy(&b).replace('\0', " ").trim().to_string()).unwrap_or_default()
}

pub fn human(n: u64) -> String {
    let mut x = n as f64;
    for unit in ["B", "KB", "MB", "GB"] {
        if x < 1024.0 || unit == "GB" {
            return if unit == "B" || unit == "KB" { format!("{:.0} {}", x, unit) } else { format!("{:.1} {}", x, unit) };
        }
        x /= 1024.0;
    }
    String::new()
}

fn tree() -> (HashMap<i64, Vec<i64>>, HashMap<i64, i64>) {
    let (mut kids, mut sid) = (HashMap::new(), HashMap::new());
    if let Ok(rd) = std::fs::read_dir("/proc") {
        for d in rd.flatten() {
            let Ok(pid) = d.file_name().to_string_lossy().parse::<i64>() else { continue };
            let Ok(st) = std::fs::read_to_string(d.path().join("stat")) else { continue };
            let Some(i) = st.rfind(')') else { continue };
            let f: Vec<&str> = st[i + 2..].split_whitespace().collect();
            let (Some(pp), Some(s)) = (f.get(1).and_then(|x| x.parse().ok()), f.get(3).and_then(|x| x.parse().ok())) else { continue };
            kids.entry(pp).or_insert_with(Vec::new).push(pid);
            sid.insert(pid, s);
        }
    }
    (kids, sid)
}

fn tree_mem(pid: i64, kids: &HashMap<i64, Vec<i64>>, sid: &HashMap<i64, i64>) -> u64 {
    let (mut total, mut todo, mut seen) = (0, vec![pid], std::collections::HashSet::new());
    while let Some(p) = todo.pop() {
        if !seen.insert(p) { continue; }
        if p != pid && sid.get(&p) == Some(&p) && sid.get(&pid) != Some(&p) { continue; }
        total += pss(p);
        if let Some(k) = kids.get(&p) { todo.extend(k); }
    }
    total
}

pub fn mem_total() -> (u64, u64) {
    let (mut total, mut avail) = (0, 0);
    if let Ok(t) = std::fs::read_to_string("/proc/meminfo") {
        for ln in t.lines() {
            let mut it = ln.split(':');
            let (k, v) = (it.next().unwrap_or(""), it.next().unwrap_or(""));
            let n = v.split_whitespace().next().and_then(|x| x.parse::<u64>().ok()).unwrap_or(0) * 1024;
            if k == "MemTotal" { total = n } else if k == "MemAvailable" { avail = n }
        }
    }
    (total, total.saturating_sub(avail))
}

struct Launcher { stem: String, name: String, icon: String, wm: String }
fn launchers_index() -> &'static Vec<Launcher> {
    static L: OnceLock<Vec<Launcher>> = OnceLock::new();
    L.get_or_init(|| desktop_entries().into_iter().filter_map(|(id, m)| {
        let name = m.get("Name").map(py::s)?;
        Some(Launcher { stem: id.trim_end_matches(".desktop").to_lowercase(), name, icon: m.get("Icon").map(py::s).unwrap_or_default(),
                        wm: m.get("StartupWMClass").map(py::s).unwrap_or_default().to_lowercase() })
    }).collect())
}

/// (friendly name, icon name or path) for a window class.
pub fn app_info(cls: &str) -> (String, String) {
    static CACHE: std::sync::Mutex<Option<HashMap<String, (String, String)>>> = std::sync::Mutex::new(None);
    let mut c = CACHE.lock().unwrap();
    let c = c.get_or_insert_with(HashMap::new);
    if let Some(v) = c.get(cls) { return v.clone(); }
    let low = cls.to_lowercase();
    let last = low.rsplit('.').next().unwrap_or(&low).to_string();
    let l = launchers_index();
    let hit = l.iter().find(|x| x.stem == low).or_else(|| l.iter().find(|x| x.stem == last)).or_else(|| l.iter().find(|x| x.wm == low))
        .or_else(|| l.iter().find(|x| x.stem.ends_with(&format!(".{}", low)) || x.stem.rsplit('.').next() == Some(&low)));
    let v = hit.map(|h| (h.name.clone(), h.icon.clone())).unwrap_or_else(|| (cls.to_string(), String::new()));
    c.insert(cls.to_string(), v.clone());
    v
}

/// [{pid, name, cls, titles, workspace, rss}] from Hyprland's window list, one per process, biggest first.
pub fn open_apps() -> Vec<Value> {
    let (kids, sid) = tree();
    let mut apps: Vec<Value> = vec![];
    for c in ipc::clients() {
        let pid = c.get("pid").map(py::int).unwrap_or(0);
        if pid <= 0 { continue; }
        let idx = match apps.iter().position(|a| a["pid"] == json!(pid)) {
            Some(i) => i,
            None => {
                let mut cls = gs(&c, "class");
                if cls.is_empty() { cls = comm(pid); }
                if cls.is_empty() { cls = "?".into(); }
                let ws = c.get("workspace").map(|w| gs(w, "name")).unwrap_or_default();
                apps.push(json!({"pid": pid, "cls": cls, "name": app_info(&cls).0, "titles": [], "workspace": ws, "rss": tree_mem(pid, &kids, &sid)}));
                apps.len() - 1
            }
        };
        let t = gs(&c, "title");
        if !t.is_empty() { apps[idx]["titles"].as_array_mut().unwrap().push(json!(t)); }
    }
    apps.sort_by_key(|a| std::cmp::Reverse(a["rss"].as_u64().unwrap_or(0)));
    apps
}

fn my_uid() -> u32 { crate::paths::unsafe_uid() }
fn owner(pid: i64) -> Option<u32> { std::fs::metadata(format!("/proc/{}", pid)).ok().map(|m| std::os::unix::fs::MetadataExt::uid(&m)) }

/// Your other processes (not kernel, not system services), biggest first.
pub fn background(skip: &[i64]) -> Vec<Value> {
    let me = my_uid();
    let own = std::process::id() as i64;
    let parent = std::fs::read_to_string("/proc/self/stat").ok().and_then(|s| { let i = s.rfind(')')?; s[i + 2..].split_whitespace().nth(1)?.parse().ok() }).unwrap_or(0);
    let mut out = vec![];
    if let Ok(rd) = std::fs::read_dir("/proc") {
        for d in rd.flatten() {
            let Ok(pid) = d.file_name().to_string_lossy().parse::<i64>() else { continue };
            if skip.contains(&pid) || pid == own || pid == parent || owner(pid) != Some(me) { continue; }
            let name = comm(pid);
            let cmd = cmdline(pid);
            if name.is_empty() || cmd.is_empty() || PROTECTED.contains(&name.as_str()) || cmd.contains("hyprsidius") { continue; }
            out.push(json!({"pid": pid, "name": name, "cmd": cmd, "rss": rss(pid)}));
        }
    }
    out.sort_by_key(|a| std::cmp::Reverse(a["rss"].as_u64().unwrap_or(0)));
    out.truncate(60);
    out
}

pub fn kill(pid: i64, force: bool) -> (bool, String) {
    let name = comm(pid);
    if name.is_empty() { return (false, "It already quit".into()); }
    if PROTECTED.contains(&name.as_str()) { return (false, format!("{} keeps your desktop running; not stopped", name)); }
    if owner(pid) != Some(my_uid()) { return (false, "That isn't your program".into()); }
    if !Path::new(&format!("/proc/{}", pid)).exists() { return (false, "It already quit".into()); }
    if !crate::sys::send_signal(pid as i32, if force { 9 } else { 15 }) { return (false, "Not allowed to stop it".into()); }
    (true, format!("{}: {}", if force { "Force quit" } else { "Asked to close" }, name))
}

/// Apps shown in launchers: (name, command without %u placeholders, icon, wm class, id stem).
pub fn launchers() -> Vec<(String, String, String, String, String)> {
    let re = regex::Regex::new(r"\s+%[fFuUdDnNickvm]").unwrap();
    let mut v: Vec<_> = desktop_entries().into_iter().filter_map(|(id, m)| {
        let g = |k: &str| m.get(k).map(py::s).unwrap_or_default();
        if !g("Type").is_empty() && g("Type") != "Application" { return None; }
        if g("NoDisplay").eq_ignore_ascii_case("true") || g("Hidden").eq_ignore_ascii_case("true") || g("Exec").is_empty() || g("Name").is_empty() { return None; }
        Some((g("Name"), re.replace_all(&g("Exec"), "").trim().to_string(), g("Icon"), g("StartupWMClass"), id.trim_end_matches(".desktop").to_string()))
    }).collect();
    v.sort_by_key(|a| a.0.to_lowercase());
    v
}
