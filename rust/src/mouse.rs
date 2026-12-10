//! Mouse and focus settings.

use crate::py;
use serde_json::Value;

pub enum Kind { Bool, Choice, Int, Float }
pub struct Opt {
    pub key: &'static str, pub sec: &'static str, pub opt: &'static str, pub kind: Kind, pub default: f64,
    pub label: &'static str, pub sub: Option<&'static str>, pub choices: &'static [&'static str], pub range: (f64, f64),
}

pub const ACCEL: [&str; 3] = ["", "flat", "adaptive"];

pub const OPTIONS: &[Opt] = &[
    Opt { key: "follow_mouse", sec: "input", opt: "follow_mouse", kind: Kind::Choice, default: 1.0, label: "Focus",
          sub: Some("How windows get keyboard focus"), range: (0.0, 0.0),
          choices: &["Click to focus", "Follow the mouse", "Hover moves mouse focus, click moves keyboard focus",
                     "Mouse and keyboard focus stay separate"] },
    Opt { key: "mouse_refocus", sec: "input", opt: "mouse_refocus", kind: Kind::Bool, default: 1.0,
          label: "Refocus while moving inside a window",
          sub: Some("With Follow the mouse: focus also changes without crossing a window edge"), choices: &[], range: (0.0, 0.0) },
    Opt { key: "float_switch_override_focus", sec: "input", opt: "float_switch_override_focus", kind: Kind::Choice,
          default: 1.0, label: "Between floating and tiled windows", sub: Some("Whether moving the mouse across them changes focus"),
          choices: &["Don't change focus", "Change focus", "Change focus, also between floating windows"], range: (0.0, 0.0) },
    Opt { key: "focus_on_close", sec: "input", opt: "focus_on_close", kind: Kind::Choice, default: 0.0,
          label: "When a window closes, focus", sub: None,
          choices: &["The next window in the layout", "The window under the mouse"], range: (0.0, 0.0) },
    Opt { key: "focus_on_activate", sec: "misc", opt: "focus_on_activate", kind: Kind::Bool, default: 0.0,
          label: "Focus apps that ask for attention", sub: Some("For example a link opening in your browser"), choices: &[], range: (0.0, 0.0) },
    Opt { key: "no_warps", sec: "cursor", opt: "no_warps", kind: Kind::Bool, default: 0.0,
          label: "Keep the mouse where it is when focus moves", sub: Some("Off: the cursor jumps to the newly focused window"),
          choices: &[], range: (0.0, 0.0) },
    Opt { key: "warp_on_change_workspace", sec: "cursor", opt: "warp_on_change_workspace", kind: Kind::Choice, default: 0.0,
          label: "Move the mouse when switching workspace", sub: None,
          choices: &["No", "Yes, to the last focused window", "Always"], range: (0.0, 0.0) },
    Opt { key: "hide_on_key_press", sec: "cursor", opt: "hide_on_key_press", kind: Kind::Bool, default: 0.0,
          label: "Hide the cursor while typing", sub: None, choices: &[], range: (0.0, 0.0) },
    Opt { key: "inactive_timeout", sec: "cursor", opt: "inactive_timeout", kind: Kind::Int, default: 0.0,
          label: "Hide the cursor when idle", sub: Some("Seconds; 0 never hides it"), choices: &[], range: (0.0, 120.0) },
    Opt { key: "sensitivity", sec: "input", opt: "sensitivity", kind: Kind::Float, default: 0.0, label: "Mouse speed",
          sub: Some("-1 slowest to 1 fastest; 0 unchanged"), choices: &[], range: (-1.0, 1.0) },
    Opt { key: "accel_profile", sec: "input", opt: "accel_profile", kind: Kind::Choice, default: 0.0, label: "Acceleration",
          sub: None, choices: &["Default", "Flat (no acceleration)", "Adaptive"], range: (0.0, 0.0) },
];

/// Lua for your mouse settings (only when Hyprsidius manages them).
pub fn build(m: &Value) -> Vec<String> {
    if !m.get("managed").map(py::truthy).unwrap_or(false) {
        return vec![];
    }
    let mut out = vec![];
    for o in OPTIONS {
        let Some(v) = m.get(o.key) else { continue };
        let val = if o.key == "accel_profile" {
            if !py::truthy(v) { continue; }
            format!("\"{}\"", ACCEL.get(py::int(v) as usize).copied().unwrap_or(""))
        } else {
            match o.kind {
                Kind::Bool => if py::truthy(v) { "true".into() } else { "false".into() },
                Kind::Float => py::fmt_g(py::float(v)),
                _ => py::int(v).to_string(),
            }
        };
        out.push(format!("pcall(hl.config, {{ {} = {{ {} = {} }} }})", o.sec, o.opt, val));
    }
    out
}

/// Hyprland's current values (falls back to its defaults).
pub fn current() -> serde_json::Map<String, Value> {
    let mut out = serde_json::Map::new();
    for o in OPTIONS {
        let v = crate::wsbehave::opt(&format!("{}:{}", o.sec, o.opt));
        let d = o.default;
        let val = match (&o.kind, v) {
            (_, None) => match o.kind { Kind::Bool => Value::Bool(d != 0.0), Kind::Float => serde_json::json!(d), _ => serde_json::json!(d as i64) },
            (_, Some(v)) if o.key == "accel_profile" => {
                let s = py::s(&v);
                serde_json::json!(ACCEL.iter().position(|a| *a == s).unwrap_or(0))
            }
            (Kind::Bool, Some(v)) => Value::Bool(py::int(&v) != 0),
            (Kind::Float, Some(v)) => serde_json::json!(py::float(&v)),
            (_, Some(v)) => serde_json::json!(py::int(&v)),
        };
        out.insert(o.key.into(), val);
    }
    out
}
