//! Keybinds and Mouse pages.

use super::base::*;
use crate::config::{self as C, gs};
use crate::keybinds as K;
use crate::{ipc, mouse, procinfo, py};
use serde_json::{json, Map, Value};

const KINDS_EXISTING: [(&str, &str); 4] = [("original", "Keep what it does, use new keys"), ("action", "A Hyprland action"),
    ("command", "Run a command instead"), ("off", "Turn this keybind off")];
const KINDS_NEW: [(&str, &str); 2] = [("command", "Run a command"), ("action", "A Hyprland action")];

struct View { e: Map<String, Value>, bind: Option<Map<String, Value>>, movable: bool, kinds: Vec<(&'static str, &'static str)>,
              kind: usize, act: usize, arg: String, keys: String, cmd: String, off: Vec<String> }

pub struct Keybinds { d: Map<String, Value>, q: String, view: Option<View>, binds: Vec<Map<String, Value>>, found: Vec<Map<String, Value>> }
impl Keybinds { pub fn new() -> Self { Keybinds { d: Map::new(), q: String::new(), view: None, binds: vec![], found: vec![] } } }

fn ms(m: &Map<String, Value>, k: &str) -> String { m.get(k).map(py::s).unwrap_or_default() }
fn entries() -> Vec<Value> { C::load_config().get("keybinds").and_then(|v| v.as_array()).cloned().unwrap_or_default() }
fn launcher_execs() -> Vec<(String, String)> { procinfo::launchers().into_iter().map(|l| (l.0, l.1)).collect() }

impl Keybinds {
    fn open(&mut self, e: &Map<String, Value>, bind: Option<Map<String, Value>>) {
        let mut e = e.clone();
        let mut guess = None;
        let bdesc = bind.as_ref().map(|b| ms(b, "desc")).filter(|s| !s.is_empty());
        if !ms(&e, "replaces").is_empty() && K::lua_action(&ms(&e, "dispatcher"), &ms(&e, "arg")).is_none() {
            guess = K::guess_action(&bdesc.clone().unwrap_or_else(|| ms(&e, "label")));
            if let Some((d, a)) = &guess { e.insert("dispatcher".into(), json!(d)); e.insert("arg".into(), json!(a)); }
        }
        let movable = !ms(&e, "replaces").is_empty() && K::lua_action(&ms(&e, "dispatcher"), &ms(&e, "arg")).is_some();
        if !ms(&e, "replaces").is_empty() && !movable && guess.is_none() && ms(&e, "command").is_empty() {
            let d = bdesc.clone().unwrap_or_else(|| ms(&e, "label"));
            let run = regex::Regex::new(r"^Run: (.+)").unwrap().captures(&d).map(|c| c[1].trim().to_string());
            let mut cmd = K::source_command(&ms(&e, "replaces"), bdesc.as_deref());
            if cmd.is_empty() { cmd = run.unwrap_or_default(); }
            if !cmd.is_empty() { e.insert("command".into(), json!(cmd)); e.insert("kind".into(), json!("command")); }
        }
        let base: Vec<(&str, &str)> = if ms(&e, "replaces").is_empty() { KINDS_NEW.to_vec() } else { KINDS_EXISTING.to_vec() };
        let kinds: Vec<(&str, &str)> = base.into_iter().filter(|k| k.0 != "original" || movable).collect();
        let ek = ms(&e, "kind");
        let kind = kinds.iter().position(|k| k.0 == ek).or_else(|| kinds.iter().position(|k| k.0 == "command")).unwrap_or(0);
        let (disp, earg) = (ms(&e, "dispatcher"), ms(&e, "arg"));
        let mut ai = 0;
        for (i, (_l, d, hint)) in K::ACTIONS.iter().enumerate() {
            if *d == disp && (hint.is_none() || *d != "fullscreen" || Some(earg.as_str()) == *hint) { ai = i; break; }
        }
        let arg = if !earg.is_empty() && K::ACTIONS.iter().any(|a| a.1 == disp) { earg } else { String::new() };
        let keys = if ms(&e, "keys").is_empty() { ms(&e, "replaces") } else { ms(&e, "keys") };
        let cmd = ms(&e, "command");
        self.view = Some(View { e, bind, movable, kinds, kind, act: ai, arg, keys, cmd, off: vec![] });
    }

