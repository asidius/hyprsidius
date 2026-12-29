//! The window: turns page rows into Slint rows, wires controls to the pages, and handles dialogs, files, the
//! clipboard, updates, live refresh and the single instance.

use super::engine::Engine;
use super::icons;
use crate::{misc, osdetect as O, paths, py, sys};
use serde_json::{json, Value};
use slint::{Color, ComponentHandle, Image, Model, ModelRc, SharedString, VecModel};
use std::cell::RefCell;
use std::rc::Rc;
use std::time::{Duration, Instant};

slint::include_modules!();

fn ss(s: impl AsRef<str>) -> SharedString { SharedString::from(s.as_ref()) }
fn gs(v: &Value, k: &str) -> String { match v.get(k) { Some(Value::String(s)) => s.clone(), Some(Value::Null) | None => String::new(), Some(x) => py::s(x) } }
fn gb(v: &Value, k: &str) -> bool { v.get(k).map(py::truthy).unwrap_or(false) }
fn gf(v: &Value, k: &str) -> f32 { v.get(k).map(py::float).unwrap_or(0.0) as f32 }
fn model<T: Clone + 'static>(v: Vec<T>) -> ModelRc<T> { ModelRc::new(VecModel::from(v)) }

/// #rrggbb or #rrggbbaa
pub fn colour(h: &str) -> Color {
    let h = h.trim().trim_start_matches('#');
    let p = |i: usize| u8::from_str_radix(h.get(i..i + 2).unwrap_or("00"), 16).unwrap_or(0);
    if h.len() < 6 { return Color::from_argb_u8(255, 0, 0, 0); }
    Color::from_argb_u8(if h.len() >= 8 { p(6) } else { 255 }, p(0), p(2), p(4))
}
fn hexcol(c: Color, alpha: bool) -> String {
    let mut s = format!("#{:02x}{:02x}{:02x}", c.red(), c.green(), c.blue());
    if alpha { s += &format!("{:02x}", c.alpha()); }
    s
}

fn icon(names: &str) -> (Image, bool, bool) {
    match icons::image(names) { Some((i, sym)) => (i, sym, true), None => (Image::default(), false, false) }
}

fn acts(v: Option<&Value>) -> ModelRc<ActData> {
    let list = v.and_then(|x| x.as_array()).cloned().unwrap_or_default();
    model(list.iter().map(|a| {
        let (img, _, has) = icon(&gs(a, "icon"));
        ActData { id: ss(gs(a, "id")), label: ss(gs(a, "label")), icon: img, has_icon: has, style: ss(gs(a, "style")), tip: ss(gs(a, "tip")),
                  enabled: a.get("enabled").map(py::truthy).unwrap_or(true) }
    }).collect())
}

fn plain_lines(text: &str) -> Vec<LineData> {
    text.split('\n').map(|l| LineData { spans: model(vec![SpanData { t: ss(l), fg: Color::default(), bg: Color::from_argb_u8(0, 0, 0, 0), has_fg: false, b: false }]) }).collect()
}

fn span_lines(v: &Value) -> Vec<LineData> {
    match v {
        Value::String(s) => plain_lines(s),
        Value::Array(lines) => lines.iter().map(|l| LineData { spans: model(l.as_array().cloned().unwrap_or_default().iter().map(|s| SpanData {
            t: ss(gs(s, "t")), has_fg: !gs(s, "fg").is_empty(), fg: colour(&gs(s, "fg")),
            bg: if gs(s, "bg").is_empty() { Color::from_argb_u8(0, 0, 0, 0) } else { colour(&gs(s, "bg")) }, b: gb(s, "b") }).collect()) }).collect(),
        _ => vec![],
    }
}

fn blank() -> RowData { RowData { enabled: true, ..Default::default() } }

