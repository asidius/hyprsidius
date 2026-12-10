//! Building blocks for pages: rows, sections, results, and the Page trait (port of qt/base.py).
//! A page returns sections of JSON rows; the window draws each row by its "type". When a control changes, the
//! window calls act(row_id, value); the page updates its drafts or runs the action and returns a result:
//!   toast · reload (default on) · confirm {title, body, ok, id, value, danger, countdown, cancel_id, cancel, choices}
//!   · pick {id, title, filters, save, name, folder} · copy · open_url · goto · relaunch

use serde_json::{json, Map, Value};
use std::any::Any;
use std::sync::mpsc::Sender;

pub fn home() -> String { crate::paths::home().to_string_lossy().into_owned() }
pub fn tilde(p: &str) -> String { p.replace(&home(), "~") }

pub type Kw = Vec<(&'static str, Value)>;

/// A row: {id, type, title, subtitle, ...kw without nulls}
pub fn row(rid: &str, rtype: &str, title: &str, subtitle: &str, kw: Kw) -> Value {
    let mut m = Map::new();
    m.insert("id".into(), json!(rid));
    m.insert("type".into(), json!(rtype));
    m.insert("title".into(), json!(title));
    m.insert("subtitle".into(), json!(subtitle));
    for (k, v) in kw { if !v.is_null() { m.insert(k.into(), v); } }
    Value::Object(m)
}

/// Add or replace keys of a row (Python's dict(row, **kw)).
pub fn with(mut r: Value, kw: Kw) -> Value {
    if let Value::Object(m) = &mut r { for (k, v) in kw { if !v.is_null() { m.insert(k.into(), v); } } }
    r
}

pub fn opt_s(s: Option<&str>) -> Value { s.map(|x| json!(x)).unwrap_or(Value::Null) }
pub fn acts(a: Vec<Value>) -> Value { if a.is_empty() { Value::Null } else { Value::Array(a) } }

pub fn info(rid: &str, title: &str, subtitle: &str, kw: Kw) -> Value { row(rid, "info", title, subtitle, kw) }

pub fn note(rid: &str, title: &str, subtitle: &str, warn: bool, actions: Option<Vec<Value>>) -> Value {
    row(rid, "info", title, subtitle, vec![
        ("icon", json!(if warn { "dialog-warning-symbolic" } else { "dialog-information-symbolic" })),
        ("tone", json!(if warn { "warn" } else { "note" })),
        ("actions", actions.map(Value::Array).unwrap_or(Value::Null))])
}

pub fn switch(rid: &str, title: &str, value: bool, subtitle: &str, enabled: bool) -> Value {
    row(rid, "switch", title, subtitle, vec![("value", json!(value)), ("enabled", json!(enabled))])
}

#[allow(clippy::too_many_arguments)]
pub fn spin(rid: &str, title: &str, value: f64, lo: f64, hi: f64, step: f64, digits: i64, subtitle: &str, enabled: bool, unit: Option<&str>) -> Value {
    row(rid, "spin", title, subtitle, vec![("value", json!(value)), ("min", json!(lo)), ("max", json!(hi)), ("step", json!(step)),
        ("digits", json!(digits)), ("enabled", json!(enabled)), ("unit", opt_s(unit))])
}

pub fn choice(rid: &str, title: &str, options: &[String], index: i64, subtitle: &str, enabled: bool, icon: Option<&str>, actions: Option<Vec<Value>>) -> Value {
    let opts: Vec<String> = if options.is_empty() { vec!["None".into()] } else { options.to_vec() };
    let idx = index.min(opts.len() as i64 - 1).max(0);
    row(rid, "choice", title, subtitle, vec![("options", json!(opts)), ("index", json!(idx)), ("enabled", json!(enabled)),
        ("icon", opt_s(icon)), ("actions", actions.map(Value::Array).unwrap_or(Value::Null))])
}

pub fn strs<S: AsRef<str>>(v: &[S]) -> Vec<String> { v.iter().map(|s| s.as_ref().to_string()).collect() }

/// Text field. apply: label of a button that sends the text (also on Enter); without it the text is sent as you
/// type. keys: adds a Record button that fills in a key combination.
pub fn entry(rid: &str, title: &str, value: &str, placeholder: &str, subtitle: &str, enabled: bool, apply: Option<&str>, keys: bool) -> Value {
    row(rid, "entry", title, subtitle, vec![("value", json!(value)), ("placeholder", json!(placeholder)), ("enabled", json!(enabled)),
        ("apply", opt_s(apply)), ("keys", json!(keys))])
}

pub fn button(rid: &str, title: &str, label: &str, subtitle: &str, style: Option<&str>, enabled: bool, icon: Option<&str>) -> Value {
    row(rid, "button", title, subtitle, vec![("label", json!(label)), ("style", opt_s(style)), ("enabled", json!(enabled)), ("icon", opt_s(icon))])
}

/// One button of a bar: (id, label, style, enabled)
pub fn bi(id: &str, label: &str, style: Option<&str>) -> Value { json!({"id": id, "label": label, "style": style, "enabled": true}) }
pub fn bie(id: &str, label: &str, style: Option<&str>, enabled: bool) -> Value { json!({"id": id, "label": label, "style": style, "enabled": enabled}) }
pub fn buttons(rid: &str, items: Vec<Value>) -> Value { row(rid, "buttons", "", "", vec![("items", Value::Array(items))]) }

/// A small button at the end of a row.
pub fn act(aid: &str, label: Option<&str>, icon: Option<&str>, style: Option<&str>, tip: Option<&str>, enabled: bool) -> Value {
    json!({"id": aid, "label": label, "icon": icon, "style": style, "tip": tip, "enabled": enabled})
}
pub fn actl(aid: &str, label: &str) -> Value { act(aid, Some(label), None, None, None, true) }
pub fn actp(aid: &str, label: &str) -> Value { act(aid, Some(label), None, Some("primary"), None, true) }
pub fn acti(aid: &str, icon: &str, tip: &str) -> Value { act(aid, None, Some(icon), None, Some(tip), true) }

pub fn check(rid: &str, title: &str, value: bool, subtitle: &str, enabled: bool, icon: Option<&str>, actions: Option<Vec<Value>>) -> Value {
    row(rid, "check", title, subtitle, vec![("value", json!(value)), ("enabled", json!(enabled)), ("icon", opt_s(icon)),
        ("actions", actions.map(Value::Array).unwrap_or(Value::Null))])
}

/// One choice of several (radio), with an optional rich preview under it.
pub fn option(rid: &str, title: &str, selected: bool, preview: Value, note_text: Option<&str>) -> Value {
    row(rid, "option", title, "", vec![("value", json!(selected)), ("preview", preview), ("note", opt_s(note_text))])
}

/// value: #rrggbb or #rrggbbaa
pub fn colour(rid: &str, title: &str, value: &str, subtitle: &str, enabled: bool, alpha: bool) -> Value {
    row(rid, "colour", title, subtitle, vec![("value", json!(value)), ("enabled", json!(enabled)), ("alpha", json!(alpha))])
}

pub fn mono(rid: &str, text: Value, rich: bool, height: Option<i64>) -> Value {
    row(rid, "mono", "", "", vec![("value", text), ("rich", json!(rich)), ("height", height.map(|h| json!(h)).unwrap_or(Value::Null))])
}

/// A small copy of a picture, made once and kept in ~/.cache/hyprsidius/thumbs.
pub fn thumb(path: &str, height: u32) -> String {
    let p = std::path::Path::new(path);
    let Ok(st) = std::fs::metadata(p) else { return path.to_string() };
    let ns = st.modified().ok().and_then(|m| m.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_nanos()).unwrap_or(0);
    let cache = std::env::var("XDG_CACHE_HOME").map(std::path::PathBuf::from).unwrap_or_else(|_| crate::paths::home().join(".cache"));
    let key = format!("{:x}", md5::compute(format!("{}:{}:{}", path, ns, height)));
    let out = cache.join("hyprsidius/thumbs").join(format!("{}.png", &key[..16]));
    if out.exists() { return out.to_string_lossy().into_owned(); }
    let Ok(img) = image::open(p) else { return path.to_string() };
    if img.height() <= height { return path.to_string(); }
    let w = (img.width() as u64 * height as u64 / img.height() as u64).max(1) as u32;
    let small = img.resize(w, height, image::imageops::FilterType::Triangle);
    let _ = std::fs::create_dir_all(out.parent().unwrap());
    if small.save(&out).is_err() { return path.to_string(); }
    out.to_string_lossy().into_owned()
}

pub fn image(rid: &str, path: &str, height: i64) -> Value {
    row(rid, "image", "", "", vec![("value", json!(thumb(path, (height * 2) as u32))), ("height", json!(height))])
}

pub fn expander(rid: &str, title: &str, subtitle: &str, open: bool, icon: Option<&str>, actions: Option<Vec<Value>>) -> Value {
    row(rid, "expander", title, subtitle, vec![("value", json!(open)), ("icon", opt_s(icon)), ("actions", actions.map(Value::Array).unwrap_or(Value::Null))])
}

pub fn sec(title: &str, rows: Vec<Value>, desc: &str, actions: Vec<Value>) -> Value {
    json!({"title": title, "desc": desc, "rows": rows.into_iter().filter(|r| !r.is_null()).collect::<Vec<_>>(), "actions": actions})
}
pub fn sec0(title: &str, rows: Vec<Value>) -> Value { sec(title, rows, "", vec![]) }

// ---------------------------------------------------------------- results
pub fn res(toast: Option<String>) -> Value {
    let mut m = Map::new();
    m.insert("reload".into(), json!(true));
    if let Some(t) = toast.filter(|t| !t.is_empty()) { m.insert("toast".into(), json!(t)); }
    Value::Object(m)
}
pub fn ok() -> Value { res(None) }
pub fn toast(t: impl Into<String>) -> Value { res(Some(t.into())) }
pub fn quiet() -> Value { json!({"reload": false}) }
pub fn toast_quiet(t: impl Into<String>) -> Value { json!({"reload": false, "toast": t.into()}) }
pub fn res_kw(toast: Option<String>, reload: bool, kw: Kw) -> Value {
    let mut r = res(toast);
    r["reload"] = json!(reload);
    if let Value::Object(m) = &mut r { for (k, v) in kw { m.insert(k.into(), v); } }
    r
}

#[derive(Default)]
pub struct Confirm<'a> { pub ok: &'a str, pub danger: bool, pub value: Value, pub countdown: i64, pub cancel_id: Option<&'a str>, pub cancel: &'a str, pub choices: Vec<(String, String)> }