    fn list_sections(&mut self) -> Vec<Value> {
        let ents = entries();
        let binds = K::current_binds();
        self.binds = binds.clone();
        let mut out = vec![];
        let errs = ipc::config_errors();
        if !errs.is_empty() {
            out.push(sec("Hyprland reports config problems", errs.iter().take(8).enumerate().map(|(i, l)| note(&format!("err{}", i), l, "", true, None)).collect(),
                         "These can stop keybinds and other settings from applying.", vec![]));
        }
        let mut rows = vec![];
        for e in &ents {
            let (title, sub) = if gs(e, "kind") == "off" {
                (format!("{}  (off)", gs(e, "replaces")), Some(gs(e, "label")).filter(|s| !s.is_empty()).unwrap_or("Turned off".into()))
            } else if !gs(e, "replaces").is_empty() && !K::same(&gs(e, "replaces"), &gs(e, "keys")) {
                (gs(e, "keys"), format!("{} · moved from {}", Some(gs(e, "label")).filter(|s| !s.is_empty()).unwrap_or_else(|| gs(e, "command")), gs(e, "replaces")))
            } else {
                (gs(e, "keys"), Some(gs(e, "label")).filter(|s| !s.is_empty()).unwrap_or_else(|| gs(e, "command")))
            };
            let id = gs(e, "id");
            rows.push(info(&format!("mine:{}", id), &title, &sub, vec![("icon", json!("starred-symbolic")), ("mono", json!(true)),
                ("actions", json!([acti(&format!("edit:{}", id), "document-edit-symbolic", "Edit"), acti(&format!("undo:{}", id), "edit-undo-symbolic", "Undo this change")]))]));
        }
        out.push(sec("Your changes", if rows.is_empty() { vec![info("none", "No changes yet", "Pick any keybind below to change it, or add a new one.", vec![])] } else { rows },
                     "Yours always win: Hyprsidius loads last and frees each key before binding it.", vec![actp("addbind", "Add keybind")]));
        let mut rows = vec![entry("q", "Search keys or actions", &self.q, "For example screenshot", "", true, None, false)];
        let q: Vec<String> = self.q.to_lowercase().split_whitespace().map(String::from).collect();
        let mut sorted = binds.clone();
        sorted.sort_by_key(|b| (ms(b, "submap"), K::norm(&ms(b, "combo"))));
        for b in &sorted {
            let sm = ms(b, "submap");
            let title = K::pretty(&K::norm(&ms(b, "combo"))) + &if sm.is_empty() { String::new() } else { format!("  ({} submap)", sm) };
            let hay = format!("{} {}", title, ms(b, "desc")).to_lowercase();
            if !q.is_empty() && !q.iter().all(|w| hay.contains(w)) { continue; }
            let mine = ents.iter().any(|e| gs(e, "kind") != "off" && !gs(e, "keys").is_empty() && K::same(&gs(e, "keys"), &ms(b, "combo")));
            rows.push(info(&format!("bind:{}|{}", ms(b, "combo"), sm), &title, &ms(b, "desc"), vec![("nav", json!(true)), ("mono", json!(true)),
                ("icon", if mine { json!("starred-symbolic") } else { Value::Null })]));
        }
        if binds.is_empty() { rows.push(info("nobinds", "Couldn't read Hyprland's keybinds", "", vec![])); }
        out.push(sec("All keybinds", rows, "Everything Hyprland has bound right now, from your config, the theme and CachyOS. Click one to change it.", vec![]));
        out
    }

