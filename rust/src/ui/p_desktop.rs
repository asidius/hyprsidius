//! Workspaces, Monitors and Look pages.

use super::base::*;
use crate::config::{self as C, gb, gs};
use crate::looks::{self as L, Mon};
use crate::wsbehave as W;
use crate::{ipc, palette, place, py};
use regex::Regex;
use serde_json::{json, Map, Value};

const ROTATIONS: [&str; 8] = ["Normal", "90°", "180°", "270°", "Flipped", "Flipped 90°", "Flipped 180°", "Flipped 270°"];
const VRR: [&str; 4] = ["Off", "On", "Fullscreen only", "Fullscreen games and video"];
const BAR_STYLES: [(&str, &str); 4] = [("numbers", "Numbers"), ("japanese", "Japanese 一 二 三"), ("roman", "Roman I II III"), ("dots", "Dots")];
const BAR_MARKS: [(&str, &str); 4] = [("filled", "Filled box"), ("outline", "Outline box"), ("underline", "Underline"), ("colour", "Colour only")];
/// (key, title, colour shown until one is picked)
const BAR_COLOURS: [(&str, &str, &str); 3] = [("current", "Current workspace", "#d9452f"), ("busy", "Has windows", "#e4e0d8"), ("empty", "Empty", "#8f897a")];
const MODE_SPECIAL: [(&str, &str); 3] = [("preferred", "Preferred"), ("highres", "Highest resolution"), ("highrr", "Highest refresh rate")];

fn bar_value(cfg: &C::Cfg) -> Option<&Value> { cfg.get("bar_symbols") }
fn ws_label(ws: &str) -> String { if ws == "gaming" { "“gaming”".into() } else { ws.into() } }
fn obj(v: Option<&Value>) -> Map<String, Value> { v.and_then(|x| x.as_object()).cloned().unwrap_or_default() }
fn mget<'a>(m: &'a Map<String, Value>, k: &str) -> &'a Value { m.get(k).unwrap_or(&Value::Null) }
fn idx_of(v: &[String], x: &str) -> Option<usize> { v.iter().position(|y| y == x) }

// ================================================================ Workspaces
pub struct Workspaces { d: Map<String, Value>, open: std::collections::BTreeSet<String>, pending: Vec<(String, Value)>,
                        ws_names: Vec<String>, mons: Vec<String>, all_ws: Vec<String>, ch: Option<Vec<(String, Vec<String>)>> }
impl Workspaces {
    pub fn new() -> Self { Workspaces { d: Map::new(), open: Default::default(), pending: vec![], ws_names: vec![], mons: vec![], all_ws: vec![], ch: None } }
    fn pend(&self, k: &str) -> Option<&Value> { self.pending.iter().find(|x| x.0 == k).map(|x| &x.1) }
    fn set_pend(&mut self, k: String, v: Value) { match self.pending.iter_mut().find(|x| x.0 == k) { Some(x) => x.1 = v, None => self.pending.push((k, v)) } }
    fn dv(&self, k: &str, saved: Value) -> Value { v(&self.d, k, saved) }
}

struct WsData { cfg: C::Cfg, homes: Vec<Map<String, Value>>, cur: Vec<(String, Map<String, Value>)>, glob: (String, i64, i64), names: Vec<String>, mons: Vec<String> }

fn ws_data() -> WsData {
    let cfg = C::load_config();
    let homes = W::effective_homes(&cfg);
    let mut extra: Vec<String> = obj(cfg.get("ws_behaviour")).keys().cloned().collect();
    extra.extend(obj(cfg.get("workspaces").and_then(|w| w.get("map"))).keys().cloned());
    extra.extend(homes.iter().map(|h| py::s(mget(h, "workspace"))));
    let (mut cur, glob) = W::current(&extra);
    cur.retain(|x| place::allowed(&x.0));
    let mons = ipc::list("monitors").into_iter().filter(|m| !gb(m, "disabled")).map(|m| gs(&m, "name")).collect();
    let names = W::sorted_ws(cur.iter().map(|x| x.0.clone()));
    WsData { cfg, homes, cur, glob, names, mons }
}

fn app_choices() -> Vec<(String, Vec<String>)> {
    let mut out = vec![];
    let mut seen: std::collections::HashSet<String> = Default::default();
    for c in ipc::clients() {
        let cls = gs(&c, "class");
        if !cls.is_empty() && seen.insert(cls.to_lowercase()) { out.push((format!("{} (open now)", cls), vec![cls])); }
    }
    for (name, exec, _icon, wm, stem) in crate::procinfo::launchers() {
        // as GLib: an entry whose program isn't installed isn't offered
        let prog = exec.split_whitespace().next().unwrap_or("").trim_matches('"').to_string();
        if prog.is_empty() || (if prog.starts_with('/') { !std::path::Path::new(&prog).exists() } else { crate::sys::which(&prog).is_none() }) { continue; }
        let last = stem.rsplit('.').next().unwrap_or("").to_string();
        let names: Vec<String> = [wm, stem.clone(), last].into_iter().filter(|n| !n.is_empty()).collect();
        if names.is_empty() || names.iter().any(|n| seen.contains(&n.to_lowercase())) { continue; }
        for n in &names { seen.insert(n.to_lowercase()); }
        out.push((if name.is_empty() { stem } else { name }, names));
    }
    out
}

impl Workspaces {
    fn choices(&mut self) -> &Vec<(String, Vec<String>)> { if self.ch.is_none() { self.ch = Some(app_choices()); } self.ch.as_ref().unwrap() }

    fn float_now(sv: &Map<String, Value>, c: &Map<String, Value>) -> bool {
        // only a saved choice or your config count, never what the open windows happen to be doing
        if py::truthy(mget(sv, "managed")) { sv.get("float").map(py::truthy).unwrap_or(py::truthy(mget(c, "float"))) }
        else { py::truthy(mget(c, "float")) }
    }

    fn add_home(&mut self, ws: &str, label: &str, names: &[String]) -> Value {
        let n: Vec<&str> = names.iter().map(|s| s.as_str()).collect();
        let h = json!({"class": W::class_regex(&n), "title": "", "workspace": ws, "silent": true, "removed": false});
        let k = W::home_key(&h);
        let mut e = h.clone();
        e["new"] = json!(true);
        e["label"] = json!(label);
        self.set_pend(k, e);
        toast(format!("{} will open on workspace {} once you press Save", label, ws))
    }

