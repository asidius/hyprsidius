//! Settings: ~/.config/hyprsidius/sizes.json, read and written exactly as the Python version did, including
//! its upgrades from older formats and keys this version doesn't know (they're kept).

use crate::paths;
use crate::py;
use serde_json::{json, Map, Value};
use std::fs;
use std::path::Path;

pub const CONFIG_VERSION: i64 = 3;
pub const MODES: [&str; 5] = ["", "float", "tile", "fullscreen", "maximize"];
pub const MODE_LABELS: [&str; 5] = ["Leave as it opens", "Floating", "Tiled", "Fullscreen", "Maximized"];
pub const POSITIONS: [&str; 3] = ["center", "saved", "none"];
pub const POSITION_LABELS: [&str; 3] = ["Center on screen", "Saved position", "Don't move"];
pub const ANCHORS: [&str; 4] = ["top-left", "top-right", "bottom-left", "bottom-right"];
pub const ANCHOR_LABELS: [&str; 4] = ["Top left", "Top right", "Bottom left", "Bottom right"];
pub const UNITS: [&str; 2] = ["px", "%"];
pub const UNIT_LABELS: [&str; 2] = ["Pixels", "% of screen"];
const KEEP_BACKUPS: usize = 20;

pub type Cfg = Map<String, Value>;

fn rule_defaults() -> Value {
    json!({
        "enabled": true, "class": "", "profile": "", "title": "", "workspace": "", "mode": "",
        "on_open": false, "size": true, "size_unit": "px", "width": 1200, "height": 800,
        "position": "center", "anchor": "top-left", "pos_unit": "px", "x": 0, "y": 0,
        "monitor": null, "pin": false, "opacity": 1.0, "no_anim": false,
        "border": false, "border_size": 2, "border_color": "rgba(33ccffee)"
    })
}

pub fn appearance_defaults() -> Value {
    json!({
        "enabled": false, "border_size": 2, "active": ["rgba(33ccffee)", "rgba(00ff99ee)"],
        "gradient": true, "angle": 45, "inactive": "rgba(595959aa)", "rounding": 10,
        "gaps_in": 5, "gaps_out": 20, "palette": "off", "palette_image": ""
    })
}

pub fn monitor_defaults() -> Value {
    json!({
        "managed": false, "disabled": false, "mode": "preferred", "full_range": false,
        "refresh": 60, "position": "auto", "scale": 1.0, "transform": 0, "vrr": 0, "bitdepth": 8
    })
}

fn bind_defaults() -> Value {
    json!({"save_active": "SUPER + ALT + S", "apply_active": "SUPER + ALT + R", "scene_save": ""})
}

fn setdefault(m: &mut Map<String, Value>, k: &str, v: Value) {
    if !m.contains_key(k) {
        m.insert(k.to_string(), v);
    }
}

/// `{**defaults, **given}`: defaults' order first, then keys only the given map has.
pub fn merged(defaults: Value, given: Option<&Value>) -> Value {
    let mut out = match defaults { Value::Object(m) => m, _ => Map::new() };
    if let Some(Value::Object(g)) = given {
        for (k, v) in g {
            out.insert(k.clone(), v.clone());
        }
    }
    Value::Object(out)
}

fn in_list(v: Option<&Value>, list: &[&str]) -> bool {
    matches!(v, Some(Value::String(s)) if list.contains(&s.as_str()))
}

/// One window rule with every field present and valid.
pub fn normalize(r: &Value, cls: Option<&str>) -> Value {
    let mut r = match r { Value::Object(m) => m.clone(), _ => Map::new() };
    if !in_list(r.get("position"), &POSITIONS) {
        let center = r.get("center").map(py::truthy).unwrap_or(true);
        r.insert("position".into(), json!(if center { "center" } else { "none" }));
    }
    r.shift_remove("center");
    if let Value::Object(d) = rule_defaults() {
        for (k, v) in d {
            setdefault(&mut r, &k, v);
        }
    }
    if let Some(c) = cls {
        r.insert("class".into(), json!(c));
    }
    if !in_list(r.get("anchor"), &ANCHORS) {
        r.insert("anchor".into(), json!("top-left"));
    }
    for k in ["size_unit", "pos_unit"] {
        if !in_list(r.get(k), &UNITS) {
            r.insert(k.into(), json!("px"));
        }
    }
    setdefault(&mut r, "id", json!(py::short_id()));
    Value::Object(r)
}

fn migrate_old_name() {
    let (new, old) = (paths::config_dir(), paths::old_config_dir());
    if !new.exists() && old.exists() {
        let _ = fs::create_dir_all(&new);
        for f in ["sizes.json", "state.json"] {
            if old.join(f).exists() {
                let _ = fs::copy(old.join(f), new.join(f));
            }
        }
    }
}

