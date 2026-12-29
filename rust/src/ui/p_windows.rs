//! Windows and Scenes pages.

use super::base::*;
use crate::config::{self as C, gb, gs};
use crate::{ipc, memory, place, procinfo, py, rules, wsbehave};
use regex::Regex;
use serde_json::{json, Map, Value};

const APP_EDIT_INTRO: &str = "Rules are checked top to bottom and the first one that fits a window is used. Add more rules to treat windows with different titles differently.";

fn n(v: &Value) -> String { py::num(v) }

pub fn rule_summary(r: &Value) -> String {
    let u = if gs(r, "size_unit") == "%" { "%" } else { "" };
    let mut bits: Vec<String> = vec![];
    let mode = gs(r, "mode");
    if !mode.is_empty() {
        bits.push(match mode.as_str() { "float" => "floats", "tile" => "tiles", "fullscreen" => "fullscreen", _ => "maximized" }.into());
    }
    if !gs(r, "title").is_empty() { bits.push(format!("title has “{}”", gs(r, "title"))); }
    if gb(r, "size") { bits.push(format!("{}{} × {}{}", n(&r["width"]), u, n(&r["height"]), u)); }
    match gs(r, "position").as_str() {
        "center" => bits.push("centered".into()),
        "saved" => {
            let pu = if gs(r, "pos_unit") == "%" { "%" } else { "" };
            bits.push(format!("{}{}, {}{} from {}", n(&r["x"]), pu, n(&r["y"]), pu, gs(r, "anchor").replace('-', " ")));
        }
        _ => {}
    }
    if rules::opens_with_rule(r) { bits.push("on open".into()); }
    let ws = py::s(r.get("workspace").unwrap_or(&Value::Null));
    if !ws.trim().is_empty() && !r.get("workspace").map(|w| w.is_null()).unwrap_or(true) { bits.push(format!("only on workspace {}", ws)); }
    if py::truthy(r.get("profile").unwrap_or(&Value::Null)) { bits.push(format!("profile {}", gs(r, "profile"))); }
    if gb(r, "pin") { bits.push("pinned".into()); }
    if !gb(r, "enabled") { bits.push("off".into()); }
    if bits.is_empty() { "nothing set".into() } else { bits.join(", ") }
}

fn hex_from_rgba(s: &str) -> String {
    let re = Regex::new(r"^rgba?\(([0-9a-fA-F]{6})([0-9a-fA-F]{2})?\)").unwrap();
    match re.captures(s) { Some(m) => format!("#{}{}", &m[1], m.get(2).map(|x| x.as_str()).unwrap_or("ff")), None => "#33ccffff".into() }
}
fn rgba_from_hex(h: &str) -> String {
    let h = if h.is_empty() { "#33ccff" } else { h };
    let h = h.trim_start_matches('#');
    let a: String = h.chars().skip(6).take(2).collect();
    format!("rgba({}{})", h.chars().take(6).collect::<String>(), if a.is_empty() { "ff".into() } else { a })
}

pub fn icon_for(cls: &str) -> String {
    let i = procinfo::app_info(cls).1;
    if i.is_empty() { "application-x-executable".into() } else { i }
}

fn sorted_ci(mut v: Vec<String>) -> Vec<String> { v.sort_by_key(|s| s.to_lowercase()); v }
fn strip_title(c: &Value) -> String { gs(c, "title").trim().to_string() }
fn trunc(s: &str, n: usize) -> String { s.chars().take(n).collect() }
fn wsize(c: &Value) -> (String, String) {
    let s = c.get("size").and_then(|v| v.as_array()).cloned().unwrap_or_default();
    (s.first().map(py::s).unwrap_or_default(), s.get(1).map(py::s).unwrap_or_default())
}

/// `fresh` is the untouched starter rule of an app with none yet: it isn't saved unless changed.
/// `home` is the workspace picked in the editor ("" = anywhere), if it was changed.
pub struct Windows { d: Map<String, Value>, view: Option<(String, Vec<Value>)>, fresh: Option<Value>, home: Option<String> }
impl Windows { pub fn new() -> Self { Windows { d: Map::new(), view: None, fresh: None, home: None } } }

/// The workspace assignment covering this app, if any.
fn home_of(cfg: &C::Cfg, cls: &str) -> Option<Value> {
    wsbehave::effective_homes(cfg).into_iter().map(Value::Object)
        .find(|h| !gs(h, "class").is_empty() && gs(h, "title").is_empty() && wsbehave::class_matches(&gs(h, "class"), cls))
}

