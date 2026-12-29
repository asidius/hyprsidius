//! 'Replug USB': cut every USB device off for a few seconds and connect it again.

use crate::config::{self, gb_or};
use crate::paths;
use crate::py::shquote;
use crate::sys;
use std::path::{Path, PathBuf};

fn src() -> PathBuf { paths::app_dir().join("usb-replug.sh") }
fn user() -> PathBuf { paths::app_dir().join("usb-replug-user.sh") }
pub const HELPER: &str = "/usr/local/lib/hyprsidius/usb-replug.sh";
const POLKIT: &str = "/etc/polkit-1/rules.d/49-hyprsidius-usb-replug.rules";
fn autostart() -> PathBuf { paths::xdg_config().join("autostart/hyprsidius-usb-replug.desktop") }

fn polkit_rule() -> String {
    format!("// Hyprsidius: lets an admin user at the desktop run the USB replug helper without a password\npolkit.addRule(function(action, subject) {{\n    if (action.id == \"org.freedesktop.policykit.exec\" &&\n        action.lookup(\"program\") == \"{}\" &&\n        subject.local && subject.active && subject.isInGroup(\"wheel\")) {{\n        return polkit.Result.YES;\n    }}\n}});\n", HELPER)
}

pub const METHODS: [(&str, &str); 4] = [("auto", "Best available (recommended)"), ("power", "Cut the power to the audio dongle's port (needs uhubctl)"),
                                         ("controller", "Reset the USB controllers"), ("ports", "Turn the ports off and on (lightest)")];

pub fn helper_installed() -> bool { Path::new(HELPER).exists() && Path::new(POLKIT).exists() }
pub fn autostart_on() -> bool { autostart().exists() }
pub fn helper_current() -> bool {
    helper_installed() && std::fs::read(HELPER).ok().is_some_and(|a| std::fs::read(src()).ok().is_some_and(|b| a == b))
}
pub fn uhubctl_installed() -> bool { sys::which("uhubctl").is_some() }

/// Root part of the setup: helper and polkit rule (run with pkexec bash -c).
pub fn install_script() -> String {
    [format!("install -Dm755 {} {}", shquote(&src().to_string_lossy()), shquote(HELPER)),
     format!("mkdir -p {}", shquote("/etc/polkit-1/rules.d")),
     format!("printf %s {} > {}", shquote(&polkit_rule()), shquote(POLKIT)),
     format!("chmod 644 {}", shquote(POLKIT))].join(" && ")
}

pub fn replug(seconds: i64, method: Option<&str>, audio: Option<bool>) -> (bool, String) {
    if sys::which("pkexec").is_none() { return (false, "pkexec is missing (install polkit)".into()); }
    let cfg = serde_json::Value::Object(config::load_config());
    let method = method.map(String::from).unwrap_or_else(|| { let m = config::gs(&cfg, "usb_replug_method"); if m.is_empty() { "auto".into() } else { m } });
    let audio = audio.unwrap_or_else(|| gb_or(&cfg, "usb_replug_audio", true));
    let root: Vec<String> = if helper_current() { vec!["pkexec".into(), HELPER.into()] }
        else if helper_installed() { vec!["pkexec".into(), "/bin/bash".into(), "-c".into(), format!("{} && exec {} \"$@\"", install_script(), shquote(HELPER)), "replug".into()] }
        else { vec!["pkexec".into(), "/bin/bash".into(), src().to_string_lossy().into_owned()] };
    let mut argv = vec!["/bin/bash".to_string(), user().to_string_lossy().into_owned(), seconds.to_string(), method, if audio { "1".into() } else { "0".into() }];
    argv.extend(root);
    sys::spawn_detached(&argv);
    (true, format!("USB devices unplugged for {} seconds{}", seconds, if audio { ", then audio refreshes" } else { "" }))
}

