//! Remembering where floating windows were left, per app, as percentages of the monitor.
//! Saved rules always win; this only fills in for apps that have none that place them.

use crate::config::{self, gb, gs, Cfg};
use crate::{ipc, paths, place, py};
use serde_json::{json, Map, Value};

fn file() -> std::path::PathBuf { paths::config_dir().join("remembered.json") }

pub fn load() -> Map<String, Value> {
    std::fs::read_to_string(file()).ok().and_then(|t| serde_json::from_str::<Value>(&t).ok())
        .and_then(|v| v.as_object().cloned()).unwrap_or_default()
}

pub fn forget(cls: Option<&str>) {
    let mut m = load();
    match cls { Some(c) => { m.shift_remove(c); } None => m.clear() }
    let _ = config::write_json(&file(), &Value::Object(m));
}

pub fn enabled(cfg: &Cfg) -> bool { cfg.get("remember").map(py::truthy).unwrap_or(false) }

/// Does this rule of yours already say where the window goes?
pub fn places(rule: &Value) -> bool {
    !gs(rule, "class").is_empty() && (gb(rule, "size") || gs(rule, "position") != "none"
        || ["tile", "fullscreen", "maximize"].contains(&gs(rule, "mode").as_str()) || gb(rule, "pin"))
}

/// Only an app's single window is remembered or placed, so dialogs and second windows are left alone.
fn alone(c: &Value, all: &[Value]) -> bool { all.iter().filter(|o| gs(o, "class") == gs(c, "class")).count() == 1 }

/// The remembered layout of this window's app, as a rule.
pub fn rule_for(c: &Value) -> Option<Value> {
    if !alone(c, &ipc::clients()) { return None; }
    let m = load().get(&gs(c, "class")).cloned()?;
    Some(config::normalize(&json!({"class": gs(c, "class"), "size": true, "size_unit": "%", "width": m["width"], "height": m["height"],
        "position": "saved", "pos_unit": "%", "x": m["x"], "y": m["y"], "anchor": "top-left", "monitor": m["monitor"]}), None))
}

/// Your rule with the remembered size and place added, so its workspace and other choices still apply.
pub fn fill(rule: Option<Value>, remembered: Value) -> Value {
    let Some(mut r) = rule else { return remembered };
    for k in ["size", "size_unit", "width", "height", "position", "pos_unit", "x", "y", "anchor"] {
        r[k] = remembered[k].clone();
    }
    if gs(&r, "monitor").is_empty() { r["monitor"] = remembered["monitor"].clone(); }
    r
}

/// Note where the floating windows in `addrs` are now. Writes only when something moved.
pub fn record(clients: &[Value], settled: impl Fn(&str) -> bool) {
    let mut m = load();
    let mut changed = false;
    let base = json!({"size_unit": "%", "pos_unit": "%", "anchor": "top-left"});
    for c in clients {
        let cls = gs(c, "class");
        if !gb(c, "floating") || gb(c, "fullscreen") || cls == paths::APP_ID || !settled(&gs(c, "address")) || !alone(c, clients) { continue; }
        let now = Value::Object(place::capture(c, Some(&base)));
        if m.get(&cls) != Some(&now) { m.insert(cls, now); changed = true; }
    }
    if changed { let _ = config::write_json(&file(), &Value::Object(m)); }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn remembering_keeps_the_rest_of_your_rule() {
        let r = fill(Some(json!({"class": "a", "workspace": "3", "monitor": ""})), json!({"size": true, "width": 40, "monitor": "DP-1"}));
        assert_eq!((r["workspace"].as_str(), r["width"].as_i64(), r["monitor"].as_str()), (Some("3"), Some(40), Some("DP-1")));
    }
}