fn set_home(cfg: &mut C::Cfg, cls: &str, ws: &str) -> Option<Value> {
    let old = home_of(cfg, cls);
    if ws.is_empty() && old.is_none() { return None; }
    let class = old.as_ref().map(|h| gs(h, "class")).unwrap_or_else(|| wsbehave::class_regex(&[cls]));
    let new = if ws.is_empty() { json!({"class": class, "title": "", "removed": true}) }
              else { json!({"class": class, "title": "", "workspace": ws, "silent": old.map(|h| gb(&h, "silent")).unwrap_or(false)}) };
    let mut all = cfg.get("app_homes").and_then(|v| v.as_array()).cloned().unwrap_or_default();
    all.retain(|h| wsbehave::home_key(h) != wsbehave::home_key(&new));
    all.push(new.clone());
    cfg.insert("app_homes".into(), Value::Array(all));
    Some(new)
}

fn rules_of(cfg: &C::Cfg) -> Vec<Value> { cfg.get("rules").and_then(|v| v.as_array()).cloned().unwrap_or_default() }

impl Windows {
    fn app_row(&self, cfg: &C::Cfg, cls: &str, wins: &[Value]) -> Value {
        let rs: Vec<Value> = rules_of(cfg).into_iter().filter(|r| gs(r, "class") == cls).collect();
        let mut sub: Vec<String> = vec![];
        if let Some(w) = wins.first() {
            let t = strip_title(w);
            if !t.is_empty() { sub.push(trunc(&t, 80)); }
            let ws = w.get("workspace").and_then(|x| x.get("name")).map(py::s).unwrap_or("?".into());
            let (sw, sh) = wsize(w);
            let mut line = format!("Now {} × {}, {}, workspace {}", sw, sh, if gb(w, "floating") { "floating" } else { "tiled" }, ws);
            if wins.len() > 1 { line += &format!(" · {} windows", wins.len()); }
            sub.push(line);
        }
        let tag = if rs.is_empty() { Value::Null } else { json!(format!("{} rule{}", rs.len(), if rs.len() != 1 { "s" } else { "" })) };
        if let Some(r) = rs.first() { sub.push(rule_summary(r)); }
        if let Some(h) = home_of(cfg, cls) { sub.push(format!("Opens on workspace {}", gs(&h, "workspace"))); }
        let s = if sub.is_empty() { "No rules yet".to_string() } else { sub.join("\n") };
        info(&format!("app:{}", cls), cls, &s, vec![("icon", json!(icon_for(cls))), ("nav", json!(true)), ("badge", tag)])
    }

    fn wins(&self) -> Vec<Value> {
        let cls = self.view.as_ref().map(|v| v.0.clone()).unwrap_or_default();
        ipc::clients().into_iter().filter(|c| gs(c, "class") == cls).collect()
    }

    fn open_editor(&mut self, cls: &str) {
        let wins: Vec<Value> = ipc::clients().into_iter().filter(|c| gs(c, "class") == cls).collect();
        let mut rs: Vec<Value> = rules_of(&C::load_config()).into_iter().filter(|r| gs(r, "class") == cls).collect();
        let new = rs.is_empty();
        if new {
            let mut base = json!({"class": cls});
            if let Some(w) = wins.first() {
                let cap = place::capture(w, Some(&C::normalize(&base, None)));
                for (k, v) in cap { base[k] = v; }
            }
            rs = vec![C::normalize(&base, None)];
        }
        let rs: Vec<Value> = rs.iter().map(|r| C::normalize(r, None)).collect();
        self.fresh = if new { rs.first().cloned() } else { None };
        self.home = None;
        self.view = Some((cls.to_string(), rs));
    }