    fn editor_sections(&mut self) -> Vec<Value> {
        let vw = self.view.as_ref().unwrap();
        let e = &vw.e;
        let kind = vw.kinds[vw.kind].0;
        let spec = K::ACTIONS[vw.act];
        let (title, desc) = if !ms(e, "replaces").is_empty() {
            let t = vw.bind.as_ref().map(|b| ms(b, "desc")).filter(|s| !s.is_empty()).or_else(|| Some(ms(e, "label")).filter(|s| !s.is_empty())).unwrap_or("Hyprland keybind".into());
            (t, format!("Currently {}", K::pretty(&K::norm(&ms(e, "replaces")))))
        } else { ("New keybind".into(), String::new()) };
        let mut rows = vec![entry("k_keys", "Keys", &vw.keys, "For example SUPER + SHIFT + T", "", kind != "off", None, true),
                            choice("k_kind", "What it does", &vw.kinds.iter().map(|k| k.1.to_string()).collect::<Vec<_>>(), vw.kind as i64, "", true, None, None)];
        if !ms(e, "replaces").is_empty() && !vw.movable {
            rows.push(note("cant", "Hyprsidius can't read this action", "Pick A Hyprland action and set it again, run a command, or turn it off.", false, None));
        }
        if kind == "action" {
            rows.push(choice("k_act", "Action", &K::ACTIONS.iter().map(|a| a.0.to_string()).collect::<Vec<_>>(), vw.act as i64, "", true, None, None));
            if let Some(hint) = spec.2 { if spec.1 != "fullscreen" { rows.push(entry("k_arg", hint, &vw.arg, "", "", true, None, false)); } }
        }
        if kind == "command" {
            rows.push(entry("k_cmd", "Command to run", &vw.cmd, "For example kitty", "", true, None, false));
            let mut opts = vec!["Choose…".to_string()];
            opts.extend(launcher_execs().into_iter().map(|l| l.0));
            rows.push(choice("k_app", "Or pick an app to open", &opts, 0, "Fills in the exact command its launcher uses", true, None, None));
        }
        let mut out = vec![sec(&title, rows, &desc, vec![actl("k_cancel", "Cancel"), actp("k_save", "Save")])];
        let combo = vw.keys.trim().to_string();
        if kind != "off" && !combo.is_empty() {
            let found: Vec<Map<String, Value>> = K::conflicts(&combo, &K::current_binds(), &entries(), &ms(e, "replaces"), &ms(e, "id"))
                .into_iter().filter(|f| !vw.off.iter().any(|o| K::same(&ms(f, "combo"), o))).collect();
            if !found.is_empty() {
                let rows = found.iter().enumerate().map(|(i, f)| note(&format!("cf:{}", i), &K::pretty(&K::norm(&ms(f, "combo"))), &ms(f, "desc"), true,
                    Some(vec![actl(&format!("k_turnoff:{}", i), "Turn it off"), actl(&format!("k_other:{}", i), "Change that one")]))).collect();
                out.push(sec("These keys are already used", rows, "Saving makes yours win and the other stops working, unless you move it.", vec![]));
            }
            self.found = found;
        }
        out
    }

    fn save(&mut self, cx: &mut Cx) -> Value {
        let vw = self.view.as_mut().unwrap();
        let mut kind = vw.kinds[vw.kind].0;
        let combo = K::norm(vw.keys.trim());
        if kind != "off" && combo.is_empty() { return toast_quiet("Enter the keys first"); }
        if kind == "command" && vw.cmd.trim().is_empty() { return toast_quiet("Enter a command to run"); }
        let e = &mut vw.e;
        if kind == "action" {
            let (_l, d, hint) = K::ACTIONS[vw.act];
            let a = if d == "fullscreen" { hint.unwrap_or("").to_string() } else if hint.is_some() { vw.arg.trim().to_string() } else { String::new() };
            if let Some(hn) = hint { if a.is_empty() { return toast_quiet(format!("Fill in the {}", if hn.contains("orkspace") { "workspace" } else { "direction" })); } }
            e.insert("dispatcher".into(), json!(d));
            e.insert("arg".into(), json!(a));
            kind = "original";
        }
        e.insert("kind".into(), json!(kind));
        e.insert("keys".into(), json!(if kind != "off" { combo.clone() } else { String::new() }));
        e.insert("command".into(), json!(vw.cmd.trim()));
        if ms(e, "label").is_empty() { let l = if kind == "command" { ms(e, "command") } else { String::new() }; e.insert("label".into(), json!(l)); }
        let mut cfg = C::load_config();
        let id = ms(e, "id");
        let mut ents: Vec<Value> = cfg.get("keybinds").and_then(|v| v.as_array()).cloned().unwrap_or_default().into_iter().filter(|x| gs(x, "id") != id).collect();
        let ev = Value::Object(e.clone());
        let mine_idx = if !(kind == "original" && !ms(e, "replaces").is_empty() && K::same(&ms(e, "replaces"), &combo)) { ents.push(ev.clone()); Some(ents.len() - 1) } else { None };
        let binds = K::current_binds();
        for c in vw.off.clone() {
            let m = ents.iter().enumerate().position(|(i, x)| Some(i) != mine_idx && gs(x, "kind") != "off" && !gs(x, "keys").is_empty() && K::same(&gs(x, "keys"), &c));
            if let Some(i) = m { ents.remove(i); } else {
                let label = binds.iter().find(|b| K::same(&ms(b, "combo"), &c)).map(|b| ms(b, "desc")).unwrap_or_default();
                ents.push(Value::Object(K::new_entry(&[("replaces", &K::norm(&c)), ("kind", "off"), ("label", &label)])));
            }
        }
        cfg.insert("keybinds".into(), Value::Array(ents));
        let msg = commit(&cfg, Some("Keybinds applied"));
        self.view = None;
        cx.later("keybinds", 1500, move |p, cx| verify(p, cx, ev));
        res(msg)
    }
}