pub fn uhubctl_script() -> String {
    match crate::osdetect::pkg_manager() {
        "pacman" => "sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm uhubctl 2>/dev/null || { h=$(command -v paru || command -v yay); [ -n \"$h\" ] && \"$h\" -S --needed --noconfirm uhubctl; } || echo 'uhubctl is in the AUR: install paru or yay first.'".into(),
        "rpm-ostree" => "sudo rpm-ostree install --idempotent --allow-inactive uhubctl && echo 'Reboot once to use it.'".into(),
        "dnf" => "sudo dnf install -y uhubctl".into(),
        _ => String::new(),
    }
}

pub fn set_auto(on: bool, _seconds: i64, delay: i64) -> (bool, String) {
    if !on {
        let _ = std::fs::remove_file(autostart());
        return (true, "Won't replug USB at login".into());
    }
    if !helper_current() {
        let r = std::process::Command::new("pkexec").args(["/bin/bash", "-c", &install_script()]).output();
        match r {
            Ok(o) if o.status.success() => {}
            Ok(o) => {
                let e = String::from_utf8_lossy(&o.stderr).trim().lines().last().unwrap_or("cancelled").to_string();
                return (false, format!("Not set up: {}", if e.is_empty() { "password not given".into() } else { e }));
            }
            Err(_) => return (false, "Not set up: pkexec failed".into()),
        }
    }
    let f = autostart();
    let _ = std::fs::create_dir_all(f.parent().unwrap());
    let _ = std::fs::write(&f, format!("[Desktop Entry]\nType=Application\nName=Hyprsidius USB replug\nComment=Replugs USB devices once after login (fixes quiet USB audio)\nExec={} --usb-replug-login {}\nNoDisplay=true\nX-GNOME-Autostart-enabled=true\n",
                                       paths::bin().to_string_lossy(), delay));
    (true, "USB devices will be replugged after every login".into())
}

fn kde_desktop() -> PathBuf { paths::home().join(".local/share/applications/hyprsidius-usb-replug.desktop") }

/// 'SUPER + CTRL + U' -> 'Meta+Ctrl+U'.
pub fn kde_key(key: &str) -> String {
    key.replace('+', " + ").split('+').map(str::trim).filter(|p| !p.is_empty()).map(|p| match p.to_uppercase().as_str() {
        "SUPER" | "META" | "WIN" => "Meta".to_string(), "CTRL" | "CONTROL" => "Ctrl".into(), "ALT" => "Alt".into(), "SHIFT" => "Shift".into(),
        "COMMA" => ",".into(), "PERIOD" => ".".into(), "SLASH" => "/".into(), "MINUS" => "-".into(), "EQUAL" => "=".into(), "SEMICOLON" => ";".into(),
        "APOSTROPHE" => "'".into(), "BRACKETLEFT" => "[".into(), "BRACKETRIGHT" => "]".into(), "BACKSLASH" => "\\".into(), "GRAVE" => "`".into(),
        _ => if p.chars().count() == 1 { p.to_uppercase() } else { let mut c = p.chars(); c.next().map(|f| f.to_uppercase().collect::<String>() + &c.as_str().to_lowercase()).unwrap_or_default() }
    }).collect::<Vec<_>>().join("+")
}

pub fn set_kde_shortcut(key: Option<&str>) {
    let f = kde_desktop();
    let name = f.file_name().unwrap().to_string_lossy().into_owned();
    if let Some(k) = key {
        let _ = std::fs::create_dir_all(f.parent().unwrap());
        let _ = std::fs::write(&f, format!("[Desktop Entry]\nType=Application\nName=Replug USB\nComment=Hyprsidius: disconnect and reconnect every USB device\nExec={} --usb-replug\nIcon=dev.ptdev.Hyprsidius\nNoDisplay=true\nX-KDE-Shortcuts={}\n",
                                           paths::bin().to_string_lossy(), kde_key(k)));
    } else {
        let _ = std::fs::remove_file(&f);
    }
    if sys::which("kwriteconfig6").is_some() {
        let mut a = vec!["kwriteconfig6", "--file", "kglobalshortcutsrc", "--group", "services", "--group", &name, "--key", "_launch"];
        let kk = key.map(kde_key);
        match &kk { Some(k) => a.push(k), None => a.push("--delete") }
        sys::run_ok(&a);
    }
}
