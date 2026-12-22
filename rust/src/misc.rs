//! Lock and screen times (Noctalia), tray icon styles, Noctalia fixes, the terminal list, backup files and updates.

use crate::config::{self, gb, Cfg};
use crate::palette::{noctalia_dir, noctalia_state, read_toml};
use crate::paths;
use crate::py;
use crate::sys;
use serde_json::{json, Map, Value};
use std::path::PathBuf;

// ---------------------------------------------------------------- idle
pub fn idle_file() -> PathBuf { noctalia_dir().join("zzz-hyprsidius.toml") }

fn toml_files() -> Vec<PathBuf> {
    let mut v: Vec<PathBuf> = std::fs::read_dir(noctalia_dir()).map(|rd| rd.flatten().map(|e| e.path())
        .filter(|p| p.extension().map(|e| e == "toml").unwrap_or(false)).collect()).unwrap_or_default();
    v.sort();
    v
}

/// Current lock/screen-off times: Hyprsidius's own, else what Noctalia's files say, else sensible ones.
pub fn idle_defaults(cfg: &Cfg) -> Value {
    let idle = cfg.get("idle").cloned().unwrap_or(json!({}));
    if gb(&idle, "managed") {
        return idle;
    }
    let mut merged: Map<String, Value> = Map::new();
    for f in toml_files() {
        if f == idle_file() { continue; }
        let t = read_toml(&f);
        let Some(Value::Object(i)) = t.get("idle") else { continue };
        if let Some(Value::Object(b)) = i.get("behavior") {
            for (k, v) in b {
                let mut cur = merged.get(k).and_then(|x| x.as_object()).cloned().unwrap_or_default();
                if let Value::Object(vm) = v { for (kk, vv) in vm { cur.insert(kk.clone(), vv.clone()); } }
                merged.insert(k.clone(), Value::Object(cur));
            }
        }
        if let Some(v) = i.get("pre_action_fade_seconds") {
            merged.insert("_fade".into(), v.clone());
        }
    }
    let get = |name: &str, action: &str, minutes: i64, on: bool| -> Value {
        let b = merged.get(name).filter(|v| py::truthy(v)).cloned().or_else(|| merged.values()
            .find(|v| v.is_object() && v.get("action").and_then(|a| a.as_str()) == Some(action)).cloned()).unwrap_or(json!({}));
        let t = b.get("timeout").filter(|v| py::truthy(v)).map(py::float).unwrap_or((minutes * 60) as f64);
        json!({"enabled": b.get("enabled").map(py::truthy).unwrap_or(on) && py::truthy(&b), "minutes": ((t / 60.0).round_ties_even() as i64).max(1)})
    };
    json!({"managed": false, "fade": merged.get("_fade").map(py::float).unwrap_or(2.0),
           "lock": get("lock", "lock", 10, true), "screen_off": get("screen-off", "screen_off", 15, true),
           "suspend": get("suspend", "lock_and_suspend", 60, false)})
}

pub fn write_idle(cfg: &Cfg) -> bool {
    let i = cfg.get("idle").cloned().unwrap_or(json!({}));
    if !gb(&i, "managed") { return false; }
    let block = |name: &str, action: &str, b: &Value| format!("[idle.behavior.{}]\ntimeout = {}\naction = \"{}\"\nenabled = {}\n",
        name, py::int(&b["minutes"]) * 60, action, if gb(b, "enabled") { "true" } else { "false" });
    let text = format!("# Written by Hyprsidius (Power page). Changes made here are replaced the next time you save there.\n[idle]\npre_action_fade_seconds = {:.1}\nbehavior_order = [\"lock\", \"screen-off\", \"suspend\"]\n\n{}\n{}\n{}",
        i.get("fade").map(py::float).unwrap_or(2.0), block("lock", "lock", &i["lock"]), block("screen-off", "screen_off", &i["screen_off"]),
        block("suspend", "lock_and_suspend", &i["suspend"]));
    std::fs::create_dir_all(noctalia_dir()).and_then(|_| std::fs::write(idle_file(), text)).is_ok()
}

pub fn noctalia_state_overrides() -> bool { read_toml(&noctalia_state()).get("idle").map(py::truthy).unwrap_or(false) }

