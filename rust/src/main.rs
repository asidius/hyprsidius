//! Hyprsidius: set up and tune Omarchy, CachyOS (Hyprland or KDE) and Bazzite.

mod actions;
mod apps;
mod asimusic;
mod config;
mod defaults;
mod hooks;
mod ipc;
mod kde;
mod keybinds;
mod looks;
mod misc;
mod mouse;
mod myterm;
mod omarchy;
mod omtheme;
mod osdetect;
mod palette;
mod paths;
mod place;
mod procinfo;
mod py;
mod resume;
mod rules;
mod service;
mod sys;
mod terminal;
mod tray;
mod tweak_scripts;
mod tweaks;
mod ui;
mod updates;
mod usbreplug;
mod wsbehave;

use std::time::Duration;

const HELP: &str = "Hyprsidius - set up and tune Omarchy, CachyOS (Hyprland or KDE) and Bazzite.

  hyprsidius --save-active          save the focused window's size and position
  hyprsidius --apply-active         restore the focused window's saved layout
  hyprsidius --scene-save NAME [WS] save floating windows on a workspace as a scene
  hyprsidius --scene-save-current   save the current workspace as a scene
  hyprsidius --scene-restore NAME   restore a scene
  hyprsidius --profile NAME|auto    force a layout profile, or go back to automatic
  hyprsidius --rules                rewrite the generated Hyprland rules and reload
";

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let a: Vec<&str> = args.iter().map(|s| s.as_str()).collect();
    let code = run(&a);
    std::process::exit(code);
}

