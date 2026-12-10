//! Shortcut actions, scenes and profiles (used by the command line, the tray and the window).

use crate::config::{self, gb, gs};
use crate::ipc::{self, dispatch_many};
use crate::place::{apply_rule, capture};
use crate::py::{self, lua_q, shquote};
use crate::rules::{active_profile, match_rule, rule_matches, sync_rules};
use crate::sys::notify;
use serde_json::{json, Value};
use std::io::{BufRead, BufReader};
use std::time::{Duration, Instant};

fn active_window() -> Option<Value> {
    let c = ipc::json("activewindow");
    if c.is_object() && !gs(&c, "class").is_empty() { Some(c) } else { None }
}

pub fn save_active() {
    let mut cfg = config::load_config();
    let Some(c) = active_window() else { return notify("No focused window", "") };
    if !gb(&c, "floating") {
        return notify("Float the window first", "Only floating windows can be saved.");
    }
    let profile = active_profile(&cfg, None);
    let rules = cfg.get_mut("rules").and_then(|v| v.as_array_mut()).unwrap();
    let idx = match rules.iter().position(|r| rule_matches(r, &c, &profile, false)) {
        Some(i) => i,
        None => {
            rules.push(config::normalize(&json!({"class": gs(&c, "class"), "on_open": true, "position": "saved"}), None));
            rules.len() - 1
        }
    };
    let cap = capture(&c, Some(&rules[idx]));
    let r = rules[idx].as_object_mut().unwrap();
    for (k, v) in cap {
        r.insert(k, v);
    }
    r.insert("size".into(), json!(true));
    r.insert("position".into(), json!("saved"));
    let rv = Value::Object(r.clone());
    let _ = config::save_config(&cfg);
    sync_rules(&cfg, false);
    let unit = if gs(&rv, "size_unit") == "%" { "%" } else { "" };
    notify(&format!("Saved {}", gs(&c, "class")), &format!("{}{} × {}{}", py::s(&rv["width"]), unit, py::s(&rv["height"]), unit));
}

pub fn apply_active() {
    let cfg = config::load_config();
    let Some(c) = active_window() else { return notify("No focused window", "") };
    match match_rule(&cfg, &c, false, None) {
        Some(r) => apply_rule(&gs(&c, "address"), &r, true, false, Some(&c)),
        None => notify(&format!("No saved layout for {}", gs(&c, "class")), ""),
    }
}

fn proc_cmd(pid: &Value) -> String {
    std::fs::read(format!("/proc/{}/cmdline", py::s(pid))).map(|b| {
        b.split(|x| *x == 0).filter(|p| !p.is_empty()).map(|p| shquote(&String::from_utf8_lossy(p))).collect::<Vec<_>>().join(" ")
    }).unwrap_or_default()
}

pub fn workspace_name(ws: &Value) -> String {
    let n = gs(ws, "name");
    if n.is_empty() { ws.get("id").map(py::s).unwrap_or_else(|| "None".into()) } else { n }
}

/// Save the floating windows on a workspace as a scene. Returns how many.
pub fn scene_save(name: &str, workspace: Option<&str>) -> usize {
    let mut cfg = config::load_config();
    let workspace = workspace.map(String::from).unwrap_or_else(|| workspace_name(&ipc::json("activeworkspace")));
    let wins: Vec<Value> = ipc::clients().into_iter().filter(|c| {
        let w = c.get("workspace").cloned().unwrap_or(json!({}));
        gb(c, "floating") && (w.get("id").map(py::s).as_deref() == Some(workspace.as_str()) || gs(&w, "name") == workspace)
    }).collect();
    let mut entries = vec![];
    for c in &wins {
        let mut e = serde_json::Map::new();
        e.insert("class".into(), json!(gs(c, "class")));
        e.insert("title".into(), json!(gs(c, "title")));
        e.insert("cmd".into(), json!(proc_cmd(c.get("pid").unwrap_or(&Value::Null))));
        for (k, v) in capture(c, None) {
            e.insert(k, v);
        }
        entries.push(Value::Object(e));
    }
    let old = cfg["scenes"].get(name).cloned().unwrap_or(json!({}));
    let n = entries.len();
    cfg.get_mut("scenes").unwrap().as_object_mut().unwrap().insert(name.into(),
        json!({"workspace": workspace, "windows": entries, "bind": gs(&old, "bind")}));
    let _ = config::save_config(&cfg);
    n
}

