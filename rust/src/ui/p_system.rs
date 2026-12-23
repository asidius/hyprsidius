//! Power, VPN, Tweaks, System, Settings, Noir Glass (KDE) and Omarchy bar pages.

use super::base::*;
use crate::config::{self as C, gb, gs};
use crate::osdetect as O;
use crate::{kde, misc, omarchy as S, paths, py, rules, sys, tweaks as TW, usbreplug as U};
use serde_json::{json, Map, Value};

fn cv() -> Value { Value::Object(C::load_config()) }
fn yes(v: &Value) -> bool { py::s(v) == "yes" }
fn in_term(t: Option<String>, what: &str) -> Value { toast_quiet(match t { Some(t) => format!("{} in {}", what, t), None => "No terminal found".into() }) }

// ================================================================ Power
pub struct Power { d: Map<String, Value> }
impl Power { pub fn new() -> Self { Power { d: Map::new() } } }
impl Page for Power {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let d = misc::idle_defaults(&C::load_config());
        let g = |k: &str, s: Value| v(&self.d, k, s);
        let lk = py::truthy(&g("lock", d["lock"]["enabled"].clone()));
        let of = py::truthy(&g("off", d["screen_off"]["enabled"].clone()));
        let su = py::truthy(&g("sus", d["suspend"]["enabled"].clone()));
        let mut out = vec![sec("Lock and screen", vec![
            switch("lock", "Lock automatically", lk, "", true),
            spin("lock_m", "Lock after", py::float(&g("lock_m", d["lock"]["minutes"].clone())), 1.0, 480.0, 1.0, 0, "", lk, Some("min")),
            switch("off", "Turn screens off automatically", of, "", true),
            spin("off_m", "Turn screens off after", py::float(&g("off_m", d["screen_off"]["minutes"].clone())), 1.0, 480.0, 1.0, 0, "", of, Some("min")),
            switch("sus", "Sleep automatically", su, "Locks first, then suspends", true),
            spin("sus_m", "Sleep after", py::float(&g("sus_m", d["suspend"]["minutes"].clone())), 5.0, 720.0, 5.0, 0, "", su, Some("min")),
            spin("fade", "Fade before acting", py::float(&g("fade", d["fade"].clone())), 0.0, 10.0, 0.5, 1, "Seconds of dimming first; move the mouse to cancel", true, Some("s")),
        ], "When to lock and when to turn the screens off after you stop using the computer. Noctalia does the locking; Hyprsidius writes its idle settings. Applies on Save.", vec![actp("save", "Save")])];
        if misc::noctalia_state_overrides() {
            out.push(sec0("Noctalia's Settings window has its own times", vec![note("ov", "Those win over the times above", "Use the button to clear them. A copy of Noctalia's file is kept.", true, Some(vec![actp("clear", "Use the times above")]))]));
        }
        out
    }
    fn act(&mut self, _cx: &mut Cx, rid: &str, _value: &Value) -> Option<Value> {
        Some(match rid {
            "save" => {
                let mut c = C::load_config();
                let d = misc::idle_defaults(&c);
                let g = |k: &str, s: Value| v(&self.d, k, s);
                c.insert("idle".into(), json!({"managed": true, "fade": py::round1(py::float(&g("fade", d["fade"].clone()))),
                    "lock": {"enabled": py::truthy(&g("lock", d["lock"]["enabled"].clone())), "minutes": py::int(&g("lock_m", d["lock"]["minutes"].clone()))},
                    "screen_off": {"enabled": py::truthy(&g("off", d["screen_off"]["enabled"].clone())), "minutes": py::int(&g("off_m", d["screen_off"]["minutes"].clone()))},
                    "suspend": {"enabled": py::truthy(&g("sus", d["suspend"]["enabled"].clone())), "minutes": py::int(&g("sus_m", d["suspend"]["minutes"].clone()))}}));
                let _ = C::save_config(&c);
                self.d.clear();
                toast(if misc::write_idle(&C::load_config()) { "Lock and screen times saved" } else { "Couldn't write Noctalia's settings" })
            }
            "clear" => toast(if misc::clear_noctalia_state_idle() { "Cleared. The times above apply now." } else { "Couldn't change Noctalia's file" }),
            _ => return None,
        })
    }
}

// ================================================================ VPN
pub struct Vpn { d: Map<String, Value>, busy: Option<String> }
impl Vpn { pub fn new() -> Self { Vpn { d: Map::new(), busy: None } } }
impl Vpn {
    fn run(&mut self, cx: &mut Cx, work: fn() -> (bool, String), label: &str) -> Value {
        if self.busy.is_some() { return quiet(); }
        self.busy = Some(label.into());
        cx.bg("vpn", work, |p, cx, r| {
            p.as_any().downcast_mut::<Vpn>().unwrap().busy = None;
            cx.toast(r.1);
            cx.dirty("vpn");
        });
        ok()
    }
}
impl Page for Vpn {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let (inst, bund) = (TW::mvpn_installed(), TW::mvpn_bundled().unwrap_or_default());
        let upd = TW::mvpn_update_available();
        let sub = match &inst { Some(i) => format!("Version {} installed{}", i, if upd { format!(" · {} is ready to install", bund) } else { " · up to date".into() }),
                                None => format!("Not installed · version {} is ready", bund) };
        let busy = self.busy.is_some();
        let mut rows = vec![info("st", if inst.is_some() { "Installed" } else { "Not installed" }, self.busy.as_deref().unwrap_or(&sub),
                                 vec![("icon", json!("network-vpn-symbolic")), ("busy", json!(busy))])];
        if TW::official_mullvad_running() {
            rows.push(note("off", "The official Mullvad app is running", "mvpn and the official app can't both control the network.", true, Some(vec![actp("unofficial", "Remove official app")])));
        }
        let bar = if inst.is_some() {
            vec![bie("remove", "Remove", Some("danger"), !busy), bie("install", &if upd { format!("Update to {}", bund) } else { "Reinstall".into() }, None, !busy), bi("open", "Open mvpn", Some("primary"))]
        } else { vec![bie("install", "Install mvpn", Some("primary"), !busy && !TW::official_mullvad_running())] };
        rows.push(buttons("b", bar));
        let good = vec![
            info("g1", "One password prompt", "Installing, updating and removing each ask once. After that the app starts its services itself, with no password.", vec![]),
            info("g2", "Lockdown", "If lockdown is on, quitting mvpn leaves you with no internet until you open it again. That's what lockdown is for.", vec![]),
            info("g3", "If something goes wrong", &format!("The install log is {}.", TW::MVPN_LOG), vec![]),
        ];
        vec![sec("mvpn", rows, "Your Mullvad VPN app: log in with your Mullvad account, pick a server, split tunnel per app (Discord outside the VPN, for example), kill switch and lockdown. Closing the window keeps it in the tray; quitting from the tray turns the VPN and its services off; opening it starts them again.", vec![]),
             sec0("Good to know", good)]
    }
    fn act(&mut self, cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        Some(match rid {
            "install" => self.run(cx, TW::mvpn_install, "Installing… enter your password when asked"),
            "unofficial" => self.run(cx, TW::remove_official_mullvad, "Removing the official app… enter your password when asked"),
            "open" => toast_quiet(if TW::mvpn_open() { "Opening mvpn" } else { "mvpn isn't installed" }),
            "remove" => if !yes(value) {
                confirm("remove", "Remove mvpn?", "Disconnects the VPN, turns lockdown off, removes this PC from your Mullvad account and deletes mvpn.", Confirm { ok: "Remove", danger: true, value: json!("yes"), ..Default::default() })
            } else { self.run(cx, TW::mvpn_uninstall, "Removing… enter your password when asked") },
            _ => return None,
        })
    }
}

