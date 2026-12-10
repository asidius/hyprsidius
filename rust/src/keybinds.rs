//! Keybinds: read Hyprland's current binds, compare key combos, and turn your changes into Lua.

use crate::config::gs;
use crate::ipc;
use crate::py::{self, lua_q, shquote};
use regex::Regex;
use serde_json::{json, Map, Value};
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::OnceLock;

pub const MOD_BITS: [(i64, &str); 8] = [(64, "SUPER"), (4, "CTRL"), (8, "ALT"), (1, "SHIFT"), (2, "CAPS"),
                                         (16, "MOD2"), (32, "MOD3"), (128, "MOD5")];

fn alias(u: &str) -> &str {
    match u {
        "CONTROL" => "CTRL", "WIN" | "LOGO" | "MOD4" | "META" | "SUPER_L" | "SUPER_R" => "SUPER", "MOD1" => "ALT",
        other => other,
    }
}

fn is_mod(u: &str) -> bool { MOD_BITS.iter().any(|(_, m)| *m == u) }

/// 'super+shift+q' -> 'SUPER + SHIFT + Q' (stable order, so combos can be compared).
pub fn norm(combo: &str) -> String {
    let mut mods = vec![];
    let mut key = String::new();
    for p in combo.replace(',', "+").split('+').map(str::trim).filter(|p| !p.is_empty()) {
        let up = p.to_uppercase();
        let u = alias(&up);
        if is_mod(u) {
            mods.push(u.to_string());
        } else {
            key = if p.chars().count() == 1 { up.clone() } else { p.to_string() };
        }
    }
    let mut out: Vec<String> = MOD_BITS.iter().map(|(_, m)| m.to_string()).filter(|m| mods.contains(m)).collect();
    if !key.is_empty() {
        out.push(key);
    }
    out.join(" + ")
}

pub fn same(a: &str, b: &str) -> bool { norm(a).to_lowercase() == norm(b).to_lowercase() }

pub fn from_hypr(b: &Value) -> String {
    let mm = py::int(b.get("modmask").unwrap_or(&json!(0)));
    let mut parts: Vec<String> = MOD_BITS.iter().filter(|(bit, _)| mm & bit != 0).map(|(_, n)| n.to_string()).collect();
    let mut key = gs(b, "key");
    if key.is_empty() {
        if let Some(k) = b.get("keycode").filter(|v| py::truthy(v)) {
            key = format!("code:{}", py::s(k));
        }
    }
    parts.push(key);
    norm(&parts.join(" + "))
}

fn keycodes() -> &'static HashMap<i64, String> {
    static K: OnceLock<HashMap<i64, String>> = OnceLock::new();
    K.get_or_init(|| {
        let mut m = HashMap::new();
        for (c0, row) in [(10, "1234567890-="), (24, "QWERTYUIOP[]"), (38, "ASDFGHJKL;'"), (52, "ZXCVBNM,./")] {
            for (i, ch) in row.chars().enumerate() {
                m.insert(c0 + i as i64, ch.to_string());
            }
        }
        for (k, v) in [(9, "Escape"), (22, "Backspace"), (23, "Tab"), (36, "Return"), (65, "Space"), (49, "`"), (51, "\\"),
                       (67, "F1"), (68, "F2"), (69, "F3"), (70, "F4"), (71, "F5"), (72, "F6"), (73, "F7"), (74, "F8"),
                       (75, "F9"), (76, "F10"), (95, "F11"), (96, "F12"), (110, "Home"), (111, "Up"), (112, "Page Up"),
                       (113, "Left"), (114, "Right"), (115, "End"), (116, "Down"), (117, "Page Down"), (118, "Insert"),
                       (119, "Delete"), (107, "Print"), (87, "Num 1"), (88, "Num 2"), (89, "Num 3"), (83, "Num 4"),
                       (84, "Num 5"), (85, "Num 6"), (79, "Num 7"), (80, "Num 8"), (81, "Num 9"), (90, "Num 0")] {
            m.insert(k, v.to_string());
        }
        m
    })
}