fn to_row(r: &Value, first: bool, last: bool) -> RowData {
    let ty = gs(r, "type");
    let (img, sym, has) = icon(&gs(r, "icon"));
    let value = r.get("value").cloned().unwrap_or(Value::Null);
    let vtext = match &value { Value::String(s) => s.clone(), Value::Null | Value::Bool(_) | Value::Array(_) | Value::Object(_) => String::new(), x => py::s(x) };
    let mut row = RowData {
        kind: ss("row"), key: ss(gs(r, "id")), id: ss(gs(r, "id")), r#type: ss(&ty), title: ss(gs(r, "title")), subtitle: ss(gs(r, "subtitle")), first, last,
        actions: acts(r.get("actions")), enabled: r.get("enabled").map(py::truthy).unwrap_or(true), icon: img, has_icon: has, symbolic: sym,
        tone: ss(gs(r, "tone")), badge: ss(gs(r, "badge")), mono: gb(r, "mono"), nav: gb(r, "nav"), indent: r.get("indent").map(py::int).unwrap_or(0) as i32,
        busy: gb(r, "busy"), vbool: value.as_bool().unwrap_or(false), vtext: ss(&vtext), vnum: if value.is_number() { py::float(&value) as f32 } else { 0.0 },
        vmin: gf(r, "min"), vmax: gf(r, "max"), step: gf(r, "step"), digits: r.get("digits").map(py::int).unwrap_or(0) as i32, unit: ss(gs(r, "unit")),
        placeholder: ss(gs(r, "placeholder")), apply: ss(gs(r, "apply")), keys: gb(r, "keys"), label: ss(gs(r, "label")), style: ss(gs(r, "style")),
        alpha: r.get("alpha").map(py::truthy).unwrap_or(true), height: gf(r, "height"), note: ss(gs(r, "note")), ratio: gf(r, "ratio"),
        pid: r.get("pid").map(py::int).unwrap_or(0) as i32, mem: ss(gs(r, "mem")), is_self: gb(r, "self"), primary: ss(gs(r, "primary")),
        long_value: ty == "info" && vtext.chars().count() > 22,
        ..blank()
    };
    match ty.as_str() {
        "choice" => {
            let opts: Vec<SharedString> = r.get("options").and_then(|o| o.as_array()).map(|a| a.iter().map(|x| ss(py::s(x))).collect()).unwrap_or_default();
            row.index = r.get("index").map(py::int).unwrap_or(0) as i32;
            row.options = model(opts);
            if let Some(Value::Array(ic)) = r.get("icons") { row.opt_icons = model(ic.iter().map(|p| icons::file(&py::s(p))).collect()); row.has_opt_icons = true; }
        }
        "items" | "buttons" => row.items = acts(r.get("items")),
        "colour" => row.col = colour(&vtext),
        "swatches" => row.swatches = model(value.as_array().cloned().unwrap_or_default().iter().map(|c| colour(&py::s(c))).collect()),
        "mono" => { row.lines = model(span_lines(&value)); if row.height == 0.0 { row.height = 300.0; } }
        "option" => { let pv = r.get("preview").cloned().unwrap_or(Value::Null); if pv.is_array() { row.lines = model(span_lines(&pv)); } else { row.vtext = ss(py::s(&pv)); } }
        "image" => { row.img = icons::file(&vtext); if row.height == 0.0 { row.height = 180.0; } }
        "stat" => { row.unit = ss(gs(r, "unit")); }
        "process" => {
            row.pills = model(r.get("pills").and_then(|p| p.as_array()).map(|a| a.iter().map(|x| ss(py::s(x))).collect()).unwrap_or_default());
        }
        "monitors" => {
            let ms: Vec<Value> = r.get("mons").and_then(|m| m.as_array()).cloned().unwrap_or_default();
            let (mut x0, mut y0, mut x1, mut y1) = (0f32, 0f32, 1f32, 1f32);
            row.mons = model(ms.iter().map(|m| {
                let (x, y, w, h) = (gf(m, "x"), gf(m, "y"), gf(m, "w"), gf(m, "h"));
                x0 = x0.min(x); y0 = y0.min(y); x1 = x1.max(x + w); y1 = y1.max(y + h);
                MonData { name: ss(gs(m, "name")), label: ss(gs(m, "label")), x, y, w, h }
            }).collect());
            row.bx0 = x0; row.by0 = y0; row.bx1 = x1; row.by1 = y1;
        }
        _ => {}
    }
    if ty == "buttons" { row.items = acts(r.get("items")); }
    row
}

/// Sections to the flat list the window draws: heads, gaps and rows.
fn flatten(secs: &[Value]) -> (Vec<RowData>, Vec<String>) {
    let mut out = vec![];
    let mut keys = vec![];
    for (si, s) in secs.iter().enumerate() {
        let rows = s.get("rows").and_then(|r| r.as_array()).cloned().unwrap_or_default();
        let title = gs(s, "title");
        let has_acts = s.get("actions").and_then(|a| a.as_array()).map(|a| !a.is_empty()).unwrap_or(false);
        if !title.is_empty() || !gs(s, "desc").is_empty() || has_acts {
            let (t0, tag) = title.split_once(" · ").map(|(a, b)| (a.to_string(), b.to_string())).unwrap_or((title.clone(), String::new()));
            out.push(RowData { kind: ss("head"), key: ss(format!("h{}:{}", si, title)), title: ss(t0), head_tag: ss(tag), desc: ss(gs(s, "desc")), actions: acts(s.get("actions")), ..blank() });
            keys.push(serde_json::to_string(s.get("actions").unwrap_or(&Value::Null)).unwrap() + &title + &gs(s, "desc"));
        } else if si > 0 {
            out.push(RowData { kind: ss("gap"), key: ss(format!("g{}", si)), ..blank() });
            keys.push(String::new());
        }
        let n = rows.len();
        for (i, r) in rows.iter().enumerate() {
            out.push(to_row(r, i == 0, i == n - 1));
            keys.push(format!("{}{}{}", serde_json::to_string(r).unwrap(), i == 0, i == n - 1));
        }
    }
    (out, keys)
}