// ================================================================ Tweaks
fn eac_section(os: &str) -> Value {
    let (title, how) = if os == O::OMARCHY { ("linux-cachyos-eac", "CachyOS's signed EAC kernel as a separate boot entry, next to your CachyOS kernel. Needs the Limine boot loader.") }
                       else { ("linux-cachyos-eac", "CachyOS's signed EAC kernel and its dependencies, added as a separate boot entry.") };
    sec("Fortnite and Easy Anti-Cheat", vec![info("eac_i", title, how, vec![("actions", json!([actl("eac", "Set up")]))])],
        if os == O::OMARCHY { "Part of the full setup. Use this if it was skipped for a BIOS setting. Don't use Omarchy's own Secure Boot setup with it: that drops the CachyOS kernel." }
        else { "It asks before it changes Secure Boot keys. Your normal kernel stays the default." }, vec![])
}

fn cursor_section() -> Value {
    let cur = O::current(&C::load_config());
    let on = TW::cursor_in_use(&cur);
    sec("Cursor", vec![info("cur", "Omarchy cursor", if on { "In use" } else if TW::cursor_installed() { "Installed, not in use" } else { "Not installed" },
        vec![("icon", json!("input-mouse-symbolic")), ("actions", json!([act("cursor", Some(if on { "Apply again" } else { "Use Omarchy cursor" }), None, if on { None } else { Some("primary") }, None, true)]))])],
        "Omarchy's default cursor: Adwaita, size 24. Installs it if missing (official repos), sets it for this setup and for GTK apps.", vec![])
}

fn has_cachy_repos() -> bool { std::fs::read_to_string("/etc/pacman.conf").map(|t| t.lines().any(|l| l.starts_with("[cachyos"))).unwrap_or(false) }

const DEFAULT_ON: [&str; 6] = ["gaming", "scheduler", "perf", "swap", "shader", "vrr"];

/// Which of the two setups is picked (shared by Tweaks and Set up this PC, remembered).
fn with_kernel(cfg: &C::Cfg) -> bool { cfg.get("tweaks_kernel").map(py::truthy).unwrap_or(true) }
fn setup_choice(rid: &str, cfg: &C::Cfg) -> Value {
    choice(rid, "Performance setup", &TW::SETUPS.iter().map(|x| x.to_string()).collect::<Vec<_>>(), if with_kernel(cfg) { 0 } else { 1 },
        if with_kernel(cfg) { "Includes the CachyOS kernel and Fortnite's EAC kernel" } else { "Everything else, with your current kernel and boot setup left alone" }, true, None, None)
}

pub struct Tweaks { d: Map<String, Value>, folio_busy: bool }
impl Tweaks { pub fn new() -> Self { Tweaks { d: Map::new(), folio_busy: false } } }
impl Page for Tweaks {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let cfg = C::load_config();
        let (det, sure, why) = O::detect();
        let cur = O::current(&cfg);
        let head = info("det", &format!("Detected: {}", O::label(det)), &format!("{}{}", why, if sure != "sure" { " (best guess)" } else { "" }), vec![("icon", json!("computer-symbolic"))]);
        let desc = "Performance setup for your OS, run in one go: enter your password once and it does the rest in a terminal window, with a log and a summary.";
        if cur != O::OMARCHY {
            let msg = if cur == O::BAZZITE { "Bazzite ships its own gaming tuning and updates as a whole image; changing it by hand isn't supported. Nothing to add." }
                      else { "CachyOS already ships this tuning (repos, kernel, schedulers, zram). Nothing to add." };
            let mut v_ = vec![sec("Tweaks", vec![head, note("none", &format!("No tweaks for {}", O::label(&cur)), msg, false, None)], desc, vec![])];
            if cur != O::BAZZITE { v_.push(eac_section(&cur)); }
            return v_;
        }
        let mut out = vec![sec("Tweaks", vec![head], desc, vec![])];
        if det != O::OMARCHY {
            out.push(sec0("", vec![note("notomarchy", "This doesn't look like Omarchy", &format!("Hyprsidius detected {}. These tweaks change pacman's repos and system services, made for Omarchy only.", O::label(det)), true, None),
                                   switch("sure", "Run them anyway", py::truthy(&v(&self.d, "sure", json!(false))), "", true)]));
        }
        if crate::resume::pending() {
            out.push(sec0("", vec![note("resume_n", "Setup waiting to continue", "It stopped so you could change BIOS settings. It opens by itself after the next login, or continue now.", false,
                                        Some(vec![actp("resume", "Continue setup"), actl("forget", "Forget it")]))]));
        }
        let kern = with_kernel(&cfg);
        let mut rows: Vec<Value> = vec![setup_choice("which", &cfg)];
        rows.extend(TW::TWEAKS.iter().filter(|t| kern || !TW::KERNEL_KEYS.contains(&t.0)).map(|(k, t, dd)| check(&format!("tw:{}", k), t, py::truthy(&v(&self.d, &format!("tw:{}", k), json!(DEFAULT_ON.contains(k)))), dd, true, None, None)));
        rows.push(choice("sched", "Scheduler at boot", &TW::SCHED_MODES.iter().map(|x| x.1.to_string()).collect::<Vec<_>>(), py::int(&v(&self.d, "sched", json!(0))), "", true, None, None));
        rows.push(note("lo", "Steam launch option", "After the tweaks, set each game's launch option to game-performance %command% (Steam > game > Properties). It holds performance mode while the game runs.", false, None));
        rows.push(buttons("tb", vec![bi("copylo", "Copy launch option", None), bi("run", "Set up performance stack", Some("primary"))]));
        out.push(sec("CachyOS performance stack", rows, "From your cachyos-on-omarchy guide. One click, one password, one reboot at the end. Installs what it needs and takes a snapshot first.", vec![]));
        out.push(eac_section(&cur));
        let (st, detail) = TW::folio_state();
        if st != "missing" {
            let mut acts_ = vec![];
            if st == "needed" || st == "built" {
                acts_.push(act("folio", Some(if self.folio_busy { "Checking…" } else if st == "needed" { "Apply the fix" } else { "Rebuild" }), None, if st == "needed" { Some("primary") } else { None }, None, !self.folio_busy));
            }
            let title = match st { "needed" => "Needs the fix", "ok" => "Not needed", _ => "Fix in place" };
            out.push(sec("Folio: mount drives from the sidebar", vec![info("folio_st", title, &detail, vec![("icon", json!("drive-harddisk-symbolic")), ("actions", json!(acts_))])],
                "Folio before 0.8.5 only shows drives that are already mounted. This builds the newest Folio release and installs it over Omarchy's package. A newer Omarchy package replaces it on a normal update.", vec![]));
        }
        out.push(sec("Undo", vec![switch("repos", "Also remove the CachyOS repos", py::truthy(&v(&self.d, "repos", json!(has_cachy_repos()))), "Goes back to Arch builds of every package (a big download, like the first run)", true),
                                  buttons("ub", vec![bi("undo", "Undo tweaks", Some("danger"))])],
            "Turns the scheduler, zram, zswap, shader cache, VRR, ananicy and CachyOS kernel changes back. Other packages stay. Takes a snapshot first.", vec![]));
        out.push(cursor_section());
        out
    }
    fn act(&mut self, cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        Some(match rid {
            "run" => {
                let (det, _, _) = O::detect();
                if det != O::OMARCHY && !py::truthy(&v(&self.d, "sure", json!(false))) { return Some(toast_quiet("Turn on “Run them anyway” first")); }
                let kern = with_kernel(&C::load_config());
                let sel: Vec<&str> = TW::TWEAKS.iter().map(|t| t.0).filter(|k| (kern || !TW::KERNEL_KEYS.contains(k)) && py::truthy(&v(&self.d, &format!("tw:{}", k), json!(DEFAULT_ON.contains(k))))).collect();
                if sel.is_empty() { return Some(toast_quiet("Nothing ticked")); }
                let term = TW::run(&sel, TW::SCHED_MODES[py::int(&v(&self.d, "sched", json!(0))) as usize].0);
                toast_quiet(match term { Some(t) => format!("Running in {}. Enter your password there.", t), None => "No terminal found. Install kitty or foot.".into() })
            }
            "which" => { save_kv(vec![("tweaks_kernel", json!(py::int(value) == 0))]); ok() }
            "resume" => in_term(crate::resume::run(), "Continuing"),
            "forget" => { crate::resume::clear(); ok() }
            "eac" => { let t = TW::eac_run(&O::current(&C::load_config())); in_term(t, "Setting up Easy Anti-Cheat") }
            "copylo" => res_kw(Some("Copied: game-performance %command%".into()), false, vec![("copy", json!("game-performance %command%"))]),
            "folio" => {
                self.folio_busy = true;
                cx.bg("tweaks", TW::folio_latest_tag, |p, cx, tag| {
                    p.as_any().downcast_mut::<Tweaks>().unwrap().folio_busy = false;
                    let t = TW::folio_run(&tag);
                    cx.toast(match t { Some(t) => format!("Building Folio {} in {}. Enter your password there.", tag, t), None => "No terminal found".into() });
                    cx.dirty("tweaks");
                });
                ok()
            }
            "undo" => {
                let repos = py::truthy(&v(&self.d, "repos", json!(has_cachy_repos())));
                if !yes(value) {
                    return Some(confirm("undo", "Undo the tweaks?", &format!("Runs in a terminal and asks for your password once.{}", if repos { "\nThe CachyOS repos are removed too and packages go back to Arch builds." } else { "" }),
                                        Confirm { ok: "Undo tweaks", danger: true, value: json!("yes"), ..Default::default() }));
                }
                in_term(TW::run_undo(repos), "Undoing")
            }
            "cursor" => { let t = TW::cursor_apply(&O::current(&C::load_config())); cx.job(); in_term(t, "Setting the cursor") }
            _ => return None,
        })
    }
}