fn code_re() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| Regex::new(r"(?i)^code:(\d+)$").unwrap())
}

/// 'SUPER + ALT + code:10' -> 'Super + Alt + 1'. Display only.
pub fn pretty(combo: &str) -> String {
    combo.split(" + ").map(str::trim).filter(|p| !p.is_empty()).map(|p| {
        if let Some(c) = code_re().captures(p) {
            keycodes().get(&c[1].parse::<i64>().unwrap_or(-1)).cloned().unwrap_or_else(|| p.to_string())
        } else {
            match p.to_uppercase().as_str() { "SUPER" => "Super".into(), "CTRL" => "Ctrl".into(), "ALT" => "Alt".into(),
                                              "SHIFT" => "Shift".into(), _ => p.to_string() }
        }
    }).collect::<Vec<_>>().join(" + ")
}

fn dsp_name(k: &str) -> Option<&'static str> {
    Some(match k {
        "window.close" | "close" => "Close window", "window.kill" | "kill" => "Kill window",
        "window.float" | "float" => "Float or tile window", "window.fullscreen" | "fullscreen" => "Fullscreen",
        "window.pseudo" | "pseudo" => "Pseudotile", "window.pin" | "pin" => "Pin window",
        "window.move" | "move" => "Move window", "window.drag" | "drag" => "Drag window",
        "window.resize" | "resize" => "Resize window", "window.cycle_next" => "Next window",
        "window.toggle_group" => "Toggle group", "focus" => "Focus", "layout" => "Layout",
        "exec_cmd" | "exec" => "Run", "exit" => "Exit Hyprland", "workspace.toggle_special" => "Special workspace",
        "workspace.move" => "Move workspace",
        _ => return None,
    })
}

fn name(d: &str) -> Option<&'static str> {
    Some(match d {
        "exec" => "Run", "killactive" => "Close window", "forcekillactive" => "Kill window",
        "togglefloating" => "Float or tile window", "setfloating" => "Float window", "fullscreen" => "Fullscreen",
        "pseudo" => "Pseudotile", "pin" => "Pin window", "workspace" => "Go to workspace",
        "movetoworkspace" => "Move window to workspace", "movetoworkspacesilent" => "Send window to workspace",
        "movefocus" => "Focus", "movewindow" => "Move window", "togglespecialworkspace" => "Toggle special workspace",
        "layoutmsg" => "Layout", "exit" => "Exit Hyprland", "resizeactive" => "Resize window", "togglesplit" => "Toggle split",
        "cyclenext" => "Next window", "focusmonitor" => "Focus monitor", "global" => "Shortcut", "submap" => "Submap",
        _ => return None,
    })
}

fn dirs(a: &str) -> Option<&'static str> {
    Some(match a { "l" | "left" => "left", "r" | "right" => "right", "u" | "up" => "up", "d" | "down" => "down", _ => return None })
}

pub fn describe(dispatcher: &str, arg: &str) -> String {
    let d = dispatcher;
    if d.starts_with("function") {
        return "Custom action from your Lua config".into();
    }
    let re = Regex::new(r"^hl\.dispatcher\((.*)\)$").unwrap();
    let m = re.captures(d);
    if m.is_some() || d.starts_with("hl.") {
        let key = match &m { Some(c) => c[1].trim().to_string(), None => d.strip_prefix("hl.dsp.").unwrap_or(d).trim().to_string() };
        return dsp_name(&key).map(String::from).unwrap_or_else(|| {
            let k = key.replace('_', " ").replace('.', " ");
            if k.is_empty() { "Hyprland action".into() } else { k }
        });
    }
    let n = name(d).map(String::from).unwrap_or_else(|| {
        let k = d.replace("hl.dsp.", "").replace('_', " ");
        if k.is_empty() { "Hyprland action".into() } else { k }
    });
    let a = arg.trim();
    if a.is_empty() { n } else { format!("{}: {}", n, a) }
}

