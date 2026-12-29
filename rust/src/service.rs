//! The background service and the tray icon, in one process. Either half can be switched on or off while it
//! runs (by signals from other Hyprsidius commands); the process ends when both are off.
//! Service: listens to Hyprland's events and applies window rules, workspace rules and profiles.

use crate::config::{self, gb, gs, Cfg};
use crate::{ipc, memory, palette, place, py, rules, sys, terminal, tray, wsbehave};
use serde_json::Value;
use std::collections::HashMap;
use std::io::{BufRead, BufReader};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::mpsc::{channel, Sender};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant, SystemTime};

pub const SIG_SERVICE_ON: i32 = 35;
pub const SIG_SERVICE_OFF: i32 = 36;
pub const SIG_TRAY_ON: i32 = 37;
pub const SIG_TRAY_OFF: i32 = 38;

pub enum Cmd { ServiceOn, ServiceOff, TrayOn, TrayOff, Exit }

fn log(msg: &str) {
    // the log lives in RAM ($XDG_RUNTIME_DIR): keep it under 256 KB by dropping the older half
    let f = crate::paths::runtime().join("hyprsidius-daemon.log");
    if let Ok(m) = std::fs::metadata(&f) {
        if m.len() > 256 * 1024 {
            if let Ok(d) = std::fs::read(&f) {
                let half = &d[d.len() / 2..];
                let cut = half.iter().position(|b| *b == b'\n').map(|i| i + 1).unwrap_or(0);
                let _ = std::fs::write(&f, &half[cut..]);
            }
        }
    }
    let t = sys::run_out(&["date", "+%H:%M:%S"]).unwrap_or_default();
    use std::io::Write;
    if let Ok(mut h) = std::fs::OpenOptions::new().create(true).append(true).open(&f) {
        let _ = writeln!(h, "{} {}", t.trim(), msg);
    }
}

fn short(s: &str, n: usize) -> String { s.chars().take(n).collect() }

struct St {
    cfg: Cfg,
    mtime: Option<SystemTime>,
    profile: Option<String>,
    recent: HashMap<String, Instant>,
    floated: HashMap<String, String>,
    last_ws: Option<String>,
    started: bool,
}

#[derive(Clone)]
struct Svc { st: Arc<Mutex<St>>, handling: Arc<Mutex<()>>, stop: Arc<AtomicBool>, mon_gen: Arc<AtomicU64> }

impl Svc {
    fn cfg(&self) -> Cfg {
        let m = std::fs::metadata(crate::paths::config_file()).and_then(|m| m.modified()).ok();
        let mut st = self.st.lock().unwrap();
        if m != st.mtime || st.mtime.is_none() && st.cfg.is_empty() {
            st.mtime = m;
            st.cfg = config::load_config();
            let p = rules::active_profile(&st.cfg, None);
            st.profile = if p.is_empty() { None } else { Some(p) };
        }
        st.cfg.clone()
    }
    fn profile(&self) -> Option<String> { self.st.lock().unwrap().profile.clone() }

    /// Monitor plugged or unplugged: switch layout profile if needed.
    fn check_profile(&self) {
        let c = config::load_config();
        let p = rules::active_profile(&c, None);
        let started = {
            let mut st = self.st.lock().unwrap();
            st.cfg = c.clone();
            st.profile = if p.is_empty() { None } else { Some(p.clone()) };
            st.started
        };
        let prim = c.get("primary_monitor").map(py::s).filter(|s| !s.is_empty() && s != "None");
        place::set_x11_primary(prim);
        if started { place::place_workspaces(&c, false); }
        let saved = config::load_state().get("active_profile").map(py::s).unwrap_or_default();
        let saved = if saved == "None" { String::new() } else { saved };
        if saved != p {
            config::set_state(&[("active_profile", if p.is_empty() { Value::Null } else { Value::String(p.clone()) })]);
            if rules::has_rules_include(false) {
                rules::write_rules(&c, if p.is_empty() { None } else { Some(&p) });
                ipc::reload();
            }
        }
    }

    fn on_monitor_change(&self) {
        let g = self.mon_gen.fetch_add(1, Ordering::SeqCst) + 1;
        let me = self.clone();
        thread::spawn(move || {
            thread::sleep(Duration::from_secs(1)); // wait for the setup to settle
            if me.mon_gen.load(Ordering::SeqCst) == g && !me.stop.load(Ordering::SeqCst) { me.check_profile(); }
        });
    }