fn run(a: &[&str]) -> i32 {
    match a {
        ["--version"] => { println!("{}", paths::VERSION); 0 }
        ["--dump-lua"] => { print!("{}", rules::build_lua(&config::load_config(), None)); 0 }
        ["--dump-lua", p] => { print!("{}", rules::build_lua(&config::load_config(), Some(p))); 0 }
        ["--dump-config"] => { println!("{}", serde_json::to_string_pretty(&serde_json::Value::Object(config::load_config())).unwrap()); 0 }
        ["--palette", p] => { println!("{:?}", palette::from_image(p)); 0 }
        ["--detect"] => { let (k, s, w) = osdetect::detect(); println!("{} ({}): {}", k, s, w); 0 }
        ["--rules"] => {
            let c = config::load_config();
            let p = rules::active_profile(&c, None);
            if rules::write_rules(&c, Some(&p)) { ipc::reload(); }
            0
        }
        ["--save-active"] => { actions::save_active(); 0 }
        ["--apply-active"] => { actions::apply_active(); 0 }
        ["--scene-save", name, rest @ ..] => { println!("Saved {} windows", actions::scene_save(name, rest.first().copied())); 0 }
        ["--scene-save-current"] => { actions::scene_save_current(); 0 }
        ["--scene-restore", name] => { actions::scene_restore(name, 30); 0 }
        ["--profile", name] => { actions::set_profile(name); 0 }
        ["--place-workspaces", rest @ ..] => {
            let login = rest.contains(&"--login");
            if login { std::thread::sleep(Duration::from_secs(1)); }
            place::place_workspaces(&config::load_config(), login);
            if login {
                for _ in 0..60 {
                    std::thread::sleep(Duration::from_secs(1));
                    place::tidy_workspaces(&config::load_config(), None);
                }
            }
            0
        }
        ["--x11-primary"] => { std::thread::sleep(Duration::from_secs(2)); if place::set_x11_primary(None) { 0 } else { 1 } }
        ["--ensure-terminal-list"] => {
            let ok = misc::ensure_terminal_list();
            let t = std::fs::read_to_string(misc::terminal_list()).ok().and_then(|t| t.split_whitespace().next().map(String::from));
            println!(":: Terminal for apps that open one: {}", if ok { t.unwrap_or_default() } else { "none found".into() });
            if ok { 0 } else { 1 }
        }
        ["--resume"] => { resume::at_login(); 0 }
        ["--resume-arm", what @ ..] => resume::arm(what),
        ["--resume-clear"] => { resume::clear(); 0 }
        ["--post-app"] => { rules::sync_rules(&config::load_config(), false); 0 }
        ["--mangohud-conf"] => { let (ok, m) = apps::write_mangohud_conf(); println!("{}", m); if ok { 0 } else { 1 } }
        ["--pacman-order", p] => tweaks::pacman_order_main(p),
        ["--pacman-order"] => tweaks::pacman_order_main("/etc/pacman.conf"),
        ["--strip-vrr", p] => tweaks::strip_vrr(p),
        ["--kde-borders-sync"] => {
            let cfg = config::load_config();
            let (mut ok, mut msg) = if cfg.get("kde_borders").map(|b| config::gb(b, "follow_wallpaper")).unwrap_or(false) { kde::sync_from_wallpaper() } else { (true, String::new()) };
            if cfg.get("term_colours").map(py::truthy).unwrap_or(false) {
                let (o2, m2) = terminal::sync_colours();
                ok = ok && o2;
                msg = format!("{} {}", msg, m2).trim().to_string();
            }
            println!("{}", msg);
            if ok { 0 } else { 1 }
        }
        ["--term-colours-sync"] => { let (ok, m) = terminal::sync_colours(); println!("{}", m); if ok { 0 } else { 1 } }
        ["--myterm-fixup"] => { myterm::fixup(); 0 }
        ["--usb-replug-login", rest @ ..] => {
            std::thread::sleep(Duration::from_secs(rest.first().and_then(|x| x.parse().ok()).unwrap_or(6)));
            let s = config::load_config().get("usb_replug_seconds").map(py::int).unwrap_or(3);
            usbreplug::replug(s, None, None);
            0
        }
        ["--usb-replug", rest @ ..] => {
            let s = rest.first().and_then(|x| x.parse().ok()).unwrap_or_else(|| config::load_config().get("usb_replug_seconds").map(py::int).unwrap_or(3));
            let (ok, m) = usbreplug::replug(s, None, None);
            println!("{}", m);
            if ok { 0 } else { 1 }
        }
        ["--check-updates"] => {
            let items = updates::run_check(false);
            for u in &items { println!("{}\t{}\t{}\t{}\t{}", u.kind, u.name, u.old, u.new, u.repo); }
            println!("{} update(s)", items.len());
            0
        }
        ["--tray-on"] => {
            if !hooks::watcher_present() { println!("!! The tray still can't start. Send this to Claude."); return 0; }
            let mut cfg = config::load_config();
            cfg.insert("tray".into(), serde_json::json!(true));
            let _ = config::save_config(&cfg);
            sys::start_tray();
            println!(":: Tray icon is on");
            0
        }
        ["--wallpaper-theme"] => match omtheme::sync(true) { Ok(c) => { println!("{}", if c { "Theme applied" } else { "Nothing to do" }); 0 } Err(e) => { println!("{}", e); 1 } },
        ["--post-theme"] => { hooks::post_theme(); 0 }
        ["--post-install"] => { hooks::post_install(); 0 }
        ["--omarchy-shell-on", rest @ ..] => { let (ok, m) = omarchy::switch_on(rest.first().copied()); println!("{}", m); if ok { 0 } else { 1 } }
        ["--dump-script", "tweaks", sched, keys @ ..] => { print!("{}", tweaks::build_script(keys, sched)); 0 }
        ["--dump-script", "newpc", os, keys @ ..] => { print!("{}", tweaks::newpc_script(os, keys)); 0 }
        [] => ui::window::run(None),
        ["--page", p] => ui::window::run(Some(p.to_string())),
        ["--qt"] | ["--gtk"] => ui::window::run(None),
        ["--daemon"] => service::run(true),
        ["--tray"] => service::run(false),
        ["--dump-page", key, rest @ ..] => ui_dump(key, rest),
        ["--help"] | ["-h"] => { print!("{}", HELP); 0 }
        _ => { eprintln!("hyprsidius {}: not available in this build yet: {:?}", paths::VERSION, a); 2 }
    }
}

/// Headless page driver for tests: print a page's sections, or run actions (`id=json` ...) and print each result
/// and the page after it, as JSON lines.
fn ui_dump(key: &str, acts: &[&str]) -> i32 {
    let mut e = ui::engine::Engine::new(std::sync::Arc::new(|| {}));
    let wait: u64 = std::env::var("HS_WAIT").ok().and_then(|w| w.parse().ok()).unwrap_or(0);
    println!("{}", serde_json::to_string(&e.sections(key)).unwrap());
    for a in acts {
        let (rid, val) = a.split_once('=').unwrap_or((a, "\"\""));
        let v: serde_json::Value = serde_json::from_str(val).unwrap_or(serde_json::json!(val));
        let r = e.act(key, rid, &v);
        if wait > 0 { e.wait(wait); }
        println!("{}", serde_json::to_string(&serde_json::json!({"result": r, "toasts": e.cx.toasts})).unwrap());
        e.cx.toasts.clear();
        println!("{}", serde_json::to_string(&e.sections(key)).unwrap());
    }
    0
}