fn lua_files() -> Vec<PathBuf> {
    let rules = crate::paths::rules_file();
    let roots = [crate::paths::hypr_dir(), crate::paths::home().join(".local/share/omarchy/default/hypr"),
                 PathBuf::from("/usr/share/omarchy/default/hypr")];
    let mut seen = std::collections::HashSet::new();
    let mut out = vec![];
    for r in roots {
        let mut fs = crate::wsbehave::rglob(&r, ".lua");
        fs.sort();
        for f in fs {
            if f != rules && seen.insert(f.clone()) {
                out.push(f);
            }
        }
    }
    out
}

const STR: &str = r#""((?:[^"\\]|\\.)*)""#;

fn friendly(rest: &str) -> String {
    let r1 = Regex::new(&format!(r"(?:exec_cmd|\bX)\s*\(\s*{}", STR)).unwrap();
    if let Some(m) = r1.captures(rest) {
        return format!("Run: {}", m[1].replace("\\\\", "\\"));
    }
    let r2 = Regex::new(r"hl\.dsp\.([a-z_.]+)\(([^)]*)\)").unwrap();
    if let Some(m) = r2.captures(rest) {
        let key = &m[1];
        let nm = dsp_name(key).map(String::from).unwrap_or_else(|| key.replace('_', " ").replace('.', " "));
        let ra = Regex::new(r#"(?:direction|workspace|mode|action)\s*=\s*"?([\w:+-]+)"?"#).unwrap();
        let mut a: Vec<String> = ra.captures_iter(&m[2]).map(|c| c[1].to_string()).collect();
        let raw = m[2].trim().trim_matches('"');
        if a.is_empty() && !raw.is_empty() {
            a = vec![raw.to_string()];
        }
        a.retain(|x| x != "toggle");
        if key == "window.fullscreen" || key == "fullscreen" {
            return if a.first().map(|s| s.as_str()) == Some("1") { "Maximize window".into() } else { "Fullscreen".into() };
        }
        return if a.is_empty() { nm } else { format!("{}: {}", nm, a.join(", ")) };
    }
    String::new()
}

/// What binds do, read from the Lua files (Hyprland itself only says 'hl.dispatcher(x)').
pub fn source_actions() -> HashMap<String, String> {
    let mut out = HashMap::new();
    let vre = Regex::new(&format!(r"\blocal\s+(\w+)\s*=\s*{}", STR)).unwrap();
    let bre = Regex::new(r"(?:hl\.bind|\bB)\s*\(\s*(.+?)\s*,\s*(?:function|hl\.|X\s*\(|NG\.|[\w.]+\s*\()").unwrap();
    let lit = Regex::new(&format!("^{}$", STR)).unwrap();
    let cat = Regex::new(r"\s*\.\.\s*").unwrap();
    for f in lua_files() {
        let Ok(bytes) = std::fs::read(&f) else { continue };
        let text = String::from_utf8_lossy(&bytes);
        let mut vars: HashMap<String, String> = HashMap::new();
        for c in vre.captures_iter(&text) {
            vars.insert(c[1].to_string(), c[2].to_string());
        }
        for line in text.lines() {
            let Some(m) = bre.captures(line) else { continue };
            let g1 = m.get(1).unwrap();
            let mut parts = vec![];
            let mut ok = true;
            for piece in cat.split(g1.as_str()) {
                let piece = piece.trim();
                if let Some(l) = lit.captures(piece) {
                    parts.push(l[1].to_string());
                } else if let Some(v) = vars.get(piece) {
                    parts.push(v.clone());
                } else {
                    ok = false;
                    break;
                }
            }
            if !ok {
                continue;
            }
            let what = friendly(&line[g1.end()..]);
            if !what.is_empty() {
                out.entry(norm(&parts.concat()).to_lowercase()).or_insert(what);
            }
        }
    }
    out
}

fn canon(combo: &str) -> String {
    norm(combo).split(" + ").map(|p| {
        let k = code_re().captures(p).and_then(|c| keycodes().get(&c[1].parse::<i64>().unwrap_or(-1)).cloned()).unwrap_or_else(|| p.to_string());
        k.replace(' ', "").to_lowercase()
    }).collect::<Vec<_>>().join(" + ")
}

fn table_command(desc: &str, body: &str) -> String {
    let kre = Regex::new(&format!(r"(\w+)\s*=\s*{}", STR)).unwrap();
    let mut kv: HashMap<String, String> = HashMap::new();
    for c in kre.captures_iter(body) {
        kv.insert(c[1].to_string(), c[2].to_string());
    }
    let focus = Regex::new(r"\bfocus\s*=\s*true").unwrap().is_match(body);
    let g = |k: &str| kv.get(k).cloned();
    if let Some(v) = g("omarchy") { return format!("omarchy-launch-{}", v); }
    if let Some(v) = g("menu") { return format!("omarchy-menu toggle {}", shquote(&v)); }
    if let Some(v) = g("panel") { return format!("omarchy-shell shell toggle {}", shquote(&v)); }
    if let Some(v) = g("audio") { return format!("omarchy-audio-output-volume {}", shquote(&v)); }
    if let Some(v) = g("brightness") { return format!("omarchy-brightness-display {}", if v == "raise" { "+5%" } else { "5%-" }); }
    if let Some(v) = g("ipc") {
        return match Regex::new(r"^(.+)\.([^.]+)$").unwrap().captures(&v) {
            Some(m) => format!("omarchy-shell {} {}", shquote(&m[1]), shquote(&m[2])), None => String::new() };
    }
    if let Some(v) = g("panel_at") {
        let m = Regex::new(r"^([^:]+):(.+)$").unwrap().captures(&v).map(|m| (m[1].to_string(), m[2].to_string()));
        let (a, b) = m.unwrap_or(("right".into(), v.clone()));
        return format!("omarchy-shell -q shell togglePanelAt {} {}", shquote(&a), shquote(&b));
    }
    if let Some(v) = g("webapp") {
        return if focus { format!("omarchy-launch-or-focus-webapp {} {}", shquote(desc), shquote(&v)) }
               else { format!("omarchy-launch-webapp {}", shquote(&v)) };
    }
    if let Some(v) = g("tui") {
        return format!("{}{}", if focus { "omarchy-launch-or-focus-tui " } else { "omarchy-launch-tui " }, shquote(&v));
    }
    String::new()
}

/// The command a bind runs, read from the config's Lua lines. '' when it can't be found.
pub fn source_command(combo: &str, desc: Option<&str>) -> String {
    let want = canon(combo);
    let r1 = Regex::new(&format!(r"\bo\.bind\(\s*{s}\s*,\s*{s}\s*,\s*{s}", s = STR)).unwrap();
    let r2 = Regex::new(&format!(r"hl\.bind\(\s*{s}\s*,\s*hl\.dsp\.exec_cmd\(\s*{s}", s = STR)).unwrap();
    let r3 = Regex::new(&format!(r"\bo\.bind\(\s*{s}\s*,\s*{s}\s*,\s*\{{(.*?)\}}", s = STR)).unwrap();
    let mut found: Vec<(String, String)> = vec![];
    for f in lua_files() {
        let Ok(bytes) = std::fs::read(&f) else { continue };
        let text = String::from_utf8_lossy(&bytes);
        for line in text.lines() {
            if let Some(m) = r1.captures(line) {
                if canon(&m[1]) == want {
                    found.push((m[2].to_string(), m[3].replace("\\\"", "\"")));
                    continue;
                }
            }
            if let Some(m) = r2.captures(line) {
                if canon(&m[1]) == want {
                    found.push((String::new(), m[2].replace("\\\"", "\"")));
                    continue;
                }
            }
            if let Some(m) = r3.captures(line) {
                if canon(&m[1]) == want {
                    let cmd = table_command(&m[2], &m[3]);
                    if !cmd.is_empty() {
                        found.push((m[2].to_string(), cmd));
                    }
                }
            }
        }
    }
    if let Some(d) = desc {
        if let Some((_, c)) = found.iter().find(|(l, _)| !d.is_empty() && l == d) {
            return c.clone();
        }
    }
    found.first().map(|f| f.1.clone()).unwrap_or_default()
}

/// Actions you can pick by hand: (label, dispatcher, argument hint or None).
pub const ACTIONS: [(&str, &str, Option<&str>); 12] = [
    ("Go to workspace", "workspace", Some("Workspace number, for example 3")),
    ("Move window to workspace and go there", "movetoworkspace", Some("Workspace number, for example 3")),
    ("Send window to workspace, stay here", "movetoworkspacesilent", Some("Workspace number, for example 3")),
    ("Close window", "killactive", None),
    ("Float or tile window", "togglefloating", None),
    ("Fullscreen", "fullscreen", Some("0")),
    ("Maximize window", "fullscreen", Some("1")),
    ("Focus window in a direction", "movefocus", Some("left, right, up or down")),
    ("Move window in a direction", "movewindow", Some("left, right, up or down")),
    ("Pin window", "pin", None),
    ("Pseudotile", "pseudo", None),
    ("Toggle split", "togglesplit", None),
];

/// (dispatcher, arg) for a bind whose Lua action can't be read, guessed from its description.
pub fn guess_action(desc: &str) -> Option<(String, String)> {
    let t = desc.trim().to_lowercase();
    let ws = |w: &str| { let w = w.trim_matches(|c| c == '.' || c == ',' || c == ' ');
                          if w == "the" || w == "gaming" { "name:gaming".to_string() } else { w.to_string() } };
    let r = Regex::new(r"(?:move|send) (?:the )?(?:active )?window to (?:the )?(?:workspace )?(\S+?)(?: workspace)?(?: and|$|\s)").unwrap();
    if let Some(m) = r.captures(&t) {
        if ws(&m[1]) != "workspace" {
            let silent = Regex::new(r"silent|stay|send ").unwrap().is_match(&t);
            return Some((if silent { "movetoworkspacesilent" } else { "movetoworkspace" }.into(), ws(&m[1])));
        }
    }
    let r = Regex::new(r"(?:go to|switch to|focus|show) (?:the )?(?:workspace )?(\S+?)(?: workspace)?$").unwrap();
    if let Some(m) = r.captures(&t) {
        if t.contains("workspace") && ws(&m[1]) != "workspace" {
            return Some(("workspace".into(), ws(&m[1])));
        }
    }
    for (pat, d, a) in [(r"^(close|kill) (the )?(active )?window", "killactive", ""), (r"(toggle )?float", "togglefloating", ""),
                        (r"^maximi[sz]e", "fullscreen", "1"), (r"^fullscreen", "fullscreen", "0"), (r"^pin", "pin", ""),
                        (r"^pseudo", "pseudo", ""), (r"toggle split|^layout: togglesplit", "togglesplit", "")] {
        if Regex::new(pat).unwrap().is_match(&t) {
            return Some((d.into(), a.into()));
        }
    }
    if let Some(m) = Regex::new(r"^focus (left|right|up|down)").unwrap().captures(&t) {
        return Some(("movefocus".into(), m[1].to_string()));
    }
    if let Some(m) = Regex::new(r"^move window (left|right|up|down)").unwrap().captures(&t) {
        return Some(("movewindow".into(), m[1].to_string()));
    }
    None
}

/// Hyprland's binds right now (yours included, once applied).
pub fn current_binds() -> Vec<Map<String, Value>> {
    let src = source_actions();
    let mut out = vec![];
    for b in ipc::list("binds") {
        if !b.is_object() {
            continue;
        }
        let combo = from_hypr(&b);
        if combo.is_empty() {
            continue;
        }
        let desc = Some(gs(&b, "description")).filter(|s| !s.is_empty())
            .or_else(|| src.get(&combo.to_lowercase()).cloned())
            .unwrap_or_else(|| describe(&gs(&b, "dispatcher"), &gs(&b, "arg")));
        let mut m = Map::new();
        m.insert("combo".into(), json!(combo));
        m.insert("dispatcher".into(), json!(gs(&b, "dispatcher")));
        m.insert("arg".into(), json!(gs(&b, "arg")));
        m.insert("desc".into(), json!(desc));
        m.insert("submap".into(), json!(gs(&b, "submap")));
        m.insert("mouse".into(), json!(b.get("mouse").map(py::truthy).unwrap_or(false)));
        out.push(m);
    }
    out
}

/// A Lua dispatcher for a bind's action, or None if Hyprsidius can't rebuild it.
pub fn lua_action(dispatcher: &str, arg: &str) -> Option<String> {
    let d = dispatcher.trim();
    let a = arg.trim();
    if d.starts_with("hl.dsp.") {
        return if d.ends_with(')') { Some(d.to_string()) } else { None };
    }
    if d == "exec" && !a.is_empty() { return Some(format!("hl.dsp.exec_cmd({})", lua_q(a))); }
    let simple = match d {
        "killactive" => Some("hl.dsp.window.close()"), "forcekillactive" => Some("hl.dsp.window.kill()"),
        "togglefloating" => Some("hl.dsp.window.float({ action = \"toggle\" })"), "pseudo" => Some("hl.dsp.window.pseudo()"),
        "pin" => Some("hl.dsp.window.pin()"), "togglesplit" => Some("hl.dsp.layout(\"togglesplit\")"), _ => None };
    if let Some(s) = simple { return Some(s.to_string()); }
    if d == "fullscreen" {
        return Some(if py::isdigit(a) { format!("hl.dsp.window.fullscreen({{ mode = {} }})", a.parse::<i64>().unwrap_or(0)) }
                    else { "hl.dsp.window.fullscreen()".into() });
    }
    if d == "workspace" && !a.is_empty() { return Some(format!("hl.dsp.focus({{ workspace = {} }})", lua_q(a))); }
    if d == "movetoworkspacesilent" && !a.is_empty() {
        return Some(format!("hl.dsp.window.move({{ workspace = {}, follow = false }})", lua_q(a)));
    }
    if d == "movetoworkspace" && !a.is_empty() {
        return Some(format!("function() hl.dispatch(hl.dsp.window.move({{ workspace = {q}, follow = false }})); hl.dispatch(hl.dsp.focus({{ workspace = {q} }})) end", q = lua_q(a)));
    }
    if d == "movefocus" { if let Some(dd) = dirs(&a.to_lowercase()) { return Some(format!("hl.dsp.focus({{ direction = {} }})", lua_q(dd))); } }
    if d == "movewindow" { if let Some(dd) = dirs(&a.to_lowercase()) { return Some(format!("hl.dsp.window.move({{ direction = {} }})", lua_q(dd))); } }
    if d == "togglespecialworkspace" {
        return Some(format!("hl.dsp.workspace.toggle_special({})", lua_q(if a.is_empty() { "special" } else { a })));
    }
    if d == "layoutmsg" && !a.is_empty() { return Some(format!("hl.dsp.layout({})", lua_q(a))); }
    None
}

pub fn new_entry(kw: &[(&str, &str)]) -> Map<String, Value> {
    let mut e = Map::new();
    for (k, v) in [("id", py::short_id()), ("keys", String::new()), ("replaces", String::new()), ("kind", "command".into()),
                   ("command", String::new()), ("dispatcher", String::new()), ("arg", String::new()), ("label", String::new())] {
        e.insert(k.into(), json!(v));
    }
    for (k, v) in kw {
        e.insert(k.to_string(), json!(v));
    }
    e
}

pub fn entry_action(e: &Value) -> Option<String> {
    let kind = gs(e, "kind");
    if kind == "command" && !gs(e, "command").trim().is_empty() {
        return Some(format!("hl.dsp.exec_cmd({})", lua_q(gs(e, "command").trim())));
    }
    if kind == "original" {
        return lua_action(&gs(e, "dispatcher"), &gs(e, "arg"));
    }
    None
}

/// Binds and your changes already using this combo (main keymap only).
pub fn conflicts(combo: &str, binds: &[Map<String, Value>], entries: &[Value], ignore_combo: &str, ignore_id: &str) -> Vec<Map<String, Value>> {
    let mut found: Vec<Map<String, Value>> = vec![];
    let moved_away: Vec<String> = entries.iter().filter(|e| !gs(e, "replaces").is_empty() && gs(e, "id") != ignore_id)
        .map(|e| norm(&gs(e, "replaces")).to_lowercase()).collect();
    for b in binds {
        let bv = Value::Object(b.clone());
        let bc = gs(&bv, "combo");
        if !gs(&bv, "submap").is_empty() || !same(&bc, combo) { continue; }
        if !ignore_combo.is_empty() && same(&bc, ignore_combo) { continue; }
        if moved_away.contains(&norm(&bc).to_lowercase()) && !entries.iter().any(|e| gs(e, "id") != ignore_id
            && gs(e, "kind") != "off" && same(&gs(e, "keys"), combo)) {
            continue;
        }
        let mut f = Map::new();
        f.insert("combo".into(), json!(bc));
        f.insert("desc".into(), json!(gs(&bv, "desc")));
        f.insert("bind".into(), bv);
        found.push(f);
    }
    for e in entries {
        if gs(e, "id") != ignore_id && gs(e, "kind") != "off" && !gs(e, "keys").is_empty() && same(&gs(e, "keys"), combo) {
            let d = Some(gs(e, "label")).filter(|s| !s.is_empty()).unwrap_or_else(|| gs(e, "command"));
            if !found.iter().any(|f| same(&gs(&Value::Object(f.clone()), "combo"), combo) && gs(&Value::Object(f.clone()), "desc") == d) {
                let mut f = Map::new();
                f.insert("combo".into(), json!(gs(e, "keys")));
                f.insert("desc".into(), json!(if d.is_empty() { "your keybind".to_string() } else { d }));
                f.insert("entry".into(), e.clone());
                found.push(f);
            }
        }
    }
    found
}

/// Lua for your keybind changes: every key involved freed first, then yours bound.
pub fn build(entries: &Value) -> Vec<String> {
    let (mut frees, mut binds) = (vec![], vec![]);
    for e in entries.as_array().cloned().unwrap_or_default() {
        let keys = if gs(&e, "keys").is_empty() { String::new() } else { norm(&gs(&e, "keys")) };
        let kind = gs(&e, "kind");
        let rep = gs(&e, "replaces");
        if !rep.is_empty() && (kind == "off" || !same(&rep, &keys)) {
            frees.push(norm(&rep));
        }
        if kind == "off" || keys.is_empty() {
            continue;
        }
        let Some(act) = entry_action(&e) else { continue };
        frees.push(keys.clone());
        let opts = if keys.to_lowercase().contains("mouse:") { ", { mouse = true }" } else { "" };
        binds.push(format!("hs_try({}, hl.bind, {}, {}{})", lua_q(&format!("keybind {}", keys)), lua_q(&keys), act, opts));
    }
    let mut seen = std::collections::HashSet::new();
    let mut out = vec![];
    for k in frees {
        if seen.insert(k.to_lowercase()) {
            out.push(format!("hs_try({}, hl.unbind, {})", lua_q(&format!("free {}", k)), lua_q(&k)));
        }
    }
    out.extend(binds);
    out
}