    fn editor_sections(&mut self) -> Vec<Value> {
        let (cls, rs) = self.view.clone().unwrap();
        let cfg = C::load_config();
        let mut profiles: Vec<String> = vec!["".into()];
        let mut pn: Vec<String> = cfg.get("profiles").and_then(|v| v.as_object()).map(|m| m.keys().cloned().collect()).unwrap_or_default();
        pn.sort();
        profiles.extend(pn);
        let wins = self.wins();
        let mut out = vec![sec(&cls, vec![info("intro", "Window rules", APP_EDIT_INTRO, vec![("icon", json!(icon_for(&cls)))])], "",
                               vec![actl("ed_cancel", "Cancel"), actp("ed_save", "Save")])];
        let mut wsopts: Vec<String> = vec!["Wherever it's launched".into()];
        wsopts.extend(wsbehave::DEFAULT_WORKSPACES.iter().map(|s| format!("Workspace {}", s)));
        let cur = home_of(&cfg, &cls);
        let sel = self.home.clone().unwrap_or_else(|| cur.as_ref().map(|h| gs(h, "workspace")).unwrap_or_default());
        let at = wsbehave::DEFAULT_WORKSPACES.iter().position(|s| *s == sel).map(|i| i as i64 + 1).unwrap_or(0);
        let shared = cur.map(|h| wsbehave::pretty(&gs(&h, "class"))).filter(|p| p.contains(", "));
        let mut top = vec![choice("home", "Open on workspace", &wsopts, at,
            &shared.map(|p| format!("Shared by {}", p)).unwrap_or_else(|| "The app always starts there".into()), true, None, None)];
        if memory::load().contains_key(&cls) {
            top.push(buttons("mem", vec![bi("mem_forget", "Forget remembered position", None)]));
        }
        out.push(sec("Workspace", top, "", vec![]));
        if !wins.is_empty() {
            let rows = wins.iter().enumerate().map(|(i, w)| {
                let t = trunc(&strip_title(w), 90);
                let (sw, sh) = wsize(w);
                info(&format!("win:{}", i), if t.is_empty() { "(no title)" } else { &t },
                     &format!("{} × {}, {}", sw, sh, if gb(w, "floating") { "floating" } else { "tiled" }),
                     vec![("actions", json!([actl(&format!("winrule:{}", i), "Rule for this window")]))])
            }).collect();
            out.push(sec("Windows open now", rows, "Popups and extra windows (a sign-in window, Steam's settings) belong to the same app. Give one its own rule; it goes first so it wins over the app's main rule.", vec![]));
        }
        let labels = |a: &[&str]| strs(a);
        for (i, r) in rs.iter().enumerate() {
            let p = format!("r{}.", i);
            let k = |f: &str| format!("{}{}", p, f);
            let mode = gs(r, "mode");
            let free = mode.is_empty() || mode == "float";
            let size_on = free && gb(r, "size");
            let pos_on = free && gs(r, "position") == "saved";
            let pct_s = gs(r, "size_unit") == "%";
            let pct_p = gs(r, "pos_unit") == "%";
            let mut acts_ = vec![];
            if i > 0 { acts_.push(acti(&format!("rup:{}", i), "go-up-symbolic", "Move up (earlier rules win)")); }
            acts_.push(acti(&format!("rdel:{}", i), "user-trash-symbolic", "Delete rule"));
            let mi = C::MODES.iter().position(|m| *m == mode).unwrap_or(0) as i64;
            let prof = gs(r, "profile");
            let pi = profiles.iter().position(|x| *x == prof).unwrap_or(0) as i64;
            let mut popts = vec!["All setups".to_string()];
            popts.extend(profiles[1..].iter().cloned());
            let idx = |a: &[&str], v: &str| a.iter().position(|x| *x == v).unwrap_or(0) as i64;
            let (slo, shi, sst, sdg, su) = if pct_s { (1.0, 100.0, 1.0, 1, "%") } else { (50.0, 10000.0, 10.0, 0, "px") };
            let (plo, phi, pst, pdg, pu) = if pct_p { (-100.0, 100.0, 1.0, 1, "%") } else { (-10000.0, 10000.0, 10.0, 0, "px") };
            let mut rows = vec![
                switch(&k("enabled"), "Enabled", gb(r, "enabled"), "", true),
                choice(&k("mode"), "Window mode", &labels(&C::MODE_LABELS), mi, "How the window opens. Floating also works on tiled workspaces.", true, None, None),
                choice(&k("profile"), "Layout profile", &popts, pi, "Only use this rule with a certain monitor setup", true, None, None),
                entry(&k("title"), "Only if window title contains", &gs(r, "title"), "Blank for any title", "", true, None, false),
                entry(&k("workspace"), "Only apply on workspace", &py::s(&r["workspace"]), "A condition, it does not move the app. Blank for any", "", true, None, false),
                switch(&k("on_open"), "Apply when it opens", if !mode.is_empty() { true } else { gb(r, "on_open") },
                       if !mode.is_empty() { "Always on with a window mode" } else { "Place the app as it launches, if it opens floating or on the set workspace" }, mode.is_empty()),
                switch(&k("size"), "Set size", gb(r, "size"), "", free),
                choice(&k("size_unit"), "Size in", &labels(&C::UNIT_LABELS), idx(&C::UNITS, &gs(r, "size_unit")), "", size_on, None, None),
                spin(&k("width"), "Width", py::float(&r["width"]), slo, shi, sst, sdg, "", size_on, Some(su)),
                spin(&k("height"), "Height", py::float(&r["height"]), slo, shi, sst, sdg, "", size_on, Some(su)),
                choice(&k("position"), "Position", &labels(&C::POSITION_LABELS), idx(&C::POSITIONS, &gs(r, "position")), "", free, None, None),
                choice(&k("anchor"), "Measure from", &labels(&C::ANCHOR_LABELS), idx(&C::ANCHORS, &gs(r, "anchor")), "Which corner of the screen the offsets count from", pos_on, None, None),
                choice(&k("pos_unit"), "Offsets in", &labels(&C::UNIT_LABELS), idx(&C::UNITS, &gs(r, "pos_unit")), "", pos_on, None, None),
                spin(&k("x"), "Horizontal offset", py::float(&r["x"]), plo, phi, pst, pdg, "", pos_on, Some(pu)),
                spin(&k("y"), "Vertical offset", py::float(&r["y"]), plo, phi, pst, pdg, "", pos_on, Some(pu)),
                switch(&k("pin"), "Show on all workspaces", gb(r, "pin"), "Pins the window", free),
                spin(&k("opacity"), "Opacity", py::float(&r["opacity"]), 0.1, 1.0, 0.05, 2, "1.00 = fully opaque", true, None),
                switch(&k("no_anim"), "Turn off animations", gb(r, "no_anim"), "", true),
                switch(&k("border"), "Custom border", gb(r, "border"), "Overrides the border for this app", true),
                spin(&k("border_size"), "Border size", py::float(&r["border_size"]), 0.0, 20.0, 1.0, 0, "", gb(r, "border"), Some("px")),
                colour(&k("border_color"), "Border colour", &hex_from_rgba(&gs(r, "border_color")), "", gb(r, "border"), true),
            ];
            if !wins.is_empty() {
                rows.push(buttons(&format!("rb{}", i), vec![bi(&format!("use:{}", i), "Use current layout", None), bi(&format!("test:{}", i), "Test", None)]));
            }
            out.push(sec(&format!("Rule {}", i + 1), rows, &rule_summary(r), acts_));
        }
        out.push(sec0("", vec![buttons("addrule", vec![bi("ed_addrule", "Add rule", None)])]));
        out
    }