pub fn clear_noctalia_state_idle() -> bool {
    let f = noctalia_state();
    let Ok(text) = std::fs::read_to_string(&f) else { return false };
    if std::fs::copy(&f, f.with_file_name("settings.toml.pre-hyprsidius")).is_err() { return false; }
    let mut out = vec![];
    let mut skip = false;
    for line in text.lines() {
        let st = line.trim();
        if st.starts_with('[') { skip = st == "[idle]" || st.starts_with("[idle."); }
        if !skip { out.push(line); }
    }
    std::fs::write(&f, out.join("\n").trim_end_matches('\n').to_string() + "\n").is_ok()
}

// ---------------------------------------------------------------- tray icon styles
pub const TRAY_STYLES: [(&str, &str); 7] = [
    ("outline-light", "App icon, line style, light (for dark bars)"), ("outline-dark", "App icon, line style, dark (for light bars)"),
    ("mono-light", "App icon, line style, all white"), ("mono-dark", "App icon, line style, all black"),
    ("colour", "App icon, full colour"), ("h-light", "Bold H, light"), ("h-dark", "Bold H, dark"),
];

pub fn tray_style(v: &str) -> &'static str {
    let v = match v { "light" => "outline-light", "dark" => "outline-dark", o => o };
    TRAY_STYLES.iter().find(|(k, _)| *k == v).map(|(k, _)| *k).unwrap_or("outline-light")
}

pub fn tray_icon(v: &str) -> String {
    let st = tray_style(v);
    if st == "colour" { "hyprsidius".into() } else { format!("hyprsidius-tray-{}", st) }
}

