//! Placing windows: sizes and positions from rules, and workspaces onto their monitors.

use crate::config::{self, gb, gs, Cfg};
use crate::ipc::{self, dispatch_many};
use crate::py::{self, lua_q};
use crate::wsbehave::{selector, sorted_ws};
use serde_json::{json, Map, Value};

fn rnd(x: f64) -> i64 { x.round_ties_even() as i64 }
fn pct(x: f64) -> f64 { (x * 10.0).round_ties_even() / 10.0 }

/// Logical x, y, width, height of a monitor.
pub fn mon_geom(m: &Value) -> (f64, f64, f64, f64) {
    let (mut w, mut h) = (m.get("width").map(py::float).unwrap_or(1920.0), m.get("height").map(py::float).unwrap_or(1080.0));
    if m.get("transform").map(py::int).unwrap_or(0) % 2 != 0 {
        std::mem::swap(&mut w, &mut h);
    }
    let s = m.get("scale").map(py::float).filter(|s| *s != 0.0).unwrap_or(1.0);
    (m.get("x").map(py::float).unwrap_or(0.0), m.get("y").map(py::float).unwrap_or(0.0), w / s, h / s)
}

fn monitor_for<'a>(client: &Value, r: &Value, mons: &'a [Value]) -> Option<&'a Value> {
    let rm = gs(r, "monitor");
    (if !rm.is_empty() { mons.iter().find(|m| gs(m, "name") == rm) } else { None })
        .or_else(|| mons.iter().find(|m| m.get("id") == client.get("monitor") && m.get("id").is_some()))
        .or(mons.first())
}

fn size_of(c: &Value) -> (f64, f64) {
    let s = c.get("size").and_then(|v| v.as_array()).cloned().unwrap_or_default();
    (s.first().map(py::float).unwrap_or(0.0), s.get(1).map(py::float).unwrap_or(0.0))
}
fn at_of(c: &Value) -> (f64, f64) {
    let s = c.get("at").and_then(|v| v.as_array()).cloned().unwrap_or_default();
    (s.first().map(py::float).unwrap_or(0.0), s.get(1).map(py::float).unwrap_or(0.0))
}

/// A window's size and position as rule fields, in the rule's units and from its anchor.
pub fn capture(c: &Value, r: Option<&Value>) -> Map<String, Value> {
    let r = config::normalize(r.unwrap_or(&json!({})), None);
    let mons = ipc::list("monitors");
    let mon = mons.iter().find(|m| m.get("id") == c.get("monitor") && m.get("id").is_some());
    let (ox, oy, mw, mh) = mon.map(mon_geom).unwrap_or((0.0, 0.0, 1920.0, 1080.0));
    let (w, h) = size_of(c);
    let (ax, ay) = at_of(c);
    let (x, y) = (ax - ox, ay - oy);
    let anchor = gs(&r, "anchor");
    let offx = if anchor.ends_with("right") { mw - x - w } else { x };
    let offy = if anchor.starts_with("bottom") { mh - y - h } else { y };
    let mut out = Map::new();
    out.insert("monitor".into(), mon.map(|m| json!(gs(m, "name"))).unwrap_or(Value::Null));
    if gs(&r, "size_unit") == "%" {
        out.insert("width".into(), json!(pct(w / mw * 100.0)));
        out.insert("height".into(), json!(pct(h / mh * 100.0)));
    } else {
        out.insert("width".into(), json!(w as i64));
        out.insert("height".into(), json!(h as i64));
    }
    if gs(&r, "pos_unit") == "%" {
        out.insert("x".into(), json!(pct(offx / mw * 100.0)));
        out.insert("y".into(), json!(pct(offy / mh * 100.0)));
    } else {
        out.insert("x".into(), json!(rnd(offx)));
        out.insert("y".into(), json!(rnd(offy)));
    }
    out
}

