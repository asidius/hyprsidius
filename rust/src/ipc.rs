//! Hyprland's control socket, spoken directly (no hyprctl process per call).

use crate::paths;
use serde_json::Value;
use std::io::{Read, Write};
use std::os::unix::net::UnixStream;
use std::sync::Mutex;
use std::time::Duration;

static SIG: Mutex<Option<String>> = Mutex::new(None);
static LUA: Mutex<Option<bool>> = Mutex::new(None);

fn sig() -> Option<String> {
    let mut s = SIG.lock().unwrap();
    if s.is_none() {
        *s = std::env::var("HYPRLAND_INSTANCE_SIGNATURE").ok().filter(|v| !v.is_empty());
    }
    s.clone()
}

/// The running Hyprland's instance id. An app started from an old session carries a stale one, so look
/// for a socket that answers and adopt it.
fn live_sig() -> Option<String> {
    let base = paths::runtime().join("hypr");
    let mut dirs: Vec<_> = std::fs::read_dir(&base).ok()?.flatten()
        .filter(|d| d.path().join(".socket.sock").exists()).collect();
    dirs.sort_by_key(|d| std::cmp::Reverse(d.metadata().and_then(|m| m.modified()).ok()));
    for d in dirs {
        if UnixStream::connect(d.path().join(".socket.sock")).is_ok() {
            let name = d.file_name().to_string_lossy().into_owned();
            *SIG.lock().unwrap() = Some(name.clone());
            return Some(name);
        }
    }
    None
}

fn talk(sig: &str, cmd: &str) -> std::io::Result<String> {
    let mut s = UnixStream::connect(paths::runtime().join("hypr").join(sig).join(".socket.sock"))?;
    s.set_read_timeout(Some(Duration::from_secs(3)))?;
    s.set_write_timeout(Some(Duration::from_secs(3)))?;
    s.write_all(cmd.as_bytes())?;
    let mut buf = Vec::new();
    s.read_to_end(&mut buf)?;
    Ok(String::from_utf8_lossy(&buf).into_owned())
}

pub fn ipc(cmd: &str) -> String {
    let mut sg = sig().or_else(live_sig);
    if let Some(s) = &sg {
        match talk(s, cmd) {
            Ok(out) => return out,
            Err(_) => {
                let new = live_sig();
                if new.is_some() && new != sg {
                    sg = new;
                    if let Ok(out) = talk(sg.as_ref().unwrap(), cmd) {
                        return out;
                    }
                }
            }
        }
    }
    // no socket: hyprctl, as a last resort
    let args: Vec<String> = if let Some(b) = cmd.strip_prefix("[[BATCH]]") {
        vec!["--batch".into(), b.into()]
    } else if let Some(j) = cmd.strip_prefix("j/") {
        std::iter::once("-j".to_string()).chain(j.split(' ').map(String::from)).collect()
    } else {
        cmd.splitn(2, ' ').map(String::from).collect()
    };
    std::process::Command::new("hyprctl").args(&args).output()
        .map(|o| String::from_utf8_lossy(&o.stdout).into_owned()).unwrap_or_default()
}

/// Parsed JSON from Hyprland, or an empty list when it can't be read (as the Python version did).
pub fn json(what: &str) -> Value {
    serde_json::from_str(&ipc(&format!("j/{}", what))).unwrap_or(Value::Array(vec![]))
}

pub fn list(what: &str) -> Vec<Value> {
    match json(what) { Value::Array(a) => a, _ => vec![] }
}

pub fn reload() {
    ipc("reload");
}

pub fn lua_mode() -> bool {
    let mut m = LUA.lock().unwrap();
    *m.get_or_insert_with(|| paths::lua_conf().exists())
}

fn send(cmds: &[String]) -> String {
    let arg = if cmds.len() > 1 {
        format!("[[BATCH]]{}", cmds.iter().map(|c| format!("dispatch {}", c)).collect::<Vec<_>>().join(";"))
    } else {
        format!("dispatch {}", cmds[0])
    };
    ipc(&arg).to_lowercase()
}

/// Dispatches given as (classic, lua) pairs, sent as one batch so changes land in the same frame.
pub fn dispatch_many(pairs: &[(String, String)]) {
    if pairs.is_empty() {
        return;
    }
    let pick = |lua: bool| pairs.iter().map(|p| if lua { p.1.clone() } else { p.0.clone() }).collect::<Vec<_>>();
    let out = send(&pick(lua_mode()));
    if out.contains("invalid dispatcher") || out.contains("hl.dispatch") || out.contains("expected a dispatcher") {
        let now = !lua_mode();
        *LUA.lock().unwrap() = Some(now);
        send(&pick(now));
    }
}

pub fn clients() -> Vec<Value> {
    list("clients").into_iter().filter(|c| {
        c.get("mapped").map(|v| v.as_bool().unwrap_or(true)).unwrap_or(true)
            && c.get("class").and_then(|v| v.as_str()).map(|s| !s.is_empty()).unwrap_or(false)
            && !c.get("hidden").and_then(|v| v.as_bool()).unwrap_or(false)
    }).collect()
}

pub fn find_client(addr: &str) -> Option<Value> {
    list("clients").into_iter().find(|c| c.get("address").and_then(|v| v.as_str()) == Some(addr))
}

pub fn current_monitor_names() -> Vec<String> {
    let mut v: Vec<String> = list("monitors").iter().filter_map(|m| m.get("name").and_then(|n| n.as_str()))
        .filter(|s| !s.is_empty()).map(String::from).collect();
    v.sort();
    v
}

/// Hyprland's own list of config problems, if any.
pub fn config_errors() -> Vec<String> {
    match json("configerrors") {
        Value::Array(a) => a.iter().map(|x| crate::py::s(x).trim().to_string()).filter(|s| !s.is_empty()).collect(),
        Value::String(s) if !s.trim().is_empty() => vec![s.trim().to_string()],
        _ => vec![],
    }
}
