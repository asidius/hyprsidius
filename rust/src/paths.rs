//! Where Hyprsidius keeps and finds things. Same places as the Python version.

use std::path::{Path, PathBuf};

pub const APP_ID: &str = "dev.ptdev.Hyprsidius";
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

pub fn home() -> PathBuf {
    std::env::var_os("HOME").map(PathBuf::from).unwrap_or_else(|| PathBuf::from("/"))
}

fn env_dir(var: &str, fallback: impl FnOnce() -> PathBuf) -> PathBuf {
    match std::env::var_os(var) {
        Some(v) if !v.is_empty() => PathBuf::from(v),
        _ => fallback(),
    }
}

pub fn xdg_config() -> PathBuf {
    env_dir("XDG_CONFIG_HOME", || home().join(".config"))
}

pub fn runtime() -> PathBuf {
    env_dir("XDG_RUNTIME_DIR", || PathBuf::from(format!("/run/user/{}", unsafe_uid())))
}

pub fn unsafe_uid() -> u32 {
    // the owner of /proc/self is this process's user
    std::fs::metadata("/proc/self").map(|m| std::os::unix::fs::MetadataExt::uid(&m)).unwrap_or(1000)
}

pub fn config_dir() -> PathBuf { xdg_config().join("hyprsidius") }
pub fn config_file() -> PathBuf { config_dir().join("sizes.json") }
pub fn state_file() -> PathBuf { config_dir().join("state.json") }
pub fn backup_dir() -> PathBuf { config_dir().join("backups") }
pub fn old_config_dir() -> PathBuf { xdg_config().join("hypr-floatsize") }
pub fn hypr_dir() -> PathBuf { xdg_config().join("hypr") }
pub fn hypr_conf() -> PathBuf { hypr_dir().join("hyprland.conf") }
pub fn main_lua() -> PathBuf { hypr_dir().join("hyprland.lua") }
/// The Lua file our lines go in. Ryoku's updates replace hyprland.lua; user.lua is yours and loads last.
pub fn lua_conf() -> PathBuf {
    if !crate::osdetect::is_ryoku() || !main_lua().exists() { return main_lua(); }
    let f = hypr_dir().join("user.lua");
    if !f.exists() { let _ = std::fs::write(&f, "-- Your Hyprland overrides\n"); }
    f
}
pub fn rules_file() -> PathBuf { hypr_dir().join("hyprsidius-rules.lua") }
pub fn old_rules_file() -> PathBuf { hypr_dir().join("hypr-floatsize-rules.lua") }
pub fn pid_file() -> PathBuf { runtime().join("hyprsidius.pid") }
pub fn tray_pid_file() -> PathBuf { runtime().join("hyprsidius-tray.pid") }
pub fn bin() -> PathBuf { home().join(".local/bin/hyprsidius") }

/// Where the app's own files (themes, icons, scripts) live: next to the program, else the install folder.
pub fn app_dir() -> PathBuf {
    if let Some(d) = std::env::var_os("HYPRSIDIUS_APP_DIR") {
        return PathBuf::from(d);
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            if dir.join("themes").is_dir() {
                return dir.to_path_buf();
            }
        }
    }
    home().join(".local/share/hyprsidius")
}

pub const REQUIRE_LINE: &str = "require(\"hyprsidius-rules\")";

/// The command line that runs Hyprsidius (for autostart lines, keybinds and the tray).
pub fn command(args: &[&str]) -> String {
    let base = if bin().exists() {
        bin().to_string_lossy().into_owned()
    } else {
        std::env::current_exe().map(|p| p.to_string_lossy().into_owned()).unwrap_or_else(|_| "hyprsidius".into())
    };
    std::iter::once(base.as_str()).chain(args.iter().copied()).map(crate::py::shquote).collect::<Vec<_>>().join(" ")
}

pub fn exists(p: &Path) -> bool { p.exists() }