    fn save(&mut self) -> Value {
        let WsData { cfg, cur, names: ws_names, mons: mon_names, .. } = ws_data();
        let mut layout_opts = vec!["".to_string()];
        layout_opts.extend(W::LAYOUTS.iter().map(|s| s.to_string()));
        let mut c = C::load_config();
        let wbc = obj(cfg.get("ws_behaviour"));
        let mut wb = Map::new();
        for ws in &ws_names {
            let mut base = cur.iter().find(|x| &x.0 == ws).unwrap().1.clone();
            let sv = obj(wbc.get(ws));
            if py::truthy(mget(&sv, "managed")) && py::truthy(mget(&sv, "float")) { base.insert("float_source".into(), json!("hyprsidius")); }
            let fnow = Self::float_now(&sv, &base);
            let p = format!("w:{}:", ws);
            let k = |f: &str| format!("{}{}", p, f);
            let fl = py::int(&self.dv(&k("mode"), json!(if fnow { 1 } else { 0 }))) == 1;
            let lay_cur = sv.get("layout").map(py::s).unwrap_or_else(|| if gb(&Value::Object(base.clone()), "layout_from_rule") { py::s(mget(&base, "layout")) } else { String::new() });
            let li = py::int(&self.dv(&k("lay"), json!(idx_of(&layout_opts, &lay_cur).unwrap_or(0)))) as usize;
            let mut vv = Map::new();
            vv.insert("float".into(), json!(fl));
            vv.insert("tile_back".into(), json!(py::truthy(&self.dv(&k("back"), sv.get("tile_back").cloned().unwrap_or(json!(true))))));
            vv.insert("float_size".into(), json!(py::truthy(&self.dv(&k("fsz"), sv.get("float_size").cloned().unwrap_or(json!(false)))) && fl));
            vv.insert("float_w".into(), json!(py::int(&self.dv(&k("fw"), sv.get("float_w").cloned().unwrap_or(json!(60))))));
            vv.insert("float_h".into(), json!(py::int(&self.dv(&k("fh"), sv.get("float_h").cloned().unwrap_or(json!(70))))));
            vv.insert("layout".into(), json!(layout_opts.get(li).cloned().unwrap_or_default()));
            vv.insert("custom_gaps".into(), json!(py::truthy(&self.dv(&k("own"), sv.get("custom_gaps").cloned().unwrap_or(json!(false))))));
            vv.insert("gaps_in".into(), json!(py::int(&self.dv(&k("gi"), sv.get("gaps_in").cloned().unwrap_or(base["gaps_in"].clone())))));
            vv.insert("gaps_out".into(), json!(py::int(&self.dv(&k("go"), sv.get("gaps_out").cloned().unwrap_or(base["gaps_out"].clone())))));
            let was_float = py::truthy(mget(&base, "float"));
            let managed = fl != was_float || !py::s(mget(&vv, "layout")).is_empty() || py::truthy(mget(&vv, "custom_gaps")) || py::truthy(mget(&vv, "float_size"))
                || (fl && py::s(mget(&base, "float_source")) == "hyprsidius");
            vv.insert("managed".into(), json!(managed));
            vv.insert("tile".into(), json!(!fl && was_float && py::s(mget(&base, "float_source")) == "config"));
            wb.insert(ws.clone(), Value::Object(vv));
        }
        c.insert("ws_behaviour".into(), Value::Object(wb.into_iter().filter(|(_, v)| gb(v, "managed")).collect()));
        let mut homes_cfg: Vec<(String, Value)> = vec![];
        for h in c.get("app_homes").and_then(|v| v.as_array()).cloned().unwrap_or_default() {
            let k = W::home_key(&h);
            match homes_cfg.iter_mut().find(|x| x.0 == k) { Some(x) => x.1 = h, None => homes_cfg.push((k, h)) }
        }
        for (k, h) in &self.pending {
            let hv: Map<String, Value> = h.as_object().unwrap().iter().filter(|(x, _)| *x != "new" && *x != "label").map(|(a, b)| (a.clone(), b.clone())).collect();
            match homes_cfg.iter_mut().find(|x| &x.0 == k) { Some(x) => x.1 = Value::Object(hv), None => homes_cfg.push((k.clone(), Value::Object(hv))) }
        }
        c.insert("app_homes".into(), Value::Array(homes_cfg.into_iter().map(|x| x.1).collect()));
        if !mon_names.is_empty() {
            let w = cfg.get("workspaces").cloned().unwrap_or(json!({}));
            let prim = Some(gs(&Value::Object(cfg.clone()), "primary_monitor")).filter(|s| !s.is_empty()).unwrap_or(mon_names[0].clone());
            let wm = obj(w.get("map"));
            let start = if wm.is_empty() { place::noirglass_workspaces(&prim, &mon_names) } else { wm };
            let mut map = Map::new();
            for ws in &self.all_ws {
                let s = start.get(ws).map(py::s).unwrap_or(prim.clone());
                let i = py::int(&self.dv(&format!("wm:{}", ws), json!(idx_of(&mon_names, &s).unwrap_or(0)))) as usize;
                map.insert(ws.clone(), json!(mon_names[i.min(mon_names.len() - 1)]));
            }
            c.insert("workspaces".into(), json!({"managed": py::truthy(&self.dv("wm_managed", w.get("managed").cloned().unwrap_or(json!(false)))), "map": map}));
        }
        if crate::sys::which("omarchy").is_some() {
            let bar = obj(cfg.get("bar_symbols"));
            let style = bar.get("style").map(py::s).unwrap_or_default();
            let at = BAR_STYLES.iter().position(|x| x.0 == style).unwrap_or(0);
            let i = py::int(&self.dv("sym_style", json!(at))) as usize;
            let old = obj(bar.get("custom"));
            let mut custom = Map::new();
            for ws in W::DEFAULT_WORKSPACES {
                let t = py::s(&self.dv(&format!("sym:{}", ws), old.get(ws).cloned().unwrap_or(json!(""))));
                let t: String = t.trim().chars().take(3).collect();
                if !t.is_empty() { custom.insert(ws.into(), json!(t)); }
            }
            let mut out = obj(bar_value(&cfg));
            out.insert("on".into(), json!(py::truthy(&self.dv("sym_on", bar.get("on").cloned().unwrap_or(json!(true))))));
            out.insert("style".into(), json!(BAR_STYLES[i.min(BAR_STYLES.len() - 1)].0));
            out.insert("custom".into(), Value::Object(custom));
            let mat = BAR_MARKS.iter().position(|x| Some(x.0) == bar.get("mark").and_then(|v| v.as_str())).unwrap_or(0);
            let m = py::int(&self.dv("sym_mark", json!(mat))) as usize;
            out.insert("mark".into(), json!(BAR_MARKS[m.min(BAR_MARKS.len() - 1)].0));
            // only picked colours are stored, so the rest keep following the theme
            for (key, _, _) in BAR_COLOURS {
                if let Some(v) = self.d.get(&format!("sym_c:{}", key)) { out.insert(key.into(), v.clone()); }
            }
            out.insert("empty_brightness".into(), json!(py::int(&self.dv("sym_dim", bar.get("empty_brightness").cloned().unwrap_or(json!(35))))));
            out.insert("dot".into(), json!(py::truthy(&self.dv("sym_dot", bar.get("dot").cloned().unwrap_or(json!(true))))));
            c.insert("bar_symbols".into(), Value::Object(out));
        }
        let mut msg = commit(&c, Some("Workspaces applied")).unwrap_or_default();
        place::place_workspaces(&C::load_config(), false);
        let moved: Vec<Value> = self.pending.iter().map(|x| x.1.clone()).filter(|h| !gb(h, "removed")).collect();
        W::move_open_windows(&moved);
        let n = place::tidy_workspaces(&C::load_config(), None);
        if n > 0 { msg += &format!(" · moved {} window{} from unassigned workspaces", n, if n != 1 { "s" } else { "" }); }
        self.d.clear();
        self.pending.clear();
        toast(msg)
    }
}

