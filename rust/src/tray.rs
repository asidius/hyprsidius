//! The tray icon (StatusNotifierItem + DBusMenu), run inside the service process.

use crate::config::{self, gs};
use crate::service::Cmd;
use crate::{misc, paths, py, rules, sys};
use ksni::blocking::TrayMethods;
use ksni::menu::{CheckmarkItem, StandardItem, SubMenu};
use ksni::MenuItem;
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::mpsc::Sender;
use std::sync::Mutex;
use std::time::{Instant, SystemTime};

fn icons_dir() -> PathBuf { paths::app_dir().join("icons") }

/// The icon as ARGB pixmaps, for bars that don't read icon files.
fn pixmaps(icon: &str) -> Vec<ksni::Icon> {
    let mut out = vec![];
    for size in [22u32, 32, 48] {
        let png = icons_dir().join("tray").join(format!("{}-{}.png", icon, size));
        let Ok(img) = image::open(&png) else { continue };
        let img = if img.width() != size { img.resize_exact(size, size, image::imageops::FilterType::Triangle) } else { img };
        let rgba = img.to_rgba8();
        let mut data = Vec::with_capacity((size * size * 4) as usize);
        for p in rgba.pixels() { data.extend_from_slice(&[p[3], p[0], p[1], p[2]]); }
        out.push(ksni::Icon { width: size as i32, height: size as i32, data });
    }
    out
}

static MENU_ICONS: Mutex<Option<HashMap<String, Vec<u8>>>> = Mutex::new(None);
fn menu_icon(name: &str) -> Vec<u8> {
    let mut m = MENU_ICONS.lock().unwrap();
    let m = m.get_or_insert_with(HashMap::new);
    m.entry(name.to_string()).or_insert_with(|| {
        let f = if name == "app" { icons_dir().join("tray/hyprsidius-32.png") } else { icons_dir().join(format!("menu/{}.png", name)) };
        std::fs::read(f).unwrap_or_default()
    }).clone()
}

static LAST_RUN: Mutex<Option<HashMap<String, Instant>>> = Mutex::new(None);
/// Run one of the user's tray menu commands; in a terminal when it needs one (sudo, output to read).
pub fn run_tray_command(c: &serde_json::Value) {
    let cmd = gs(c, "command").trim().to_string();
    if cmd.is_empty() { return; }
    {
        let mut l = LAST_RUN.lock().unwrap();
        let l = l.get_or_insert_with(HashMap::new);
        if l.get(&cmd).map(|t| t.elapsed().as_secs_f64() < 4.0).unwrap_or(false) { return; }  // never twice within a few seconds
        l.insert(cmd.clone(), Instant::now());
    }
    if c.get("terminal").map(py::truthy).unwrap_or(true) {
        sys::run_in_terminal(&format!("{}; echo; read -r -p 'Done. Press Enter to close. ' _", cmd));
    } else {
        sys::spawn_detached(&["bash".into(), "-c".into(), cmd]);
    }
}

pub struct Item { icon: String, pix: Vec<ksni::Icon>, tx: Sender<Cmd> }

fn std_item(label: &str, ico: Option<&str>, f: impl Fn(&mut Item) + Send + 'static) -> MenuItem<Item> {
    StandardItem { label: label.into(), icon_data: ico.map(menu_icon).unwrap_or_default(), activate: Box::new(f), ..Default::default() }.into()
}

fn set_override(name: &str) {
    let mut c = config::load_config();
    c.insert("profile_override".into(), serde_json::json!(name));
    let _ = config::save_config(&c);
    sys::spawn_self(&["--profile", if name.is_empty() { "auto" } else { name }]);
}

impl ksni::Tray for Item {
    fn id(&self) -> String { format!("hyprsidius-tray-{}", self.icon) }
    fn title(&self) -> String { "Hyprsidius".into() }
    fn icon_name(&self) -> String { self.icon.clone() }
    fn icon_theme_path(&self) -> String { icons_dir().to_string_lossy().into_owned() }
    fn icon_pixmap(&self) -> Vec<ksni::Icon> { self.pix.clone() }
    fn tool_tip(&self) -> ksni::ToolTip {
        ksni::ToolTip { icon_name: "hyprsidius".into(), icon_pixmap: vec![], title: "Hyprsidius".into(), description: "Window layouts, scenes and more".into() }
    }
    fn activate(&mut self, _x: i32, _y: i32) { sys::spawn_self(&[]); }
    fn secondary_activate(&mut self, _x: i32, _y: i32) { sys::spawn_self(&[]); }
    fn watcher_offline(&self, _r: ksni::OfflineReason) -> bool { true }