    /// Float windows moved onto a float workspace; tile them again when they leave it.
    fn on_move(&self, addr: String, wsname: String) {
        let conf = self.cfg();
        let fws = wsbehave::float_workspaces(&conf);
        let Some(c) = ipc::find_client(&addr) else { return };
        if conf.get("float_all").map(py::truthy).unwrap_or(false) {
            let tiles = rules::match_rule(&conf, &c, false, self.profile().as_deref()).map(|r| gs(&r, "mode") == "tile").unwrap_or(false);
            if !tiles && !gb(&c, "floating") && !gb(&c, "fullscreen") { wsbehave::set_floating(&addr, true); }
            return self.handle(addr, false, true, false);
        }
        if fws.contains(&wsname) && !gb(&c, "floating") {
            wsbehave::set_floating(&addr, true);
            self.st.lock().unwrap().floated.insert(addr.clone(), wsname);
            thread::sleep(Duration::from_millis(50));
        } else if !fws.contains(&wsname) && gb(&c, "floating") {
            let src = self.st.lock().unwrap().floated.remove(&addr);
            if let Some(src) = src {
                let tile_back = conf.get("ws_behaviour").and_then(|w| w.get(&src)).and_then(|b| b.get("tile_back")).map(py::truthy).unwrap_or(true);
                if tile_back { wsbehave::set_floating(&addr, false); return; }
            }
        }
        self.handle(addr, false, true, false);
    }

    /// `recall`: a window that just opened or floated may take its remembered layout.
    fn handle(&self, addr: String, opened: bool, retry: bool, recall: bool) {
        let rule;
        let c;
        {
            let _g = self.handling.lock().unwrap();
            let now = Instant::now();
            if let Some(t) = self.st.lock().unwrap().recent.get(&addr) {
                if now.duration_since(*t) < Duration::from_millis(300) { return; }
            }
            let Some(cl) = ipc::find_client(&addr) else { return };
            c = cl;
            let conf = self.cfg();
            let prof = self.profile();
            let mut r = rules::match_rule(&conf, &c, opened, prof.as_deref());
            if recall && memory::enabled(&conf) && gb(&c, "floating") && !gb(&c, "fullscreen") && !r.as_ref().map(memory::places).unwrap_or(false) {
                if let Some(m) = memory::rule_for(&c) { r = Some(memory::fill(r, m)); }
            }
            let class = gs(&c, "class");
            let title = short(&gs(&c, "title"), 40);
            let mode = r.as_ref().map(|r| gs(r, "mode")).unwrap_or_default();
            if !gb(&c, "floating") && !(opened && r.is_some() && ["float", "tile", "fullscreen", "maximize"].contains(&mode.as_str())) {
                if opened && retry { self.later(150, addr, opened); }  // a float rule may land a moment later
                else if opened { log(&format!("open {}: tiled, no float rule matched", class)); }
                return;
            }
            let Some(r) = r else {
                if opened && retry { self.later(250, addr, opened); }  // titles are often set just after opening
                else if opened { log(&format!("open {} '{}': no rule matched", class, title)); }
                return;
            };
            if opened && gb(&r, "size") {
                // Chromium/Electron apps open at their own remembered size and only obey the rule's size on the
                // next resize, so check again once they've drawn and fix it.
                log(&format!("open {} '{}' size {} rule {}", class, title, py_list(c.get("size")), py::s(r.get("id").unwrap_or(&Value::Null))));
                for (delay, nudge) in [(400, true), (1200, true), (2500, false)] {
                    let (me, a, rr) = (self.clone(), addr.clone(), r.clone());
                    thread::spawn(move || { thread::sleep(Duration::from_millis(delay)); me.recheck(&a, &rr, nudge); });
                }
            }
            if opened && place::already_applied(&c, &r, &ipc::list("monitors")) { return; }
            self.st.lock().unwrap().recent.insert(addr.clone(), now);
            rule = r;
        }
        place::apply_rule(&addr, &rule, false, false, Some(&c));
    }

    fn later(&self, ms: u64, addr: String, opened: bool) {
        let me = self.clone();
        thread::spawn(move || { thread::sleep(Duration::from_millis(ms)); me.handle(addr, opened, false, true); });
    }