impl Page for Workspaces {
    fn reset(&mut self) { self.pending.clear(); }
    crate::page_common!();

    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let WsData { cfg, homes, cur, glob, names: ws_names, mons: mon_names } = ws_data();
        self.ws_names = ws_names.clone();
        self.mons = mon_names.clone();
        let mut out = vec![sec("", vec![], "Each workspace starts from what it does now. Windows dragged onto a float workspace float, and tile again when they leave. Applies on Save.", vec![actp("save", "Save")])];
        if !mon_names.is_empty() {
            let w = cfg.get("workspaces").cloned().unwrap_or(json!({}));
            let managed = py::truthy(&self.dv("wm_managed", w.get("managed").cloned().unwrap_or(json!(false))));
            let prim = Some(gs(&Value::Object(cfg.clone()), "primary_monitor")).filter(|s| !s.is_empty()).unwrap_or(mon_names[0].clone());
            let wm = obj(w.get("map"));
            let start = if wm.is_empty() { place::noirglass_workspaces(&prim, &mon_names) } else { wm.clone() };
            let all_ws = W::sorted_ws(W::DEFAULT_WORKSPACES.iter().map(|s| s.to_string()));
            self.all_ws = all_ws.clone();
            let mut rows = vec![switch("wm_managed", "Manage workspace placement", managed, "", true)];
            for ws in &all_ws {
                let c = start.get(ws).map(py::s).unwrap_or(prim.clone());
                rows.push(choice(&format!("wm:{}", ws), &format!("Workspace {}", ws_label(ws)), &mon_names,
                                 py::int(&self.dv(&format!("wm:{}", ws), json!(idx_of(&mon_names, &c).unwrap_or(0)))), "", managed, None, None));
            }
            rows.push(buttons("wmb", vec![bi("noir", "Noir Glass layout", None)]));
            out.push(sec("Which monitor", rows, "Choose which monitor each workspace lives on. This overrides the theme, and existing workspaces move over as soon as you press Save.", vec![]));
        }
        if crate::sys::which("omarchy").is_some() {
            let bar = obj(cfg.get("bar_symbols"));
            let style = bar.get("style").map(py::s).unwrap_or_default();
            let at = BAR_STYLES.iter().position(|x| x.0 == style).unwrap_or(0);
            let custom = obj(bar.get("custom"));
            let on = py::truthy(&self.dv("sym_on", bar.get("on").cloned().unwrap_or(json!(true))));
            let mut rows = vec![switch("sym_on", "Custom workspace look", on, "Off looks like Omarchy's own. Each monitor still shows only its workspaces", true),
                                choice("sym_style", "Style", &strs(&BAR_STYLES.map(|x| x.1)), py::int(&self.dv("sym_style", json!(at))), "", on, None, None)];
            for ws in W::DEFAULT_WORKSPACES {
                let k = format!("sym:{}", ws);
                let val = py::s(&self.dv(&k, custom.get(ws).cloned().unwrap_or(json!(""))));
                let hint = if ws == "gaming" { "Gamepad" } else { "From the style" };
                rows.push(entry(&k, &format!("Workspace {}", ws_label(ws)), &val, hint, "", on, None, false));
            }
            out.push(sec("Bar symbols", rows, "What the Omarchy bar shows for each workspace. Type any character or icon to override the style. Applies on Save.", vec![]));
            let mark = bar.get("mark").map(py::s).unwrap_or_default();
            let mat = BAR_MARKS.iter().position(|x| x.0 == mark).unwrap_or(0);
            let mut rows = vec![choice("sym_mark", "Current workspace highlight", &strs(&BAR_MARKS.map(|x| x.1)), py::int(&self.dv("sym_mark", json!(mat))), "", on, None, None)];
            for (key, title, shown) in BAR_COLOURS {
                let id = format!("sym_c:{}", key);
                let val = py::s(&self.dv(&id, bar.get(key).cloned().unwrap_or(json!(shown))));
                rows.push(colour(&id, &format!("{} colour", title), &val, if key == "current" || bar.contains_key(key) { "" } else { "Follows the theme until you pick one" }, on, false));
            }
            rows.push(spin("sym_dim", "Empty brightness", py::float(&self.dv("sym_dim", bar.get("empty_brightness").cloned().unwrap_or(json!(35)))), 10.0, 100.0, 5.0, 0, "", on, Some("%")));
            rows.push(switch("sym_dot", "Dot under workspaces with windows", py::truthy(&self.dv("sym_dot", bar.get("dot").cloned().unwrap_or(json!(true)))), "", on));
            out.push(sec("Bar states", rows, "How the current, busy and empty workspaces look on the Omarchy bar. Applies on Save.", vec![]));
        }
        let mut rows = vec![];
        let mut layout_opts = vec!["".to_string()];
        layout_opts.extend(W::LAYOUTS.iter().map(|s| s.to_string()));
        let wbc = obj(cfg.get("ws_behaviour"));
        let ind = || vec![("indent", json!(1))];
        for ws in &ws_names {
            let c = &cur.iter().find(|x| &x.0 == ws).unwrap().1;
            let sv = obj(wbc.get(ws));
            let fnow = Self::float_now(&sv, c);
            let mut bits = vec![if fnow { format!("floats everything{}", if py::s(mget(c, "float_source")) == "config" { " (your config)" } else { "" }) } else { "tiles windows".into() },
                                format!("{} layout", py::s(mget(c, "layout"))), format!("gaps {}/{}", py::s(mget(c, "gaps_in")), py::s(mget(c, "gaps_out")))];
            let nw = py::int(mget(c, "windows"));
            if nw > 0 { bits.push(format!("{} window{} open", nw, if nw != 1 { "s" } else { "" })); }
            let mine: Vec<&Map<String, Value>> = homes.iter().filter(|h| py::s(mget(h, "workspace")) == *ws).collect();
            let p = format!("w:{}:", ws);
            let k = |f: &str| format!("{}{}", p, f);
            let is_open = self.open.contains(ws);
            let sub = format!("Now: {}{}", bits.join(", "), if mine.is_empty() { String::new() } else { format!(" · apps: {}", mine.iter().map(|h| py::s(mget(h, "label"))).collect::<Vec<_>>().join(", ")) });
            rows.push(expander(&format!("wsx:{}", ws), &format!("Workspace {}", ws_label(ws)), &sub, is_open, Some("view-grid-symbolic"), None));
            if !is_open { continue; }
            let mode = py::int(&self.dv(&k("mode"), json!(if fnow { 1 } else { 0 })));
            let own = py::truthy(&self.dv(&k("own"), sv.get("custom_gaps").cloned().unwrap_or(json!(false))));
            let fsz = py::truthy(&self.dv(&k("fsz"), sv.get("float_size").cloned().unwrap_or(json!(false))));
            let lay_cur = sv.get("layout").map(py::s).unwrap_or_else(|| if py::truthy(mget(c, "layout_from_rule")) { py::s(mget(c, "layout")) } else { String::new() });
            let mut lo = vec![format!("Same as everywhere ({})", glob.0)];
            lo.extend(W::LAYOUTS.iter().map(|s| s.to_string()));
            for r in [
                choice(&k("mode"), "Windows", &strs(&["Tile", "Float everything"]), mode, "", true, None, None),
                switch(&k("back"), "Tile again when moved out", py::truthy(&self.dv(&k("back"), sv.get("tile_back").cloned().unwrap_or(json!(true)))),
                       "Windows that floated here go back to tiling on other workspaces", mode == 1),
                switch(&k("fsz"), "Default size for floating windows", fsz, "Windows with no rule of their own open this size, centred. App rules win.", true),
                spin(&k("fw"), "Width", py::float(&self.dv(&k("fw"), sv.get("float_w").cloned().unwrap_or(json!(60)))), 10.0, 100.0, 5.0, 0, "", fsz, Some("%")),
                spin(&k("fh"), "Height", py::float(&self.dv(&k("fh"), sv.get("float_h").cloned().unwrap_or(json!(70)))), 10.0, 100.0, 5.0, 0, "", fsz, Some("%")),
                choice(&k("lay"), "Layout", &lo, py::int(&self.dv(&k("lay"), json!(idx_of(&layout_opts, &lay_cur).unwrap_or(0)))), "", true, None, None),
                switch(&k("own"), "Own gaps", own, "", true),
                spin(&k("gi"), "Gaps between windows", py::float(&self.dv(&k("gi"), sv.get("gaps_in").cloned().unwrap_or(c["gaps_in"].clone()))), 0.0, 60.0, 1.0, 0, "", own, Some("px")),
                spin(&k("go"), "Gaps at screen edges", py::float(&self.dv(&k("go"), sv.get("gaps_out").cloned().unwrap_or(c["gaps_out"].clone()))), 0.0, 100.0, 1.0, 0, "", own, Some("px")),
            ] { rows.push(with(r, ind())); }
            for hh in &mine {
                let hv = Value::Object((*hh).clone());
                let kk = W::home_key(&hv);
                let pend = self.pend(&kk).cloned();
                let removed = pend.as_ref().map(|p| gb(p, "removed")).unwrap_or(false);
                let target = match &pend { Some(p) if !removed => gs(p, "workspace"), _ => ws.clone() };
                let sub = if removed { "Removed. Press Save to apply; it will open wherever you start it.".to_string() } else {
                    format!("Opens here · from {}{}{}{}", gs(&hv, "source"), if gb(&hv, "silent") { " · in the background" } else { "" },
                            if gb(&hv, "changed") { " · changed in Hyprsidius" } else { "" }, if pend.is_some() { " · not saved yet" } else { "" })
                };
                rows.push(with(choice(&format!("home:{}", kk), &gs(&hv, "label"), &ws_names.iter().map(|w| ws_label(w)).collect::<Vec<_>>(),
                    idx_of(&ws_names, &target).unwrap_or(0) as i64, &sub, !removed, Some("application-x-executable-symbolic"),
                    Some(vec![acti(&format!("homedel:{}", kk), "user-trash-symbolic", "Stop opening this app here")])), ind()));
            }
            for (kk, hv) in &self.pending {
                if gb(hv, "new") && gs(hv, "workspace") == *ws {
                    rows.push(info(&format!("new:{}", kk), &gs(hv, "label"), "Not saved yet · press Save at the top", vec![("icon", json!("list-add-symbolic")), ("indent", json!(1))]));
                }
            }
            let mut opts = vec!["Choose an app…".to_string()];
            opts.extend(self.choices().iter().map(|x| x.0.clone()));
            rows.push(with(choice(&format!("addapp:{}", ws), "Add an app to open here", &opts, 0, "Open apps are listed first", true, None, None), ind()));
            rows.push(with(entry(&format!("addcls:{}", ws), "Or type its class name", "", "For example steam", "", true, Some("Add"), false), ind()));
        }
        rows.push(note("wslock", "Locked to 1-5 and gaming", "No other workspace can be created. Windows that land on one go straight back.", false, None));
        out.push(sec0("Each workspace", rows));
        out
    }

    fn act(&mut self, _cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        let a = arg(rid).to_string();
        Some(match h(rid).as_str() {
            "wsx" => { if !self.open.remove(&a) { self.open.insert(a); } self.ch = None; ok() }
            "noir" => {
                let names = self.mons.clone();
                let prim = Some(gs(&Value::Object(C::load_config()), "primary_monitor")).filter(|s| !s.is_empty()).unwrap_or_else(|| names.first().cloned().unwrap_or_default());
                let lay = place::noirglass_workspaces(&prim, &names);
                for ws in self.all_ws.clone() {
                    if let Some(m) = lay.get(&ws).map(py::s) { if let Some(i) = idx_of(&names, &m) { self.d.insert(format!("wm:{}", ws), json!(i)); } }
                }
                self.d.insert("wm_managed".into(), json!(true));
                toast("Primary gets 1 and gaming, the other monitor gets 2 to 5. Press Save to apply.")
            }
            "home" => {
                let hh = W::effective_homes(&C::load_config()).into_iter().map(Value::Object).find(|h| W::home_key(h) == a)?;
                let ws = self.ws_names[py::int(value) as usize].clone();
                self.set_pend(a, json!({"class": gs(&hh, "class"), "title": gs(&hh, "title"), "silent": gb(&hh, "silent"), "workspace": ws, "removed": false}));
                toast(format!("{} will open on {}. Press Save to apply.", gs(&hh, "label"), ws))
            }
            "homedel" => {
                let hh = W::effective_homes(&C::load_config()).into_iter().map(Value::Object).find(|h| W::home_key(h) == a)?;
                self.set_pend(a, json!({"class": gs(&hh, "class"), "title": gs(&hh, "title"), "workspace": hh["workspace"].clone(), "silent": gb(&hh, "silent"), "removed": true}));
                ok()
            }
            "addapp" => {
                let i = py::int(value);
                if i <= 0 { return Some(quiet()); }
                let (label, names) = self.choices()[i as usize - 1].clone();
                self.add_home(&a, label.trim_end_matches(" (open now)"), &names)
            }
            "addcls" => { let n = py::s(value).trim().to_string(); if n.is_empty() { quiet() } else { self.add_home(&a, &n, std::slice::from_ref(&n)) } }
            "save" => self.save(),
            // kept as typed: redrawing the page would take the cursor out of the box
            "sym" => { self.d.insert(rid.into(), value.clone()); quiet() }
            _ => return None,
        })
    }
}