fn timestamp() -> String {
    // local time like time.strftime('%Y%m%d-%H%M%S')
    let out = std::process::Command::new("date").arg("+%Y%m%d-%H%M%S").output();
    match out {
        Ok(o) if o.status.success() => String::from_utf8_lossy(&o.stdout).trim().to_string(),
        _ => format!("{}", std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)),
    }
}

/// Copy the settings file into backups/. Never fails the caller.
/// Tag for a settings file that can't be read. Each different one is kept, since saving replaces it with defaults.
const UNREADABLE: &str = "unreadable";

pub fn backup_config(tag: &str, once: bool) -> Option<std::path::PathBuf> {
    let src = paths::config_file();
    if !src.exists() {
        return None;
    }
    let dir = paths::backup_dir();
    fs::create_dir_all(&dir).ok()?;
    let prefix = format!("sizes-{}-", tag);
    let list = |d: &Path| -> Vec<std::path::PathBuf> {
        fs::read_dir(d).map(|it| it.flatten().map(|e| e.path()).collect()).unwrap_or_default()
    };
    if once && list(&dir).iter().any(|p| {
        let n = p.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
        n.starts_with(&prefix) && n.ends_with(".json")
    }) {
        return None;
    }
    // Same broken file as last time: already kept.
    if tag == UNREADABLE {
        let now = fs::read(&src).ok();
        if list(&dir).iter().any(|p| p.file_name().map(|n| n.to_string_lossy().starts_with(&prefix)).unwrap_or(false) && fs::read(p).ok() == now) {
            return None;
        }
    }
    let stamp = timestamp();
    let mut dst = dir.join(format!("sizes-{}-{}.json", tag, stamp));
    let mut n = 2;
    while dst.exists() { // two in the same second
        dst = dir.join(format!("sizes-{}-{}-{}.json", tag, stamp, n));
        n += 1;
    }
    fs::copy(&src, &dst).ok()?;
    let mut old: Vec<_> = list(&dir).into_iter().filter(|p| {
        let n = p.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
        n.starts_with("sizes-") && n.ends_with(".json")
    }).collect();
    old.sort_by_key(|p| fs::metadata(p).and_then(|m| m.modified()).ok());
    if old.len() > KEEP_BACKUPS {
        for p in &old[..old.len() - KEEP_BACKUPS] {
            let _ = fs::remove_file(p);
        }
    }
    Some(dst)
}

fn disk_version(raw: &Cfg) -> i64 {
    match raw.get("version") {
        Some(v) => py::int(v),
        None => if raw.is_empty() { CONFIG_VERSION } else { 1 },
    }
}

fn migrate(mut cfg: Cfg, ver: i64) -> Cfg {
    if ver < 2 { // v1: {"apps": {class: rule}} -> v2: {"rules": [rule, ...]}
        let mut rules: Vec<Value> = cfg.get("rules").and_then(|v| v.as_array()).cloned().unwrap_or_default();
        if let Some(Value::Object(apps)) = cfg.get("apps") {
            for (cls, r) in apps {
                if r.is_object() {
                    rules.push(normalize(r, Some(cls)));
                }
            }
        }
        cfg.insert("rules".into(), Value::Array(rules));
        cfg.shift_remove("apps");
    }
    if ver < 3 {
        setdefault(&mut cfg, "programs", json!({}));
    }
    cfg
}