pub fn scene_save_current() {
    let ws = workspace_name(&ipc::json("activeworkspace"));
    let n = scene_save(&format!("Workspace {}", ws), Some(&ws));
    notify(&format!("Saved scene “Workspace {}”", ws), &format!("{} floating window{}", n, if n != 1 { "s" } else { "" }));
}

fn scene_rule(e: &Value) -> Value {
    config::normalize(&json!({"size": true, "width": e["width"], "height": e["height"], "position": "saved",
                              "x": e["x"], "y": e["y"], "monitor": e.get("monitor").cloned().unwrap_or(Value::Null)}), None)
}

pub fn scene_restore(name: &str, wait: u64) {
    let cfg = config::load_config();
    let Some(s) = cfg["scenes"].get(name).cloned() else { return notify(&format!("No scene called {}", name), "") };
    let ws = py::s(&s["workspace"]);
    let clients = ipc::clients();
    let mut used = std::collections::HashSet::new();
    let mut pending = vec![];
    for e in s["windows"].as_array().cloned().unwrap_or_default() {
        let cands: Vec<&Value> = clients.iter().filter(|c| gs(c, "class") == gs(&e, "class") && !used.contains(&gs(c, "address"))).collect();
        let c = cands.iter().find(|c| gs(c, "title") == gs(&e, "title")).or(cands.first()).copied();
        if let Some(c) = c {
            used.insert(gs(c, "address"));
            let t = format!("address:{}", gs(c, "address"));
            if workspace_name(&c.get("workspace").cloned().unwrap_or(json!({}))) != ws {
                dispatch_many(&[(format!("movetoworkspacesilent {},{}", ws, t),
                                 format!("hl.dsp.window.move({{ workspace = {}, window = \"{}\" }})", lua_q(&ws), t))]);
            }
            apply_rule(&gs(c, "address"), &scene_rule(&e), true, false, None);
        } else if !gs(&e, "cmd").is_empty() {
            let cmd = gs(&e, "cmd");
            dispatch_many(&[(format!("exec [workspace {} silent] {}", ws, cmd),
                             format!("hl.dsp.exec_cmd({}, {{ workspace = {} }})", lua_q(&cmd), lua_q(&format!("{} silent", ws))))]);
            pending.push(e);
        }
    }
    dispatch_many(&[(format!("workspace {}", ws), format!("hl.dsp.focus({{ workspace = {} }})", lua_q(&ws)))]);
    if !pending.is_empty() {
        place_when_open(pending, wait);
    }
}

/// Wait for launched apps to open (Hyprland's event socket), then place them.
fn place_when_open(mut pending: Vec<Value>, wait: u64) {
    let Ok(sig) = std::env::var("HYPRLAND_INSTANCE_SIGNATURE") else { return };
    let path = crate::paths::runtime().join("hypr").join(sig).join(".socket2.sock");
    let Ok(s) = std::os::unix::net::UnixStream::connect(path) else { return };
    let _ = s.set_read_timeout(Some(Duration::from_secs(1)));
    let end = Instant::now() + Duration::from_secs(wait);
    let mut rd = BufReader::new(s);
    let mut line = String::new();
    while !pending.is_empty() && Instant::now() < end {
        line.clear();
        match rd.read_line(&mut line) {
            Ok(0) => break,
            Ok(_) => {}
            Err(_) => continue,
        }
        let (ev, data) = line.trim_end().split_once(">>").unwrap_or(("", ""));
        if ev != "openwindow" {
            continue;
        }
        let parts: Vec<&str> = data.splitn(4, ',').collect();
        if parts.len() < 3 {
            continue;
        }
        if let Some(i) = pending.iter().position(|e| gs(e, "class") == parts[2]) {
            let e = pending.remove(i);
            std::thread::sleep(Duration::from_millis(300));
            apply_rule(&format!("0x{}", parts[0]), &scene_rule(&e), true, false, None);
        }
    }
}

pub fn set_profile(name: &str) {
    let mut cfg = config::load_config();
    cfg.insert("profile_override".into(), json!(if name.is_empty() || name == "auto" { "" } else { name }));
    let _ = config::save_config(&cfg);
    sync_rules(&cfg, false);
    let p = active_profile(&cfg, None);
    notify("Layout profile", if p.is_empty() { "No matching profile" } else { &p });
}