struct App {
    win: MainWindow,
    engine: RefCell<Engine>,
    rows: Rc<VecModel<RowData>>,
    keys: RefCell<Vec<String>>,
    current: RefCell<String>,
    last_reload: RefCell<Instant>,
    last_wheel: RefCell<Instant>,
    job_until: RefCell<Option<Instant>>,
    toast_id: RefCell<i32>,
    upd: RefCell<(Option<String>, bool, bool)>,  // (new version, busy, restart)
    dialog_open: RefCell<bool>,
}

thread_local! {
    static APP: RefCell<Option<Rc<App>>> = const { RefCell::new(None) };
    static SOFTWARE: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
}

/// The window's opacity: below 1 when glass is on (always, or by the theme when Noir Glass is installed).
fn glass_level() -> f64 {
    let c = crate::config::load_config();
    let mode = c.get("glass").map(py::s).unwrap_or("theme".into());
    let on = mode == "on" || (mode == "theme" && (crate::looks::installed_theme().is_some() || crate::kde::noirglass_installed()));
    if on { c.get("glass_opacity").map(py::float).unwrap_or(0.55).clamp(0.15, 0.95) } else { 1.0 }
}
fn app() -> Option<Rc<App>> { APP.with(|a| a.borrow().clone()) }

impl App {
    fn reload(&self) {
        let cur = self.current.borrow().clone();
        if cur.is_empty() { return; }
        let secs = self.engine.borrow_mut().sections(&cur);
        let (rows, keys) = flatten(&secs);
        let old = self.keys.borrow().clone();
        let same_shape = old.len() == keys.len() && (0..rows.len()).all(|i| self.rows.row_data(i).map(|r| r.key == rows[i].key).unwrap_or(false));
        if same_shape {
            for (i, r) in rows.into_iter().enumerate() { if old[i] != keys[i] { self.rows.set_row_data(i, r); } }
        } else {
            self.rows.set_vec(rows);
        }
        *self.keys.borrow_mut() = keys;
        *self.last_reload.borrow_mut() = Instant::now();
        self.after();
    }

    /// Show toasts, dialogs and the rest a page asked for.
    fn after(&self) {
        let (toasts, dirty, jobs, restyle, check) = {
            let mut e = self.engine.borrow_mut();
            
            (std::mem::take(&mut e.cx.toasts), std::mem::take(&mut e.cx.dirty), std::mem::take(&mut e.cx.jobs), std::mem::take(&mut e.cx.restyled), std::mem::take(&mut e.cx.check_updates))
        };
        if let Some(t) = toasts.last() { self.toast(t); }
        if jobs { *self.job_until.borrow_mut() = Some(Instant::now() + Duration::from_secs(300)); }
        if restyle { self.restyle(); }
        if check { check_updates(false); }
        let out = std::mem::take(&mut self.engine.borrow_mut().outbox);
        for (page, r) in out {
            if let Some(c) = r.get("copy").and_then(|c| c.as_str()) { copy(c); }
            if let Some(u) = r.get("open_url").and_then(|c| c.as_str()) { sys::spawn_detached(&["xdg-open".into(), u.into()]); }
            if let Some(q) = r.get("confirm") { self.ask(&page, q); }
            if let Some(p) = r.get("pick") { pick_file(page.clone(), p.clone()); }
            if let Some(g) = r.get("goto").and_then(|c| c.as_str()) { let g = g.to_string(); slint::Timer::single_shot(Duration::ZERO, move || if let Some(a) = app() { a.go(&g, ""); }); }
            if r.get("relaunch").map(py::truthy).unwrap_or(false) { misc::relaunch(); let _ = slint::quit_event_loop(); }
        }
        let cur = self.current.borrow().clone();
        if dirty.iter().any(|d| d.is_empty() || *d == cur) {
            slint::Timer::single_shot(Duration::ZERO, || if let Some(a) = app() { a.reload(); });
        }
    }

    fn toast(&self, t: &str) {
        let mut id = self.toast_id.borrow_mut();
        *id += 1;
        self.win.set_toast_text(ss(t));
        self.win.set_toast_id(*id);
    }

