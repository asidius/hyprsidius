//! Per-workspace behaviour (float everything, layout, gaps) and apps assigned to workspaces.

use crate::config::{gb, gs, Cfg};
use crate::ipc;
use crate::paths;
use crate::py::{self, lua_q};
use regex::Regex;
use serde_json::{json, Map, Value};
use std::collections::{BTreeSet, HashSet};
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

pub const LAYOUTS: [&str; 4] = ["dwindle", "master", "scrolling", "monocle"];
pub const DEFAULT_WORKSPACES: [&str; 6] = ["1", "2", "3", "4", "5", "gaming"];

/// Sort order of workspaces: numbers first, numerically; then names.
pub fn sort_key(w: &str) -> (bool, i64, String) {
    let d = py::isdigit(w);
    (!d, if d { w.parse().unwrap_or(0) } else { 0 }, w.to_string())
}

pub fn sorted_ws<I: IntoIterator<Item = String>>(it: I) -> Vec<String> {
    let mut v: Vec<String> = it.into_iter().collect();
    v.sort_by_key(|w| sort_key(w));
    v
}

pub fn selector(w: &str) -> String {
    if py::isdigit(w) { w.to_string() } else { format!("name:{}", w) }
}

/// A global Hyprland option (tries both the classic and Lua spellings).
pub fn opt(name: &str) -> Option<Value> {
    for q in [name.to_string(), name.replace(':', ".")] {
        if let Value::Object(r) = ipc::json(&format!("getoption {}", q)) {
            if !r.is_empty() {
                for k in ["str", "int", "float", "custom"] {
                    if let Some(v) = r.get(k) {
                        if !v.is_null() && v.as_str() != Some("[[EMPTY]]") {
                            return Some(v.clone());
                        }
                    }
                }
            }
        }
    }
    None
}

pub fn gap(v: &Value) -> Option<i64> {
    if let Value::Array(a) = v {
        if let Some(f) = a.first() {
            return Some(py::int(f));
        }
    }
    static RE: OnceLock<Regex> = OnceLock::new();
    let re = RE.get_or_init(|| Regex::new(r"^\s*(-?\d+)").unwrap());
    let s = if v.is_null() { String::new() } else { py::s(v) };
    re.captures(&s).and_then(|c| c[1].parse().ok())
}

pub fn global_defaults() -> (String, i64, i64) {
    let layout = opt("general:layout").map(|v| py::s(&v)).unwrap_or_else(|| "dwindle".into());
    let gi = opt("general:gaps_in").and_then(|v| gap(&v)).unwrap_or(5);
    let go = opt("general:gaps_out").and_then(|v| gap(&v)).unwrap_or(20);
    (layout, gi, go)
}

/// Every *.lua (or other pattern) file under a folder, in the order Python's rglob gave them.
pub fn rglob(dir: &Path, ext: &str) -> Vec<PathBuf> {
    fn walk(d: &Path, ext: &str, out: &mut Vec<PathBuf>, seen: &mut HashSet<PathBuf>, depth: u32) {
        if depth > 24 {
            return;
        }
        if let Ok(c) = d.canonicalize() {
            if !seen.insert(c) {
                return;
            }
        }
        let Ok(rd) = std::fs::read_dir(d) else { return };
        let entries: Vec<_> = rd.flatten().collect();
        for e in &entries {
            let p = e.path();
            if p.is_file() && p.file_name().map(|n| n.to_string_lossy().ends_with(ext)).unwrap_or(false) {
                out.push(p);
            }
        }
        for e in &entries {
            let p = e.path();
            if p.is_dir() {
                walk(&p, ext, out, seen, depth + 1);
            }
        }
    }
    let mut out = vec![];
    walk(dir, ext, &mut out, &mut HashSet::new(), 0);
    out
}

