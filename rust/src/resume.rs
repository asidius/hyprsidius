//! Carry on with a setup after the reboot into the BIOS. The script saves what it was doing (--resume-arm), the next
//! login opens it again (--resume), and the script clears it (--resume-clear) once the BIOS check passes or is skipped.

use crate::{paths, sys, tweaks};
use std::path::PathBuf;

fn file() -> PathBuf { paths::config_dir().join("resume-setup") }
fn autostart() -> PathBuf { paths::xdg_config().join("autostart/hyprsidius-resume.desktop") }
fn boot_id() -> String { std::fs::read_to_string("/proc/sys/kernel/random/boot_id").unwrap_or_default().trim().to_string() }

/// "boot id\nwhat to run" -> (boot id, words)
fn parse(t: &str) -> Option<(String, Vec<String>)> {
    let (boot, what) = t.split_once('\n')?;
    let words: Vec<String> = what.split_whitespace().map(String::from).collect();
    if words.is_empty() { None } else { Some((boot.trim().to_string(), words)) }
}

pub fn arm(args: &[&str]) -> i32 {
    let entry = format!("[Desktop Entry]\nType=Application\nName=Hyprsidius: continue setup\nExec={}\nTerminal=false\n", paths::command(&["--resume"]));
    let a = autostart();
    let _ = std::fs::create_dir_all(paths::config_dir());
    let _ = std::fs::create_dir_all(a.parent().unwrap());
    if std::fs::write(file(), format!("{}\n{}\n", boot_id(), args.join(" "))).is_ok() && std::fs::write(a, entry).is_ok() { 0 } else { 1 }
}

pub fn clear() { let _ = std::fs::remove_file(file()); let _ = std::fs::remove_file(autostart()); }
pub fn pending() -> bool { file().exists() }

/// Open the saved setup in a terminal.
pub fn run() -> Option<String> {
    let (_, w) = parse(&std::fs::read_to_string(file()).ok()?)?;
    let w: Vec<&str> = w.iter().map(String::as_str).collect();
    match w.as_slice() {
        ["tweaks", sched, keys @ ..] => tweaks::run(keys, sched),
        ["newpc", os, keys @ ..] => tweaks::newpc_run(os, keys),
        ["eac", os] => tweaks::eac_run(os),
        _ => { clear(); None }
    }
}

/// At login: once per boot (the service and the autostart entry both call this), and only after a real reboot.
pub fn at_login() {
    let Some((boot, _)) = std::fs::read_to_string(file()).ok().and_then(|t| parse(&t)) else { return };
    if boot == boot_id() { return; }
    if std::fs::OpenOptions::new().write(true).create_new(true).open(paths::runtime().join("hyprsidius-resumed")).is_err() { return; }
    std::thread::sleep(std::time::Duration::from_secs(4)); // let the desktop settle
    if run().is_none() { sys::notify("Setup not finished", "Open Hyprsidius > Tweaks and press Continue setup."); }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn parses() {
        assert_eq!(parse("abc\ntweaks none repos eac\n").unwrap(), ("abc".into(), vec!["tweaks".to_string(), "none".into(), "repos".into(), "eac".into()]));
        assert!(parse("abc\n\n").is_none() && parse("").is_none());
    }
}