    fn menu(&self) -> Vec<MenuItem<Self>> {
        let cfg = config::load_config();
        let mut scenes: Vec<MenuItem<Self>> = vec![];
        let mut names: Vec<String> = cfg.get("scenes").and_then(|v| v.as_object()).map(|m| m.keys().cloned().collect()).unwrap_or_default();
        names.sort();
        for n in &names {
            let n2 = n.clone();
            scenes.push(std_item(&format!("Restore “{}”", n), Some("play"), move |_| sys::spawn_self(&["--scene-restore", &n2])));
        }
        if !scenes.is_empty() { scenes.push(MenuItem::Separator); }
        scenes.push(std_item("Save current workspace", Some("save"), |_| sys::spawn_self(&["--scene-save-current"])));

        let ov = cfg.get("profile_override").map(py::s).unwrap_or_default();
        let mut profs: Vec<MenuItem<Self>> = vec![CheckmarkItem { label: "Automatic".into(), checked: ov.is_empty(), activate: Box::new(|_: &mut Item| set_override("")), ..Default::default() }.into()];
        let mut pn: Vec<String> = cfg.get("profiles").and_then(|v| v.as_object()).map(|m| m.keys().cloned().collect()).unwrap_or_default();
        pn.sort();
        for n in pn {
            let n2 = n.clone();
            profs.push(CheckmarkItem { label: n.clone(), checked: ov == n, activate: Box::new(move |_: &mut Item| set_override(&n2)), ..Default::default() }.into());
        }

        let mut cmds: Vec<MenuItem<Self>> = vec![];
        for c in sys::tray_commands(&cfg) {
            if gs(&c, "command").is_empty() { continue; }
            let label = if gs(&c, "name").is_empty() { gs(&c, "command") } else { gs(&c, "name") };
            let ico = if c.get("terminal").map(py::truthy).unwrap_or(true) { "terminal" } else { "run" };
            cmds.push(std_item(&label, Some(ico), move |_| run_tray_command(&c)));
        }
        if !cmds.is_empty() { cmds.push(MenuItem::Separator); }

        let ap = rules::active_profile(&cfg, None);
        let running = sys::daemon_pid().is_some();
        let mut top = vec![std_item("Open Hyprsidius", Some("app"), |_| sys::spawn_self(&[])), MenuItem::Separator];
        top.extend(cmds);
        let nu = crate::updates::pending_count();
        if nu > 0 { top.push(std_item(&format!("Updates available ({})", nu), None, |_| sys::spawn_self(&["--page", "updates"]))); top.push(MenuItem::Separator); }
        top.extend([
            std_item("Save focused window layout", Some("save"), |_| sys::spawn_self(&["--save-active"])),
            std_item("Restore focused window layout", Some("restore"), |_| sys::spawn_self(&["--apply-active"])),
            SubMenu { label: "Scenes".into(), icon_data: menu_icon("scenes"), submenu: scenes, ..Default::default() }.into(),
            SubMenu { label: format!("Profile: {}", if ap.is_empty() { "none" } else { &ap }), icon_data: menu_icon("display"), submenu: profs, ..Default::default() }.into(),
            MenuItem::Separator,
            CheckmarkItem { label: "Background service".into(), checked: running,
                            activate: Box::new(move |t: &mut Item| { let _ = t.tx.send(if sys::daemon_pid().is_some() { Cmd::ServiceOff } else { Cmd::ServiceOn }); }), ..Default::default() }.into(),
            std_item("Hide tray icon", Some("hide"), |t| {
                let mut c = config::load_config();
                c.insert("tray".into(), serde_json::json!(false));
                let _ = config::save_config(&c);
                let tx = t.tx.clone();  // after the click is answered
                std::thread::spawn(move || { std::thread::sleep(std::time::Duration::from_millis(200)); let _ = tx.send(Cmd::TrayOff); });
            }),
        ]);
        top
    }
}

pub struct Tray { handle: ksni::blocking::Handle<Item>, icon: String, key: (Option<SystemTime>, bool, Option<SystemTime>), tx: Sender<Cmd> }

fn spawn(icon: &str, tx: Sender<Cmd>) -> Option<ksni::blocking::Handle<Item>> {
    let item = Item { icon: icon.into(), pix: pixmaps(icon), tx };
    match item.assume_sni_available(true).spawn() {
        Ok(h) => Some(h),
        Err(e) => { eprintln!("tray: {}", e); None }
    }
}

fn key() -> (Option<SystemTime>, bool, Option<SystemTime>) {
    (std::fs::metadata(paths::config_file()).and_then(|m| m.modified()).ok(), sys::daemon_pid().is_some(),
     std::fs::metadata(crate::updates::cache_file()).and_then(|m| m.modified()).ok())
}

impl Tray {
    pub fn start(tx: Sender<Cmd>) -> Option<Tray> {
        let icon = misc::tray_icon(&config::load_config().get("tray_style").map(py::s).unwrap_or_default());
        let handle = spawn(&icon, tx.clone())?;
        let _ = std::fs::write(paths::tray_pid_file(), std::process::id().to_string());
        Some(Tray { handle, icon, key: key(), tx })
    }

    pub fn tick(&mut self) {
        if key() != self.key { self.tick_force(); }
    }

    /// Re-read the settings: new icon or menu.
    pub fn tick_force(&mut self) {
        self.key = key();
        let icon = misc::tray_icon(&config::load_config().get("tray_style").map(py::s).unwrap_or_default());
        if icon != self.icon {
            // some bars (Omarchy's Quickshell) keep the first icon and ignore NewIcon: show up as a new tray item
            // under a new name, so the bar reads the icon fresh
            if let Some(h) = spawn(&icon, self.tx.clone()) {
                let old = std::mem::replace(&mut self.handle, h);
                old.shutdown().wait();
                self.icon = icon;
            }
            return;
        }
        self.handle.update(|_| {});
    }

    pub fn stop(self) {
        self.handle.shutdown().wait();
        if std::fs::read_to_string(paths::tray_pid_file()).map(|t| t.trim() == std::process::id().to_string()).unwrap_or(false) {
            let _ = std::fs::remove_file(paths::tray_pid_file());
        }
    }
}