    fn recheck(&self, addr: &str, rule: &Value, nudge: bool) {
        let Some(c) = ipc::find_client(addr) else { return };
        if !gb(&c, "floating") || gb(&c, "fullscreen") { return; }
        if !place::already_applied(&c, rule, &ipc::list("monitors")) {
            log(&format!("recheck {}: was {}, fixing", gs(&c, "class"), py_list(c.get("size"))));
            place::apply_rule(addr, rule, false, false, Some(&c));
        } else if nudge {
            // Hyprland can report the right size while Chromium still draws at its old size; a 1px resize and back
            // makes the app redraw at the size it was given
            let sz = c.get("size").and_then(|v| v.as_array()).cloned().unwrap_or_default();
            let (w, h) = (sz.first().map(py::int).unwrap_or(0), sz.get(1).map(py::int).unwrap_or(0));
            let lw = format!("window = \"address:{}\"", addr);
            let mut pairs = vec![
                (format!("resizewindowpixel exact {} {},address:{}", w - 1, h, addr), format!("hl.dsp.window.resize({{ x = {}, y = {}, relative = false, {} }})", w - 1, h, lw)),
                (format!("resizewindowpixel exact {} {},address:{}", w, h, addr), format!("hl.dsp.window.resize({{ x = {}, y = {}, relative = false, {} }})", w, h, lw)),
            ];
            if gs(&config::normalize(rule, None), "position") == "center" {
                pairs.push(("centerwindow 1".into(), format!("hl.dsp.window.center({{ {} }})", lw)));
            }
            ipc::dispatch_many(&pairs);
            log(&format!("nudge {} at {}x{}", gs(&c, "class"), w, h));
        }
    }

    fn every(&self, secs: f64, f: impl Fn(&Svc) + Send + 'static) {
        let me = self.clone();
        thread::spawn(move || loop {
            thread::sleep(Duration::from_secs_f64(secs));
            if me.stop.load(Ordering::SeqCst) { return; }
            f(&me);
        });
    }

    fn last_ws(&self) -> Option<String> { self.st.lock().unwrap().last_ws.clone() }

    /// 'Only allow my workspaces' is on: something opened a workspace that isn't assigned.
    fn lock_workspace(&self, name: String) {
        for delay in [150, 600] {
            thread::sleep(Duration::from_millis(delay));
            let n = place::tidy_workspaces(&self.cfg(), self.last_ws().as_deref());
            log(&format!("workspace lock: '{}' is not one of yours; moved {} window(s) back", name, n));
        }
    }
}

fn py_list(v: Option<&Value>) -> String {
    match v.and_then(|v| v.as_array()) {
        Some(a) => format!("[{}]", a.iter().map(py::s).collect::<Vec<_>>().join(", ")),
        None => "None".into(),
    }
}