// ================================================================ System
pub struct System { d: Map<String, Value> }
impl System { pub fn new() -> Self { System { d: Map::new() } } }
fn save_kv(kv: Vec<(&str, Value)>) -> C::Cfg {
    let mut c = C::load_config();
    for (k, v) in kv { c.insert(k.into(), v); }
    let _ = C::save_config(&c);
    c
}
fn auto_tray() -> std::path::PathBuf { paths::xdg_config().join("autostart/hyprsidius-tray.desktop") }

impl Page for System {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let cfg = C::load_config();
        let c = Value::Object(cfg.clone());
        let os = O::current(&cfg);
        let mut rows: Vec<Value> = TW::newpc_plan(&os).into_iter().map(|k| { let (t, s) = TW::newpc_step(k); check(&format!("np:{}", k), t, py::truthy(&v(&self.d, &format!("np:{}", k), json!(true))), s, true, None, None) }).collect();
        if rows.iter().any(|r| r["id"] == "np:tweaks") { rows.insert(1, setup_choice("which", &cfg)); }
        rows.push(buttons("npb", vec![bi("setup", "Set up this PC", Some("primary"))]));
        let mut out = vec![sec("Set up this PC", rows, &format!("Everything Hyprsidius installs for {}, in the right order, in one terminal with one password prompt. Steps already done are skipped.", O::label(&os)), vec![])];
        let m = c.get("usb_replug_method").map(py::s).unwrap_or("auto".into());
        let mi = U::METHODS.iter().position(|x| x.0 == m).unwrap_or(0) as i64;
        let mut rows = vec![spin("u_secs", "Seconds unplugged", c.get("usb_replug_seconds").map(py::float).unwrap_or(3.0), 1.0, 10.0, 1.0, 0, "", true, Some("s")),
            choice("u_method", "How", &U::METHODS.iter().map(|x| x.1.to_string()).collect::<Vec<_>>(), mi, "", true, None, None),
            switch("u_audio", "Refresh the audio afterwards", c.get("usb_replug_audio").map(py::truthy).unwrap_or(true), "Restarts WirePlumber so the dongle starts fresh, then moves apps (Discord too) back to it. Volume and default devices are kept", true)];
        if !U::uhubctl_installed() {
            rows.push(note("uhub", "uhubctl isn't installed", "Without it Hyprsidius can't cut a port's power, which is the closest thing to pulling the plug. Resetting the controllers is used instead", false,
                           if U::uhubctl_script().is_empty() { None } else { Some(vec![actl("uhubget", "Install")]) }));
        }
        rows.push(info("now", "Replug now", if U::helper_current() { "No password" } else { "Asks for your password" }, vec![("actions", json!([actp("replug", "Replug USB")]))]));
        rows.push(switch("u_login", "Replug after every login", U::autostart_on(), "Runs once, a few seconds after you log in. Sets up a small helper so it needs no password (asks once now).", true));
        rows.push(entry("u_key", "Keyboard shortcut", &gs(&c, "usb_replug_key"), "Empty for none", "", true, Some("Set"), true));
        out.push(sec("Replug USB", rows, "Disconnects every USB device for a few seconds and connects them again, like pulling the plugs. Fixes a USB audio dongle that comes up quiet after a shutdown. Your keyboard and mouse stop for those seconds. Ports with a USB drive on them are skipped.", vec![]));
        let (det, sure, why) = O::detect();
        let manual = py::truthy(&v(&self.d, "manual", json!(py::truthy(c.get("os_override").unwrap_or(&Value::Null)))));
        let sel = if manual { py::int(&v(&self.d, "os", json!(O::ORDER.iter().position(|x| *x == os).unwrap_or(0)))) as usize } else { O::ORDER.iter().position(|x| *x == det).unwrap_or(0) };
        let chosen = if manual { O::ORDER[sel] } else { "" };
        let mut rows = vec![info("det", &format!("Detected: {}", O::label(det)), &format!("{}{}", why, if sure != "sure" { " (best guess)" } else { "" }), vec![("icon", json!("computer-symbolic"))]),
            switch("manual", "Choose it myself", manual, "Only if detection is wrong. Pages for the wrong setup can change things your system doesn't use, or break them.", true),
            choice("os", "Setup", &O::ORDER.iter().map(|k| O::label(k).to_string()).collect::<Vec<_>>(), sel as i64, "", manual, None, None)];
        if !chosen.is_empty() && chosen != det { rows.push(note("osw", "Not what was detected", "Hyprsidius restarts with the pages for this setup.", true, None)); }
        let ov = c.get("os_override").filter(|x| py::truthy(x)).map(py::s).unwrap_or_default();
        rows.push(buttons("osb", vec![bie("osapply", "Apply and restart", Some("primary"), chosen != ov)]));
        out.push(sec("Your setup", rows, "Hyprsidius shows only the pages that fit your OS and desktop.", vec![]));
        if O::is_kde(&os) {
            out.push(sec0("Hyprsidius", vec![
                switch("ktray", "Tray icon", sys::tray_pid().is_some() || auto_tray().exists(), "In the system tray, and started when you log in", true),
                info("ver", &format!("Version {}", paths::VERSION), "Your settings are kept when you update", vec![("actions", json!([actl("updates", "Check for updates")]))]),
            ]));
        }
        out
    }
    fn act(&mut self, cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        let sync = |c: &C::Cfg| { if O::is_hyprland(&O::current(c)) && paths::rules_file().exists() { rules::sync_rules(c, false); true } else { false } };
        Some(match rid {
            "setup" => {
                let cfg = C::load_config();
                let os = O::current(&cfg);
                let mut keys: Vec<&str> = TW::newpc_plan(&os).into_iter().filter(|k| py::truthy(&v(&self.d, &format!("np:{}", k), json!(true)))).collect();
                if keys.is_empty() { return Some(toast_quiet("Nothing ticked")); }
                if !with_kernel(&cfg) { keys.push(TW::NO_KERNEL); }
                if O::overridden(&cfg) { return Some(toast_quiet(format!("Pages are set to {} by hand. Switch back to the detected setup first", O::label(&os)))); }
                let t = TW::newpc_run(&os, &keys);
                cx.job();
                toast_quiet(match t { Some(t) => format!("Setting up in {}. Enter your password there.", t), None => "No terminal found".into() })
            }
            "which" => { save_kv(vec![("tweaks_kernel", json!(py::int(value) == 0))]); ok() }
            "u_secs" => { save_kv(vec![("usb_replug_seconds", json!(py::int(value)))]); quiet() }
            "u_method" => { save_kv(vec![("usb_replug_method", json!(U::METHODS[py::int(value) as usize].0))]); quiet() }
            "u_audio" => { save_kv(vec![("usb_replug_audio", json!(py::truthy(value)))]); quiet() }
            "uhubget" => { let t = sys::run_in_terminal(&format!("{}; echo; read -r -p 'Press Enter to close. ' _", U::uhubctl_script())); cx.job(); in_term(t, "Installing") }
            "replug" => {
                let c = cv();
                let (_, msg) = U::replug(c.get("usb_replug_seconds").map(py::int).unwrap_or(3), Some(&c.get("usb_replug_method").map(py::s).unwrap_or("auto".into())),
                                         Some(c.get("usb_replug_audio").map(py::truthy).unwrap_or(true)));
                toast_quiet(msg)
            }
            "u_login" => {
                let on = py::truthy(value);
                let (okk, msg) = U::set_auto(on, cv().get("usb_replug_seconds").map(py::int).unwrap_or(3), 6);
                let c = save_kv(vec![("usb_replug_login", json!(on && okk))]);
                sync(&c);
                toast(msg)
            }
            "u_key" => {
                let k = py::s(value).split('+').map(|p| p.trim().to_uppercase()).filter(|p| !p.is_empty()).collect::<Vec<_>>().join(" + ");
                let c = save_kv(vec![("usb_replug_key", json!(k))]);
                if O::is_hyprland(&O::current(&c)) {
                    if sync(&c) { return Some(toast(if k.is_empty() { "Shortcut removed".into() } else { format!("Replug USB on {}", k) })); }
                    return Some(toast("Saved. Turn on Hyprland integration in Settings for it to work"));
                }
                U::set_kde_shortcut(if k.is_empty() { None } else { Some(&k) });
                toast(format!("{}. Active after your next login", if k.is_empty() { "Shortcut removed".into() } else { format!("Replug USB on {}", U::kde_key(&k)) }))
            }
            "osapply" => {
                let cfg = C::load_config();
                let manual = py::truthy(&v(&self.d, "manual", json!(py::truthy(cfg.get("os_override").unwrap_or(&Value::Null)))));
                let cur = O::current(&cfg);
                let ov = if manual { O::ORDER[py::int(&v(&self.d, "os", json!(O::ORDER.iter().position(|x| *x == cur).unwrap_or(0)))) as usize] } else { "" };
                save_kv(vec![("os_override", json!(ov))]);
                res_kw(None, false, vec![("relaunch", json!(true))])
            }
            "ktray" => {
                let on = py::truthy(value);
                save_kv(vec![("tray", json!(on))]);
                let f = auto_tray();
                if on {
                    let _ = std::fs::create_dir_all(f.parent().unwrap());
                    let _ = std::fs::write(&f, format!("[Desktop Entry]\nType=Application\nName=Hyprsidius tray\nExec={} --tray\nIcon=dev.ptdev.Hyprsidius\nNoDisplay=true\nX-GNOME-Autostart-enabled=true\n", paths::bin().to_string_lossy()));
                    sys::start_tray();
                } else { let _ = std::fs::remove_file(&f); sys::stop_tray(); }
                ok()
            }
            "updates" => { cx.check_updates = true; quiet() }
            _ => return None,
        })
    }
}