// ================================================================ Monitors
pub struct Monitors { d: Map<String, Value>, old: Option<(Value, Value, Value, Value)> }
impl Monitors { pub fn new() -> Self { Monitors { d: Map::new(), old: None } } }

struct MState { s: Value, keys: Vec<String>, labels: Vec<String>, cur_mode: String }

impl Monitors {
    fn mons(&self) -> Vec<Value> { ipc::list("monitors all") }
    fn m(&self, name: &str, field: &str, saved: Value) -> Value { v(&self.d, &format!("m:{}:{}", name, field), saved) }

    fn state(&self, m: &Value) -> MState {
        let name = gs(m, "name");
        let saved = C::load_config().get("monitors").and_then(|x| x.get(&name)).cloned();
        let rr = m.get("refreshRate").map(py::float).unwrap_or(60.0);
        let cur_mode = format!("{}x{}@{:.2}", py::s(mget(m.as_object().unwrap(), "width")), py::s(mget(m.as_object().unwrap(), "height")), rr);
        let mut modes: Vec<String> = m.get("availableModes").and_then(|v| v.as_array()).map(|a| a.iter().map(|x| py::s(x).trim_end_matches("Hz").to_string()).collect()).unwrap_or_default();
        if !modes.contains(&cur_mode) { modes.insert(0, cur_mode.clone()); }
        let s = match saved { Some(s) if gb(&s, "managed") => s, _ => json!({"managed": false, "disabled": gb(m, "disabled"), "mode": cur_mode, "full_range": false,
            "refresh": 60, "position": format!("{}x{}", m.get("x").map(py::s).unwrap_or("0".into()), m.get("y").map(py::s).unwrap_or("0".into())),
            "scale": m.get("scale").cloned().unwrap_or(json!(1)), "transform": m.get("transform").cloned().unwrap_or(json!(0)),
            "vrr": if gb(m, "vrr") { 1 } else { 0 }, "bitdepth": 8}) };
        let mut keys: Vec<String> = MODE_SPECIAL.iter().map(|x| x.0.to_string()).collect();
        keys.extend(modes.iter().cloned());
        let mut labels: Vec<String> = MODE_SPECIAL.iter().map(|x| x.1.to_string()).collect();
        labels.extend(modes);
        MState { s, keys, labels, cur_mode }
    }

    fn values(&self, m: &Value) -> Value {
        let name = gs(m, "name");
        let MState { s, keys, cur_mode, .. } = self.state(m);
        let g = |f: &str, d: Value| self.m(&name, f, d);
        let mut mk = keys[(py::int(&g("mode", json!(idx_of(&keys, &gs(&s, "mode")).unwrap_or(0)))) as usize).min(keys.len() - 1)].clone();
        let fix = py::truthy(&g("full_range", s["full_range"].clone()));
        if fix && !Regex::new(r"^\d+x\d+").unwrap().is_match(&mk) { mk = cur_mode; }
        let pos = py::s(&g("position", s["position"].clone())).trim().to_string();
        json!({"managed": py::truthy(&g("managed", s["managed"].clone())), "disabled": !py::truthy(&g("enabled", json!(!gb(&s, "disabled")))),
            "mode": mk, "full_range": fix, "refresh": py::int(&g("refresh", s["refresh"].clone())),
            "position": if pos.is_empty() { "auto".into() } else { pos }, "scale": py::round_n(py::float(&g("scale", s["scale"].clone())), 2),
            "transform": py::int(&g("rot", s["transform"].clone())), "vrr": py::int(&g("vrr", s["vrr"].clone())),
            "bitdepth": if py::truthy(&g("ten", json!(py::int(&s["bitdepth"]) == 10))) { 10 } else { 8 }})
    }

    fn size(&self, m: &Value) -> (f64, f64) {
        let v = self.values(m);
        let (mut w, mut hh) = match Regex::new(r"^(\d+)x(\d+)").unwrap().captures(&gs(&v, "mode")) {
            Some(r) => (r[1].parse().unwrap_or(1920.0), r[2].parse().unwrap_or(1080.0)),
            None => (m.get("width").map(py::float).unwrap_or(1920.0), m.get("height").map(py::float).unwrap_or(1080.0)),
        };
        if py::int(&v["transform"]) % 2 != 0 { std::mem::swap(&mut w, &mut hh); }
        let sc = py::float(&v["scale"]);
        let sc = if sc == 0.0 { 1.0 } else { sc };
        (w / sc, hh / sc)
    }