/// Target (w, h, local x, local y, monitor x, monitor y) for a window under a rule.
pub fn target(c: &Value, r: &Value, mons: &[Value]) -> (i64, i64, i64, i64, i64, i64) {
    let (ox, oy, mw, mh) = monitor_for(c, r, mons).map(mon_geom).unwrap_or((0.0, 0.0, 1920.0, 1080.0));
    let (tw, th) = if gb(r, "size") {
        if gs(r, "size_unit") == "%" { (mw * py::float(&r["width"]) / 100.0, mh * py::float(&r["height"]) / 100.0) }
        else { (py::float(&r["width"]), py::float(&r["height"])) }
    } else { size_of(c) };
    let pctu = gs(r, "pos_unit") == "%";
    let offx = if pctu { mw * py::float(&r["x"]) / 100.0 } else { py::float(&r["x"]) };
    let offy = if pctu { mh * py::float(&r["y"]) / 100.0 } else { py::float(&r["y"]) };
    let anchor = gs(r, "anchor");
    let lx = if anchor.ends_with("right") { mw - tw - offx } else { offx };
    let ly = if anchor.starts_with("bottom") { mh - th - offy } else { offy };
    (rnd(tw), rnd(th), rnd(lx), rnd(ly), ox as i64, oy as i64)
}

fn move_pair(addr: &str, px: i64, py_: i64) -> (String, String) {
    let t = format!("address:{}", addr);
    (format!("movewindowpixel exact {} {},{}", px, py_, t),
     format!("hl.dsp.window.move({{ x = {}, y = {}, relative = false, window = \"{}\" }})", px, py_, t))
}

pub fn already_applied(c: &Value, r: &Value, mons: &[Value]) -> bool {
    let (tw, th, lx, ly, ox, oy) = target(c, r, mons);
    let (w, h) = size_of(c);
    let (ax, ay) = at_of(c);
    if gb(r, "size") && ((w - tw as f64).abs() > 2.0 || (h - th as f64).abs() > 2.0) {
        return false;
    }
    if gs(r, "position") == "saved" && ((ax - (ox + lx) as f64).abs() > 2.0 || (ay - (oy + ly) as f64).abs() > 2.0) {
        return false;
    }
    !(gb(r, "pin") && !gb(c, "pinned"))
}

pub fn apply_rule(addr: &str, rule: &Value, make_float: bool, focus: bool, client: Option<&Value>) {
    let r = config::normalize(rule, None);
    let owned;
    let c = match client { Some(c) => c, None => match ipc::find_client(addr) { Some(c) => { owned = c; &owned } None => return } };
    let t = format!("address:{}", addr);
    let lw = format!("window = \"{}\"", t);
    let mons = ipc::list("monitors");
    let (tw, th, lx, ly, ox, oy) = target(c, &r, &mons);
    let mut pairs: Vec<(String, String)> = vec![];
    let mode = gs(&r, "mode");
    let mut make_float = make_float;
    if mode == "tile" {
        if gb(c, "floating") {
            dispatch_many(&[(format!("settiled {}", t), format!("hl.dsp.window.float({{ action = \"toggle\", {} }})", lw))]);
        }
        return;
    }
    if mode == "fullscreen" || mode == "maximize" {
        if !gb(c, "fullscreen") {
            let m = if mode == "fullscreen" { 0 } else { 1 };
            dispatch_many(&[(format!("fullscreen {},{}", m, t), format!("hl.dsp.window.fullscreen({{ mode = {}, {} }})", m, lw))]);
        }
        return;
    }
    if mode == "float" {
        make_float = true;
    }
    if make_float && !gb(c, "floating") {
        pairs.push((format!("setfloating {}", t), format!("hl.dsp.window.float({{ action = \"toggle\", {} }})", lw)));
    }
    if gb(&r, "size") {
        pairs.push((format!("resizewindowpixel exact {} {},{}", tw, th, t),
                    format!("hl.dsp.window.resize({{ x = {}, y = {}, relative = false, {} }})", tw, th, lw)));
    }
    if gb(&r, "pin") && !gb(c, "pinned") {
        pairs.push((format!("pin {}", t), format!("hl.dsp.window.pin({{ {} }})", lw)));
    }
    if focus {
        pairs.push((format!("focuswindow {}", t), format!("hl.dsp.focus({{ {} }})", lw)));
    }
    let mut calibrate = None;
    match gs(&r, "position").as_str() {
        "center" => {
            let center = ("centerwindow 1".to_string(), format!("hl.dsp.window.center({{ {} }})", lw));
            if ipc::lua_mode() || focus {
                pairs.push(center);
            } else if gs(&ipc::json("activewindow"), "address") == addr {
                pairs.push(center);
            }
        }
        "saved" => {
            let rel = config::load_state().get("move_relative").cloned();
            let relb = rel.as_ref().map(py::truthy);
            pairs.push(if relb == Some(true) { move_pair(addr, lx, ly) } else { move_pair(addr, ox + lx, oy + ly) });
            if rel.is_none() || rel == Some(Value::Null) {
                if (ox, oy) != (0, 0) {
                    calibrate = Some((ox, oy, lx, ly));
                }
            }
        }
        _ => {}
    }
    dispatch_many(&pairs);
    if let Some((ox, oy, x, y)) = calibrate { // learn once whether "exact" moves are global or monitor-relative
        std::thread::sleep(std::time::Duration::from_millis(400));
        if let Some(c2) = ipc::find_client(addr) {
            let (ax, ay) = at_of(&c2);
            let (ax, ay) = (ax as i64, ay as i64);
            if (ax - x - 2 * ox).abs() < 4 && (ay - y - 2 * oy).abs() < 4 {
                config::set_state(&[("move_relative", json!(true))]);
                dispatch_many(&[move_pair(addr, x, y)]);
            } else if (ax - x - ox).abs() < 4 && (ay - y - oy).abs() < 4 {
                config::set_state(&[("move_relative", json!(false))]);
            }
        }
    }
}