// ================================================================ Settings
#[derive(Clone, PartialEq)]
enum TcEdit { New, At(usize) }
pub struct Settings { d: Map<String, Value>, tray_cmd: Option<TcEdit> }
impl Settings { pub fn new() -> Self { Settings { d: Map::new(), tray_cmd: None } } }

impl Settings {
    fn tray_editor(&self, c: &Value) -> Vec<Value> {
        let ind = || vec![("indent", json!(1))];
        vec![with(entry("tc_name", "Menu label", &py::s(&v(&self.d, "tc_name", json!(gs(c, "name")))), "", "", true, None, false), ind()),
             with(entry("tc_cmd", "Command", &py::s(&v(&self.d, "tc_cmd", json!(gs(c, "command")))), "", "", true, None, false), ind()),
             with(switch("tc_term", "Run in a terminal", py::truthy(&v(&self.d, "tc_term", c.get("terminal").cloned().unwrap_or(json!(true)))), "Needed for sudo password prompts", true), ind()),
             with(buttons("tcb", vec![bi("tccancel", "Cancel", None), bi("tcsave", "Save", Some("primary"))]), ind())]
    }
    fn tray_commands(&self, cfg: &C::Cfg) -> Value {
        let cmds = sys::tray_commands(cfg);
        let mut rows = vec![];
        for (i, c) in cmds.iter().enumerate() {
            if self.tray_cmd == Some(TcEdit::At(i)) { rows.extend(self.tray_editor(c)); continue; }
            let name = Some(gs(c, "name")).filter(|s| !s.is_empty()).unwrap_or_else(|| gs(c, "command"));
            rows.push(info(&format!("tc:{}", i), &name, &format!("{}{}", gs(c, "command"), if c.get("terminal").map(py::truthy).unwrap_or(true) { "  · in a terminal" } else { "" }),
                vec![("mono", json!(true)), ("actions", json!([acti(&format!("tcedit:{}", i), "document-edit-symbolic", "Edit"), acti(&format!("tcdel:{}", i), "user-trash-symbolic", "Remove")]))]));
        }
        if self.tray_cmd == Some(TcEdit::New) { rows.extend(self.tray_editor(&json!({"name": "", "command": "", "terminal": true}))); }
        if rows.is_empty() { rows.push(info("tcnone", "No commands yet", "", vec![])); }
        sec("Tray menu commands", rows, "Your own commands at the top of the tray icon's right-click menu. Commands that use sudo or print output should run in a terminal.", vec![actp("tcadd", "Add")])
    }
    fn tc_reset(&mut self) { self.tray_cmd = None; for k in ["tc_name", "tc_cmd", "tc_term"] { self.d.remove(k); } }
}