    fn pos(&self, m: &Value) -> (f64, f64) {
        let v = self.values(m);
        match Regex::new(r"^\s*(-?\d+)\s*x\s*(-?\d+)").unwrap().captures(&gs(&v, "position")) {
            Some(r) => (r[1].parse().unwrap_or(0.0), r[2].parse().unwrap_or(0.0)),
            None => (m.get("x").map(py::float).unwrap_or(0.0), m.get("y").map(py::float).unwrap_or(0.0)),
        }
    }

    fn layout(&self, mons: &[Value]) -> Vec<Mon> {
        mons.iter().filter(|m| !gb(m, "disabled")).map(|m| { let (x, y) = self.pos(m); let (w, hh) = self.size(m); Mon { name: gs(m, "name"), x, y, w, h: hh } }).collect()
    }

    fn apply_layout(&mut self, lay: &[Mon]) {
        for c in lay {
            self.d.insert(format!("m:{}:position", c.name), json!(format!("{}x{}", c.x as i64, c.y as i64)));
            self.d.insert(format!("m:{}:managed", c.name), json!(true));
        }
    }

    fn save(&mut self) -> Value {
        let mut cfg = C::load_config();
        let mons = self.mons();
        let names: Vec<String> = mons.iter().filter(|m| !gb(m, "disabled")).map(|m| gs(m, "name")).collect();
        let cv = Value::Object(cfg.clone());
        self.old = Some((cfg.get("monitors").cloned().unwrap_or(json!({})), json!(gs(&cv, "primary_monitor")),
                         cfg.get("primary_ws1").cloned().unwrap_or(json!(true)), cfg.get("workspaces").cloned().unwrap_or(json!({}))));
        if let Some(p) = self.d.get("prim") { if let Some(n) = names.get(py::int(p) as usize) { cfg.insert("primary_monitor".into(), json!(n)); } }
        cfg.insert("primary_ws1".into(), json!(py::truthy(&v(&self.d, "ws1", cfg.get("primary_ws1").cloned().unwrap_or(json!(true))))));
        let a = obj(cfg.get("app_scale"));
        let sv = (py::int(a.get("value").unwrap_or(&json!(1))) - 1).clamp(0, 2);
        cfg.insert("app_scale".into(), json!({"managed": py::truthy(&v(&self.d, "sc_on", a.get("managed").cloned().unwrap_or(json!(false)))),
                                               "value": py::int(&v(&self.d, "sc_val", json!(sv))) + 1}));
        for m in &mons {
            let vv = self.values(m);
            let n = gs(m, "name");
            let mut mm = obj(cfg.get("monitors"));
            if gb(&vv, "managed") || mm.contains_key(&n) { mm.insert(n, vv); cfg.insert("monitors".into(), Value::Object(mm)); }
        }
        if !crate::paths::lua_conf().exists() { return toast("Monitor settings need a Lua Hyprland config"); }
        let msg = commit(&cfg, Some("Display settings applied"));
        place::set_x11_primary(Some(gs(&Value::Object(cfg.clone()), "primary_monitor")).filter(|s| !s.is_empty()));
        place::place_workspaces(&C::load_config(), false);
        self.d.clear();
        if self.old.as_ref().unwrap().0 == cfg.get("monitors").cloned().unwrap_or(json!({})) { return res(msg); }
        confirm("mon_keep", "Keep these display settings?", "Reverting in {n} seconds.", Confirm { ok: "Keep", countdown: 15, cancel_id: Some("mon_revert"), cancel: "Revert", ..Default::default() })
    }
}