    fn restyle(&self) {
        let g = glass_level();
        if g < 1.0 && SOFTWARE.with(|s| s.get()) {
            if self.win.global::<T>().get_glass() >= 1.0 { self.toast("Glass shows the next time Hyprsidius opens"); }
            return;
        }
        self.win.global::<T>().set_glass(g as f32);
    }

    fn ask(&self, page: &str, q: &Value) {
        *self.dialog_open.borrow_mut() = true;
        let choices = q.get("choices").and_then(|c| c.as_array()).cloned().unwrap_or_default();
        self.win.set_ask(AskData {
            page: ss(page), id: ss(gs(q, "id")), title: ss(gs(q, "title")), body: ss(gs(q, "body")), ok: ss(gs(q, "ok")), danger: gb(q, "danger"),
            value: ss(gs(q, "value")), countdown: q.get("countdown").map(py::int).unwrap_or(0) as i32, cancel_id: ss(gs(q, "cancel_id")),
            cancel: ss(Some(gs(q, "cancel")).filter(|s| !s.is_empty()).unwrap_or("Cancel".into())),
            choices: model(choices.iter().map(|c| HitData { title: ss(gs(c, "label")), r#where: ss(""), key: ss(gs(c, "value")), row: ss(if gs(c, "label").contains("(detected)") { "detected" } else { "" }) }).collect()),
        });
        self.win.set_asking(true);
    }

    fn act(&self, page: &str, id: &str, v: Value) {
        if page == "__app__" { return self.app_act(id, &v); }
        self.engine.borrow_mut().act(page, id, &v);
        self.after();
    }

    fn app_act(&self, id: &str, v: &Value) {
        let cur = self.engine.borrow().cx.os.clone();
        let val = py::s(v);
        if id == "setup" && !val.is_empty() && val != cur {
            let det = O::detect().0;
            let mut c = crate::config::load_config();
            c.insert("os_override".into(), json!(if val == det { String::new() } else { val }));
            let _ = crate::config::save_config(&c);
            misc::relaunch();
            let _ = slint::quit_event_loop();
        }
    }

    fn go(&self, key: &str, row: &str) {
        let cur = self.current.borrow().clone();
        if cur != key {
            if !cur.is_empty() { self.engine.borrow_mut().left(&cur); }
            *self.current.borrow_mut() = key.to_string();
            let e = self.engine.borrow();
            if let Some(n) = e.nav.iter().find(|n| n.key == key) {
                self.win.set_current(ss(key));
                self.win.set_cur_title(ss(&n.title));
                self.win.set_cur_group(ss(&n.group));
                self.win.set_cur_desc(ss(&n.desc));
                self.win.set_cur_icon(icon(&n.icon).0);
            }
            drop(e);
            self.rows.set_vec(vec![]);
            self.keys.borrow_mut().clear();
            self.win.invoke_reset_scroll();
        }
        self.win.set_flash_row(ss(""));
        self.reload();
        if !row.is_empty() {
            let r = row.to_string();
            slint::Timer::single_shot(Duration::from_millis(80), move || if let Some(a) = app() { a.win.set_flash_row(ss(&r)); });
            slint::Timer::single_shot(Duration::from_millis(2400), || if let Some(a) = app() { a.win.set_flash_row(ss("")); });
        }
    }

    fn tick(&self) {
        let cur = self.current.borrow().clone();
        if self.win.get_asking() || *self.dialog_open.borrow() { return; }
        let since = self.last_reload.borrow().elapsed();
        let wheel = self.last_wheel.borrow().elapsed();
        let live = self.engine.borrow_mut().live(&cur);
        let job = self.job_until.borrow().map(|t| Instant::now() < t).unwrap_or(false);
        let every = if live > 0 { Duration::from_secs(live) } else if job { Duration::from_secs(3) } else { return };
        if since >= every && wheel > Duration::from_millis(1500) { self.reload(); }
    }
}

fn copy(text: &str) {
    use std::io::Write;
    let tries: Vec<Vec<&str>> = vec![vec!["wl-copy"], vec!["xclip", "-selection", "clipboard"], vec!["xsel", "-ib"]];
    for t in tries {
        if sys::which(t[0]).is_none() { continue; }
        if let Ok(mut ch) = std::process::Command::new(t[0]).args(&t[1..]).stdin(std::process::Stdio::piped()).stdout(std::process::Stdio::null()).stderr(std::process::Stdio::null()).spawn() {
            if let Some(mut i) = ch.stdin.take() { let _ = i.write_all(text.as_bytes()); }
            std::thread::spawn(move || { let _ = ch.wait(); });
            return;
        }
    }
    sys::run_ok(&["busctl", "--user", "call", "org.kde.klipper", "/klipper", "org.kde.klipper.klipper", "setClipboardContents", "s", text]);
}

/// A file dialog: KDE's own on KDE, zenity elsewhere, else the desktop portal.
fn pick_file(page: String, p: Value) {
    if let Some(a) = app() { *a.dialog_open.borrow_mut() = true; }
    std::thread::spawn(move || {
        let save = gb(&p, "save");
        let title = gs(&p, "title");
        let folder = Some(gs(&p, "folder")).filter(|s| !s.is_empty()).unwrap_or_else(|| paths::home().to_string_lossy().into_owned());
        let name = gs(&p, "name");
        let start = if save && !name.is_empty() { format!("{}/{}", folder, name) } else { format!("{}/", folder) };
        let filters: Vec<String> = p.get("filters").and_then(|f| f.as_array()).map(|a| a.iter().map(py::s).collect()).unwrap_or_default();
        let kde = std::env::var("XDG_CURRENT_DESKTOP").unwrap_or_default().to_uppercase().contains("KDE");
        let out: Option<String> = if kde && sys::which("kdialog").is_some() {
            let f = filters.iter().map(|x| x.as_str()).collect::<Vec<_>>().join("\n");
            let mut a = vec!["kdialog".to_string(), "--title".into(), title.clone(), if save { "--getsavefilename".into() } else { "--getopenfilename".into() }, start.clone()];
            if !f.is_empty() { a.push(f); }
            std::process::Command::new(&a[0]).args(&a[1..]).output().ok().filter(|o| o.status.success()).map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
        } else if sys::which("zenity").is_some() {
            let mut a = vec!["--file-selection".to_string(), format!("--title={}", title), format!("--filename={}", start)];
            if save { a.push("--save".into()); a.push("--confirm-overwrite".into()); }
            for f in &filters {
                let (label, pat) = f.split_once('(').map(|(l, p)| (l.trim().to_string(), p.trim_end_matches(')').to_string())).unwrap_or((f.clone(), "*".into()));
                a.push(format!("--file-filter={} | {}", label, pat));
            }
            a.push("--file-filter=All files | *".into());
            std::process::Command::new("zenity").args(&a).output().ok().filter(|o| o.status.success()).map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
        } else {
            let mut d = rfd::FileDialog::new().set_title(&title).set_directory(&folder);
            for f in &filters {
                if let Some((label, pat)) = f.split_once('(') {
                    let exts: Vec<String> = pat.trim_end_matches(')').split_whitespace().map(|x| x.trim_start_matches("*.").to_string()).filter(|x| x != "*").collect();
                    if !exts.is_empty() { d = d.add_filter(label.trim(), &exts); }
                }
            }
            if save { if !name.is_empty() { d = d.set_file_name(&name); } d.save_file() } else { d.pick_file() }.map(|p| p.to_string_lossy().into_owned())
        };
        let _ = slint::invoke_from_event_loop(move || if let Some(a) = app() {
            *a.dialog_open.borrow_mut() = false;
            if let Some(path) = out.filter(|s| !s.is_empty()) { a.act(&page, &gs(&p, "id"), json!(path)); }
        });
    });
}

fn update_label(u: &(Option<String>, bool, bool)) -> String {
    if u.1 { "Updating…".into() } else if u.2 { "Restart to finish".into() } else if let Some(v) = &u.0 { format!("Update to {}", v) } else { "Updates".into() }
}
fn show_update(a: &App) {
    let u = a.upd.borrow().clone();
    a.win.set_update_label(ss(update_label(&u)));
    a.win.set_update_ready(u.0.is_some() || u.2);
}

fn check_updates(quiet: bool) {
    std::thread::spawn(move || {
        let v = misc::update_available();
        let _ = slint::invoke_from_event_loop(move || if let Some(a) = app() {
            a.upd.borrow_mut().0 = v.clone();
            show_update(&a);
            if v.is_none() && !quiet { a.toast(&format!("You have the latest version ({})", paths::VERSION)); }
        });
    });
}

fn update_clicked() {
    let Some(a) = app() else { return };
    let u = a.upd.borrow().clone();
    if u.1 { return; }
    if u.2 { misc::relaunch(); let _ = slint::quit_event_loop(); return; }
    if u.0.is_none() { return check_updates(false); }
    a.upd.borrow_mut().1 = true;
    show_update(&a);
    std::thread::spawn(|| {
        let (okk, msg) = misc::update_in_place();
        let _ = slint::invoke_from_event_loop(move || if let Some(a) = app() {
            a.upd.borrow_mut().1 = false;
            show_update(&a);
            match okk {
                None => a.toast(if misc::run_update().is_some() { "This update needs new packages; enter your password in the terminal" } else { "No terminal found. Install kitty or foot." }),
                Some(false) => a.toast(&format!("Update failed: {}", msg).chars().take(120).collect::<String>()),
                Some(true) => { misc::relaunch(); let _ = slint::quit_event_loop(); }
            }
        });
    });
}

/// A key's name for keybinds (from Slint's key text).
fn key_name(t: &str) -> String {
    let mut cs = t.chars();
    let (Some(c), None) = (cs.next(), cs.next()) else { return String::new() };
    match c as u32 {
        0x08 => "BACKSPACE".into(), 0x09 | 0x19 => "TAB".into(), 0x0a | 0x0d => "RETURN".into(), 0x1b => "ESCAPE".into(), 0x7f => "DELETE".into(), 0x20 => "SPACE".into(),
        0x10..=0x18 => String::new(),  // a modifier on its own: wait for the key
        0xF700 => "UP".into(), 0xF701 => "DOWN".into(), 0xF702 => "LEFT".into(), 0xF703 => "RIGHT".into(),
        n @ 0xF704..=0xF71B => format!("F{}", n - 0xF704 + 1),
        0xF727 => "INSERT".into(), 0xF729 => "HOME".into(), 0xF72B => "END".into(), 0xF72C => "PAGE_UP".into(), 0xF72D => "PAGE_DOWN".into(), 0xF731 => "PRINT".into(),
        n if (0x21..0x7f).contains(&n) => symbol_key(c),
        _ => String::new(),
    }
}


/// Hyprland's name for the key that types this character (US layout: "!" is Shift+1, so the key is "1").
/// A bare "," can't be stored at all, since commas separate the parts of a combination.
fn symbol_key(c: char) -> String {
    let base = match c {
        '!' => '1', '@' => '2', '#' => '3', '$' => '4', '%' => '5', '^' => '6', '&' => '7', '*' => '8', '(' => '9', ')' => '0',
        '_' => '-', '+' => '=', '{' => '[', '}' => ']', '|' => '\\', ':' => ';', '"' => '\'', '<' => ',', '>' => '.', '?' => '/', '~' => '`',
        c => c,
    };
    match base {
        ',' => "comma", '.' => "period", '/' => "slash", '-' => "minus", '=' => "equal", ';' => "semicolon", '\'' => "apostrophe",
        '[' => "bracketleft", ']' => "bracketright", '\\' => "backslash", '`' => "grave",
        c => return c.to_uppercase().to_string(),
    }.into()
}

#[cfg(test)]
mod tests {
    #[test]
    fn recorded_keys() {
        for (typed, key) in [("a", "A"), ("!", "1"), (",", "comma"), ("<", "comma"), ("?", "slash"), ("5", "5")] {
            assert_eq!(super::key_name(typed), key, "{typed}");
        }
    }
}

fn diag_text() -> String {
    let (own, libs, gfx) = crate::procinfo::mem_parts("self");
    let mb = |b: u64| format!("{:.0}", b as f64 / 1048576.0);
    format!("memory {} MB resident = own {} · libraries {} · graphics {} · fair share {} MB\nrenderer {}\n{}",
            mb(own + libs + gfx), mb(own), mb(libs), mb(gfx), mb(crate::procinfo::pss(std::process::id() as i64)),
            std::env::var("SLINT_BACKEND").unwrap_or_else(|_| if SOFTWARE.with(|s| s.get()) { "winit · software (CPU)".into() } else { "winit · femtovg (OpenGL)".into() }),
            if std::env::var_os("WAYLAND_DISPLAY").is_some() { "wayland" } else { "x11" })
}

/// One window: a second launch raises the first one and exits.
fn single_instance() -> Option<std::os::unix::net::UnixListener> {
    let sock = paths::runtime().join("hyprsidius-ui.sock");
    if let Ok(mut s) = std::os::unix::net::UnixStream::connect(&sock) {
        use std::io::Write;
        let _ = s.write_all(b"raise");
        return None;
    }
    let _ = std::fs::remove_file(&sock);
    std::os::unix::net::UnixListener::bind(&sock).ok()
}

pub fn run(start_page: Option<String>) -> i32 {
    let Some(listener) = single_instance() else { return 0 };
    unsafe { lean_malloc(); }
    // Drawn on the CPU it needs a fraction of the memory (no GPU driver in the process); see-through glass needs
    // the GPU renderer, so that's used when glass is on.
    let glass = glass_level() < 1.0;
    let mut sel = slint::BackendSelector::new();
    if std::env::var_os("SLINT_BACKEND").is_none() {
        sel = sel.backend_name("winit".into()).renderer_name(if glass || std::env::var("HYPRSIDIUS_RENDERER").as_deref() == Ok("gl") { "femtovg".into() } else { "software".into() });
    }
    SOFTWARE.with(|s| s.set(!glass && std::env::var("HYPRSIDIUS_RENDERER").as_deref() != Ok("gl") && std::env::var_os("SLINT_BACKEND").is_none()));
    let sel = sel.with_winit_window_attributes_hook(|a| {
        use slint::winit_030::winit::platform::{wayland::WindowAttributesExtWayland, x11::WindowAttributesExtX11};
        let a = WindowAttributesExtWayland::with_name(a, paths::APP_ID, paths::APP_ID);
        let a = WindowAttributesExtX11::with_name(a, paths::APP_ID, paths::APP_ID);
        a.with_transparent(true)
    });
    if let Err(e) = sel.select() { eprintln!("hyprsidius: no window backend: {}", e); }
    let win = match MainWindow::new() { Ok(w) => w, Err(e) => { eprintln!("hyprsidius: can't open the window: {}", e); return 1; } };
    let t = win.global::<T>();
    let col = crate::ui::theme::colours();
    t.set_accent(colour(&col.0));
    t.set_accent_text(colour(&col.1));
    let ic = |n: &str| icon(n).0;
    t.set_go_next(ic("go-next-symbolic"));
    t.set_pan_down(ic("pan-down-symbolic"));
    t.set_search(ic("system-search-symbolic"));
    t.set_check(ic("object-select-symbolic"));
    t.set_keyboard(ic("input-keyboard-symbolic"));
    t.set_update(ic("software-update-available-symbolic"));
    t.set_computer(ic("computer-symbolic"));
    t.set_close(ic("window-close-symbolic|process-stop-symbolic"));
    t.set_power(ic("system-shutdown-symbolic|application-exit-symbolic"));
    t.set_logo(icons::file(&paths::app_dir().join("icons/logo.png").to_string_lossy()));

    let wake: std::sync::Arc<dyn Fn() + Send + Sync> = std::sync::Arc::new(|| {
        let _ = slint::invoke_from_event_loop(|| if let Some(a) = app() { if a.engine.borrow_mut().drain() { a.after(); } });
    });
    let engine = Engine::new(wake);
    let cfg = crate::config::load_config();
    let os = engine.cx.os.clone();
    win.set_os_label(ss(format!("{}{}", O::label(&os), if O::overridden(&cfg) { "  (manual)" } else { "" })));
    win.set_version(ss(paths::VERSION));
    let mut last_group = String::new();
    let nav: Vec<NavData> = engine.nav.iter().map(|n| {
        let first = n.group != last_group;
        last_group = n.group.clone();
        NavData { key: ss(&n.key), title: ss(&n.title), icon: icon(&n.icon).0, group: ss(&n.group), desc: ss(&n.desc), first_in_group: first }
    }).collect();
    let first_key = engine.nav.first().map(|n| n.key.clone()).unwrap_or_default();
    let start = start_page.filter(|p| engine.nav.iter().any(|n| &n.key == p)).unwrap_or(first_key);
    win.set_nav(model(nav));
    let rows = Rc::new(VecModel::<RowData>::default());
    win.set_rows(ModelRc::from(rows.clone()));
    let a = Rc::new(App { win: win.clone_strong(), engine: RefCell::new(engine), rows, keys: RefCell::new(vec![]), current: RefCell::new(String::new()),
                          last_reload: RefCell::new(Instant::now()), last_wheel: RefCell::new(Instant::now() - Duration::from_secs(10)),
                          job_until: RefCell::new(None), toast_id: RefCell::new(0), upd: RefCell::new((None, false, false)), dialog_open: RefCell::new(false) });
    APP.with(|x| *x.borrow_mut() = Some(a.clone()));
    a.restyle();

    let api = win.global::<Api>();
    let cur = || app().map(|a| a.current.borrow().clone()).unwrap_or_default();
    api.on_act_str(move |id, v| if let Some(a) = app() { if std::env::var_os("HS_DEBUG").is_some() { eprintln!("act-str {} {}", id, v); } a.act(&cur(), &id, json!(v.as_str())); });
    api.on_act_bool(move |id, v| if let Some(a) = app() { a.act(&cur(), &id, json!(v)); });
    api.on_act_num(move |id, v| if let Some(a) = app() {
        if std::env::var_os("HS_DEBUG").is_some() { eprintln!("act-num {} {}", id, v); }
        let n = v as f64;
        a.act(&cur(), &id, if n == n.trunc() { json!(n as i64) } else { json!(py::round_n(n, 4)) });
    });
    api.on_act_canvas(move |name, x, y| if let Some(a) = app() { a.act(&cur(), "canvas", json!({"name": name.as_str(), "x": x as i64, "y": y as i64})); });
    api.on_key_name(|t| ss(key_name(&t)));
    api.on_hex(|c, a| ss(hexcol(c, a)));
    api.on_parse_colour(|t| colour(&t));
    api.on_fixed(|v, d| ss(format!("{:.*}", d.max(0) as usize, v)));
    api.on_matches(|o, f| f.is_empty() || o.to_lowercase().contains(&f.to_lowercase()));
    api.on_fill_n(|b, n| ss(b.replace("{n}", &n.to_string())));
    api.on_ask_force(move |id, title| if let Some(a) = app() {
        a.ask(&cur(), &json!({"id": id.as_str(), "value": "force", "title": format!("Force quit {}?", title), "body": "It stops at once. Anything unsaved in it is lost.", "ok": "Force quit", "danger": true}));
    });
    api.on_choose_filtered(move |id, f| if let Some(a) = app() {
        let f = f.to_lowercase();
        let n = a.rows.row_count();
        let hit = (0..n).filter_map(|i| a.rows.row_data(i)).find(|r| r.id == id).and_then(|r| (0..r.options.row_count()).find(|i| r.options.row_data(*i).map(|o| o.to_lowercase().contains(&f)).unwrap_or(false)));
        if let Some(i) = hit { a.act(&cur(), &id, json!(i)); }
    });
    win.on_go(|k, r| if let Some(a) = app() { a.go(&k, &r); });
    win.on_search_changed(|q| if let Some(a) = app() {
        let hits = a.engine.borrow_mut().search(&q);
        a.win.set_hits(model(hits.iter().map(|h| HitData { title: ss(gs(h, "title")), r#where: ss(gs(h, "where")), key: ss(gs(h, "key")), row: ss(gs(h, "row")) }).collect()));
    });
    win.on_update_clicked(update_clicked);
    win.on_pick_setup(|| if let Some(a) = app() {
        let (det, _s, why) = O::detect();
        let cur = a.engine.borrow().cx.os.clone();
        let _ = cur;
        a.ask("__app__", &json!({"id": "setup", "title": "Show pages for", "ok": "", "cancel": "Cancel",
            "body": format!("Detected: {} ({}).\nPicking another setup shows its pages so you can look around. Running its installers or tweaks on the wrong system can change or break things. Hyprsidius restarts to switch.", O::label(det), why),
            "choices": O::ORDER.iter().map(|k| json!({"value": k, "label": format!("{}{}", O::label(k), if *k == det { " (detected)" } else { "" })})).collect::<Vec<_>>()}));
    });
    win.on_answer(|page, id, v| if let Some(a) = app() { *a.dialog_open.borrow_mut() = false; a.act(&page, &id, json!(v.as_str())); });
    win.on_ask_closed(|| if let Some(a) = app() { a.win.set_asking(false); *a.dialog_open.borrow_mut() = false; });
    win.on_reload(|| if let Some(a) = app() { a.reload(); });
    win.on_wheel(|| if let Some(a) = app() { *a.last_wheel.borrow_mut() = Instant::now(); });
    win.on_colour_picked(move |id, c, alpha| if let Some(a) = app() { a.act(&cur(), &id, json!(hexcol(c, alpha))); });

    // live pages, terminal jobs and the diagnostics overlay
    let tick = slint::Timer::default();
    tick.start(slint::TimerMode::Repeated, Duration::from_secs(1), || if let Some(a) = app() { a.tick(); a.win.set_diag_text(ss(diag_text())); });
    // a second launch raises this window
    listener.set_nonblocking(true).ok();
    let raise = slint::Timer::default();
    raise.start(slint::TimerMode::Repeated, Duration::from_millis(400), move || {
        if listener.accept().is_ok() {
            if let Some(a) = app() { let _ = a.win.show(); }
            if std::env::var_os("HYPRLAND_INSTANCE_SIGNATURE").is_some() {
                crate::ipc::dispatch_many(&[(format!("focuswindow class:^({})$", paths::APP_ID), format!("hl.dsp.focus({{ window = \"class:^({})$\" }})", paths::APP_ID))]);
            }
        }
    });
    let upd = slint::Timer::default();
    upd.start(slint::TimerMode::Repeated, Duration::from_secs(3 * 3600), || check_updates(true));
    check_updates(true);

    a.go(&start, "");
    let r = win.run();
    APP.with(|x| *x.borrow_mut() = None);
    let _ = std::fs::remove_file(paths::runtime().join("hyprsidius-ui.sock"));
    if r.is_err() { 1 } else { 0 }
}

/// glibc keeps freed memory for reuse; fewer arenas and a fixed mmap threshold give it back to the system.
unsafe fn lean_malloc() {
    extern "C" { fn mallopt(param: i32, value: i32) -> i32; }
    mallopt(-8, 2);
    mallopt(-3, 256 * 1024);
}