fn ticon(st: &str) -> String {
    let d = paths::app_dir().join("icons");
    let name = misc::tray_icon(st);
    let png = d.join("tray").join(format!("{}-32.png", name));
    if png.exists() { png.to_string_lossy().into_owned() } else { d.join(format!("{}.svg", name)).to_string_lossy().into_owned() }
}

impl Page for Settings {
    fn live(&self) -> u64 { 3 }
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let cfg = C::load_config();
        let c = Value::Object(cfg.clone());
        let running = sys::daemon_pid().is_some();
        let styles: Vec<&str> = misc::TRAY_STYLES.iter().map(|x| x.0).collect();
        let tray_on = sys::tray_pid().is_some() || gb(&c, "tray");
        let lua = paths::lua_conf().exists();
        let cur_style = misc::tray_style(&c.get("tray_style").map(py::s).unwrap_or_default());
        let mut out = vec![sec0("Service", vec![
            switch("svc", "Background service", running, if running { "Running · applies layouts when apps float, move workspace or open" } else { "Stopped · applies layouts when apps float, move workspace or open" }, true),
            switch("auto", "Start with Hyprland", sys::has_autostart(), &format!("Adds a startup line to {}", tilde(&sys::conf_file().to_string_lossy())), true),
            switch("native", "Hyprland integration", rules::has_rules_include(false), if lua { "Needed for instant placement, shortcuts, borders and monitor settings. Adds one line to ~/.config/hypr/hyprland.lua" } else { "Needs a Lua config (Hyprland 0.55+)" }, lua),
            switch("float", "Open Hyprsidius as a floating window", c.get("float_self").map(py::truthy).unwrap_or(true), "Centred and floating above your other windows, like Noctalia's settings", true),
            switch("tray", "Tray icon", tray_on, "", true),
            with(choice("tstyle", "Tray icon style", &misc::TRAY_STYLES.iter().map(|x| x.1.to_string()).collect::<Vec<_>>(), styles.iter().position(|x| *x == cur_style).unwrap_or(0) as i64, "", tray_on, None, None),
                 vec![("icons", json!(styles.iter().map(|s| ticon(s)).collect::<Vec<_>>())), ("icon", json!(ticon(cur_style)))]),
        ])];
        out.push(self.tray_commands(&cfg));
        let b = c.get("binds").cloned().unwrap_or(json!({}));
        out.push(sec("Shortcuts", vec![
            entry("b_save", "Save focused window layout", &py::s(&v(&self.d, "b_save", json!(gs(&b, "save_active")))), "None", "", true, None, true),
            entry("b_apply", "Restore focused window layout", &py::s(&v(&self.d, "b_apply", json!(gs(&b, "apply_active")))), "None", "", true, None, true),
            entry("b_scene", "Save current workspace as a scene", &py::s(&v(&self.d, "b_scene", json!(gs(&b, "scene_save")))), "None", "", true, None, true),
        ], "Press Record and a combination, or type one like SUPER + ALT + S. Leave a field empty to turn that shortcut off.", vec![actp("bsave", "Save")]));
        out.push(sec("Back up and restore", vec![buttons("bk", vec![bi("import", "Import…", None), bi("export", "Export…", Some("primary"))])],
            "Export everything Hyprsidius manages (window rules, scenes, monitors, workspaces, keybinds, looks, power, mouse) plus your default apps to one file, then import it on another setup. Importing keeps a backup of what it replaces.", vec![]));
        let bd = paths::backup_dir();
        let n = std::fs::read_dir(&bd).map(|r| r.flatten().filter(|e| { let n = e.file_name().to_string_lossy().into_owned(); n.starts_with("sizes-") && n.ends_with(".json") }).count()).unwrap_or(0);
        out.push(sec0("About", vec![
            info("about", "Hyprsidius", &format!("Version {} · github.com/asidius/hyprsidius", paths::VERSION), vec![("icon", json!("dev.ptdev.Hyprsidius")), ("actions", json!([actl("updates", "Check for updates")]))]),
            info("file", "Settings file", &tilde(&paths::config_file().to_string_lossy()), vec![]),
            info("backups", "Settings backups", &format!("{} kept in {}, made before every upgrade", n, tilde(&bd.to_string_lossy())), vec![]),
        ]));
        out
    }

    fn act(&mut self, cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        let on = py::truthy(value);
        Some(match h(rid).as_str() {
            "svc" => { if on { sys::start_daemon() } else { sys::stop_daemon() } cx.later("settings", 700, |_, cx| cx.dirty("settings")); quiet() }
            "auto" => match sys::set_autostart(on) { Ok(()) => toast(if on { "Starts with Hyprland" } else { "Won't start with Hyprland" }),
                Err(e) => toast(format!("Could not edit {}: {}", sys::conf_file().file_name().unwrap().to_string_lossy(), e)) },
            "native" => match rules::set_rules_include(on) {
                Ok(()) => { let mut c = C::load_config(); c.insert("integration_off".into(), json!(!on)); let _ = C::save_config(&c); toast(if on { "Hyprland integration on" } else { "Hyprland integration off" }) }
                Err(e) => toast(format!("Could not edit hyprland.lua: {}", e)) },
            "float" => {
                let mut c = C::load_config();
                c.insert("float_self".into(), json!(on));
                let _ = C::save_config(&c);
                if paths::lua_conf().exists() && rules::has_rules_include(false) { rules::sync_rules(&c, false); }
                toast("Applies the next time Hyprsidius opens")
            }
            "tray" => {
                if on && !crate::hooks::watcher_present() { return Some(toast("Your bar isn't showing a tray. Add Noctalia's Tray widget to the bar, then try again.")); }
                save_kv(vec![("tray", json!(on))]);
                if on { sys::start_tray() } else { sys::stop_tray() }
                ok()
            }
            "tstyle" => { save_kv(vec![("tray_style", json!(misc::TRAY_STYLES[py::int(value) as usize].0))]); ok() }
            "tcadd" => { self.tc_reset(); self.tray_cmd = Some(TcEdit::New); ok() }
            "tcedit" => { self.tc_reset(); self.tray_cmd = Some(TcEdit::At(argi(rid))); ok() }
            "tccancel" => { self.tc_reset(); ok() }
            "tcsave" => {
                let mut c = C::load_config();
                let mut cmds = sys::tray_commands(&c);
                let cur = match self.tray_cmd { Some(TcEdit::At(i)) => cmds.get(i).cloned().unwrap_or(json!({})), _ => json!({"name": "", "command": "", "terminal": true}) };
                let item = json!({"name": py::s(&v(&self.d, "tc_name", json!(gs(&cur, "name")))).trim(), "command": py::s(&v(&self.d, "tc_cmd", json!(gs(&cur, "command")))).trim(),
                                  "terminal": py::truthy(&v(&self.d, "tc_term", cur.get("terminal").cloned().unwrap_or(json!(true))))});
                if gs(&item, "command").is_empty() { return Some(toast_quiet("Enter a command")); }
                match self.tray_cmd { Some(TcEdit::At(i)) if i < cmds.len() => cmds[i] = item, _ => cmds.push(item) }
                c.insert("tray_commands".into(), Value::Array(cmds));
                let _ = C::save_config(&c);
                self.tc_reset();
                toast("Saved to the tray menu")
            }
            "tcdel" => {
                let mut c = C::load_config();
                let mut cmds = sys::tray_commands(&c);
                let i = argi(rid);
                if i < cmds.len() { cmds.remove(i); }
                c.insert("tray_commands".into(), Value::Array(cmds));
                let _ = C::save_config(&c);
                self.tc_reset();
                toast("Removed from the tray menu")
            }
            "bsave" => {
                let mut c = C::load_config();
                let b = c.get("binds").cloned().unwrap_or(json!({}));
                c.insert("binds".into(), json!({"save_active": py::s(&v(&self.d, "b_save", json!(gs(&b, "save_active")))).trim(),
                    "apply_active": py::s(&v(&self.d, "b_apply", json!(gs(&b, "apply_active")))).trim(), "scene_save": py::s(&v(&self.d, "b_scene", json!(gs(&b, "scene_save")))).trim()}));
                for k in ["b_save", "b_apply", "b_scene"] { self.d.remove(k); }
                res(commit(&c, Some("Shortcuts saved")))
            }
            "b_save" | "b_apply" | "b_scene" | "tc_name" | "tc_cmd" => { self.d.insert(rid.into(), value.clone()); quiet() }
            "export" => match value { Value::String(p) if !p.is_empty() => match misc::export_bundle(p) {
                    Ok(_) => toast_quiet(format!("Exported to {}", std::path::Path::new(p).file_name().unwrap().to_string_lossy())),
                    Err(e) => toast_quiet(format!("Couldn't export: {}", e)) },
                _ => pick("export", "Export Hyprsidius settings", &["Hyprsidius settings (*.json)"], true,
                          &format!("hyprsidius-settings-{}.json", sys::run_out(&["date", "+%Y-%m-%d"]).unwrap_or_default().trim()), None) },
            "import" => match value { Value::String(p) if !p.is_empty() => match misc::import_bundle(p) {
                    Ok(s) => {
                        commit(&C::load_config(), None);
                        let mut msg = format!("Imported {} window rules, {} scenes, {} keybinds and {} default apps", py::s(&s["rules"]), py::s(&s["scenes"]), py::s(&s["keybinds"]), py::s(&s["defaults"]));
                        let sk: Vec<String> = s.get("skipped_apps").and_then(|v| v.as_array()).map(|a| a.iter().take(4).map(|x| py::s(x).trim_end_matches(".desktop").to_string()).collect()).unwrap_or_default();
                        if !sk.is_empty() { msg += &format!(" · not installed here: {}", sk.join(", ")); }
                        cx.dirty("");
                        toast(msg)
                    }
                    Err(e) => toast_quiet(format!("Couldn't import: {}", e)) },
                _ => pick("import", "Import Hyprsidius settings", &["Hyprsidius settings (*.json)"], false, "", None) },
            "updates" => { cx.check_updates = true; quiet() }
            _ => return None,
        })
    }
}