pub fn load_config() -> Cfg {
    migrate_old_name();
    let mut cfg: Cfg = match fs::read_to_string(paths::config_file()) {
        Ok(text) => match serde_json::from_str::<Value>(&text) {
            Ok(Value::Object(m)) => m,
            _ => { backup_config(UNREADABLE, false); Map::new() }
        },
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Map::new(),
        Err(_) => { backup_config(UNREADABLE, false); Map::new() }
    };
    let ver = disk_version(&cfg);
    if ver < CONFIG_VERSION {
        backup_config(&format!("v{}", ver), true);
        cfg = migrate(cfg, ver);
    }
    let rules: Vec<Value> = cfg.get("rules").and_then(|v| v.as_array()).cloned().unwrap_or_default()
        .iter().map(|r| normalize(r, None))
        .filter(|r| py::truthy(&r["class"])).collect();
    cfg.insert("rules".into(), Value::Array(rules));
    let d = cfg.get("default").cloned().unwrap_or(json!({"enabled": false}));
    cfg.insert("default".into(), normalize(&d, None));
    let a = merged(appearance_defaults(), cfg.get("appearance"));
    cfg.insert("appearance".into(), a);
    let mut mons = Map::new();
    if let Some(Value::Object(m)) = cfg.get("monitors") {
        for (k, v) in m {
            mons.insert(k.clone(), merged(monitor_defaults(), Some(v)));
        }
    }
    cfg.insert("monitors".into(), Value::Object(mons));
    setdefault(&mut cfg, "profiles", json!({}));
    setdefault(&mut cfg, "profile_override", json!(""));
    setdefault(&mut cfg, "scenes", json!({}));
    let b = merged(bind_defaults(), cfg.get("binds"));
    cfg.insert("binds".into(), b);
    setdefault(&mut cfg, "tray", json!(false));
    setdefault(&mut cfg, "float_self", json!(true));
    setdefault(&mut cfg, "float_all", json!(false));
    setdefault(&mut cfg, "remember", json!(false));
    setdefault(&mut cfg, "wall_theme", json!(true));
    setdefault(&mut cfg, "tray_commands", json!([{"name": "EAC setup (boot)", "command": "sudo eac-setup boot", "terminal": true}]));
    setdefault(&mut cfg, "programs", json!({}));
    setdefault(&mut cfg, "keybinds", json!([]));
    setdefault(&mut cfg, "ws_behaviour", json!({}));
    setdefault(&mut cfg, "app_homes", json!([]));
    setdefault(&mut cfg, "mouse", json!({"managed": false}));
    let mut w = merged(json!({"managed": false, "map": {}}), cfg.get("workspaces"));
    // only 1-5 and gaming exist: forget anything saved for another one
    if let Some(m) = w.get_mut("map").and_then(|m| m.as_object_mut()) { m.retain(|k, _| crate::place::allowed(k)); }
    if let Some(m) = cfg.get_mut("ws_behaviour").and_then(|m| m.as_object_mut()) { m.retain(|k, _| crate::place::allowed(k)); }
    cfg.insert("workspaces".into(), w);
    cfg.insert("version".into(), json!(ver.max(CONFIG_VERSION)));
    cfg
}

pub fn write_json(path: &Path, data: &Value) -> std::io::Result<()> {
    if let Some(p) = path.parent() {
        fs::create_dir_all(p)?;
    }
    // The service and the window can save at the same moment, so each has its own temporary file.
    let tmp = path.with_extension(format!("{}.tmp", std::process::id()));
    fs::write(&tmp, serde_json::to_string_pretty(data).unwrap_or_default())?;
    fs::rename(tmp, path)
}

pub fn save_config(cfg: &Cfg) -> std::io::Result<()> {
    if let Ok(text) = fs::read_to_string(paths::config_file()) {
        if let Ok(Value::Object(disk)) = serde_json::from_str::<Value>(&text) {
            if let Some(v) = disk.get("version") {
                if py::int(v) > CONFIG_VERSION {
                    backup_config(&format!("newer-v{}", py::s(v)), true);
                }
            }
        }
    }
    write_json(&paths::config_file(), &Value::Object(cfg.clone()))
}

pub fn load_state() -> Cfg {
    fs::read_to_string(paths::state_file()).ok()
        .and_then(|t| serde_json::from_str::<Value>(&t).ok())
        .and_then(|v| if let Value::Object(m) = v { Some(m) } else { None })
        .unwrap_or_default()
}

pub fn set_state(kv: &[(&str, Value)]) {
    let mut st = load_state();
    for (k, v) in kv {
        st.insert(k.to_string(), v.clone());
    }
    let _ = write_json(&paths::state_file(), &Value::Object(st));
}

// ---- convenient reads from a settings map
pub fn get<'a>(m: &'a Value, k: &str) -> &'a Value {
    static NULL: Value = Value::Null;
    m.get(k).unwrap_or(&NULL)
}
pub fn gs(m: &Value, k: &str) -> String {
    match m.get(k) { Some(Value::String(s)) => s.clone(), Some(Value::Null) | None => String::new(), Some(v) => py::s(v) }
}
pub fn gb(m: &Value, k: &str) -> bool { m.get(k).map(py::truthy).unwrap_or(false) }
pub fn gb_or(m: &Value, k: &str, d: bool) -> bool { m.get(k).map(py::truthy).unwrap_or(d) }

#[cfg(test)]
mod tests {
    #[test]
    fn broken_settings_are_kept() {
        let home = std::env::temp_dir().join(format!("hyprsidius-cfg-{}", std::process::id()));
        std::env::set_var("HOME", &home);
        std::env::set_var("XDG_CONFIG_HOME", home.join(".config"));
        let f = super::paths::config_file();
        std::fs::create_dir_all(f.parent().unwrap()).unwrap();
        for text in ["{broken one", "{broken two"] {
            std::fs::write(&f, text).unwrap();
            super::load_config();
            super::load_config();
        }
        let mut kept: Vec<String> = std::fs::read_dir(super::paths::backup_dir()).unwrap().flatten().map(|e| std::fs::read_to_string(e.path()).unwrap()).collect();
        kept.sort();
        assert_eq!(kept, ["{broken one", "{broken two"]);
        let _ = std::fs::remove_dir_all(&home);
    }
}