    fn mon_size(&self) -> (f64, f64) {
        let mons = ipc::list("monitors");
        let wins = self.wins();
        let c = wins.first();
        let m = mons.iter().find(|m| c.map(|c| m.get("id") == c.get("monitor")).unwrap_or(false)).or(mons.first());
        match m { Some(m) => { let g = place::mon_geom(m); (g.2, g.3) } None => (1920.0, 1080.0) }
    }

    fn set_field(&mut self, rid: &str, value: &Value) -> Value {
        let (i, field) = rid[1..].split_once('.').unwrap();
        let i: usize = i.parse().unwrap_or(0);
        let (mw, mh) = if field == "size_unit" || field == "pos_unit" { self.mon_size() } else { (0.0, 0.0) };
        let view = self.view.as_mut().unwrap();
        let r = &mut view.1[i];
        match field {
            "mode" => { let m = C::MODES[py::int(value) as usize]; r["mode"] = json!(m); if !m.is_empty() { r["on_open"] = json!(true); } }
            "profile" => {
                let mut pn: Vec<String> = C::load_config().get("profiles").and_then(|v| v.as_object()).map(|m| m.keys().cloned().collect()).unwrap_or_default();
                pn.sort();
                let mut profiles = vec!["".to_string()];
                profiles.extend(pn);
                r["profile"] = json!(profiles[py::int(value) as usize]);
            }
            "size_unit" | "pos_unit" => {
                let new = C::UNITS[py::int(value) as usize];
                if new != gs(r, field) {
                    let (a, b) = if field == "size_unit" { ("width", "height") } else { ("x", "y") };
                    if new == "%" {
                        r[a] = json!(py::round1(py::float(&r[a]) / mw * 100.0));
                        r[b] = json!(py::round1(py::float(&r[b]) / mh * 100.0));
                    } else {
                        r[a] = json!(py::round0(py::float(&r[a]) * mw / 100.0));
                        r[b] = json!(py::round0(py::float(&r[b]) * mh / 100.0));
                    }
                    r[field] = json!(new);
                }
            }
            "position" => r["position"] = json!(C::POSITIONS[py::int(value) as usize]),
            "anchor" => r["anchor"] = json!(C::ANCHORS[py::int(value) as usize]),
            "border_color" => r["border_color"] = json!(rgba_from_hex(&py::s(value))),
            "width" | "height" | "x" | "y" => {
                let unit = if field == "width" || field == "height" { gs(r, "size_unit") } else { gs(r, "pos_unit") };
                r[field] = if unit == "%" { json!(py::round1(py::float(value))) } else { json!(py::round0(py::float(value))) };
            }
            "opacity" => r[field] = json!(py::round_n(py::float(value), 2)),
            "border_size" => r[field] = json!(py::int(value)),
            "title" | "workspace" => r[field] = json!(py::s(value).trim()),
            _ => r[field] = json!(py::truthy(value)),
        }
        *r = C::normalize(r, None);
        ok()
    }