// ================================================================ Noir Glass (KDE)
pub struct NoirGlass { d: Map<String, Value> }
impl NoirGlass { pub fn new() -> Self { NoirGlass { d: Map::new() } } }
const BKEYS: [&str; 7] = ["active_color", "active_alpha", "active_width", "inactive_color", "inactive_alpha", "inactive_width", "radius"];
impl NoirGlass {
    fn merged(&self) -> Value {
        let mut b = kde::borders_current();
        for (k, val) in &self.d { if let Some(x) = k.strip_prefix("bd_") { b[x] = val.clone(); } }
        b
    }
    fn values(&self) -> Value {
        let b = self.merged();
        let mut out = Map::new();
        for k in BKEYS { out.insert(k.into(), if k.ends_with("color") { json!(py::s(&b[k]).chars().take(7).collect::<String>()) } else { json!(py::int(&b[k])) }); }
        out.insert("follow_wallpaper".into(), json!(cv().get("kde_borders").map(|k| gb(k, "follow_wallpaper")).unwrap_or(false)));
        Value::Object(out)
    }
}
impl Page for NoirGlass {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let cur = O::current(&C::load_config());
        let bz = cur == O::BAZZITE;
        let ed = if bz { "Bazzite" } else { "CachyOS KDE" };
        let inst = kde::noirglass_installed();
        let ver = kde::theme_version(&kde::theme_dir(&cur));
        let imported = kde::is_imported(&cur);
        let mut rows = vec![info("st", if inst { "Installed" } else { "Not installed" }, "Log out and back in after installing or removing it", vec![("icon", json!("color-select-symbolic|preferences-desktop-appearance-symbolic"))])];
        if bz { rows.push(note("bz", "Bazzite takes two runs", "System packages are layered with rpm-ostree. Install, reboot, then press Install again: the second run switches the blur and corner effects on.", false, None)); }
        let dv = |k: &str| py::truthy(&v(&self.d, k, json!(true)));
        let ice = py::int(&v(&self.d, "look", json!(if kde::blackice_installed() { 1 } else { 0 }))) == 1;
        rows.push(choice("look", "Theme", &strs(&["Noir Glass", "Black ICE"]), if ice { 1 } else { 0 }, "Black ICE is Noir Glass in teal and near-black. Press Install to apply", true, None, None));
        rows.push(switch("panels", "Set up the panels", dv("panels"), "Top bar and floating dock. Off keeps your panels and widgets", true));
        rows.push(switch("lock", "Noir Glass lock screen", dv("lock"), "Smooth blurred lock screen. Off keeps KDE's own", true));
        rows.push(switch("login", "Theme the login screen", dv("login"), "Asks for your password in the terminal", true));
        rows.push(switch("pkgs", "Install the packages it needs", dv("pkgs"), &format!("Kvantum, kitty, the KWin effects, fonts, cursor{}", if bz { " (rpm-ostree + Homebrew)" } else { " (pacman + AUR)" }), true));
        let mut a = vec![actl("zip", "Load zip…")];
        if imported { a.push(actl("bundled", "Use bundled")); }
        rows.push(info("ver", "Theme version", &if imported { format!("{}, loaded from your zip", ver) } else { format!("{}, bundled with Hyprsidius. Load a newer zip when you have one", ver) }, vec![("actions", json!(a))]));
        let mut bar = vec![];
        if inst { bar.push(bi("remove", "Remove", None)); }
        bar.push(bi("install", if inst { "Reinstall" } else { "Install" }, Some("primary")));
        rows.push(buttons("b", bar));
        let mut out = vec![sec(&format!("Noir Glass {} · {} edition", ver, ed), rows, "Monochrome frosted-glass rice for KDE Plasma 6: colours, Kvantum style, frosted titlebars, Better Blur DX, rounded corners with outlines, panels, lock and login screen, kitty, fish, Starship, fastfetch.", vec![])];
        let b = self.merged();
        let follow = cv().get("kde_borders").map(|k| gb(k, "follow_wallpaper")).unwrap_or(false);
        out.push(sec("Window borders", vec![
            colour("bd_active_color", "Focused window colour", &py::s(&b["active_color"]), "", true, false),
            spin("bd_active_width", "Focused window thickness", py::float(&b["active_width"]), 0.0, 8.0, 1.0, 0, "", true, Some("px")),
            spin("bd_active_alpha", "Focused window opacity", py::float(&b["active_alpha"]), 0.0, 255.0, 1.0, 0, "0 hidden, 255 solid", true, None),
            colour("bd_inactive_color", "Other windows colour", &py::s(&b["inactive_color"]), "", true, false),
            spin("bd_inactive_width", "Other windows thickness", py::float(&b["inactive_width"]), 0.0, 8.0, 1.0, 0, "", true, Some("px")),
            spin("bd_inactive_alpha", "Other windows opacity", py::float(&b["inactive_alpha"]), 0.0, 255.0, 1.0, 0, "", true, None),
            spin("bd_radius", "Corner radius", py::float(&b["radius"]), 0.0, 30.0, 1.0, 0, "", true, Some("px")),
            switch("follow", "Colours follow the wallpaper", follow, "Takes the outline colours from your desktop wallpaper, and again every time you change it", true),
            buttons("bb", vec![bi("bdef", "Noir Glass defaults", None), bi("bwall", "Use wallpaper colours", None), bi("bapply", "Apply", Some("primary"))]),
        ], "The outline drawn by the Rounded Corners effect that Noir Glass uses.", vec![]));
        out
    }
    fn act(&mut self, cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        let cur = O::current(&C::load_config());
        Some(match rid {
            "install" => {
                let dv = |k: &str| py::truthy(&v(&self.d, k, json!(true)));
                let ice = py::int(&v(&self.d, "look", json!(if kde::blackice_installed() { 1 } else { 0 }))) == 1;
                let t = kde::install_look(&cur, ice, dv("panels"), dv("lock"), dv("login"), dv("pkgs"));
                cx.job();
                in_term(t, "Installing")
            }
            "remove" => { let t = kde::uninstall_noirglass(&cur); cx.job(); in_term(t, "Removing") }
            "zip" => match value { Value::String(p) if !p.is_empty() => toast(kde::import_zip(p, &cur).1),
                                   _ => pick("zip", "Choose a Noir Glass zip", &["Zip files (*.zip)"], false, "", None) },
            "bundled" => { kde::drop_import(&cur); toast("Back to the bundled version") }
            "bapply" => { let (_, msg) = kde::apply_borders(&self.values()); self.d.retain(|k, _| !k.starts_with("bd_")); toast(msg) }
            "bwall" => match kde::borders_from_wallpaper(Some(&self.values())) {
                None => toast_quiet("Couldn't read the wallpaper's colours"),
                Some(w) => { self.d.insert("bd_active_color".into(), w["active_color"].clone()); self.d.insert("bd_inactive_color".into(), w["inactive_color"].clone());
                             toast("Colours taken from the wallpaper. Press Apply to use them") } },
            "bdef" => { for (k, val) in kde::border_defaults().as_object().unwrap() { if k != "follow_wallpaper" { self.d.insert(format!("bd_{}", k), val.clone()); } } ok() }
            "follow" => { let (_, msg) = kde::set_follow_wallpaper(py::truthy(value)); self.d.remove("bd_active_color"); self.d.remove("bd_inactive_color"); toast(msg) }
            _ => return None,
        })
    }
}

