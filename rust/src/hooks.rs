//! Steps run after imports, installs and theme changes.

use crate::config::{self, Cfg};
use crate::{kde, misc, paths, rules, sys, usbreplug};
use serde_json::Value;

/// After an import on KDE: apply the imported window borders and the USB replug shortcut.
pub fn kde_after_import(cfg: &Cfg) {
    if let Some(Value::Object(b)) = cfg.get("kde_borders") {
        if !b.is_empty() {
            let mut m = kde::border_defaults().as_object().unwrap().clone();
            for (k, v) in b { m.insert(k.clone(), v.clone()); }
            kde::apply_borders(&Value::Object(m));
            kde::set_follow_wallpaper(config::gb(&cfg["kde_borders"], "follow_wallpaper"));
        }
    }
    let key = cfg.get("usb_replug_key").map(crate::py::s).unwrap_or_default();
    usbreplug::set_kde_shortcut(if key.is_empty() { None } else { Some(&key) });
}

/// True if the bar shows tray icons (a StatusNotifierWatcher is on the session bus).
pub fn watcher_present() -> bool {
    sys::run_out(&["busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                   "NameHasOwner", "s", "org.kde.StatusNotifierWatcher"]).map(|o| o.trim() == "b true").unwrap_or(false)
}

/// Noir Glass's GTK 4 file predates libadwaita's CSS variables; add them so libadwaita apps go glassy too.
pub fn fix_theme_gtk4() {
    let f = paths::xdg_config().join("gtk-4.0/gtk.css");
    let src = paths::app_dir().join("themes/noirglass-hyprland/apps/gtk/gtk4.css");
    let Ok(text) = std::fs::read_to_string(&f) else { return };
    if !text.contains("Noir Glass translucency") || text.contains("--window-bg-color") { return; }
    let Ok(s) = std::fs::read_to_string(&src) else { return };
    let Some((_, block)) = s.split_once("/* libadwaita 1.6+") else { return };
    let _ = std::fs::copy(&f, f.with_file_name("gtk.css.pre-hyprsidius"));
    let _ = std::fs::write(&f, format!("{}\n\n/* libadwaita 1.6+{}", text.trim_end_matches('\n'), block));
}

const GTK4_BLUR: &str = "\n/* GTK 4.24+ tells the compositor where to blur. Without a backdrop blur here it says \"nowhere\",\n   and Hyprland skips blur for every GTK 4 app (gThumb, Nautilus, ...). */\nwindow.background, window.dialog { backdrop-filter: blur(20px); }\n";

pub fn fix_theme_gtk4_blur() {
    let f = paths::xdg_config().join("gtk-4.0/gtk.css");
    let Ok(text) = std::fs::read_to_string(&f) else { return };
    if text.contains("Noir Glass translucency") && !text.contains("backdrop-filter") {
        let _ = std::fs::write(&f, format!("{}\n{}", text.trim_end_matches('\n'), GTK4_BLUR));
    }
}

pub fn post_theme() {
    if paths::lua_conf().exists() && rules::has_rules_include(false) { let _ = rules::set_rules_include(true); }
    misc::fix_noctalia_legacy();
    fix_theme_gtk4();
    fix_theme_gtk4_blur();
    println!("Hyprsidius settings re-applied on top of the theme");
}

/// Point startup lines and generated rules at this install (carrying over old setups), then restart the service.
pub fn post_install() {
    let old_pid = paths::runtime().join("hypr-floatsize.pid");
    let old_tray = paths::runtime().join("hypr-floatsize-tray.pid");
    let was_running = sys::daemon_pid().is_some() || sys::pid_alive(&old_pid, "--daemon").is_some();
    let had_tray = sys::tray_pid().is_some() || sys::pid_alive(&old_tray, "--tray").is_some();
    for (pf, mk) in [(old_pid, "--daemon"), (paths::pid_file(), "--daemon"), (old_tray, "--tray"), (paths::tray_pid_file(), "--tray")] {
        if let Some(p) = sys::pid_alive(&pf, mk) { sys::send_signal(p, 15); }
    }
    config::load_config();
    config::backup_config(&format!("before-{}", paths::VERSION), false);
    let cfg = config::load_config();
    let _ = config::save_config(&cfg);
    if sys::has_autostart() { let _ = sys::set_autostart(true); }
    if paths::lua_conf().exists() && (rules::has_rules_include(false) || rules::has_rules_include(true)) {
        let _ = rules::set_rules_include(true);
        let _ = std::fs::remove_file(paths::old_rules_file());
    }
    if paths::rules_file().exists() { rules::sync_rules(&cfg, false); }
    std::thread::sleep(std::time::Duration::from_millis(500));
    // always on: the service holds the workspace lock
    let _ = was_running;
    if std::env::var_os("HYPRLAND_INSTANCE_SIGNATURE").is_some() { sys::start_daemon(); }
    else if had_tray { sys::start_tray(); }
    fix_theme_gtk4();
    fix_theme_gtk4_blur();
    if let Err(e) = crate::omtheme::sync(false) { println!("Wallpaper theme: {}", e); }
    let fixed = misc::fix_noctalia_legacy();
    if !fixed.is_empty() { println!("Updated old Noctalia settings in: {}", fixed.join(", ")); }
    println!("Hyprsidius {} installed", paths::VERSION);
}