    fn window_for(&self, i: usize) -> Option<Value> {
        let cur: Vec<Value> = self.wins().iter().filter_map(|w| ipc::find_client(&gs(w, "address"))).collect();
        let mut v = self.view.as_ref().unwrap().1[i].clone();
        v["enabled"] = json!(true);
        let prof = rules::active_profile(&C::load_config(), None);
        cur.iter().find(|c| rules::rule_matches(&v, c, &prof, false)).cloned().or_else(|| cur.first().cloned())
    }
}

impl Page for Windows {
    fn live(&self) -> u64 { 3 }
    fn reset(&mut self) { self.view = None; }
    crate::page_common!();

    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        if self.view.is_some() { return self.editor_sections(); }
        let cfg = C::load_config();
        let mut by_cls: Vec<(String, Vec<Value>)> = vec![];
        for c in ipc::clients() {
            let cls = gs(&c, "class");
            if cls == crate::paths::APP_ID { continue; }
            match by_cls.iter_mut().find(|x| x.0 == cls) { Some(x) => x.1.push(c), None => by_cls.push((cls, vec![c])) }
        }
        let names = sorted_ci(by_cls.iter().map(|x| x.0.clone()).collect());
        let rows: Vec<Value> = names.iter().map(|cls| self.app_row(&cfg, cls, &by_cls.iter().find(|x| &x.0 == cls).unwrap().1)).collect();
        let mut saved: Vec<String> = vec![];
        for r in rules_of(&cfg) { let c = gs(&r, "class"); if !saved.contains(&c) && !names.contains(&c) { saved.push(c); } }
        for c in memory::load().keys() { if !saved.contains(c) && !names.contains(c) { saved.push(c.clone()); } }
        let saved = sorted_ci(saved);
        let d = cfg.get("default").cloned().unwrap_or(json!({}));
        let fa = py::truthy(&v(&self.d, "float_all", json!(gb(&Value::Object(cfg.clone()), "float_all"))));
        let rem = py::truthy(&v(&self.d, "remember", json!(memory::enabled(&cfg))));
        let en = py::truthy(&v(&self.d, "def_en", json!(gb(&d, "enabled"))));
        let mut all = vec![
            switch("float_all", "Float all windows", fa, "Every app, on every workspace. An app set to Tile stays tiled.", true),
            switch("remember", "Remember where I leave windows", rem, "A floating app reopens with its last size and position. Your rules win.", true),
            switch("def_en", "Default size for other apps", en, "For floating apps with no rules of their own", true),
            spin("def_w", "Width", py::float(&v(&self.d, "def_w", d["width"].clone())), 50.0, 10000.0, 10.0, 0, "", en, Some("px")),
            spin("def_h", "Height", py::float(&v(&self.d, "def_h", d["height"].clone())), 50.0, 10000.0, 10.0, 0, "", en, Some("px")),
            switch("def_c", "Center on screen", py::truthy(&v(&self.d, "def_c", json!(gs(&d, "position") == "center"))), "", en),
        ];
        if !memory::load().is_empty() { all.push(buttons("mem", vec![bi("mem_clear", "Forget all remembered positions", None)])); }
        vec![
            sec("All windows", all, "", vec![actp("all_save", "Save")]),
            sec("Open apps", if rows.is_empty() { vec![info("none", "No windows found", "", vec![])] } else { rows },
                "Pick an app to choose its workspace, size and position. Tip: float a window, drag it where you want it, then use Use current layout.", vec![]),
            sec0("Saved apps (not open)", if saved.is_empty() { vec![info("none2", "None", "", vec![])] } else { saved.iter().map(|c| self.app_row(&cfg, c, &[])).collect() }),
            sec0("", vec![entry("add", "Add an app by class name", "", "For example com.discordapp.Discord", "", true, Some("Open"), false)]),
        ]
    }

    fn act(&mut self, _cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        if self.view.is_some() && Regex::new(r"^r\d+\.").unwrap().is_match(rid) { return Some(self.set_field(rid, value)); }
        Some(match h(rid).as_str() {
            "app" => { self.open_editor(arg(rid)); ok() }
            "add" => { let t = py::s(value).trim().to_string(); if !t.is_empty() { self.open_editor(&t); } ok() }
            "all_save" => {
                let mut cfg = C::load_config();
                let was = cfg.get("float_all").map(py::truthy).unwrap_or(false);
                let fa = py::truthy(&v(&self.d, "float_all", json!(was)));
                let rem = py::truthy(&v(&self.d, "remember", json!(memory::enabled(&cfg))));
                cfg.insert("float_all".into(), json!(fa));
                cfg.insert("remember".into(), json!(rem));
                let d = cfg.get("default").cloned().unwrap_or(json!({}));
                cfg.insert("default".into(), C::normalize(&json!({
                    "enabled": v(&self.d, "def_en", d["enabled"].clone()), "size": true, "size_unit": "px",
                    "width": py::int(&v(&self.d, "def_w", d["width"].clone())), "height": py::int(&v(&self.d, "def_h", d["height"].clone())),
                    "position": if py::truthy(&v(&self.d, "def_c", json!(gs(&d, "position") == "center"))) { "center" } else { "none" }}), None));
                for k in ["float_all", "remember", "def_en", "def_w", "def_h", "def_c"] { self.d.remove(k); }
                let msg = commit(&cfg, Some("Saved"));
                if fa && !was {
                    let prof = rules::active_profile(&cfg, None);
                    for c in ipc::clients() {
                        let tiles = rules::match_rule(&cfg, &c, false, Some(&prof)).map(|r| gs(&r, "mode") == "tile").unwrap_or(false);
                        if !tiles && !gb(&c, "floating") && !gb(&c, "fullscreen") && gs(&c, "class") != crate::paths::APP_ID { wsbehave::set_floating(&gs(&c, "address"), true); }
                    }
                }
                // remembering needs the background service
                if rem && crate::sys::daemon_pid().is_none() && std::env::var_os("HYPRLAND_INSTANCE_SIGNATURE").is_some() {
                    if let Ok(exe) = std::env::current_exe() { let _ = std::process::Command::new(exe).arg("--daemon").spawn(); }
                }
                res(msg)
            }
            "home" => {
                let i = py::int(value) as usize;
                self.home = Some(if i == 0 { String::new() } else { wsbehave::DEFAULT_WORKSPACES.get(i - 1).map(|s| s.to_string()).unwrap_or_default() });
                ok()
            }
            "mem_forget" => { memory::forget(self.view.as_ref().map(|v| v.0.as_str())); ok() }
            "mem_clear" => { memory::forget(None); ok() }
            "use" => {
                let i = argi(rid);
                let Some(c) = self.window_for(i) else { return Some(toast("That window has closed")) };
                let r = &mut self.view.as_mut().unwrap().1[i];
                let cap = place::capture(&c, Some(r));
                for k in ["monitor", "width", "height", "x", "y"] { r[k] = cap.get(k).cloned().unwrap_or(Value::Null); }
                r["size"] = json!(true);
                r["position"] = json!("saved");
                toast("Copied the window's layout. Press Save to keep it.")
            }
            "test" => {
                let i = argi(rid);
                let Some(c) = self.window_for(i) else { return Some(toast("That window has closed")) };
                place::apply_rule(&gs(&c, "address"), &self.view.as_ref().unwrap().1[i], true, true, None);
                quiet()
            }
            "winrule" => {
                let Some(w) = self.wins().get(argi(rid)).cloned() else { return Some(toast("That window has closed")) };
                let cls = self.view.as_ref().unwrap().0.clone();
                let title = strip_title(&w);
                let mut parts: Vec<String> = Regex::new(r" [-—–|] ").unwrap().split(&title).map(|p| p.trim().to_string()).filter(|p| !p.is_empty()).collect();
                let last = cls.rsplit('.').next().unwrap_or("").to_lowercase();
                if parts.len() > 1 && parts.last().unwrap().to_lowercase().contains(&last) { parts.pop(); }
                let t = if parts.is_empty() { title.clone() } else { parts.join(" - ") };
                let t = if t.is_empty() { title } else { t };
                let mut base = C::normalize(&json!({"class": cls, "title": t, "mode": "float", "on_open": true, "position": "center"}), None);
                for (k, v) in place::capture(&w, Some(&base)) { base[k] = v; }
                base["position"] = json!("center");
                self.view.as_mut().unwrap().1.insert(0, base);
                toast("Added a rule for that window at the top. Adjust it, then press Save.")
            }
            "rup" => { let i = argi(rid); if i > 0 { self.view.as_mut().unwrap().1.swap(i - 1, i); } ok() }
            "rdel" => { self.view.as_mut().unwrap().1.remove(argi(rid)); ok() }
            "ed_addrule" => {
                let cls = self.view.as_ref().unwrap().0.clone();
                let mut base = json!({"class": cls});
                if let Some(w) = self.wins().first() { for (k, v) in place::capture(w, Some(&C::normalize(&base, None))) { base[k] = v; } }
                self.view.as_mut().unwrap().1.push(C::normalize(&base, None));
                ok()
            }
            "ed_cancel" => { self.view = None; ok() }
            "ed_save" => {
                let (cls, rs) = self.view.take().unwrap();
                let mut cfg = C::load_config();
                let all = rules_of(&cfg);
                let idx = all.iter().position(|r| gs(r, "class") == cls).unwrap_or(all.len());
                let rest: Vec<Value> = all.into_iter().filter(|r| gs(r, "class") != cls).collect();
                let idx = idx.min(rest.len());
                let mut new = rest[..idx].to_vec();
                if !(rs.len() == 1 && self.fresh.as_ref() == rs.first()) { new.extend(rs); }
                new.extend(rest[idx..].iter().cloned());
                cfg.insert("rules".into(), Value::Array(new));
                let home = self.home.take().and_then(|ws| set_home(&mut cfg, &cls, &ws));
                let msg = commit(&cfg, Some(&format!("Saved {}", cls)));
                if let Some(h) = home.filter(|h| !gb(h, "removed")) { wsbehave::move_open_windows(&[h]); }
                res(msg)
            }
            _ => return None,
        })
    }
}