// ================================================================ Omarchy bar (CachyOS Hyprland)
pub struct OmarchyShell { d: Map<String, Value>, busy: bool, names: Vec<String> }
impl OmarchyShell { pub fn new() -> Self { OmarchyShell { d: Map::new(), busy: false, names: vec![] } } }
impl OmarchyShell {
    fn pick_theme(&self) -> String {
        let cur = S::theme_name().unwrap_or_default();
        if self.names.is_empty() { return String::new(); }
        let i = py::int(&v(&self.d, "theme", json!(self.names.iter().position(|x| *x == cur).unwrap_or(0)))) as usize;
        self.names.get(i).cloned().unwrap_or_default()
    }
    fn install(&mut self, cx: &mut Cx) -> Value {
        let theme = self.pick_theme();
        self.busy = true;
        cx.bg("omarchyshell", S::latest_tag, move |p, cx, t| {
            p.as_any().downcast_mut::<OmarchyShell>().unwrap().busy = false;
            let okk = S::install(&t, &theme).is_some();
            cx.job();
            cx.toast(if okk { format!("Installing Omarchy {}'s shell in a terminal", t) } else { "No terminal found".into() });
            cx.dirty("omarchyshell");
        });
        toast("Checking Omarchy's latest release…")
    }
}
impl Page for OmarchyShell {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let cfg = C::load_config();
        let (inst, on) = (S::installed(), S::active(&cfg));
        let noct = S::noctalia_packages();
        let tag = S::installed_tag();
        self.names = S::themes();
        let cur = S::theme_name().unwrap_or_default();
        let st = if on && S::shell_running() { "In use" } else if on { "Switched on, not running" } else if inst { "Downloaded, not in use" } else { "Not installed" };
        let mut bar = if on { vec![bi("off", if noct.is_empty() { "Turn off" } else { "Back to Noctalia" }, None), bie("install", "Update", None, !self.busy)] }
                      else { vec![bie("switch", if inst { "Switch to Omarchy's bar" } else { "Install and switch" }, Some("primary"), !self.busy)] };
        if inst { bar.push(bi("uninstall", "Remove", Some("danger"))); }
        let sub = format!("{}{}", tag.map(|t| format!("Omarchy {}", t)).unwrap_or_default(), if cur.is_empty() { String::new() } else { format!(" · theme {}", cur) });
        let opts = if self.names.is_empty() { vec!["None".to_string()] } else { self.names.clone() };
        let mut out = vec![sec("Omarchy's bar and launcher", vec![
            info("st", st, &sub, vec![("icon", json!("view-app-grid-symbolic")), ("busy", json!(self.busy))]),
            choice("theme", "Theme", &opts, py::int(&v(&self.d, "theme", json!(self.names.iter().position(|x| *x == cur).unwrap_or(0)))), "Colours for the bar and menus; your wallpaper stays", true, None, None),
            buttons("b", bar),
        ], "Omarchy's shell in place of Noctalia: the bar, app launcher, Omarchy menu, notifications, OSD, lock screen and background. Downloaded from Omarchy's GitHub releases; Quickshell from Omarchy's package repo. Switching back to Noctalia puts everything as it was.", vec![])];
        out.push(sec("Keys", rules::SHELL_BINDS.iter().enumerate().map(|(i, (key, desc, _))| info(&format!("k{}", i), desc, key, vec![("mono", json!(true))])).collect(),
                     "Your own keybinds in Hyprsidius still win over these.", vec![]));
        let lines = S::noctalia_start_lines();
        let mut sub = noct.join(", ");
        if S::noctalia_running() { sub += " · running"; }
        if !lines.is_empty() { sub += &format!(" · {} start line(s) in your Hyprland config", lines.len()); }
        let mut rows = vec![info("noct", if noct.is_empty() { "Not installed" } else { "Installed" }, &sub,
            vec![("badge", if !noct.is_empty() && !on { json!("Switch first") } else { Value::Null }),
                 ("actions", if !noct.is_empty() && on { json!([act("noctrm", Some("Uninstall Noctalia"), None, Some("danger"), None, true)]) } else { Value::Null })])];
        if on { rows.push(note("idle", "Lock and screen-off times", "Omarchy's shell locks the screen now; the Power page's times are Noctalia's and don't apply while this is on.", false, None)); }
        out.push(sec0("Noctalia", rows));
        out
    }
    fn act(&mut self, cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        Some(match rid {
            "theme" => {
                self.d.insert(rid.into(), value.clone());
                if S::active(&C::load_config()) && Some(self.pick_theme()) != S::theme_name() {
                    return Some(toast(if S::set_theme(&self.pick_theme()) { "Theme set" } else { "Couldn't set that theme" }));
                }
                ok()
            }
            "install" => self.install(cx),
            "switch" => if !yes(value) {
                confirm("switch", "Switch to Omarchy's bar?", "Noctalia's start lines in your Hyprland config are commented out (marked, and a copy of each file is kept) and Noctalia stops. Omarchy's shell keys take over SUPER+SPACE, SUPER+ESCAPE, SUPER+K and others.",
                        Confirm { ok: "Switch", value: json!("yes"), ..Default::default() })
            } else { self.install(cx) },
            "off" => toast(S::switch_off().1),
            "uninstall" => if !yes(value) {
                confirm("uninstall", "Remove Omarchy's shell?", "Switches back to Noctalia (if installed) and deletes the downloaded Omarchy files. Quickshell and the [omarchy] repo line in pacman.conf stay.",
                        Confirm { ok: "Remove", danger: true, value: json!("yes"), ..Default::default() })
            } else { toast(S::uninstall().1) },
            "noctrm" => if !yes(value) {
                confirm("noctrm", "Uninstall Noctalia?", &format!("Removes {} with pacman. Its config files in ~/.config/noctalia stay. You can't switch back to it afterwards without reinstalling.", S::noctalia_packages().join(", ")),
                        Confirm { ok: "Uninstall", danger: true, value: json!("yes"), ..Default::default() })
            } else { let okk = S::remove_noctalia().is_some(); cx.job(); toast_quiet(if okk { "Removing in a terminal" } else { "No terminal found" }) },
            _ => return None,
        })
    }
}