impl Page for Monitors {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let cfg = C::load_config();
        let cv = Value::Object(cfg.clone());
        let mons = self.mons();
        if mons.is_empty() {
            let raw: String = ipc::ipc("j/monitors all").split_whitespace().collect::<Vec<_>>().join(" ").chars().take(300).collect();
            return vec![sec0("", vec![note("none", "No monitors found", &format!("Hyprland said: {}", if raw.is_empty() { "no reply from Hyprland".into() } else { raw }), true, None)])];
        }
        let active: Vec<&Value> = mons.iter().filter(|m| !gb(m, "disabled")).collect();
        let names: Vec<String> = active.iter().map(|m| gs(m, "name")).collect();
        let lay = self.layout(&mons);
        let mut prim_name = match self.d.get("prim") { Some(p) => names.get(py::int(p) as usize).cloned().unwrap_or_default(), _ => gs(&cv, "primary_monitor") };
        if !names.contains(&prim_name) {
            prim_name = active.iter().min_by(|a, b| (py::float(a.get("x").unwrap_or(&json!(0))), py::float(a.get("y").unwrap_or(&json!(0))))
                .partial_cmp(&(py::float(b.get("x").unwrap_or(&json!(0))), py::float(b.get("y").unwrap_or(&json!(0))))).unwrap()).map(|m| gs(m, "name")).unwrap_or_default();
        }
        let gaps = L::gaps(&lay);
        let a = obj(cfg.get("app_scale"));
        let sc_on = py::truthy(&v(&self.d, "sc_on", a.get("managed").cloned().unwrap_or(json!(false))));
        let mut out = vec![sec("", vec![], "Applies on Save. If a screen goes blank, wait 15 seconds and the old settings come back by themselves.", vec![actp("save", "Save")])];
        let canvas: Vec<Value> = lay.iter().map(|c| json!({"name": c.name, "x": c.x, "y": c.y, "w": c.w, "h": c.h, "label": format!("{} × {}", c.w as i64, c.h as i64)})).collect();
        let pn = if names.is_empty() { vec!["none".to_string()] } else { names.clone() };
        let sv = (py::int(a.get("value").unwrap_or(&json!(1))) - 1).clamp(0, 2);
        let mut lrows = vec![row("canvas", "monitors", "", "", vec![("mons", json!(canvas)), ("primary", json!(prim_name))]),
            choice("prim", "Primary monitor", &pn, idx_of(&names, &prim_name).unwrap_or(0) as i64, "", true, None, None),
            switch("ws1", "Workspace 1 opens on the primary monitor", py::truthy(&v(&self.d, "ws1", cfg.get("primary_ws1").cloned().unwrap_or(json!(true)))), "", true),
            switch("sc_on", "Set app scaling", sc_on, "GTK and XWayland apps like Steam. A setting of 2 makes them huge on a 1x monitor. Restart the app to see it.", true),
            choice("sc_val", "App scale", &strs(&["1", "2", "3"]), py::int(&v(&self.d, "sc_val", json!(sv))), "", sc_on, None, None),
            choice("align", "Line up along", &strs(&["Top edges", "Centres", "Bottom edges"]), py::int(&v(&self.d, "align", json!(0))), "", true, None, None)];
        if !gaps.is_empty() {
            lrows.push(note("gapwarn", "Gap between screens", &format!("{} doesn't touch another screen, so the cursor can't reach it. Drag it next to one.", gaps.join(", ")), true, None));
        }
        lrows.push(buttons("lb", vec![bi("swap", "Swap order", None), bi("lineup", "Line up left to right", None)]));
        out.push(sec("Layout", lrows, "Drag the screens into place. They snap edge to edge, so the cursor can move between them. The primary monitor gets the cursor at login, workspace 1 and the primary role for games and X11 apps.", vec![]));
        for m in &mons {
            let name = gs(m, "name");
            let st = self.state(m);
            let vv = self.values(m);
            let on = gb(&vv, "managed");
            let mk = |k: &str| m.get(k).map(py::s).filter(|s| !s.is_empty() && s != "None");
            let desc = [mk("make"), mk("model")].into_iter().flatten().collect::<Vec<_>>().join(" ");
            let desc = if desc.is_empty() { gs(m, "description") } else { desc };
            let is_dell = format!("{}{}", gs(m, "model"), gs(m, "description")).contains("SE2416H");
            let p = format!("m:{}:", name);
            let k = |f: &str| format!("{}{}", p, f);
            let fr = gb(&vv, "full_range");
            out.push(sec(&name, vec![
                switch(&k("managed"), "Manage this monitor", on, "Off: your Hyprland config decides. On: these settings override it.", true),
                switch(&k("enabled"), "Enabled", !gb(&vv, "disabled"), "", on),
                choice(&k("mode"), "Resolution and refresh rate", &st.labels, py::int(&self.m(&name, "mode", json!(idx_of(&st.keys, &gs(&st.s, "mode")).unwrap_or(0)))), "", on, None, None),
                switch(&k("full_range"), "Full-range colour fix", fr, &format!("{}Uses a reduced-blanking timing so the GPU sends full-range colour. Fixes washed-out blacks and greys over HDMI.",
                       if is_dell && name.starts_with("HDMI") { "Recommended for this monitor. " } else { "" }), on),
                spin(&k("refresh"), "Refresh rate for the colour fix", py::float(&vv["refresh"]), 24.0, 240.0, 1.0, 0, "", on && fr, Some("Hz")),
                entry(&k("position"), "Position", &gs(&vv, "position"), "auto, auto-right, or like 1920x0", "", on, None, false),
                spin(&k("scale"), "Scale", py::float(&vv["scale"]), 0.5, 4.0, 0.05, 2, "", on, None),
                choice(&k("rot"), "Rotation", &strs(&ROTATIONS), py::int(&vv["transform"]), "", on, None, None),
                choice(&k("vrr"), "Adaptive sync", &strs(&VRR), py::int(&vv["vrr"]), "", on, None, None),
                switch(&k("ten"), "10-bit colour", py::int(&vv["bitdepth"]) == 10, "", on),
            ], &desc, vec![]));
        }
        let hc = obj(cfg.get("hdr"));
        let hm = py::truthy(mget(&hc, "managed"));
        let curh = if hm { hc.get("auto").cloned() } else { W::opt("render:cm_auto_hdr") };
        let curh = curh.and_then(|x| match x { Value::Number(n) => n.as_i64(), Value::String(s) => s.trim().parse().ok(), Value::Bool(b) => Some(b as i64), _ => None }).unwrap_or(1);
        out.push(sec("HDR", vec![choice("hdr", "Switch to HDR for fullscreen HDR video", &strs(&["Never", "Yes", "Yes, using the monitor's own HDR data"]),
            py::int(&v(&self.d, "hdr", json!(if (0..=2).contains(&curh) { curh } else { 1 }))), if hm { "Your setting from Hyprsidius" } else { "Hyprland's current setting" }, true, None, None)],
            "Hyprland can switch a monitor into HDR when a fullscreen app plays HDR video. On screens with weak HDR this looks washed out and blanks the screen for a moment when switching.",
            vec![actp("hdr_save", "Save")]));
        let cur_names = ipc::current_monitor_names();
        let profiles = obj(cfg.get("profiles"));
        let mut pnames: Vec<String> = profiles.keys().cloned().collect();
        pnames.sort();
        let mut opts = vec!["".to_string()];
        opts.extend(pnames.iter().cloned());
        let mut popts = vec!["Automatic".to_string()];
        popts.extend(pnames.iter().cloned());
        let ap = crate::rules::active_profile(&cfg, None);
        let po = gs(&cv, "profile_override");
        let mut rows = vec![info("conn", "Connected monitors", &if cur_names.is_empty() { "none".into() } else { cur_names.join(", ") }, vec![]),
            info("activep", "Active profile", if ap.is_empty() { "No matching profile" } else { &ap }, vec![]),
            choice("pmode", "Profile choice", &popts, idx_of(&opts, &po).unwrap_or(0) as i64, "", true, None, None),
            entry("pname", "New profile", "", "Profile name, for example Docked", "", true, Some("Create from current setup"), false)];
        let rules = cfg.get("rules").and_then(|v| v.as_array()).cloned().unwrap_or_default();
        for n in &pnames {
            let ms: Vec<String> = profiles[n].get("monitors").and_then(|v| v.as_array()).map(|a| a.iter().map(py::s).collect()).unwrap_or_default();
            let cnt = rules.iter().filter(|r| gs(r, "profile") == *n).count();
            rows.push(info(&format!("prof:{}", n), n, &format!("{} · {} rules", ms.join(", "), cnt), vec![("actions", json!([acti(&format!("pdel:{}", n), "user-trash-symbolic", "Delete profile")]))]));
        }
        out.push(sec("Profiles", rows, "A profile is a monitor setup. Rules can be limited to a profile, and the right profile switches on by itself when monitors are plugged in or removed.", vec![]));
        out
    }

    fn act(&mut self, _cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        Some(match h(rid).as_str() {
            "canvas" => {
                let mut lay = self.layout(&self.mons());
                let Some(i) = lay.iter().position(|c| c.name == gs(value, "name")) else { return Some(quiet()) };
                lay[i].x = py::float(&value["x"]);
                lay[i].y = py::float(&value["y"]);
                L::snap(&mut lay, i);
                L::normalize(&mut lay);
                self.apply_layout(&lay);
                ok()
            }
            "swap" => { let mut lay = self.layout(&self.mons()); L::swap(&mut lay); self.apply_layout(&lay); ok() }
            "lineup" => {
                let mut lay = self.layout(&self.mons());
                L::line_up(&mut lay, ["top", "center", "bottom"][py::int(&v(&self.d, "align", json!(0))) as usize]);
                self.apply_layout(&lay);
                ok()
            }
            "save" => self.save(),
            "mon_keep" => toast("Display settings kept"),
            "mon_revert" => {
                let mut c = C::load_config();
                let Some(old) = self.old.clone() else { return Some(ok()) };
                c.insert("monitors".into(), old.0);
                c.insert("primary_monitor".into(), old.1.clone());
                c.insert("primary_ws1".into(), old.2);
                c.insert("workspaces".into(), old.3);
                let msg = commit(&c, Some("Display settings reverted"));
                place::set_x11_primary(Some(py::s(&old.1)).filter(|s| !s.is_empty()));
                res(msg)
            }
            "hdr_save" => {
                let mut c = C::load_config();
                c.insert("hdr".into(), json!({"managed": true, "auto": py::int(&v(&self.d, "hdr", json!(1)))}));
                self.d.remove("hdr");
                res(commit(&c, Some("HDR setting applied")))
            }
            "pmode" => {
                let mut c = C::load_config();
                let mut pn: Vec<String> = obj(c.get("profiles")).keys().cloned().collect();
                pn.sort();
                let mut opts = vec!["".to_string()];
                opts.extend(pn);
                c.insert("profile_override".into(), json!(opts[py::int(value) as usize]));
                res(commit(&c, Some("Profile updated")))
            }
            "pname" => {
                let n = py::s(value).trim().to_string();
                if n.is_empty() { return Some(toast_quiet("Enter a profile name")); }
                let names = ipc::current_monitor_names();
                let mut c = C::load_config();
                let mut p = obj(c.get("profiles"));
                p.insert(n.clone(), json!({"monitors": names}));
                c.insert("profiles".into(), Value::Object(p));
                res(commit(&c, Some(&format!("Created “{}” for {}", n, names.join(", ")))))
            }
            "pdel" => {
                let n = arg(rid).to_string();
                let mut c = C::load_config();
                let mut p = obj(c.get("profiles"));
                p.remove(&n);
                c.insert("profiles".into(), Value::Object(p));
                if let Some(Value::Array(rs)) = c.get_mut("rules") { for r in rs { if gs(r, "profile") == n { r["profile"] = json!(""); } } }
                if gs(&Value::Object(c.clone()), "profile_override") == n { c.insert("profile_override".into(), json!("")); }
                res(commit(&c, Some(&format!("Deleted “{}”. Its rules now apply to all setups.", n))))
            }
            _ => return None,
        })
    }
}

// ================================================================ Look
pub struct Look { d: Map<String, Value> }
impl Look { pub fn new() -> Self { Look { d: Map::new() } } }