// ---------------------------------------------------------------- Noctalia's renamed settings
pub fn fix_noctalia_legacy() -> Vec<String> {
    let re = regex::Regex::new(r#"^(\s*)display\s*=\s*"(none|id|name)"\s*(#.*)?$"#).unwrap();
    let mut changed = vec![];
    for f in toml_files() {
        let Ok(text) = std::fs::read_to_string(&f) else { continue };
        let (mut out, mut section, mut hit) = (vec![], String::new(), false);
        for line in text.lines() {
            let st = line.trim();
            if st.starts_with('[') && st.ends_with(']') { section = st.trim_matches(|c| c == '[' || c == ']').trim().to_string(); }
            if section == "widget.workspaces" {
                if let Some(m) = re.captures(line) {
                    let (ind, val) = (&m[1], &m[2]);
                    if val == "none" { out.push(format!("{}show_labels = false", ind)); }
                    else { out.push(format!("{}label_source = \"{}\"", ind, val)); out.push(format!("{}show_labels = true", ind)); }
                    hit = true;
                    continue;
                }
            }
            out.push(line.to_string());
        }
        if hit {
            let name = f.file_name().unwrap().to_string_lossy().into_owned();
            if std::fs::copy(&f, f.with_file_name(format!("{}.pre-hyprsidius", name))).is_ok()
                && std::fs::write(&f, out.join("\n") + "\n").is_ok() {
                changed.push(name);
            }
        }
    }
    changed
}

// ---------------------------------------------------------------- launchers (.desktop files)
pub fn data_dirs() -> Vec<PathBuf> {
    let mut v = vec![std::env::var_os("XDG_DATA_HOME").filter(|x| !x.is_empty()).map(PathBuf::from).unwrap_or_else(|| paths::home().join(".local/share"))];
    let dd = std::env::var("XDG_DATA_DIRS").ok().filter(|s| !s.is_empty()).unwrap_or_else(|| "/usr/local/share:/usr/share".into());
    v.extend(dd.split(':').filter(|s| !s.is_empty()).map(PathBuf::from));
    v.push(PathBuf::from("/var/lib/flatpak/exports/share"));
    v.push(paths::home().join(".local/share/flatpak/exports/share"));
    v
}

/// Launcher entries on this PC: (id like "kitty.desktop", fields). Earlier folders win.
pub fn desktop_entries() -> Vec<(String, Map<String, Value>)> {
    let mut seen = std::collections::HashSet::new();
    let mut out = vec![];
    for d in data_dirs() {
        let apps = d.join("applications");
        let Ok(rd) = std::fs::read_dir(&apps) else { continue };
        let mut files: Vec<PathBuf> = rd.flatten().map(|e| e.path()).filter(|p| p.extension().map(|e| e == "desktop").unwrap_or(false)).collect();
        files.sort();
        for f in files {
            let id = f.file_name().unwrap().to_string_lossy().into_owned();
            if !seen.insert(id.clone()) { continue; }
            let Ok(text) = std::fs::read_to_string(&f) else { continue };
            let mut m = Map::new();
            let mut in_entry = false;
            for ln in text.lines() {
                if ln.starts_with('[') { in_entry = ln.trim() == "[Desktop Entry]"; continue; }
                if !in_entry { continue; }
                if let Some((k, v)) = ln.split_once('=') {
                    let k = k.trim();
                    if !m.contains_key(k) { m.insert(k.to_string(), json!(v.trim())); }
                }
            }
            out.push((id, m));
        }
    }
    out
}

pub fn desktop_exists(id: &str) -> bool { desktop_entries().iter().any(|(i, _)| i == id) }

// ---------------------------------------------------------------- terminal for apps that open one
const TERMINAL_PREFERENCE: [&str; 6] = ["kitty.desktop", "foot.desktop", "Alacritty.desktop", "org.wezfurlong.wezterm.desktop",
                                        "com.mitchellh.ghostty.desktop", "org.kde.konsole.desktop"];

pub fn terminal_list() -> PathBuf { paths::xdg_config().join("xdg-terminals.list") }

pub fn terminal_list_ok() -> bool {
    std::fs::read_to_string(terminal_list()).map(|t| t.lines().any(|l| !l.trim().is_empty() && !l.trim().starts_with('#'))).unwrap_or(false)
}

pub fn ensure_terminal_list() -> bool {
    if terminal_list_ok() { return true; }
    let entries = desktop_entries();
    let pick = TERMINAL_PREFERENCE.iter().find(|t| entries.iter().any(|(i, _)| i == *t)).map(|s| s.to_string())
        .or_else(|| entries.iter().find(|(_, m)| m.get("Categories").map(py::s).unwrap_or_default().split(';').any(|c| c == "TerminalEmulator")).map(|(i, _)| i.clone()));
    let Some(p) = pick else { return false };
    let f = terminal_list();
    let _ = std::fs::create_dir_all(f.parent().unwrap());
    std::fs::write(f, p + "\n").is_ok()
}

pub fn cachy_update_tray_ok() -> bool { sys::which("xdg-terminal-exec").is_some() && terminal_list_ok() }

pub fn cachy_update_fix_job() -> Option<String> {
    let body = format!("(\n{}\n) && {} && echo && echo ':: Done. Click the cachy-update tray icon again.' || echo '!! Something failed, see above'; echo; read -r -p 'Press Enter to close. ' _",
                       crate::apps::install_script(&["xdg-terminal-exec".into()]), paths::command(&["--ensure-terminal-list"]));
    sys::run_in_terminal(&body)
}

// ---------------------------------------------------------------- export and import
fn mimeapps() -> PathBuf { paths::xdg_config().join("mimeapps.list") }

/// The [Default Applications] section of mimeapps.list, in order.
fn read_defaults() -> Vec<(String, String)> { read_defaults_in(&mimeapps()) }

fn read_defaults_in(f: &std::path::Path) -> Vec<(String, String)> {
    let Ok(t) = std::fs::read_to_string(f) else { return vec![] };
    let mut out = vec![];
    let mut on = false;
    for l in t.lines() {
        let s = l.trim();
        if s.starts_with('[') { on = s == "[Default Applications]"; continue; }
        if on {
            if let Some((k, v)) = s.split_once('=') {
                let k = k.trim().to_string();
                if let Some(e) = out.iter_mut().find(|(kk, _): &&mut (String, String)| *kk == k) { e.1 = v.trim().to_string(); }
                else { out.push((k, v.trim().to_string())); }
            }
        }
    }
    out
}

/// Write the [Default Applications] section, keeping every other section as it was.
pub fn write_defaults(set: &[(String, String)]) -> std::io::Result<()> { write_defaults_in(&mimeapps(), set) }

pub fn write_defaults_in(f: &std::path::Path, set: &[(String, String)]) -> std::io::Result<()> {
    let f = f.to_path_buf();
    let text = std::fs::read_to_string(&f).unwrap_or_default();
    let mut out: Vec<String> = vec![];
    let mut cur: Vec<(String, String)> = read_defaults_in(&f);
    for (k, v) in set {
        if let Some(e) = cur.iter_mut().find(|(kk, _)| kk == k) { e.1 = v.clone(); } else { cur.push((k.clone(), v.clone())); }
    }
    let mut on = false;
    let mut wrote = false;
    for l in text.lines() {
        let s = l.trim();
        if s.starts_with('[') {
            on = s == "[Default Applications]";
            if on {
                out.push(l.to_string());
                out.extend(cur.iter().map(|(k, v)| format!("{}={}", k, v)));
                wrote = true;
                continue;
            }
        }
        if !on { out.push(l.to_string()); }
    }
    if !wrote {
        if !out.is_empty() && !out.last().unwrap().is_empty() { out.push(String::new()); }
        out.push("[Default Applications]".into());
        out.extend(cur.iter().map(|(k, v)| format!("{}={}", k, v)));
    }
    let _ = std::fs::create_dir_all(f.parent().unwrap());
    std::fs::write(f, out.join("\n") + "\n")
}

pub fn export_bundle(path: &str) -> std::io::Result<Value> {
    let defaults: Map<String, Value> = read_defaults().into_iter().map(|(k, v)| (k, json!(v))).collect();
    let terminals: Vec<String> = std::fs::read_to_string(terminal_list()).map(|t| t.lines().map(|l| l.trim().to_string()).filter(|l| !l.is_empty()).collect()).unwrap_or_default();
    let stamp = sys::run_out(&["date", "+%Y-%m-%dT%H:%M:%S"]).unwrap_or_default().trim().to_string();
    let data = json!({"hyprsidius_export": 1, "app_version": paths::VERSION, "exported": stamp,
                      "settings": Value::Object(config::load_config()), "default_apps": defaults, "terminals": terminals});
    std::fs::write(path, serde_json::to_string_pretty(&data).unwrap())?;
    Ok(data)
}

/// Load an exported file (current settings backed up first). Returns a short summary.
pub fn import_bundle(path: &str) -> Result<Value, String> {
    let text = std::fs::read_to_string(path).map_err(|e| e.to_string())?;
    let data: Value = serde_json::from_str(&text).map_err(|_| "That isn't a Hyprsidius export file".to_string())?;
    if !data.is_object() || data.get("settings").is_none() || !gb(&data, "hyprsidius_export") {
        return Err("That isn't a Hyprsidius export file".into());
    }
    config::backup_config("before-import", false);
    let here = config::load_config();
    let mut incoming = data["settings"].as_object().cloned().unwrap_or_default();
    for k in ["os_override", "usb_replug_login"] {
        let d = if k == "os_override" { json!("") } else { json!(false) };
        incoming.insert(k.into(), here.get(k).cloned().unwrap_or(d));
    }
    config::write_json(&paths::config_file(), &Value::Object(incoming)).map_err(|e| e.to_string())?;
    let cfg = config::load_config();
    let _ = config::save_config(&cfg);
    let mut defaults = 0;
    let mut skipped: Vec<String> = vec![];
    if let Some(Value::Object(d)) = data.get("default_apps").filter(|v| py::truthy(v)) {
        let mut set = vec![];
        for (mime, ids) in d {
            let ids = py::s(ids);
            let first = ids.split(';').next().unwrap_or("").trim().to_string();
            if desktop_exists(&first) { set.push((mime.clone(), ids.clone())); defaults += 1; }
            else if !skipped.contains(&first) { skipped.push(first); }
        }
        if mimeapps().exists() { let _ = std::fs::copy(mimeapps(), mimeapps().with_file_name("mimeapps.list.pre-hyprsidius-import")); }
        let _ = write_defaults(&set);
    }
    if let Some(Value::Array(t)) = data.get("terminals").filter(|v| py::truthy(v)) {
        let _ = std::fs::write(terminal_list(), t.iter().map(py::s).collect::<Vec<_>>().join("\n") + "\n");
    }
    if cfg.get("idle").map(|i| gb(i, "managed")).unwrap_or(false) { write_idle(&cfg); }
    if crate::osdetect::is_kde(&crate::osdetect::current(&cfg)) {
        crate::hooks::kde_after_import(&cfg);
    } else if paths::rules_file().exists() {
        crate::rules::sync_rules(&cfg, false);
    }
    let n = |k: &str| cfg.get(k).map(|v| v.as_array().map(|a| a.len()).or(v.as_object().map(|o| o.len())).unwrap_or(0)).unwrap_or(0);
    Ok(json!({"rules": n("rules"), "scenes": n("scenes"), "keybinds": n("keybinds"), "defaults": defaults, "skipped_apps": skipped}))
}

// ---------------------------------------------------------------- updates from GitHub
pub const REPO: &str = "asidius/hyprsidius";
pub fn update_cmd() -> String { format!("curl -fsSL https://raw.githubusercontent.com/{}/main/get.sh | bash", REPO) }

pub fn vtuple(v: &str) -> Vec<i64> {
    regex::Regex::new(r"\d+").unwrap().find_iter(v).take(3).filter_map(|m| m.as_str().parse().ok()).collect()
}

fn fetch(url: &str, accept: &str, timeout: u32) -> Option<String> {
    let out = std::process::Command::new("curl").args(["-fsSL", "--max-time", &timeout.to_string(), "-H", &format!("Accept: {}", accept),
        "-H", "User-Agent: hyprsidius", "-H", "Cache-Control: no-cache", url]).output().ok()?;
    if !out.status.success() { return None; }
    let s = String::from_utf8_lossy(&out.stdout).trim().to_string();
    if s.is_empty() { None } else { Some(s) }
}

pub fn latest_commit() -> Option<String> {
    fetch(&format!("https://api.github.com/repos/{}/commits/main", REPO), "application/vnd.github.sha", 6)
}

/// From the bin branch, which only changes once the new version is built and ready to download.
pub fn latest_version() -> Option<String> {
    fetch(&format!("https://api.github.com/repos/{}/contents/VERSION?ref=bin", REPO), "application/vnd.github.raw", 6)
        .or_else(|| {
            let t = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
            fetch(&format!("https://raw.githubusercontent.com/{}/bin/VERSION?t={}", REPO, t), "text/plain", 6)
        })
}

pub fn update_available() -> Option<String> {
    latest_version().filter(|v| vtuple(v) > vtuple(paths::VERSION))
}

/// Download the newest version and install it without a terminal. (ok, message); ok None: packages are needed.
pub fn update_in_place() -> (Option<bool>, String) {
    let tmp = paths::home().join(format!(".cache/hyprsidius/update-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&tmp);
    if std::fs::create_dir_all(&tmp).is_err() { return (Some(false), "Couldn't make a temporary folder".into()); }
    let r = (|| -> Result<(Option<bool>, String), String> {
        let rf = latest_commit().unwrap_or_else(|| "refs/heads/main".into());
        let url = format!("https://github.com/{}/archive/{}.tar.gz", REPO, rf);
        let tgz = tmp.join("src.tar.gz");
        if !sys::run_ok(&["curl", "-fsSL", "--connect-timeout", "15", "--max-time", "900", "-o", &tgz.to_string_lossy(), &url]) { return Err("Download failed".into()); }
        if !sys::run_ok(&["tar", "-xzf", &tgz.to_string_lossy(), "-C", &tmp.to_string_lossy()]) { return Err("Couldn't unpack the download".into()); }
        let src = std::fs::read_dir(&tmp).map_err(|e| e.to_string())?.flatten().map(|e| e.path())
            .find(|p| p.is_dir() && p.file_name().unwrap().to_string_lossy().starts_with("hyprsidius-")).ok_or("Unexpected download")?;
        let out = std::process::Command::new("bash").arg("./install.sh").current_dir(&src).env("HYPRSIDIUS_IN_APP", "1")
            .stdin(std::process::Stdio::null()).output().map_err(|e| e.to_string())?;
        let log = format!("{}{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr));
        let _ = std::fs::write(paths::config_dir().join("last-update.log"), &log);
        if out.status.code() == Some(3) && log.contains("NEEDS_PACKAGES") { return Ok((None, "New packages are needed".into())); }
        if !out.status.success() { { let why: Vec<&str> = log.lines().filter(|l| l.starts_with("!!")).collect();
            return Ok((Some(false), if why.is_empty() { log.trim().lines().last().unwrap_or("install failed").to_string() } else { why.join(" ") })); } }
        Ok((Some(true), "Updated".into()))
    })();
    let _ = std::fs::remove_dir_all(&tmp);
    r.unwrap_or_else(|e| (Some(false), e))
}

/// Start a fresh copy of the app once this one has closed.
pub fn relaunch() {
    sys::bash(&format!("sleep 1; exec {}", py::shquote(&paths::bin().to_string_lossy())));
}

pub fn run_update() -> Option<String> {
    sys::run_in_terminal(&format!("{}; echo; read -r -p 'Done. Reopen Hyprsidius to use the new version. Press Enter to close. ' _", update_cmd()))
}