// ---------------------------------------------------------------- Updates
pub struct Updates { d: Map<String, Value>, busy: bool }
impl Updates { pub fn new() -> Self { Updates { d: Map::new(), busy: false } } }

impl Page for Updates {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        use crate::updates as U;
        let cfg = C::load_config();
        let uc = cfg.get("updates").cloned().unwrap_or(Value::Null);
        let g = |k: &str, s: Value| v(&self.d, k, s);
        let (when, items) = match U::load() { Some((t, i)) => (Some(t), i), None => (None, vec![]) };
        let status = if self.busy { "Checking every repo…".to_string() } else { match when {
            None => "Not checked yet".into(),
            Some(t) if items.is_empty() => format!("Everything is up to date · checked {}", U::ago(t)),
            Some(t) => format!("{} update{} · checked {}", items.len(), if items.len() == 1 { "" } else { "s" }, U::ago(t)) } };
        let mut out = vec![sec("Updates", vec![
            info("status", &status, "Compares what's installed with every repo in pacman.conf, so a newer build in a later repo shows up too. Nothing is installed until you press Update.",
                 vec![("icon", json!("software-update-available-symbolic"))]),
        ], "", vec![act("check", Some(if self.busy { "Checking…" } else { "Check now" }), None, None, None, !self.busy),
                    act("updall", Some("Update everything"), None, Some("primary"), None, !items.is_empty() && !self.busy)])];
        let err = U::last_error();
        if !err.is_empty() && !self.busy {
            out.push(sec0("", vec![note("uerr", "Couldn't refresh the package databases", &format!("{}. The list below may be out of date; Omarchy's own update can still show more.", err), true, None)]));
        }
        let row = |u: &U::Upd| {
            let sub = match u.kind.as_str() {
                "other" => format!("{} → {} · from {}, pacman would use {}", u.old, u.new, u.repo, u.first),
                "flatpak" => format!("{}{}", if u.new.is_empty() { "New version".to_string() } else { format!("→ {}", u.new) }, format!(" · {}", u.repo)),
                _ => format!("{} → {} · {}", u.old, u.new, u.repo) };
            let acts_ = if u.kind == "repo" { vec![] } else { vec![actl(&format!("one:{}", u.name), "Update")] };
            info(&format!("u:{}", u.name), &u.name, &sub, vec![("actions", acts(acts_)), ("mono", json!(false))])
        };
        let other: Vec<&U::Upd> = items.iter().filter(|u| u.kind == "other").collect();
        if !other.is_empty() {
            out.push(sec("Newer in another repo", other.iter().map(|u| row(u)).collect(),
                "pacman skips these because an earlier repo also has the package. Each one installs from the repo named, and Update everything includes them.", vec![]));
        }
        let repo: Vec<&U::Upd> = items.iter().filter(|u| u.kind == "repo").collect();
        if !repo.is_empty() { out.push(sec("Repositories", repo.iter().map(|u| row(u)).collect(), "", vec![])); }
        let aur: Vec<&U::Upd> = items.iter().filter(|u| u.kind == "aur").collect();
        if !aur.is_empty() { out.push(sec("AUR", aur.iter().map(|u| row(u)).collect(), "", vec![])); }
        let fl: Vec<&U::Upd> = items.iter().filter(|u| u.kind == "flatpak").collect();
        if !fl.is_empty() { out.push(sec("Flatpak", fl.iter().map(|u| row(u)).collect(), "", vec![])); }
        let on = py::truthy(&g("notify", uc.get("notify").cloned().unwrap_or(json!(true))));
        out.push(sec("Notifications", vec![
            switch("notify", "Tell me about new updates", on, "A notification, and an entry in the tray menu. Needs the background service or the tray icon to be on.", true),
            spin("hours", "Check every", py::float(&g("hours", uc.get("hours").cloned().unwrap_or(json!(6)))), 1.0, 168.0, 1.0, 0, "", on, Some("h")),
            switch("aur", "Include the AUR", py::truthy(&g("aur", uc.get("aur").cloned().unwrap_or(json!(true)))),
                   &match U::aur_helper() { Some(h) => format!("Uses {} to look for newer AUR builds", h), None => "No AUR helper (paru or yay) is installed".into() }, U::aur_helper().is_some()),
            switch("flatpak", "Include Flatpak", py::truthy(&g("flatpak", uc.get("flatpak").cloned().unwrap_or(json!(true)))),
                   if crate::sys::which("flatpak").is_some() { "" } else { "Flatpak isn't installed" }, crate::sys::which("flatpak").is_some()),
        ], "Applies on Save.", vec![actp("save", "Save")]));
        out
    }
    fn act(&mut self, cx: &mut Cx, rid: &str, _value: &Value) -> Option<Value> {
        use crate::updates as U;
        Some(match h(rid).as_str() {
            "check" => {
                if self.busy { return Some(quiet()); }
                self.busy = true;
                cx.bg("updates", || U::run_check(false), |p, cx, items| {
                    p.as_any().downcast_mut::<Updates>().unwrap().busy = false;
                    cx.toast(if items.is_empty() { "Everything is up to date".to_string() } else { format!("{} update{} available", items.len(), if items.len() == 1 { "" } else { "s" }) });
                    cx.dirty("updates");
                });
                ok()
            }
            "updall" | "one" => {
                let items = U::load().map(|x| x.1).unwrap_or_default();
                let only = if h(rid) == "one" { Some(arg(rid).to_string()) } else { None };
                if h(rid) == "updall" && !items.iter().any(|u| u.kind == "other") && items.is_empty() { return Some(quiet()); }
                toast(term_msg(U::apply(&items, only.as_deref()), "Updating"))
            }
            "save" => {
                let mut c = C::load_config();
                let old = c.get("updates").cloned().unwrap_or(Value::Null);
                let g = |k: &str, dflt: Value| v(&self.d, k, old.get(k).cloned().unwrap_or(dflt));
                c.insert("updates".into(), json!({"notify": py::truthy(&g("notify", json!(true))), "hours": py::int(&g("hours", json!(6))),
                    "aur": py::truthy(&g("aur", json!(true))), "flatpak": py::truthy(&g("flatpak", json!(true)))}));
                let _ = C::save_config(&c);
                self.d.clear();
                toast("Saved")
            }
            _ => return None,
        })
    }
}