pub fn hex_from_rgba(s: &str) -> String {
    match Regex::new(r"^rgba?\(([0-9a-fA-F]{6})([0-9a-fA-F]{2})?\)").unwrap().captures(s) {
        Some(m) => format!("#{}{}", &m[1], m.get(2).map(|x| x.as_str()).unwrap_or("ff")), None => "#33ccffff".into() }
}
pub fn rgba_from_hex(h: &str) -> String {
    let h = if h.is_empty() { "#33ccff" } else { h }.trim_start_matches('#');
    let a: String = h.chars().skip(6).take(2).collect();
    format!("rgba({}{})", h.chars().take(6).collect::<String>(), if a.is_empty() { "ff".into() } else { a })
}

fn appearance(cfg: &C::Cfg) -> (Value, Option<L::Theme>) {
    let mut a = cfg.get("appearance").cloned().unwrap_or(json!({}));
    let theme = L::installed_theme();
    if let Some(t) = &theme { if !gb(&a, "enabled") { for (k, v) in t.border.as_object().unwrap() { a[k] = v.clone(); } } }
    (a, theme)
}
fn blur_of(cfg: &C::Cfg) -> Value {
    let mut b = json!({"managed": false, "enabled": true, "size": 6, "passes": 3, "vibrancy": 0.0, "brightness": 0.75});
    for (k, v) in obj(cfg.get("blur")) { b[k] = v; }
    b
}
fn act_list(a: &Value) -> Vec<String> { a.get("active").and_then(|v| v.as_array()).map(|x| x.iter().map(py::s).collect()).unwrap_or_default() }

impl Look {
    fn theme_sections(&self, i: usize, t: &L::Theme) -> Vec<Value> {
        let inst = L::theme_installed(t);
        let blocked = L::theme_blocked(t);
        let prev = t.dir.join(t.preview);
        let mut rows = vec![];
        if prev.exists() { rows.push(image("prev", &prev.to_string_lossy(), 200)); }
        rows.push(info("status", "Status", if inst { "Installed" } else if !blocked.is_empty() { "Not available" } else { "Not installed" }, vec![]));
        if !blocked.is_empty() && !inst { rows.push(note("blocked", "Can't install here", blocked, true, None)); }
        let dv = |k: String, d: bool| py::truthy(&v(&self.d, &k, json!(d)));
        rows.push(switch(&format!("t_pkgs:{}", i), "Install and update its packages", dv(format!("t_pkgs:{}", i), true), "Noctalia, Kvantum, kitty, fonts, Luciole and the cursor theme", true));
        rows.push(switch(&format!("t_login:{}", i), "Theme the login screen", dv(format!("t_login:{}", i), true), "", true));
        rows.push(switch(&format!("t_apps:{}", i), "Offer to remove unused apps", dv(format!("t_apps:{}", i), false), "Asks first, in the install window", true));
        if inst { rows.push(switch(&format!("t_keep:{}", i), "When removing, keep kitty, GTK and Noctalia files", dv(format!("t_keep:{}", i), false), "", true)); }
        let mut bar = vec![];
        if inst { bar.push(bi(&format!("t_remove:{}", i), "Remove", Some("danger"))); bar.push(bi(&format!("t_config:{}", i), "Update for my monitors", None)); }
        bar.push(bie(&format!("t_install:{}", i), if inst { "Reinstall" } else { "Install" }, Some("primary"), blocked.is_empty()));
        rows.push(buttons("tb", bar));
        vec![sec(t.name, rows, t.summary, vec![])]
    }

    fn theme_go(&self, cx: &mut Cx, rid: &str, action: &str, opts: &[&str]) -> Value {
        let ts = L::themes();
        let t = &ts[argi(rid)];
        if (action == "install" || action == "config") && !L::theme_blocked(t).is_empty() { return toast_quiet("This theme is blocked on Omarchy."); }
        let term = L::theme_job(t, action, opts);
        cx.job();
        toast_quiet(term_msg(term, &format!("{}: follow the steps", t.name)))
    }
}

pub fn glass_section() -> Value {
    let c = Value::Object(C::load_config());
    let g = c.get("glass").map(py::s).unwrap_or("theme".into());
    let gm = ["theme", "on", "off"];
    sec("Hyprsidius window", vec![
        choice("glass", "Glass background", &strs(&["Follow the theme", "On", "Off"]), gm.iter().position(|x| *x == g).unwrap_or(0) as i64,
               "See-through window so Hyprland's blur shows behind it. Follow the theme turns it on when Noir Glass or Black ICE is installed.", true, None, None),
        spin("glass_amt", "Glass opacity", c.get("glass_opacity").map(py::float).unwrap_or(0.55), 0.15, 0.95, 0.05, 2, "Lower shows more of the blur behind the window", true, None),
    ], "How this app's own window looks.", vec![])
}

pub fn on_glass(cx: &mut Cx, rid: &str, value: &Value) -> Value {
    let mut c = C::load_config();
    if rid == "glass" { c.insert("glass".into(), json!(["theme", "on", "off"][py::int(value) as usize])); }
    else { c.insert("glass_opacity".into(), json!(py::round_n(py::float(value), 2))); }
    let _ = C::save_config(&c);
    cx.restyle();
    quiet()
}