/// Start the Hyprland half. Returns its stop flag, or None if Hyprland isn't running.
fn start_service() -> Option<Arc<AtomicBool>> {
    let sig = std::env::var("HYPRLAND_INSTANCE_SIGNATURE").ok()?;
    let sock = crate::paths::runtime().join("hypr").join(&sig).join(".socket2.sock");
    let stream = std::os::unix::net::UnixStream::connect(&sock).ok()?;
    let _ = stream.set_read_timeout(Some(Duration::from_secs(1)));
    let svc = Svc {
        st: Arc::new(Mutex::new(St { cfg: Cfg::new(), mtime: None, profile: None, recent: HashMap::new(), floated: HashMap::new(), last_ws: None, started: false })),
        handling: Arc::new(Mutex::new(())), stop: Arc::new(AtomicBool::new(false)), mon_gen: Arc::new(AtomicU64::new(0)),
    };
    let stop = svc.stop.clone();
    let _ = std::fs::write(crate::paths::pid_file(), std::process::id().to_string());

    // borders and terminal colours that follow the wallpaper
    let last: Arc<Mutex<Option<Option<(String, SystemTime)>>>> = Arc::new(Mutex::new(None));
    svc.every(4.0, move |s| {
        let c = s.cfg();
        let a = c.get("appearance").cloned().unwrap_or(Value::Null);
        let terms = c.get("term_colours").map(py::truthy).unwrap_or(false);
        let wall = gb(&a, "enabled") && gs(&a, "palette") == "wallpaper";
        let mut l = last.lock().unwrap();
        if !(terms || wall) { *l = None; return; }
        let sig = palette::wallpaper_signature(&c);
        if let Some(prev) = l.as_ref() {
            if *prev != sig {
                if terms { log(&format!("wallpaper changed: terminal colours {}", terminal::sync_colours().1)); }
                if wall && rules::has_rules_include(false) {
                    rules::write_rules(&c, s.profile().as_deref());
                    ipc::reload();
                    log(&format!("wallpaper changed: borders updated from {}", sig.as_ref().map(|x| x.0.clone()).unwrap_or("none".into())));
                }
            }
        }
        *l = Some(sig);
    });
    // the Omarchy theme follows the wallpaper
    let seen: Arc<Mutex<Option<(String, SystemTime)>>> = Arc::new(Mutex::new(None));
    svc.every(5.0, move |s| {
        let sig = palette::wallpaper_signature(&s.cfg());
        let mut seen = seen.lock().unwrap();
        if *seen == sig { return; }
        *seen = sig;
        match crate::omtheme::sync(false) {
            Ok(true) => log("wallpaper theme applied"),
            Err(e) => log(&format!("wallpaper theme: {}", e)),
            _ => {}
        }
    });
    // Hyprsidius must load last: if an update of your setup rewrote hyprland.lua, put it back
    let quiet = Arc::new(Mutex::new(Instant::now()));
    svc.every(20.0, move |_| {
        let mut q = quiet.lock().unwrap();
        if Instant::now() < *q { return; }
        if rules::guard_include() {
            log("hyprland.lua changed: moved the Hyprsidius rules back to the end");
            *q = Instant::now() + Duration::from_secs(40);
        }
    });
    // belt and braces: every second, send anything on an unassigned workspace home
    svc.every(1.0, |s| {
        let c = s.cfg();
        let n = place::tidy_workspaces(&c, s.last_ws().as_deref());
        if n > 0 { log(&format!("workspace lock: swept {} window(s) off unassigned workspaces", n)); }
    });

    // remember where floating windows are left, once they have been open long enough to be placed
    let first: Arc<Mutex<HashMap<String, Instant>>> = Arc::new(Mutex::new(HashMap::new()));
    svc.every(2.0, move |s| {
        if !memory::enabled(&s.cfg()) { return; }
        let clients = ipc::clients();
        let mut f = first.lock().unwrap();
        f.retain(|a, _| clients.iter().any(|c| gs(c, "address") == *a));
        for c in &clients { f.entry(gs(c, "address")).or_insert_with(Instant::now); }
        memory::record(&clients, |a| f.get(a).map(|t| t.elapsed() > Duration::from_secs(4)).unwrap_or(false));
    });

    svc.cfg();
    svc.check_profile();
    svc.st.lock().unwrap().started = true;

    let s = svc.clone();
    thread::spawn(move || {
        let mut rd = BufReader::new(stream);
        let mut recent: Vec<String> = vec![];
        let mut line = String::new();
        while !s.stop.load(Ordering::SeqCst) {
            line.clear();
            match rd.read_line(&mut line) {
                Ok(0) => break,
                Ok(_) => {}
                Err(e) if e.kind() == std::io::ErrorKind::WouldBlock || e.kind() == std::io::ErrorKind::TimedOut => continue,
                Err(_) => break,
            }
            let l = line.trim_end_matches('\n').to_string();
            recent.push(short(&l, 90));
            if recent.len() > 8 { recent.remove(0); }
            let (ev, data) = l.split_once(">>").unwrap_or((&l, ""));
            if ev == "closewindow" {  // forget closed windows so these maps don't grow all day
                let a = data.trim();
                let mut st = s.st.lock().unwrap();
                for k in [a.to_string(), format!("0x{}", a), a.trim_start_matches("0x").to_string()] {
                    st.recent.remove(&k);
                    st.floated.remove(&k);
                }
            }
            {
                let mut st = s.st.lock().unwrap();
                if st.recent.len() > 256 {
                    let mut v: Vec<(String, Instant)> = st.recent.drain().collect();
                    v.sort_by_key(|x| x.1);
                    st.recent.extend(v.split_off(v.len() - 128));
                }
            }
            if ev.starts_with("monitoradded") || ev.starts_with("monitorremoved") { s.on_monitor_change(); continue; }
            let parts: Vec<&str> = data.split(',').collect();
            let lastp = parts.last().copied().unwrap_or("").to_string();
            match ev {
                "workspacev2" => {
                    if place::allowed(&lastp) {
                        s.st.lock().unwrap().last_ws = Some(lastp);
                    }
                }
                "createworkspacev2" => {
                    if !place::allowed(&lastp) && !lastp.starts_with("special") {
                        let n = recent.len();
                        let before = &recent[..n - 1];
                        log(&format!("workspace '{}' created right after: {}", lastp, before[before.len().saturating_sub(6)..].join(" | ")));
                        let me = s.clone();
                        thread::spawn(move || me.lock_workspace(lastp));
                    }
                }
                "openwindow" => { let (me, a) = (s.clone(), format!("0x{}", parts[0])); thread::spawn(move || me.handle(a, true, true, true)); }
                "movewindowv2" => { let (me, a) = (s.clone(), format!("0x{}", parts[0])); thread::spawn(move || me.on_move(a, lastp)); }
                "changefloatingmode" if lastp == "1" => { let (me, a) = (s.clone(), format!("0x{}", parts[0])); thread::spawn(move || me.handle(a, false, true, true)); }
                _ => {}
            }
        }
        s.stop.store(true, Ordering::SeqCst);
    });
    Some(stop)
}