// ---------------------------------------------------------------- workspaces
pub fn noirglass_workspaces(primary: &str, names: &[String]) -> Map<String, Value> {
    let others: Vec<&String> = names.iter().filter(|n| *n != primary).collect();
    let second = others.first().map(|s| s.as_str()).unwrap_or(primary);
    let mut m = Map::new();
    m.insert("1".into(), json!(primary));
    m.insert("gaming".into(), json!(primary));
    for i in 2..6 {
        m.insert(i.to_string(), json!(second));
    }
    m
}

/// The only workspaces that exist: 1-5 and gaming.
pub fn allowed(name: &str) -> bool { crate::wsbehave::DEFAULT_WORKSPACES.contains(&name) }

/// Which monitor each allowed workspace lives on: your placement if managed, else the Noir Glass layout.
/// Every connected monitor gets at least one, so Hyprland never has a reason to make up another.
pub fn workspace_map(cfg: &Cfg, names: &[String]) -> Map<String, Value> {
    if names.is_empty() { return Map::new(); }
    let ws = cfg.get("workspaces").cloned().unwrap_or(json!({}));
    let prim = cfg.get("primary_monitor").map(py::s).filter(|p| names.contains(p)).unwrap_or_else(|| names[0].clone());
    let mut map = noirglass_workspaces(&prim, names);
    if gb(&ws, "managed") {
        if let Some(mine) = ws.get("map").and_then(|v| v.as_object()) {
            for (k, v) in mine.iter().filter(|(k, _)| allowed(k)) { map.insert(k.clone(), v.clone()); }
        }
    }
    for n in names {
        if map.values().any(|m| m.as_str() == Some(n.as_str())) { continue; }
        let spare = ["5", "4", "3", "2", "1"].iter().find(|w| {
            let on = py::s(&map[**w]);
            !names.contains(&on) || map.values().filter(|m| m.as_str() == Some(on.as_str())).count() > 1
        });
        if let Some(w) = spare { map.insert(w.to_string(), json!(n)); }
    }
    map
}