/// The body of a Lua table starting just after its '{', with nested tables and quotes respected.
pub fn table(text: &str, i: usize) -> &str {
    let b = text.as_bytes();
    let (mut depth, mut j, mut q) = (1, i, 0u8);
    while j < b.len() && depth > 0 {
        let ch = b[j];
        if q != 0 {
            if ch == b'\\' {
                j += 1;
            } else if ch == q {
                q = 0;
            }
        } else if ch == b'"' || ch == b'\'' {
            q = ch;
        } else if ch == b'{' {
            depth += 1;
        } else if ch == b'}' {
            depth -= 1;
        }
        j += 1;
    }
    let end = j.saturating_sub(1).max(i).min(text.len());
    text.get(i..end).unwrap_or("")
}

fn re(p: &'static str, cell: &'static OnceLock<Regex>) -> &'static Regex {
    cell.get_or_init(|| Regex::new(p).unwrap())
}
static RULE_RE: OnceLock<Regex> = OnceLock::new();
static MATCH_RE: OnceLock<Regex> = OnceLock::new();
static FLOAT_RE: OnceLock<Regex> = OnceLock::new();
static TILE_RE: OnceLock<Regex> = OnceLock::new();
fn rule_re() -> &'static Regex { re(r"(?:window_rule|\brule)\s*\(\s*\{", &RULE_RE) }
fn match_re() -> &'static Regex { re(r#"match\s*=\s*\{((?:[^{}"]|"(?:[^"\\]|\\.)*")*)\}"#, &MATCH_RE) }
fn float_re() -> &'static Regex { re(r"\bfloat\s*=\s*true", &FLOAT_RE) }
fn tile_re() -> &'static Regex { re(r"\btile\s*=\s*true", &TILE_RE) }