/// A question. ok sends cid; Cancel sends cancel_id (if given). countdown: seconds before Cancel happens by itself.
/// choices: [(value, label)] buttons instead of OK, each sending cid with its value.
pub fn confirm(cid: &str, title: &str, body: &str, c: Confirm) -> Value {
    json!({"reload": false, "confirm": {"id": cid, "title": title, "body": body, "ok": if c.ok.is_empty() { "OK" } else { c.ok },
        "danger": c.danger, "value": if c.value.is_null() { json!("") } else { c.value }, "countdown": c.countdown, "cancel_id": c.cancel_id,
        "cancel": if c.cancel.is_empty() { "Cancel" } else { c.cancel },
        "choices": c.choices.iter().map(|(v, l)| json!({"value": v, "label": l})).collect::<Vec<_>>()}})
}
pub fn ask(cid: &str, title: &str, body: &str, ok: &str, danger: bool) -> Value {
    confirm(cid, title, body, Confirm { ok, danger, ..Default::default() })
}

pub fn pick(pid: &str, title: &str, filters: &[&str], save: bool, name: &str, folder: Option<&str>) -> Value {
    json!({"reload": false, "pick": {"id": pid, "title": title, "filters": filters, "save": save, "name": name,
        "folder": folder.map(String::from).unwrap_or_else(home)}})
}