impl Page for Look {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let cfg = C::load_config();
        let mut out = vec![];
        for (i, t) in L::themes().iter().enumerate() { out.extend(self.theme_sections(i, t)); }
        let (a, theme) = appearance(&cfg);
        let dv = |k: &str, s: Value| v(&self.d, k, s);
        let en = py::truthy(&dv("en", a["enabled"].clone()));
        let wall = py::int(&dv("pal", json!(if gs(&a, "palette") == "wallpaper" { 1 } else { 0 }))) == 1;
        let grad = py::truthy(&dv("grad", a["gradient"].clone()));
        let img = py::s(&dv("pal_img", json!(Some(gs(&a, "palette_image")).filter(|s| s != "None").unwrap_or_default())));
        let mut rows = vec![switch("en", "Manage borders and gaps", en, "", true),
            spin("size", "Border size", py::float(&dv("size", a["border_size"].clone())), 0.0, 20.0, 1.0, 0, "", en, Some("px")),
            choice("pal", "Border colours from", &strs(&["The colours I pick", "My wallpaper"]), if wall { 1 } else { 0 }, "Wallpaper follows it when it changes", en, None, None)];
        if wall {
            let mut probe = C::Cfg::new();
            probe.insert("appearance".into(), json!({"palette_image": img}));
            probe.insert("primary_monitor".into(), cfg.get("primary_monitor").cloned().unwrap_or(Value::Null));
            let wp = palette::current_wallpaper(&probe);
            let pal = wp.as_ref().and_then(|w| palette::from_image(w));
            let sub = if pal.is_some() || wp.is_none() {
                format!("{}{}", wp.as_ref().map(|w| std::path::Path::new(w).file_name().unwrap().to_string_lossy().into_owned()).unwrap_or("No wallpaper found".into()),
                        if img.is_empty() { "" } else { "  ·  your pick" })
            } else { "Couldn't read that image".into() };
            let mut acts_ = vec![];
            if !img.is_empty() { acts_.push(acti("pal_reset", "edit-undo-symbolic", "Go back to my current wallpaper")); }
            acts_.push(acti("pal_pick", "document-open-symbolic", "Take colours from another image"));
            rows.push(row("swatch", "swatches", "Colours", &sub, vec![("value", json!(pal.map(|p| p.iter().map(|c| hex_from_rgba(c)).collect::<Vec<_>>()).unwrap_or_default())),
                ("enabled", json!(en)), ("actions", json!(acts_))]));
        } else {
            let a0 = act_list(&a);
            let first = a0.first().cloned().unwrap_or_default();
            rows.push(colour("c1", "Active border colour", &py::s(&dv("c1", json!(hex_from_rgba(&first)))), "", en, true));
            rows.push(switch("grad", "Gradient", grad, "Blend into a second colour", en));
            rows.push(colour("c2", "Second colour", &py::s(&dv("c2", json!(hex_from_rgba(a0.get(1).unwrap_or(&first))))), "", en && grad, true));
            rows.push(spin("angle", "Gradient angle", py::float(&dv("angle", a["angle"].clone())), 0.0, 360.0, 15.0, 0, "", en && grad, Some("°")));
            rows.push(colour("inact", "Inactive border colour", &py::s(&dv("inact", json!(hex_from_rgba(&gs(&a, "inactive"))))), "", en, true));
        }
        rows.push(spin("round", "Corner rounding", py::float(&dv("round", a["rounding"].clone())), 0.0, 40.0, 1.0, 0, "", en, Some("px")));
        rows.push(spin("gin", "Gaps between windows", py::float(&dv("gin", a["gaps_in"].clone())), 0.0, 60.0, 1.0, 0, "", en, Some("px")));
        rows.push(spin("gout", "Gaps at screen edges", py::float(&dv("gout", a["gaps_out"].clone())), 0.0, 100.0, 1.0, 0, "", en, Some("px")));
        let d = format!("{}Applies on Save and overrides the same settings in your Hyprland config.",
                        theme.as_ref().map(|t| format!("{} is installed. Turn this on to use your own borders instead of the theme's; turn it off to go back to the theme's. ", t.name)).unwrap_or_default());
        out.push(sec("Borders and gaps", rows, &d, vec![actp("app_save", "Save")]));
        let b = blur_of(&cfg);
        let bm = py::truthy(&dv("b_managed", b["managed"].clone()));
        out.push(sec("Blur", vec![
            switch("b_managed", "Manage blur", bm, "", true),
            switch("b_en", "Blur", py::truthy(&dv("b_en", b["enabled"].clone())), "", bm),
            spin("b_size", "Blur size", py::float(&dv("b_size", b["size"].clone())), 1.0, 20.0, 1.0, 0, "How far each pass spreads", bm, None),
            spin("b_passes", "Passes", py::float(&dv("b_passes", b["passes"].clone())), 1.0, 6.0, 1.0, 0, "More passes is smoother but uses more GPU", bm, None),
            spin("b_bright", "Brightness", py::float(&dv("b_bright", b["brightness"].clone())), 0.2, 2.0, 0.05, 2, "", bm, None),
            spin("b_vib", "Colour boost", py::float(&dv("b_vib", b["vibrancy"].clone())), 0.0, 1.0, 0.05, 2, "Vibrancy: makes colours behind the glass richer", bm, None),
        ], "Frosted glass behind see-through windows, bars and menus. Applies on Save and overrides the theme's blur.", vec![actp("blur_save", "Save")]));
        out.push(glass_section());
        if crate::osdetect::current(&cfg) == crate::osdetect::OMARCHY && crate::sys::which("omarchy-theme-set").is_some() {
            out.insert(0, sec("Wallpaper theme", vec![switch("wall_theme", "Theme from my wallpaper", crate::omtheme::enabled(&cfg),
                "The whole Omarchy theme in the apps' colours, turned to your wallpaper's hue", true)],
                "Turn off to go back to the theme you had.", vec![]));
            out.insert(0, sec("Dossier theme", vec![switch("dossier_theme", "Match MiniNord and MiniAgent", crate::omtheme::dossier_on(),
                "Paper on black: bar, menus, notifications, lock screen, terminals, window borders and wallpaper", true)],
                "Turns off the wallpaper theme. Borders you set below still override it.", vec![]));
        }
        out
    }

    fn act(&mut self, cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        let i = arg(rid).to_string();
        let dv = |d: &Map<String, Value>, k: &str, s: Value| v(d, k, s);
        Some(match h(rid).as_str() {
            "dossier_theme" => {
                let r = if py::truthy(value) { crate::omtheme::dossier_apply().map(|_| "Dossier theme on") }
                        else { crate::omtheme::dossier_revert().map(|_| "Back to your theme") };
                crate::rules::sync_rules(&C::load_config(), false);
                toast(match r { Ok(m) => m.to_string(), Err(e) => e })
            }
            "wall_theme" => {
                let on = py::truthy(value);
                let mut c = C::load_config();
                c.insert("wall_theme".into(), json!(on));
                let _ = C::save_config(&c);
                let msg = if on { match crate::omtheme::sync(true) { Ok(_) => "Wallpaper theme on".to_string(), Err(e) => e } }
                          else { crate::omtheme::revert(); "Back to your theme".to_string() };
                crate::rules::sync_rules(&C::load_config(), false);
                toast(msg)
            }
            "t_install" => {
                let mut opts = vec![];
                if !py::truthy(&dv(&self.d, &format!("t_pkgs:{}", i), json!(true))) { opts.push("--no-pkgs"); }
                if !py::truthy(&dv(&self.d, &format!("t_login:{}", i), json!(true))) { opts.push("--no-login"); }
                if !py::truthy(&dv(&self.d, &format!("t_apps:{}", i), json!(false))) { opts.push("--keep-apps"); }
                self.theme_go(cx, rid, "install", &opts)
            }
            "t_config" => self.theme_go(cx, rid, "config", &[]),
            "t_remove" => {
                let keep = py::truthy(&dv(&self.d, &format!("t_keep:{}", i), json!(false)));
                self.theme_go(cx, rid, "uninstall", if keep { &["--keep-theme"] } else { &[] })
            }
            "pal_pick" => pick("pal_img", "Choose a wallpaper to take colours from", &["Images (*.png *.jpg *.jpeg *.webp *.gif *.bmp)"], false, "",
                               Some(&crate::paths::home().join("Pictures").to_string_lossy())),
            "pal_reset" => { self.d.insert("pal_img".into(), json!("")); ok() }
            "app_save" => {
                let mut cfg = C::load_config();
                let (a, _) = appearance(&cfg);
                let a0 = act_list(&a);
                let first = a0.first().cloned().unwrap_or_default();
                let d = &self.d;
                cfg.insert("appearance".into(), json!({
                    "enabled": py::truthy(&dv(d, "en", a["enabled"].clone())), "border_size": py::int(&dv(d, "size", a["border_size"].clone())),
                    "active": [rgba_from_hex(&py::s(&dv(d, "c1", json!(hex_from_rgba(&first))))), rgba_from_hex(&py::s(&dv(d, "c2", json!(hex_from_rgba(a0.get(1).unwrap_or(&first))))))],
                    "gradient": py::truthy(&dv(d, "grad", a["gradient"].clone())), "angle": py::int(&dv(d, "angle", a["angle"].clone())),
                    "inactive": rgba_from_hex(&py::s(&dv(d, "inact", json!(hex_from_rgba(&gs(&a, "inactive")))))),
                    "rounding": py::int(&dv(d, "round", a["rounding"].clone())), "gaps_in": py::int(&dv(d, "gin", a["gaps_in"].clone())),
                    "gaps_out": py::int(&dv(d, "gout", a["gaps_out"].clone())),
                    "palette": if py::int(&dv(d, "pal", json!(if gs(&a, "palette") == "wallpaper" { 1 } else { 0 }))) == 1 { "wallpaper" } else { "off" },
                    "palette_image": dv(d, "pal_img", json!(Some(gs(&a, "palette_image")).filter(|s| s != "None").unwrap_or_default()))}));
                for k in ["en", "size", "pal", "pal_img", "c1", "c2", "grad", "angle", "inact", "round", "gin", "gout"] { self.d.remove(k); }
                res(commit(&cfg, Some("Borders and gaps applied")))
            }
            "blur_save" => {
                let mut c = C::load_config();
                let b = blur_of(&c);
                let d = &self.d;
                c.insert("blur".into(), json!({"managed": py::truthy(&dv(d, "b_managed", b["managed"].clone())), "enabled": py::truthy(&dv(d, "b_en", b["enabled"].clone())),
                    "size": py::int(&dv(d, "b_size", b["size"].clone())), "passes": py::int(&dv(d, "b_passes", b["passes"].clone())),
                    "brightness": py::round_n(py::float(&dv(d, "b_bright", b["brightness"].clone())), 2), "vibrancy": py::round_n(py::float(&dv(d, "b_vib", b["vibrancy"].clone())), 2)}));
                self.d.retain(|k, _| !k.starts_with("b_"));
                res(commit(&c, Some("Blur applied")))
            }
            "glass" | "glass_amt" => on_glass(cx, rid, value),
            _ => return None,
        })
    }
}