/// Workspaces your own Hyprland config already floats everything on (best effort).
pub fn config_float_workspaces() -> BTreeSet<String> {
    let mut found = BTreeSet::new();
    let rules = paths::rules_file();
    let hd = paths::hypr_dir();
    let mut files: Vec<PathBuf> = rglob(&hd, ".lua").into_iter().filter(|p| *p != rules).collect();
    files.extend(rglob(&hd, ".conf"));
    let ws_re = Regex::new(r#"workspace\s*=\s*"([^"]+)""#).unwrap();
    let wr = Regex::new(r"^\s*windowrule").unwrap();
    let fl = Regex::new(r"\bfloat\b").unwrap();
    let wsl = Regex::new(r"(?:match:)?workspace[:\s]+([\w:-]+)").unwrap();
    for p in files {
        let Ok(bytes) = std::fs::read(&p) else { continue };
        let text = String::from_utf8_lossy(&bytes);
        for m in rule_re().find_iter(&text) {
            let chunk = table(&text, m.end());
            let ws = match_re().captures(chunk).and_then(|mm| ws_re.captures(mm.get(1).unwrap().as_str()).map(|c| c[1].to_string()));
            if let Some(ws) = ws {
                if float_re().is_match(chunk) {
                    found.insert(ws.strip_prefix("name:").unwrap_or(&ws).to_string());
                }
            }
        }
        for line in text.lines() {
            if wr.is_match(line) && fl.is_match(line) {
                if let Some(c) = wsl.captures(line) {
                    let w = &c[1];
                    found.insert(w.strip_prefix("name:").unwrap_or(w).to_string());
                }
            }
        }
    }
    found
}

fn rule_for(ws: &str, rules: &[Value]) -> Map<String, Value> {
    let sel = selector(ws);
    for r in rules {
        if let Value::Object(m) = r {
            let w = m.get("workspaceString").map(py::s).unwrap_or_default();
            let w = w.trim();
            if w == ws || w == sel {
                return m.clone();
            }
        }
    }
    Map::new()
}

/// What each workspace does right now: layout, gaps, and whether everything on it floats.
pub fn current(extra: &[String]) -> (Vec<(String, Map<String, Value>)>, (String, i64, i64)) {
    let g = global_defaults();
    let rules = ipc::list("workspacerules");
    let cfg_float = config_float_workspaces();
    let clients = ipc::clients();
    let mut names: BTreeSet<String> = BTreeSet::new();
    for w in ipc::list("workspaces") {
        if w.get("id").map(py::int).unwrap_or(0) > 0 {
            let n = w.get("name").map(py::s).filter(|s| !s.is_empty()).unwrap_or_else(|| py::s(&w["id"]));
            names.insert(n);
        }
    }
    let base: Vec<String> = if extra.is_empty() { DEFAULT_WORKSPACES.iter().map(|s| s.to_string()).collect() } else { extra.to_vec() };
    let all: BTreeSet<String> = base.into_iter().chain(names).collect();
    let mut out = vec![];
    for ws in sorted_ws(all) {
        let r = rule_for(&ws, &rules);
        let wins: Vec<&Value> = clients.iter().filter(|c| {
            let w = c.get("workspace").cloned().unwrap_or(Value::Null);
            w.get("name").map(py::s).as_deref() == Some(ws.as_str()) || w.get("id").map(py::s).as_deref() == Some(ws.as_str())
        }).collect();
        let all_float = !wins.is_empty() && wins.iter().all(|c| c.get("floating").map(py::truthy).unwrap_or(false));
        let gget = |k: &str| r.get(k).filter(|v| !v.is_null() && v.as_array().map(|a| !a.is_empty()).unwrap_or(true)).and_then(gap);
        let gi = gget("gapsIn").filter(|v| *v >= 0).unwrap_or(g.1);
        let go = gget("gapsOut").filter(|v| *v >= 0).unwrap_or(g.2);
        let lay = r.get("layout").map(py::s).filter(|s| !s.is_empty() && s != "None");
        let fl = cfg_float.contains(&ws);
        let mut m = Map::new();
        m.insert("layout".into(), json!(lay.clone().unwrap_or_else(|| g.0.clone())));
        m.insert("layout_from_rule".into(), json!(lay.is_some()));
        m.insert("gaps_in".into(), json!(gi));
        m.insert("gaps_out".into(), json!(go));
        m.insert("float".into(), json!(fl));
        m.insert("float_source".into(), json!(if fl { "config" } else { "" }));
        m.insert("looks_floating".into(), json!(all_float));
        m.insert("windows".into(), json!(wins.len()));
        out.push((ws, m));
    }
    (out, g)
}

/// Lua for your workspace behaviour; each option its own call.
pub fn build(wb: &Value) -> Vec<String> {
    let mut out = vec![];
    let Value::Object(wb) = wb else { return out };
    for ws in sorted_ws(wb.keys().cloned()) {
        let b = &wb[&ws];
        if !gb(b, "managed") {
            continue;
        }
        let sel = lua_q(&selector(&ws));
        if gb(b, "float") {
            out.push(format!("pcall(hl.window_rule, {{ name = {}, match = {{ workspace = {} }}, float = true }})",
                             lua_q(&format!("hyprsidius-ws-{}-float", ws)), sel));
        } else if gb(b, "tile") {
            out.push(format!("pcall(hl.window_rule, {{ name = {}, match = {{ workspace = {} }}, tile = true }})",
                             lua_q(&format!("hyprsidius-ws-{}-tile", ws)), sel));
        }
        let lay = gs(b, "layout");
        if LAYOUTS.contains(&lay.as_str()) {
            out.push(format!("pcall(hl.workspace_rule, {{ workspace = {}, layout = {} }})", sel, lua_q(&lay)));
        }
        if gb(b, "custom_gaps") {
            out.push(format!("pcall(hl.workspace_rule, {{ workspace = {}, gaps_in = {} }})", sel, py::int(&b["gaps_in"])));
            out.push(format!("pcall(hl.workspace_rule, {{ workspace = {}, gaps_out = {} }})", sel, py::int(&b["gaps_out"])));
        }
    }
    out
}

/// Default size for windows that open floating on a workspace.
pub fn build_float_sizes(wb: &Value) -> Vec<String> {
    let mut out = vec![];
    let Value::Object(wb) = wb else { return out };
    for ws in sorted_ws(wb.keys().cloned()) {
        let b = &wb[&ws];
        if !gb(b, "float_size") {
            continue;
        }
        let w = py::int(b.get("float_w").unwrap_or(&json!(60))).clamp(10, 100) as f64 / 100.0;
        let h = py::int(b.get("float_h").unwrap_or(&json!(70))).clamp(10, 100) as f64 / 100.0;
        out.push(format!("pcall(hl.window_rule, {{ name = {}, match = {{ workspace = {} }}, size = {{ \"monitor_w*{}\", \"monitor_h*{}\" }}, center = true }})",
                         lua_q(&format!("hyprsidius-ws-{}-size", ws)), lua_q(&selector(&ws)), py::fmt_g(w), py::fmt_g(h)));
    }
    out
}

pub fn float_workspaces(cfg: &Cfg) -> BTreeSet<String> {
    let mut s = BTreeSet::new();
    if let Some(Value::Object(wb)) = cfg.get("ws_behaviour") {
        for (ws, b) in wb {
            if gb(b, "managed") && gb(b, "float") {
                s.insert(ws.clone());
            }
        }
    }
    s
}

pub fn set_floating(addr: &str, on: bool) {
    let t = format!("address:{}", addr);
    let lua = format!("hl.dsp.window.float({{ action = \"toggle\", window = \"{}\" }})", t);
    let classic = if on { format!("setfloating {}", t) } else { format!("settiled {}", t) };
    ipc::dispatch_many(&[(classic, lua)]);
}

// ---------------------------------------------------------------- apps assigned to workspaces
/// '^(discord|vesktop)$' -> 'discord, vesktop'.
pub fn pretty(regex: &str) -> String {
    let r = regex.strip_prefix("(?i)").unwrap_or(regex);
    let r = Regex::new(r"^\^|\$$").unwrap().replace_all(r, "").to_string();
    let r = r.trim_matches(|c| c == '(' || c == ')').replace("\\.", ".").replace("[Ss]", "s");
    let parts: Vec<&str> = r.split('|').filter(|p| !p.is_empty()).collect();
    if parts.is_empty() { regex.to_string() } else { parts.join(", ") }
}

fn ws_name(v: &str) -> (String, bool) {
    let v = v.trim();
    let silent = v.ends_with(" silent");
    let v = v.strip_suffix(" silent").unwrap_or(v).trim();
    (v.strip_prefix("name:").unwrap_or(v).to_string(), silent)
}

/// Rules in your Hyprland config and theme that send apps to a workspace (best effort).
pub fn config_app_homes() -> Vec<Map<String, Value>> {
    let mut found = vec![];
    let rules = paths::rules_file();
    let ws_re = Regex::new(r#"\bworkspace\s*=\s*"([^"]+)""#).unwrap();
    let cls_re = Regex::new(r#"class\s*=\s*"((?:[^"\\]|\\.)*)""#).unwrap();
    let title_re = Regex::new(r#"title\s*=\s*"((?:[^"\\]|\\.)*)""#).unwrap();
    for p in rglob(&paths::hypr_dir(), ".lua") {
        if p == rules {
            continue;
        }
        let Ok(bytes) = std::fs::read(&p) else { continue };
        let text = String::from_utf8_lossy(&bytes);
        let src = if p.to_string_lossy().contains("noirglass") || p.to_string_lossy().contains("blackice") { "theme" } else { "your config" };
        for m in rule_re().find_iter(&text) {
            let chunk = table(&text, m.end());
            let Some(mm) = match_re().captures(chunk) else { continue };
            let whole = mm.get(0).unwrap();
            let inner = mm.get(1).unwrap().as_str();
            let rest = format!("{}{}", &chunk[..whole.start()], &chunk[whole.end()..]);
            let Some(ws) = ws_re.captures(&rest) else { continue };
            let cls = cls_re.captures(inner).map(|c| c[1].replace("\\\\", "\\"));
            let title = title_re.captures(inner).map(|c| c[1].replace("\\\\", "\\"));
            if cls.is_none() && title.is_none() {
                continue;
            }
            let (name, silent) = ws_name(&ws[1]);
            let mode = if float_re().is_match(&rest) { "float" } else if tile_re().is_match(&rest) { "tile" } else { "" };
            let mut h = Map::new();
            h.insert("class".into(), json!(cls.unwrap_or_default()));
            h.insert("title".into(), json!(title.unwrap_or_default()));
            h.insert("workspace".into(), json!(name));
            h.insert("silent".into(), json!(silent));
            h.insert("source".into(), json!(src));
            h.insert("mode".into(), json!(mode));
            found.push(h);
        }
    }
    found
}

pub fn home_key(h: &Value) -> String {
    format!("{}\x00{}", gs(h, "class"), gs(h, "title"))
}

/// All app assignments: from config/theme, with your Hyprsidius changes applied on top.
pub fn effective_homes(cfg: &Cfg) -> Vec<Map<String, Value>> {
    let mut mine: Vec<(String, Value)> = vec![];
    for h in cfg.get("app_homes").and_then(|v| v.as_array()).cloned().unwrap_or_default() {
        let k = home_key(&h);
        if let Some(e) = mine.iter_mut().find(|(kk, _)| *kk == k) {
            e.1 = h;
        } else {
            mine.push((k, h));
        }
    }
    let mut out: Vec<Map<String, Value>> = vec![];
    let mut seen = HashSet::new();
    for h in config_app_homes() {
        let k = home_key(&Value::Object(h.clone()));
        if !seen.insert(k.clone()) {
            continue;
        }
        let mut h = h;
        if let Some((_, m)) = mine.iter().find(|(kk, _)| *kk == k) {
            if gb(m, "removed") {
                continue;
            }
            h.insert("workspace".into(), m["workspace"].clone());
            let s = m.get("silent").cloned().unwrap_or_else(|| h["silent"].clone());
            h.insert("silent".into(), s);
            h.insert("changed".into(), json!(true));
        }
        out.push(h);
    }
    for (k, m) in &mine {
        if !seen.contains(k) && !gb(m, "removed") {
            let mut h = m.as_object().cloned().unwrap_or_default();
            h.insert("source".into(), json!("Hyprsidius"));
            out.push(h);
        }
    }
    for h in out.iter_mut() {
        let hv = Value::Object(h.clone());
        let (c, t) = (gs(&hv, "class"), gs(&hv, "title"));
        let mut label = if !c.is_empty() { pretty(&c) } else { format!("title {}", pretty(&t)) };
        if !c.is_empty() && !t.is_empty() {
            label += &format!(" ({})", pretty(&t));
        }
        h.insert("label".into(), json!(label));
    }
    out
}

/// Case-insensitive, full-match regex for one or more app class names.
pub fn class_regex(names: &[&str]) -> String {
    let mut alts: Vec<String> = vec![];
    for n in names {
        let n = n.trim();
        if !n.is_empty() && !alts.iter().any(|a| a.to_lowercase() == n.to_lowercase()) {
            alts.push(n.to_string());
        }
    }
    format!("(?i)^({})$", alts.iter().map(|a| py::re_escape(a)).collect::<Vec<_>>().join("|"))
}

pub fn class_matches(regex: &str, cls: &str) -> bool {
    let (ci, body) = match regex.strip_prefix("(?i)") { Some(b) => (true, b), None => (false, regex) };
    let pat = format!("{}^(?:{})$", if ci { "(?i)" } else { "" }, body);
    Regex::new(&pat).map(|r| r.is_match(cls)).unwrap_or(false)
}

/// Send windows that are already open to their newly assigned workspace.
pub fn move_open_windows(homes: &[Value]) {
    let mut pairs = vec![];
    for c in ipc::clients() {
        for h in homes {
            if gb(h, "removed") || gs(h, "class").is_empty() {
                continue;
            }
            if class_matches(&gs(h, "class"), &gs(&c, "class")) {
                let t = format!("address:{}", gs(&c, "address"));
                let sel = selector(&gs(h, "workspace"));
                pairs.push((format!("movetoworkspacesilent {},{}", sel, t),
                            format!("hl.dsp.window.move({{ workspace = {}, window = \"{}\" }})", lua_q(&sel), t)));
                break;
            }
        }
    }
    if !pairs.is_empty() {
        ipc::dispatch_many(&pairs);
    }
}

fn md5_8(s: &str) -> String {
    format!("{:x}", md5::compute(s.as_bytes()))[..8].to_string()
}

fn match_fields(h: &Value) -> Vec<String> {
    let mut m = vec![];
    let (c, t) = (gs(h, "class"), gs(h, "title"));
    if !c.is_empty() { m.push(format!("class = {}", lua_q(&c))); }
    if !t.is_empty() { m.push(format!("title = {}", lua_q(&t))); }
    m
}

pub fn build_homes(homes: &Value) -> Vec<String> {
    let mut out = vec![];
    for h in homes.as_array().cloned().unwrap_or_default() {
        let m = match_fields(&h);
        if m.is_empty() {
            continue;
        }
        let ws = if gb(&h, "removed") { "unset".to_string() } else {
            selector(&gs(&h, "workspace")) + if gb(&h, "silent") { " silent" } else { "" }
        };
        out.push(format!("pcall(hl.window_rule, {{ name = {}, match = {{ {} }}, workspace = {} }})",
                         lua_q(&format!("hyprsidius-home-{}", md5_8(&home_key(&h)))), m.join(", "), lua_q(&ws)));
    }
    out
}

fn safe_search(pattern: &str, text: &str) -> bool {
    Regex::new(pattern).map(|r| r.is_match(text)).unwrap_or(false)
}

/// The open state (float or tile) from the workspace an app is going to, not the one it opened from.
pub fn build_home_states(cfg: &Cfg, rules: &[Value]) -> Vec<String> {
    if cfg.get("float_all").map(py::truthy).unwrap_or(false) {
        return vec![]; // no app is told to tile when everything floats
    }
    let mut floats = float_workspaces(cfg);
    floats.extend(config_float_workspaces());
    if floats.is_empty() {
        return vec![];
    }
    let fsel: HashSet<String> = floats.iter().map(|w| selector(w)).collect();
    let own: Vec<String> = rules.iter().filter(|r| gb(r, "enabled") && !gs(r, "class").is_empty()
        && (!gs(r, "mode").is_empty() || !gs(r, "workspace").trim().is_empty())).map(|r| gs(r, "class")).collect();
    let mut out = vec![];
    for h in effective_homes(cfg) {
        let h = Value::Object(h);
        if gb(&h, "removed") || !gs(&h, "mode").is_empty() || gs(&h, "workspace").is_empty() {
            continue;
        }
        let c = gs(&h, "class");
        if !c.is_empty() && own.iter().any(|o| safe_search(&c, o)) {
            continue;
        }
        let m = match_fields(&h);
        if m.is_empty() {
            continue;
        }
        let state = if fsel.contains(&selector(&gs(&h, "workspace"))) { "float" } else { "tile" };
        out.push(format!("pcall(hl.window_rule, {{ name = {}, match = {{ {} }}, {} = true }})",
                         lua_q(&format!("hyprsidius-homestate-{}", md5_8(&home_key(&h)))), m.join(", "), state));
    }
    out
}
