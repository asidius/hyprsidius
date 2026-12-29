//! Processes, terminals, autostart lines and other small system jobs.

use crate::config::Cfg;
use crate::paths;
use crate::py::lua_q;
use regex::Regex;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

pub fn which(name: &str) -> Option<PathBuf> {
    if name.contains('/') {
        let p = PathBuf::from(name);
        return if is_exec(&p) { Some(p) } else { None };
    }
    let path = std::env::var_os("PATH")?;
    std::env::split_paths(&path).map(|d| d.join(name)).find(|p| is_exec(p))
}

fn is_exec(p: &Path) -> bool {
    use std::os::unix::fs::PermissionsExt;
    std::fs::metadata(p).map(|m| m.is_file() && m.permissions().mode() & 0o111 != 0).unwrap_or(false)
}

/// Start a program on its own (new session, no output), like Python's Popen(start_new_session=True).
pub fn spawn_detached(argv: &[String]) -> bool {
    use std::os::unix::process::CommandExt;
    if argv.is_empty() {
        return false;
    }
    let mut c = Command::new(&argv[0]);
    c.args(&argv[1..]).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    unsafe {
        c.pre_exec(|| {
            libc_setsid();
            Ok(())
        });
    }
    match c.spawn() {
        // Collected when it ends; otherwise every finished command stays behind as a zombie of the service.
        Ok(mut child) => { std::thread::spawn(move || { let _ = child.wait(); }); true }
        Err(_) => false,
    }
}

extern "C" {
    fn setsid() -> i32;
    fn kill(pid: i32, sig: i32) -> i32;
    fn flock(fd: i32, operation: i32) -> i32;
}
fn libc_setsid() {
    unsafe { setsid(); }
}

pub fn send_signal(pid: i32, sig: i32) -> bool {
    unsafe { kill(pid, sig) == 0 }
}

pub fn bash(cmd: &str) -> bool {
    spawn_detached(&["bash".into(), "-c".into(), cmd.into()])
}

pub fn run_out(argv: &[&str]) -> Option<String> {
    Command::new(argv[0]).args(&argv[1..]).stdin(Stdio::null()).stderr(Stdio::null()).output().ok()
        .map(|o| String::from_utf8_lossy(&o.stdout).into_owned())
}

pub fn run_ok(argv: &[&str]) -> bool {
    Command::new(argv[0]).args(&argv[1..]).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null())
        .status().map(|s| s.success()).unwrap_or(false)
}

/// Run Hyprsidius itself with these arguments, in the background.
pub fn spawn_self(args: &[&str]) {
    let base = if paths::bin().exists() { paths::bin() } else { std::env::current_exe().unwrap_or_else(|_| "hyprsidius".into()) };
    let mut argv = vec![base.to_string_lossy().into_owned()];
    argv.extend(args.iter().map(|s| s.to_string()));
    spawn_detached(&argv);
}

pub const TERMINALS: [(&str, &[&str]); 7] = [
    ("kitty", &["kitty", "--title", "Hyprsidius", "-e"]), ("foot", &["foot", "-T", "Hyprsidius"]),
    ("alacritty", &["alacritty", "-e"]), ("wezterm", &["wezterm", "start", "--"]), ("konsole", &["konsole", "-e"]),
    ("ghostty", &["ghostty", "-e"]), ("xdg-terminal-exec", &["xdg-terminal-exec"]),
];

/// Run a bash script in a terminal window so sudo prompts and progress are visible. The terminal's name, or None.
pub fn run_in_terminal(script: &str) -> Option<String> {
    for (name, pre) in TERMINALS {
        if which(name).is_some() {
            let mut argv: Vec<String> = pre.iter().map(|s| s.to_string()).collect();
            argv.extend(["bash".into(), "-c".into(), script.into()]);
            spawn_detached(&argv);
            return Some(name.to_string());
        }
    }
    None
}

pub fn notify(title: &str, body: &str) {
    if which("notify-send").is_some() {
        spawn_detached(&["notify-send".into(), "-a".into(), "Hyprsidius".into(), "-i".into(), "hyprsidius".into(),
                         "-t".into(), "2500".into(), title.into(), body.into()]);
    }
}

// ---------------------------------------------------------------- the service and the tray
/// A leftover pid file can name a number that another program has since been given, so the name must match too.
fn is_ours(cmdline: &str, marker: &str) -> bool {
    (cmdline.contains("hyprsidius") || cmdline.contains("hypr-floatsize")) && cmdline.split('\0').any(|a| a == marker)
}

pub fn pid_alive(pid_file: &Path, marker: &str) -> Option<i32> {
    let pid: i32 = std::fs::read_to_string(pid_file).ok()?.trim().parse().ok()?;
    if !send_signal(pid, 0) {
        return None;
    }
    let cmd = std::fs::read(format!("/proc/{}/cmdline", pid)).ok()?;
    if is_ours(&String::from_utf8_lossy(&cmd), marker) { Some(pid) } else { None }
}