pub fn term_msg(term: Option<String>, doing: &str) -> String {
    match term { Some(t) => format!("{} in {}", doing, t), None => "No terminal found. Install kitty or foot.".into() }
}

/// Save settings, regenerate Hyprsidius's Hyprland rules and reload. Returns the toast text.
pub fn commit(cfg: &crate::config::Cfg, msg: Option<&str>) -> Option<String> {
    let _ = crate::config::save_config(cfg);
    let c = crate::config::load_config();
    let mut added = false;
    if crate::paths::lua_conf().exists() {
        added = crate::rules::sync_rules(&c, !c.get("integration_off").map(crate::py::truthy).unwrap_or(false));
    }
    msg.map(|m| format!("{}{}", m, if added { " (Hyprland integration turned on)" } else { "" }))
}

// ---------------------------------------------------------------- the context pages get
pub type Done = Box<dyn FnOnce(&mut dyn Page, &mut Cx) + Send>;

pub struct Cx {
    pub os: String,
    pub toasts: Vec<String>,
    pub dirty: Vec<String>,   // "" = every page
    pub jobs: bool,
    pub restyled: bool,
    pub check_updates: bool,
    pub tx: Sender<(String, Done)>,
    pub wake: std::sync::Arc<dyn Fn() + Send + Sync>,
}