// ---------------------------------------------------------------- Scenes
pub struct Scenes { d: Map<String, Value>, open: std::collections::BTreeSet<String>, wss: Vec<String> }
impl Scenes { pub fn new() -> Self { Scenes { d: Map::new(), open: Default::default(), wss: vec![] } } }

impl Page for Scenes {
    fn reset(&mut self) {}
    crate::page_common!();

    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let cfg = C::load_config();
        let mut wss: Vec<String> = vec![];
        for w in ipc::list("workspaces") {
            if w.get("id").map(py::int).unwrap_or(0) > 0 {
                let n = w.get("name").map(py::s).filter(|s| !s.is_empty() && s != "None").unwrap_or_else(|| py::s(&w["id"]));
                if !wss.contains(&n) { wss.push(n); }
            }
        }
        wss.sort_by_key(|s| (!py::isdigit(s), if py::isdigit(s) { s.parse::<i64>().unwrap_or(0) } else { 0 }, s.clone()));
        let a = ipc::json("activeworkspace");
        let an = a.get("name").map(py::s).filter(|s| !s.is_empty() && s != "None").unwrap_or_else(|| a.get("id").map(py::s).unwrap_or_default());
        self.wss = if wss.is_empty() { vec!["1".into()] } else { wss };
        let def = self.wss.iter().position(|x| *x == an).unwrap_or(0);
        let mut out = vec![sec("Save a scene", vec![
            choice("ws", "Workspace", &self.wss, py::int(&v(&self.d, "ws", json!(def))), "", true, None, None),
            entry("name", "Scene name", &py::s(&v(&self.d, "name", json!(""))), "Workspace and a name, for example Work", "", true, None, false),
            buttons("b", vec![bi("save", "Save scene", Some("primary"))]),
        ], "A scene remembers every floating window on a workspace. Restoring it moves open apps back into place and launches any that are closed.", vec![])];
        let scenes = cfg.get("scenes").and_then(|v| v.as_object()).cloned().unwrap_or_default();
        let mut names: Vec<&String> = scenes.keys().collect();
        names.sort();
        let mut rows = vec![];
        for name in names {
            let s = &scenes[name];
            let open = self.open.contains(name);
            let wins = s.get("windows").and_then(|v| v.as_array()).cloned().unwrap_or_default();
            rows.push(expander(&format!("sc:{}", name), name, &format!("Workspace {} · {} windows", py::s(&s["workspace"]), wins.len()), open,
                               Some("view-paged-symbolic"), Some(vec![actp(&format!("restore:{}", name), "Restore")])));
            if open {
                for (j, e) in wins.iter().enumerate() {
                    let launch = if py::truthy(e.get("cmd").unwrap_or(&Value::Null)) { "can relaunch" } else { "can't relaunch" };
                    let mon = e.get("monitor").filter(|m| py::truthy(m)).map(py::s).unwrap_or("?".into());
                    rows.push(info(&format!("scw:{}:{}", name, j), &gs(e, "class"),
                        &format!("{} × {} at {}, {} on {} · {}", py::s(&e["width"]), py::s(&e["height"]), py::s(&e["x"]), py::s(&e["y"]), mon, launch),
                        vec![("icon", json!(icon_for(&gs(e, "class")))), ("indent", json!(1))]));
                }
                let bk = format!("bind:{}", name);
                rows.push(with(entry(&bk, "Shortcut to restore", &py::s(&v(&self.d, &bk, json!(gs(s, "bind")))), "Optional, for example SUPER + ALT + 1", "", true, None, true), vec![("indent", json!(1))]));
                rows.push(with(buttons(&format!("scb:{}", name), vec![bi(&format!("del:{}", name), "Delete", Some("danger")),
                    bi(&format!("resave:{}", name), "Update from workspace", None), bi(&format!("savebind:{}", name), "Save shortcut", Some("primary"))]), vec![("indent", json!(1))]));
            }
        }
        out.push(sec0("Scenes", if rows.is_empty() { vec![info("none", "No scenes yet", "", vec![])] } else { rows }));
        out
    }

    fn act(&mut self, _cx: &mut Cx, rid: &str, _value: &Value) -> Option<Value> {
        let n = arg(rid).to_string();
        Some(match h(rid).as_str() {
            "sc" => { if !self.open.remove(&n) { self.open.insert(n); } ok() }
            "save" => {
                let ws = self.wss.get(py::int(&v(&self.d, "ws", json!(0))) as usize).cloned().unwrap_or("1".into());
                let name = py::s(&v(&self.d, "name", json!(""))).trim().to_string();
                let name = if name.is_empty() { format!("Workspace {}", ws) } else { name };
                let k = crate::actions::scene_save(&name, Some(&ws));
                self.d.remove("name");
                res(commit(&C::load_config(), Some(&format!("Saved scene “{}” with {} window{}", name, k, if k != 1 { "s" } else { "" }))))
            }
            "restore" => { crate::sys::spawn_self(&["--scene-restore", &n]); toast_quiet(format!("Restoring “{}”", n)) }
            "savebind" => {
                let mut c = C::load_config();
                let bk = format!("bind:{}", n);
                let cur = c["scenes"][&n].get("bind").map(py::s).unwrap_or_default();
                c["scenes"][&n]["bind"] = json!(py::s(&v(&self.d, &bk, json!(cur))).trim());
                self.d.remove(&bk);
                res(commit(&c, Some("Saved shortcut")))
            }
            "resave" => {
                let ws = py::s(&C::load_config()["scenes"][&n]["workspace"]);
                crate::actions::scene_save(&n, Some(&ws));
                res(commit(&C::load_config(), Some(&format!("Updated “{}”", n))))
            }
            "del" => {
                let mut c = C::load_config();
                if let Some(m) = c.get_mut("scenes").and_then(|v| v.as_object_mut()) { m.remove(&n); }
                self.open.remove(&n);
                res(commit(&c, Some(&format!("Deleted “{}”", n))))
            }
            _ => return None,
        })
    }
}