/// Takes an exclusive lock without waiting; it is held until the file is closed or the process ends.
pub fn try_lock(f: &std::fs::File) -> bool {
    use std::os::fd::AsRawFd;
    unsafe { flock(f.as_raw_fd(), 2 | 4) == 0 }  // LOCK_EX | LOCK_NB
}

// The service and the tray share one process: each pid file names it while that half is on, and the other
// commands switch halves on and off with signals (see service.rs).
fn svc_pid(f: &Path) -> Option<i32> { pid_alive(f, "--daemon").or_else(|| pid_alive(f, "--tray")) }
pub fn daemon_pid() -> Option<i32> { svc_pid(&paths::pid_file()) }
pub fn tray_pid() -> Option<i32> { svc_pid(&paths::tray_pid_file()) }

pub fn start_daemon() {
    if daemon_pid().is_some() { return; }
    match tray_pid() { Some(p) => { send_signal(p, crate::service::SIG_SERVICE_ON); } None => spawn_self(&["--daemon"]) }
}
pub fn stop_daemon() { if let Some(p) = daemon_pid() { send_signal(p, crate::service::SIG_SERVICE_OFF); } }
pub fn start_tray() {
    if tray_pid().is_some() { return; }
    match daemon_pid() { Some(p) => { send_signal(p, crate::service::SIG_TRAY_ON); } None => spawn_self(&["--tray"]) }
}
pub fn stop_tray() { if let Some(p) = tray_pid() { send_signal(p, crate::service::SIG_TRAY_OFF); } }

// ---------------------------------------------------------------- autostart in the Hyprland config
pub fn conf_file() -> PathBuf {
    if paths::lua_conf().exists() { paths::lua_conf() } else { paths::hypr_conf() }
}

fn autostart_re() -> Regex { Regex::new(r"(hyprsidius|hypr-floatsize)\S*\s+--daemon").unwrap() }
const MARKERS: [&str; 4] = ["# hyprsidius", "-- hyprsidius", "# hypr-floatsize", "-- hypr-floatsize"];

fn is_autostart(line: &str, re: &Regex) -> bool {
    let l = line.trim();
    !l.starts_with('#') && !l.starts_with("--") && re.is_match(l)
}

pub fn has_autostart() -> bool {
    let re = autostart_re();
    std::fs::read_to_string(conf_file()).map(|t| t.lines().any(|l| is_autostart(l, &re))).unwrap_or(false)
}

/// Drop trailing blanks and runs of blank lines left behind by removed lines.
pub fn tidy(lines: Vec<String>) -> Vec<String> {
    let mut out: Vec<String> = vec![];
    for l in lines {
        let n = out.len();
        if l.trim().is_empty() && n >= 2 && out[n - 1].trim().is_empty() && out[n - 2].trim().is_empty() {
            continue;
        }
        out.push(l);
    }
    while out.last().map(|l| l.trim().is_empty()).unwrap_or(false) {
        out.pop();
    }
    out
}

pub fn set_autostart(on: bool) -> std::io::Result<()> {
    let f = conf_file();
    let re = autostart_re();
    let text = std::fs::read_to_string(&f)?;
    let mut lines = tidy(text.lines().filter(|l| !is_autostart(l, &re) && !MARKERS.contains(&l.trim()))
        .map(String::from).collect());
    if on {
        let cmd = paths::command(&["--daemon"]);
        if f.extension().map(|e| e == "lua").unwrap_or(false) {
            lines.extend(["".into(), "-- hyprsidius".into(), format!("hl.on(\"hyprland.start\", function() hl.exec_cmd({}) end)", lua_q(&cmd))]);
        } else {
            lines.extend(["".into(), "# hyprsidius".into(), format!("exec-once = {}", cmd)]);
        }
    }
    std::fs::write(&f, lines.join("\n") + "\n")
}

pub fn tray_commands(cfg: &Cfg) -> Vec<serde_json::Value> {
    cfg.get("tray_commands").and_then(|v| v.as_array()).cloned().unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_our_process() {
        assert!(is_ours("/home/a/.local/bin/hyprsidius\0--daemon\0", "--daemon"));
        assert!(is_ours("python3\0/home/a/.local/bin/hypr-floatsize\0--tray\0", "--tray"));
        assert!(!is_ours("/usr/bin/syncthing\0--daemon\0", "--daemon"));
        assert!(!is_ours("/home/a/.local/bin/hyprsidius\0--page\0updates\0", "--daemon"));
    }
    #[test]
    fn no_zombies() {
        assert!(spawn_detached(&["true".into()]));
        std::thread::sleep(std::time::Duration::from_millis(500));
        let me = std::process::id().to_string();
        let left = std::fs::read_dir("/proc").unwrap().flatten().filter_map(|e| std::fs::read_to_string(e.path().join("stat")).ok())
            .filter(|s| s.contains("(true) Z ") && s.split(") ").nth(1).and_then(|r| r.split(' ').nth(1)) == Some(me.as_str())).count();
        assert_eq!(left, 0);
    }
}