fn clear_pid(f: std::path::PathBuf) {
    if std::fs::read_to_string(&f).map(|t| t.trim() == std::process::id().to_string()).unwrap_or(false) { let _ = std::fs::remove_file(f); }
}

/// `--daemon` (service, plus the tray if it's on) or `--tray` (tray only). If another Hyprsidius service or tray
/// is already running, it is asked to switch the missing half on instead, so there is only ever one.
pub fn run(want_service: bool) -> i32 {
    // At login the startup line (--daemon) and the autostart entry (--tray) run at the same moment, before either
    // has written its pid file. Only the holder of this lock may run; the other waits to hand its request over.
    let lock = std::fs::File::create(crate::paths::runtime().join("hyprsidius-service.lock")).ok();
    let mut tries = 0;
    let other = loop {
        let owner = lock.as_ref().map_or(true, |l| sys::try_lock(l));
        let pid = sys::daemon_pid().or_else(sys::tray_pid);
        if owner || pid.is_some() { break pid; }
        if tries == 50 { return 0; }
        tries += 1;
        thread::sleep(Duration::from_millis(100));
    };
    if let Some(p) = other {
        if p as u32 != std::process::id() {
            if want_service {
                if sys::daemon_pid().is_some() { println!("hyprsidius daemon already running"); return 0; }
                sys::send_signal(p, SIG_SERVICE_ON);
            } else {
                if sys::tray_pid().is_some() { return 0; }
                sys::send_signal(p, SIG_TRAY_ON);
            }
            return 0;
        }
    }
    if want_service && std::env::var_os("HYPRLAND_INSTANCE_SIGNATURE").is_none() {
        eprintln!("Not running under Hyprland");
        return 1;
    }
    let (tx, rx) = channel::<Cmd>();
    let txs = tx.clone();
    match signal_hook::iterator::Signals::new([signal_hook::consts::SIGTERM, signal_hook::consts::SIGINT, SIG_SERVICE_ON, SIG_SERVICE_OFF, SIG_TRAY_ON, SIG_TRAY_OFF]) {
        Ok(mut signals) => { thread::spawn(move || for s in signals.forever() {
            let _ = txs.send(match s { SIG_SERVICE_ON => Cmd::ServiceOn, SIG_SERVICE_OFF => Cmd::ServiceOff, SIG_TRAY_ON => Cmd::TrayOn, SIG_TRAY_OFF => Cmd::TrayOff, _ => Cmd::Exit });
        }); }
        Err(e) => eprintln!("signals: {}", e),
    }
    let mut service: Option<Arc<AtomicBool>> = None;
    let mut tray_h: Option<tray::Tray> = None;
    if want_service {
        let _ = tx.send(Cmd::ServiceOn);
        if config::load_config().get("tray").map(py::truthy).unwrap_or(false) { let _ = tx.send(Cmd::TrayOn); }
    } else {
        let _ = tx.send(Cmd::TrayOn);
    }
    // the service ends by itself if Hyprland goes away
    let watch_tx: Sender<Cmd> = tx.clone();
    loop {
        let cmd = match rx.recv_timeout(Duration::from_secs(2)) {
            Ok(c) => c,
            Err(std::sync::mpsc::RecvTimeoutError::Timeout) => {
                if let Some(t) = tray_h.as_mut() { t.tick(); }
                if service.as_ref().map(|s| s.load(Ordering::SeqCst)).unwrap_or(false) { let _ = watch_tx.send(Cmd::ServiceOff); }
                continue;
            }
            Err(_) => break,
        };
        match cmd {
            Cmd::ServiceOn => if service.is_none() { service = start_service(); if service.is_none() { log("service: Hyprland's event socket isn't there"); } },
            Cmd::ServiceOff => if let Some(s) = service.take() { s.store(true, Ordering::SeqCst); clear_pid(crate::paths::pid_file()); },
            Cmd::TrayOn => if tray_h.is_none() { tray_h = tray::Tray::start(tx.clone()); },
            Cmd::TrayOff => if let Some(t) = tray_h.take() { t.stop(); },
            Cmd::Exit => break,
        }
        if let Some(t) = tray_h.as_mut() { t.tick_force(); }
        if service.is_none() && tray_h.is_none() { break; }
    }
    if let Some(s) = service { s.store(true, Ordering::SeqCst); }
    if let Some(t) = tray_h { t.stop(); }
    clear_pid(crate::paths::pid_file());
    clear_pid(crate::paths::tray_pid_file());
    0
}