/// After Hyprland reloads, check its keybind list matches what was set; say what's wrong if not.
fn verify(_p: &mut dyn Page, cx: &mut Cx, e: Value) {
    let binds: Vec<Map<String, Value>> = K::current_binds().into_iter().filter(|b| ms(b, "submap").is_empty()).collect();
    let errs = ipc::config_errors();
    let tail = errs.first().map(|e| format!(" · Hyprland reports: {}", e)).unwrap_or_default();
    let keys = gs(&e, "keys");
    let mut msg: Option<String>;
    if gs(&e, "kind") == "off" {
        let left: Vec<_> = binds.iter().filter(|b| K::same(&ms(b, "combo"), &gs(&e, "replaces"))).collect();
        msg = left.first().map(|b| format!("{} still runs {}", K::pretty(&gs(&e, "replaces")), ms(b, "desc")));
    } else {
        let mine: Vec<_> = binds.iter().filter(|b| K::same(&ms(b, "combo"), &keys)).collect();
        msg = if mine.is_empty() { Some(format!("Hyprland doesn't list {} yet", keys)) } else { None };
        let cmd = gs(&e, "command");
        if !mine.is_empty() && gs(&e, "kind") == "command" && !cmd.is_empty() {
            let first = cmd.split_whitespace().next().unwrap_or("");
            let want = first.rsplit('/').next().unwrap_or("");
            let others: Vec<String> = mine.iter().filter(|b| !ms(b, "arg").contains(want)).map(|b| ms(b, "desc")).collect();
            if others.len() == mine.len() { msg = Some(format!("{} still runs {}", keys, others[0])); }
            else if !others.is_empty() { msg = Some(format!("{} runs yours but also still {}", keys, others[0])); }
        }
    }
    match msg {
        Some(m) => { cx.toast(m + &tail); cx.dirty("keybinds"); }
        None => cx.toast(format!("Checked: Hyprland now uses {} as you set it", if keys.is_empty() { gs(&e, "replaces") } else { keys })),
    }
}

impl Page for Keybinds {
    fn reset(&mut self) { self.view = None; }
    crate::page_common!();

    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        if self.view.is_some() { self.editor_sections() } else { self.list_sections() }
    }

    fn search_rows(&mut self, cx: &mut Cx) -> Vec<Value> {
        let q = std::mem::take(&mut self.q);
        let r = self.sections(cx);
        self.q = q;
        r
    }

    fn act(&mut self, cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        Some(match h(rid).as_str() {
            "q" => { self.q = py::s(value); ok() }
            "undo" => {
                let i = arg(rid);
                let mut c = C::load_config();
                let ents: Vec<Value> = entries().into_iter().filter(|x| gs(x, "id") != i).collect();
                c.insert("keybinds".into(), Value::Array(ents));
                res(commit(&c, Some("Change removed. The original keybind is back.")))
            }
            "edit" | "mine" => {
                let i = arg(rid);
                if let Some(e) = entries().into_iter().find(|x| gs(x, "id") == i) { self.open(e.as_object().unwrap(), None); }
                ok()
            }
            "addbind" => { self.open(&K::new_entry(&[]), None); ok() }
            "bind" => {
                let (combo, sub) = arg(rid).rsplit_once('|').unwrap_or((arg(rid), ""));
                let Some(b) = self.binds.iter().find(|b| ms(b, "combo") == combo && ms(b, "submap") == sub).cloned() else { return Some(toast("That keybind is gone")) };
                let mine = entries().into_iter().find(|e| gs(e, "kind") != "off" && !gs(e, "keys").is_empty() && K::same(&gs(e, "keys"), &ms(&b, "combo")));
                match mine {
                    Some(m) => self.open(m.as_object().unwrap(), None),
                    None => {
                        let e = K::new_entry(&[("replaces", &ms(&b, "combo")), ("keys", &ms(&b, "combo")), ("kind", "original"),
                            ("dispatcher", &ms(&b, "dispatcher")), ("arg", &ms(&b, "arg")), ("label", &ms(&b, "desc"))]);
                        self.open(&e, Some(b));
                    }
                }
                ok()
            }
            "k_keys" => { self.view.as_mut()?.keys = py::s(value); ok() }
            "k_kind" => { self.view.as_mut()?.kind = py::int(value) as usize; ok() }
            "k_act" => { self.view.as_mut()?.act = py::int(value) as usize; ok() }
            "k_arg" => { self.view.as_mut()?.arg = py::s(value); quiet() }
            "k_cmd" => { self.view.as_mut()?.cmd = py::s(value); quiet() }
            "k_app" => {
                let i = py::int(value);
                if i > 0 { if let Some(l) = launcher_execs().get(i as usize - 1) { self.view.as_mut()?.cmd = l.1.clone(); } }
                ok()
            }
            "k_turnoff" => { let c = ms(self.found.get(argi(rid))?, "combo"); self.view.as_mut()?.off.push(c); ok() }
            "k_other" => {
                let f = self.found.get(argi(rid))?.clone();
                if let Some(Value::Object(e)) = f.get("entry") { self.open(e, None); }
                else if let Some(Value::Object(b)) = f.get("bind") {
                    let e = K::new_entry(&[("replaces", &ms(b, "combo")), ("keys", &ms(b, "combo")), ("kind", "original"),
                        ("dispatcher", &ms(b, "dispatcher")), ("arg", &ms(b, "arg")), ("label", &ms(b, "desc"))]);
                    self.open(&e, Some(b.clone()));
                }
                ok()
            }
            "k_cancel" => { self.view = None; ok() }
            "k_save" => self.save(cx),
            _ => return None,
        })
    }
}