impl Cx {
    pub fn toast(&mut self, m: impl Into<String>) { let m = m.into(); if !m.is_empty() { self.toasts.push(m); } }
    pub fn dirty(&mut self, key: &str) { self.dirty.push(key.into()); }
    pub fn job(&mut self) { self.jobs = true; }
    pub fn restyle(&mut self) { self.restyled = true; }
    /// Run work in a thread, then done(page, cx, result) on the window's thread.
    pub fn bg<R: Send + 'static>(&self, key: &str, work: impl FnOnce() -> R + Send + 'static,
                                  done: impl FnOnce(&mut dyn Page, &mut Cx, R) + Send + 'static) {
        let (tx, wake, key) = (self.tx.clone(), self.wake.clone(), key.to_string());
        std::thread::spawn(move || {
            let r = work();
            let d: Done = Box::new(move |p, cx| done(p, cx, r));
            let _ = tx.send((key, d));
            wake();
        });
    }
    pub fn later(&self, key: &str, ms: u64, f: impl FnOnce(&mut dyn Page, &mut Cx) + Send + 'static) {
        let ms = if std::env::var_os("HS_NO_DELAY").is_some() { 0 } else { ms };
        self.bg(key, move || std::thread::sleep(std::time::Duration::from_millis(ms)), move |p, cx, _| f(p, cx));
    }
}

// ---------------------------------------------------------------- page
pub trait Page: Any {
    fn live(&self) -> u64 { 0 }
    fn sections(&mut self, cx: &mut Cx) -> Vec<Value>;
    fn search_rows(&mut self, cx: &mut Cx) -> Vec<Value> { self.sections(cx) }
    /// Handle a control; return None to fall back to storing the value as a draft.
    fn act(&mut self, cx: &mut Cx, rid: &str, value: &Value) -> Option<Value>;
    fn drafts(&mut self) -> &mut Map<String, Value>;
    fn left(&mut self) { self.drafts().clear(); self.reset(); }
    /// Drop sub-views and page state when the page is left.
    fn reset(&mut self) {}
    fn as_any(&mut self) -> &mut dyn Any;
}

/// Draft value of a control once touched, else what's saved.
pub fn v(d: &Map<String, Value>, rid: &str, saved: Value) -> Value { d.get(rid).cloned().unwrap_or(saved) }

/// The handler name of a row id: the part before ':' with '-' as '_' (as Python's on_<name>).
pub fn h(rid: &str) -> String { rid.split(':').next().unwrap_or("").replace('-', "_") }
/// What follows the first ':' of a row id.
pub fn arg(rid: &str) -> &str { rid.split_once(':').map(|x| x.1).unwrap_or("") }
pub fn argi(rid: &str) -> usize { rid.split(':').nth(1).and_then(|x| x.parse().ok()).unwrap_or(0) }

#[macro_export]
macro_rules! page_common {
    () => {
        fn drafts(&mut self) -> &mut serde_json::Map<String, serde_json::Value> { &mut self.d }
        fn as_any(&mut self) -> &mut dyn std::any::Any { self }
    };
}