/// Move existing workspaces onto their monitors now (rules only cover new workspaces).
pub fn place_workspaces(cfg: &Cfg, login: bool) {
    let map = workspace_map(cfg, &ipc::current_monitor_names());
    if map.is_empty() {
        return;
    }
    let connected: std::collections::HashSet<String> = ipc::current_monitor_names().into_iter().collect();
    let act = ipc::json("activeworkspace");
    let existing: std::collections::HashSet<String> = ipc::list("workspaces").iter().map(|w| py::s(config::get(w, "name"))).collect();
    let mut pairs = vec![];
    for w in sorted_ws(map.keys().cloned()) {
        let mon = py::s(&map[&w]);
        let sel = selector(&w);
        if !py::isdigit(&w) && !existing.contains(sel.strip_prefix("name:").unwrap_or(&sel)) {
            continue;
        }
        if connected.contains(&mon) {
            pairs.push((format!("moveworkspacetomonitor {} {}", sel, mon),
                        format!("hl.dsp.workspace.move({{ workspace = {}, monitor = {} }})", lua_q(&sel), lua_q(&mon))));
        }
    }
    let back = if login { "1".to_string() } else {
        Some(gs(&act, "name")).filter(|s| !s.is_empty()).unwrap_or_else(|| act.get("id").map(py::s).unwrap_or_else(|| "1".into()))
    };
    let sel = selector(&back);
    pairs.push((format!("workspace {}", sel), format!("hl.dsp.focus({{ workspace = {} }})", lua_q(&sel))));
    dispatch_many(&pairs);
}

/// Windows on a workspace you didn't assign go to that monitor's own workspace. Returns how many moved.
pub fn tidy_workspaces(cfg: &Cfg, back: Option<&str>) -> usize {
    let map = workspace_map(cfg, &ipc::current_monitor_names());
    if map.is_empty() {
        return 0;
    }
    let mut homes: Vec<(String, String)> = vec![];
    for w in sorted_ws(map.keys().cloned()) {
        let mon = py::s(&map[&w]);
        if !homes.iter().any(|(m, _)| *m == mon) {
            homes.push((mon, w));
        }
    }
    let home = |m: &str| homes.iter().find(|(mm, _)| mm == m).map(|(_, w)| w.clone());
    let mut stray: Vec<(i64, String)> = vec![];
    for w in ipc::list("workspaces") {
        let name = py::s(config::get(&w, "name"));
        let mon = gs(&w, "monitor");
        let id = w.get("id").map(py::int).unwrap_or(0);
        if allowed(&name) || name.starts_with("special") || id == 0 || home(&mon).is_none() {
            continue;
        }
        stray.push((id, mon));
    }
    if stray.is_empty() {
        return 0;
    }
    let mut pairs = vec![];
    let mut moved = 0;
    for c in ipc::list("clients") {
        let wid = c.get("workspace").and_then(|w| w.get("id")).map(py::int);
        let Some((_, mon)) = stray.iter().find(|(i, _)| Some(*i) == wid) else { continue };
        if !c.get("mapped").map(py::truthy).unwrap_or(true) {
            continue;
        }
        let t = format!("address:{}", gs(&c, "address"));
        let sel = selector(&home(mon).unwrap());
        pairs.push((format!("movetoworkspacesilent {},{}", sel, t),
                    format!("hl.dsp.window.move({{ workspace = {}, window = \"{}\", follow = false }})", lua_q(&sel), t)));
        moved += 1;
    }
    for m in ipc::list("monitors") {
        let aid = m.get("activeWorkspace").and_then(|w| w.get("id")).map(py::int);
        let name = gs(&m, "name");
        if stray.iter().any(|(i, _)| Some(*i) == aid) && home(&name).is_some() {
            let target = match back { Some(b) if map.get(b).map(py::s).as_deref() == Some(name.as_str()) => b.to_string(), _ => home(&name).unwrap() };
            let sel = selector(&target);
            pairs.push((format!("focusworkspaceoncurrentmonitor {}", sel), format!("hl.dsp.focus({{ workspace = {} }})", lua_q(&sel))));
        }
    }
    if !pairs.is_empty() {
        dispatch_many(&pairs);
    }
    moved
}

/// Mark the primary monitor for X11 apps and games.
pub fn set_x11_primary(name: Option<String>) -> bool {
    let name = name.or_else(|| config::load_config().get("primary_monitor").map(py::s)).filter(|s| !s.is_empty() && s != "None");
    match name {
        Some(n) if crate::sys::which("xrandr").is_some() => crate::sys::run_ok(&["xrandr", "--output", &n, "--primary"]),
        _ => false,
    }
}