// ---------------------------------------------------------------- Mouse
pub struct Mouse { d: Map<String, Value> }
impl Mouse { pub fn new() -> Self { Mouse { d: Map::new() } } }

fn mouse_vals(m: &Value) -> Map<String, Value> {
    let mut vals = mouse::current();
    if py::truthy(m.get("managed").unwrap_or(&Value::Null)) {
        if let Some(o) = m.as_object() { for (k, v) in o { if k != "managed" { vals.insert(k.clone(), v.clone()); } } }
    }
    vals
}

impl Page for Mouse {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let m = C::load_config().get("mouse").cloned().unwrap_or(json!({}));
        let vals = mouse_vals(&m);
        let mut rows = vec![];
        for o in mouse::OPTIONS {
            let val = v(&self.d, o.key, vals.get(o.key).cloned().unwrap_or(json!(o.default)));
            let sub = o.sub.unwrap_or("");
            rows.push(match o.kind {
                mouse::Kind::Bool => switch(o.key, o.label, py::truthy(&val), sub, true),
                mouse::Kind::Choice => { let i = py::int(&val); choice(o.key, o.label, &strs(o.choices), if (i as usize) < o.choices.len() { i } else { 0 }, sub, true, None, None) }
                mouse::Kind::Int => spin(o.key, o.label, py::float(&val), o.range.0, o.range.1, 1.0, 0, sub, true, None),
                mouse::Kind::Float => spin(o.key, o.label, py::float(&val), o.range.0, o.range.1, 0.05, 2, sub, true, None),
            });
        }
        let managed = py::truthy(m.get("managed").unwrap_or(&Value::Null));
        let mut a = vec![];
        if managed { a.push(act("reset", Some("Use Hyprland's"), None, None, Some("Stop overriding; your Hyprland config decides"), true)); }
        a.push(actp("save", "Save"));
        vec![sec("Mouse and focus", rows, &format!("{}Applies on Save.", if managed { "Your Hyprsidius settings are in use. " } else { "These are Hyprland's current settings. " }), a)]
    }

    fn act(&mut self, _cx: &mut Cx, rid: &str, _value: &Value) -> Option<Value> {
        Some(match rid {
            "save" => {
                let mut c = C::load_config();
                let vals = mouse_vals(&c.get("mouse").cloned().unwrap_or(json!({})));
                let mut out = Map::new();
                out.insert("managed".into(), json!(true));
                for o in mouse::OPTIONS {
                    let val = v(&self.d, o.key, vals.get(o.key).cloned().unwrap_or(json!(o.default)));
                    out.insert(o.key.into(), match o.kind {
                        mouse::Kind::Bool => json!(py::truthy(&val)),
                        mouse::Kind::Choice | mouse::Kind::Int => json!(py::int(&val)),
                        mouse::Kind::Float => json!(py::round_n(py::float(&val), 2)),
                    });
                }
                c.insert("mouse".into(), Value::Object(out));
                self.d.clear();
                res(commit(&c, Some("Mouse and focus applied")))
            }
            "reset" => {
                let mut c = C::load_config();
                c.insert("mouse".into(), json!({"managed": false}));
                self.d.clear();
                res(commit(&c, Some("Back to your Hyprland config's mouse settings")))
            }
            _ => return None,
        })
    }
}
