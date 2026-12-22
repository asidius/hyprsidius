//! Update centre: pending updates from every pacman repo (not just the first one that has a package), the AUR and Flatpak.
//! pacman's own upgrade picks, for each package, the first repo in pacman.conf that has it. A newer build in a later
//! repo (say Omarchy's Helium while CachyOS comes first) is never offered, so it's looked for here and listed as "other repo".

use crate::{config, paths, py, sys};
use serde_json::{json, Value};
use std::collections::{HashMap, HashSet};
use std::path::PathBuf;

#[derive(Clone, Debug, PartialEq)]
pub struct Upd { pub name: String, pub old: String, pub new: String, pub repo: String, pub kind: String, pub first: String }

impl Upd {
    pub fn to_json(&self) -> Value { json!({"name": self.name, "old": self.old, "new": self.new, "repo": self.repo, "kind": self.kind, "first": self.first}) }
    pub fn from_json(v: &Value) -> Upd {
        let g = |k: &str| v.get(k).map(py::s).unwrap_or_default();
        Upd { name: g("name"), old: g("old"), new: g("new"), repo: g("repo"), kind: g("kind"), first: g("first") }
    }
}

// ---------------------------------------------------------------- version order (port of libalpm's vercmp)
fn rpmvercmp(a: &str, b: &str) -> i32 {
    if a == b { return 0; }
    let (a, b) = (a.as_bytes(), b.as_bytes());
    let (mut one, mut two, mut p1, mut p2) = (0usize, 0usize, 0usize, 0usize);
    while one < a.len() && two < b.len() {
        while one < a.len() && !a[one].is_ascii_alphanumeric() { one += 1; }
        while two < b.len() && !b[two].is_ascii_alphanumeric() { two += 1; }
        if one >= a.len() || two >= b.len() { break; }
        if one - p1 != two - p2 { return if one - p1 < two - p2 { -1 } else { 1 }; }
        p1 = one; p2 = two;
        let isnum = a[p1].is_ascii_digit();
        if isnum {
            while one < a.len() && a[one].is_ascii_digit() { one += 1; }
            while two < b.len() && b[two].is_ascii_digit() { two += 1; }
        } else {
            while one < a.len() && a[one].is_ascii_alphabetic() { one += 1; }
            while two < b.len() && b[two].is_ascii_alphabetic() { two += 1; }
        }
        if p2 == two { return if isnum { 1 } else { -1 }; }
        let (x, y) = (&a[p1..one], &b[p2..two]);
        let rc = if isnum {
            let xs: &[u8] = { let mut t = x; while t.first() == Some(&b'0') { t = &t[1..]; } t };
            let ys: &[u8] = { let mut t = y; while t.first() == Some(&b'0') { t = &t[1..]; } t };
            if xs.len() != ys.len() { if xs.len() > ys.len() { 1 } else { -1 } } else { xs.cmp(ys) as i32 }
        } else { x.cmp(y) as i32 };
        if rc != 0 { return rc; }
        p1 = one; p2 = two;
    }
    let (ea, eb) = (one >= a.len(), two >= b.len());
    if ea && eb { return 0; }
    if (ea && !b[two].is_ascii_alphabetic()) || (!ea && a[one].is_ascii_alphabetic()) { -1 } else { 1 }
}

fn split_evr(v: &str) -> (&str, &str, Option<&str>) {
    let (epoch, rest) = match v.split_once(':') { Some((e, r)) if e.chars().all(|c| c.is_ascii_digit()) && !e.is_empty() => (e, r), _ => ("0", v) };
    match rest.rsplit_once('-') { Some((ver, rel)) => (epoch, ver, Some(rel)), None => (epoch, rest, None) }
}

/// -1, 0, 1 like `vercmp`.
pub fn vercmp(a: &str, b: &str) -> i32 {
    if a == b { return 0; }
    let ((ea, va, ra), (eb, vb, rb)) = (split_evr(a), split_evr(b));
    let c = rpmvercmp(ea, eb);
    if c != 0 { return c; }
    let c = rpmvercmp(va, vb);
    if c != 0 { return c; }
    match (ra, rb) { (Some(x), Some(y)) => rpmvercmp(x, y), _ => 0 }
}

// ---------------------------------------------------------------- finding updates
pub fn cache_file() -> PathBuf { paths::home().join(".cache/hyprsidius/updates.json") }
pub fn available() -> bool { sys::which("pacman").is_some() }

fn temp_db() -> PathBuf { paths::runtime().join("hyprsidius-updates-db") }

/// Run pacman the way Omarchy allows (its wrapper refuses direct use without this variable).
fn pacman(args: &[&str], fake: bool) -> Option<(bool, String, String)> {
    let mut argv: Vec<&str> = vec![];
    if fake && sys::which("fakeroot").is_some() { argv.extend(["fakeroot", "--"]); }
    argv.push("pacman");
    argv.extend(args);
    let o = std::process::Command::new(argv[0]).args(&argv[1..]).env("OMARCHY_ALLOW_DIRECT_PACMAN", "1").env("LC_ALL", "C")
        .stdin(std::process::Stdio::null()).output().ok()?;
    Some((o.status.success(), String::from_utf8_lossy(&o.stdout).into_owned(), String::from_utf8_lossy(&o.stderr).into_owned()))
}

/// Download every repo's database into a private folder (no root, no fakeroot): the first mirror that answers wins.
/// Only package versions are read from these copies; installing still goes through the real pacman.
/// Returns the folder and, if some repo couldn't be fetched, why.
fn refresh_db() -> (Option<PathBuf>, Option<String>) {
    let db = temp_db();
    if std::fs::create_dir_all(db.join("sync")).is_err() { return (None, Some("Couldn't make a temporary folder".into())); }
    let local = db.join("local");
    if !local.exists() { let _ = std::os::unix::fs::symlink("/var/lib/pacman/local", &local); }
    let repos: Vec<String> = sys::run_out(&["pacman-conf", "--repo-list"]).unwrap_or_default().lines().map(|l| l.trim().to_string()).filter(|l| !l.is_empty()).collect();
    if repos.is_empty() { return (Some(db), Some("pacman-conf lists no repositories".into())); }
    let mut bad: Vec<String> = vec![];
    for r in &repos {
        let file = db.join("sync").join(format!("{}.db", r));
        let servers: Vec<String> = sys::run_out(&["pacman-conf", "-r", r, "Server"]).unwrap_or_default().lines().map(|l| l.trim().to_string()).filter(|l| !l.is_empty()).collect();
        let mut ok = false;
        for sv in servers.iter().take(4) {
            let url = format!("{}/{}.db", sv.trim_end_matches('/'), r);
            let tmp = db.join("sync").join(format!("{}.db.part", r));
            let _ = std::fs::remove_file(&tmp);
            if sys::run_ok(&["curl", "-fsSL", "--connect-timeout", "8", "--max-time", "90", "-o", &tmp.to_string_lossy(), &url]) && std::fs::metadata(&tmp).map(|m| m.len() > 0).unwrap_or(false) {
                ok = std::fs::rename(&tmp, &file).is_ok();
                if ok { break; }
            }
            let _ = std::fs::remove_file(&tmp);
        }
        if !ok { bad.push(r.clone()); }
    }
    let err = if bad.is_empty() { None } else { Some(format!("Couldn't download the database for {}", bad.join(", "))) };
    (Some(db), err)
}

fn ignored() -> HashSet<String> {
    sys::run_out(&["pacman-conf", "IgnorePkg"]).unwrap_or_default().split_whitespace().map(String::from).collect()
}

/// (repo, name, version) for every package in every repo, in pacman.conf order.
pub fn parse_sl(out: &str) -> Vec<(String, String, String)> {
    out.lines().filter_map(|l| { let mut p = l.split_whitespace(); Some((p.next()?.to_string(), p.next()?.to_string(), p.next()?.to_string())) }).collect()
}
pub fn parse_q(out: &str) -> HashMap<String, String> {
    out.lines().filter_map(|l| { let mut p = l.split_whitespace(); Some((p.next()?.to_string(), p.next()?.to_string())) }).collect()
}

/// Compare what's installed with every repo's version. Pure, so it can be tested.
pub fn compare(sl: &[(String, String, String)], installed: &HashMap<String, String>, skip: &HashSet<String>) -> Vec<Upd> {
    let mut by: HashMap<&str, Vec<(&str, &str)>> = HashMap::new();
    for (r, n, v) in sl { by.entry(n.as_str()).or_default().push((r.as_str(), v.as_str())); }
    let mut out = vec![];
    for (name, old) in installed {
        if skip.contains(name) { continue; }
        let Some(c) = by.get(name.as_str()) else { continue };
        let first = c[0].0;
        let mut best = c[0];
        for x in &c[1..] { if vercmp(x.1, best.1) > 0 { best = *x; } }
        if vercmp(best.1, old) > 0 {
            let kind = if best.0 == first { "repo" } else { "other" };
            out.push(Upd { name: name.clone(), old: old.clone(), new: best.1.into(), repo: best.0.into(), kind: kind.into(), first: first.into() });
        }
    }
    out.sort_by(|a, b| (a.kind != "other", a.name.as_str()).cmp(&(b.kind != "other", b.name.as_str())));
    out
}

pub fn aur_helper() -> Option<&'static str> { ["paru", "yay"].into_iter().find(|h| sys::which(h).is_some()) }

pub fn parse_aur(out: &str) -> Vec<(String, String, String)> {
    out.lines().filter_map(|l| {
        let p: Vec<&str> = l.split_whitespace().collect();
        if p.len() >= 4 && p[2] == "->" { Some((p[0].to_string(), p[1].to_string(), p[3].to_string())) } else { None }
    }).collect()
}

pub fn check(cfg: &config::Cfg) -> (Vec<Upd>, Option<String>) {
    let uc = cfg.get("updates").cloned().unwrap_or(Value::Null);
    let flag = |k: &str| uc.get(k).map(py::truthy).unwrap_or(true);
    let mut items: Vec<Upd> = vec![];
    let mut err: Option<String> = None;
    if available() {
        let (db, e) = refresh_db();
        err = e;
        let d = db.as_ref().map(|p| p.to_string_lossy().into_owned());
        let sl = match &d { Some(d) => pacman(&["--dbpath", d, "-Sl"], false), None => pacman(&["-Sl"], false) }.map(|x| x.1).unwrap_or_default();
        let q = pacman(&["-Q"], false).map(|x| x.1).unwrap_or_default();
        if sl.trim().is_empty() && err.is_none() { err = Some("pacman -Sl returned nothing".into()); }
        items = compare(&parse_sl(&sl), &parse_q(&q), &ignored());
    }
    if flag("aur") {
        if let Some(h) = aur_helper() {
            let out = sys::run_out(&["timeout", "90", h, "-Qua"]).unwrap_or_default();
            let have: HashSet<String> = items.iter().map(|u| u.name.clone()).collect();
            for (n, o, w) in parse_aur(&out) {
                if !have.contains(&n) { items.push(Upd { name: n, old: o, new: w, repo: "AUR".into(), kind: "aur".into(), first: "AUR".into() }); }
            }
        }
    }
    if flag("flatpak") && sys::which("flatpak").is_some() {
        let out = sys::run_out(&["timeout", "90", "flatpak", "remote-ls", "--updates", "--app", "--columns=application,version,origin"]).unwrap_or_default();
        for l in out.lines() {
            let p: Vec<&str> = l.split('\t').collect();
            if p.len() >= 1 && !p[0].trim().is_empty() {
                items.push(Upd { name: p[0].trim().into(), old: String::new(), new: p.get(1).map(|s| s.trim()).unwrap_or("").into(),
                                 repo: p.get(2).map(|s| s.trim()).unwrap_or("flathub").into(), kind: "flatpak".into(), first: String::new() });
            }
        }
    }
    (items, err)
}

// ---------------------------------------------------------------- cache and notification
pub fn now() -> u64 { std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0) }

pub fn save(items: &[Upd], notified: Option<String>, err: Option<String>) {
    let prev = load_raw();
    let notified = notified.or_else(|| prev.get("notified").map(py::s)).unwrap_or_default();
    let v = json!({"time": now(), "items": items.iter().map(Upd::to_json).collect::<Vec<_>>(), "notified": notified, "error": err.unwrap_or_default()});
    let f = cache_file();
    if let Some(p) = f.parent() { let _ = std::fs::create_dir_all(p); }
    let _ = std::fs::write(f, serde_json::to_string(&v).unwrap_or_default());
}
fn load_raw() -> Value { std::fs::read_to_string(cache_file()).ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or(Value::Null) }

/// (when it was checked in unix seconds, items); None if never checked.
pub fn load() -> Option<(u64, Vec<Upd>)> {
    let v = load_raw();
    let t = v.get("time")?.as_u64()?;
    Some((t, v.get("items")?.as_array()?.iter().map(Upd::from_json).collect()))
}
pub fn last_error() -> String { load_raw().get("error").map(py::s).unwrap_or_default() }
pub fn pending_count() -> usize { load().map(|x| x.1.len()).unwrap_or(0) }

pub fn ago(t: u64) -> String {
    let s = now().saturating_sub(t);
    if s < 90 { "just now".into() } else if s < 5400 { format!("{} min ago", s / 60) } else if s < 172800 { format!("{} h ago", s / 3600) } else { format!("{} days ago", s / 86400) }
}

fn signature(items: &[Upd]) -> String {
    let mut v: Vec<String> = items.iter().map(|u| format!("{}={}", u.name, u.new)).collect();
    v.sort();
    format!("{:x}", md5::compute(v.join("\n")))
}

pub fn summary(items: &[Upd]) -> (String, String) {
    let other = items.iter().filter(|u| u.kind == "other").count();
    let title = format!("{} update{} available", items.len(), if items.len() == 1 { "" } else { "s" });
    let mut names: Vec<String> = items.iter().filter(|u| u.kind == "other").take(3).map(|u| format!("{} ({})", u.name, u.repo)).collect();
    for u in items.iter().filter(|u| u.kind != "other") { if names.len() >= 5 { break; } names.push(u.name.clone()); }
    let mut body = names.join(", ");
    if items.len() > names.len() { body.push_str(&format!(" and {} more", items.len() - names.len())); }
    if other > 0 { body.push_str(&format!("\n{} newer in another repo than pacman would pick", other)); }
    (title, body)
}

/// Check, store, and notify once per new set of updates. Returns the items.
pub fn run_check(notify: bool) -> Vec<Upd> {
    let cfg = config::load_config();
    let (items, err) = check(&cfg);
    let sig = if items.is_empty() { String::new() } else { signature(&items) };
    let seen = load_raw().get("notified").map(py::s).unwrap_or_default();
    let fire = notify && !items.is_empty() && sig != seen;
    save(&items, Some(if items.is_empty() { String::new() } else if fire { sig } else { seen }), err);
    if fire {
        let (t, b) = summary(&items);
        std::thread::spawn(move || announce(&t, &b));
    }
    items
}

/// A notification with an Open button where the notification daemon supports actions.
fn announce(title: &str, body: &str) {
    if sys::which("notify-send").is_none() { return; }
    let out = std::process::Command::new("notify-send").args(["-a", "Hyprsidius", "-i", "hyprsidius", "-t", "30000", "-A", "open=Open updates", title, body])
        .stdin(std::process::Stdio::null()).stderr(std::process::Stdio::null()).output();
    match out {
        Ok(o) if o.status.success() => { if String::from_utf8_lossy(&o.stdout).trim() == "open" { sys::spawn_self(&["--page", "updates"]); } }
        _ => sys::notify(title, body),
    }
}

/// Background loop for the service/tray process: first check shortly after start, then every few hours.
pub fn start_loop() {
    std::thread::spawn(|| {
        std::thread::sleep(std::time::Duration::from_secs(90));
        loop {
            let c = config::load_config();
            let uc = c.get("updates").cloned().unwrap_or(Value::Null);
            let on = uc.get("notify").map(py::truthy).unwrap_or(true);
            let hours = uc.get("hours").map(py::float).unwrap_or(6.0).clamp(1.0, 168.0);
            let due = load().map(|(t, _)| now().saturating_sub(t) as f64 >= hours * 3600.0 - 60.0).unwrap_or(true);
            if on && due && available() { run_check(true); }
            std::thread::sleep(std::time::Duration::from_secs(300));
        }
    });
}

// ---------------------------------------------------------------- applying
fn q(s: &str) -> String { py::shquote(s) }

const PAC: &str = "PAC(){ sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman \"$@\"; }\n";

/// Bash that installs one repo package. The newer version was found in a private copy of the databases, so pacman's own
/// may not know it yet and would install the old one again. Refreshing only the databases risks a half-updated system,
/// so then everything is updated together.
fn one(u: &Upd) -> String {
    let t = if u.kind == "other" { format!("{}/{}", q(&u.repo), q(&u.name)) } else { q(&u.name) };
    format!("have=$(LC_ALL=C OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -Si {t} 2>/dev/null | sed -n 's/^Version *: *//p' | head -n1)\n\
             if [ -n \"$have\" ] && [ \"$(vercmp \"$have\" {new})\" -ge 0 ]; then\n  PAC -S {t} || exit 1\n\
             else\n  echo {name}' {ver} needs the newest package lists, so the whole system is updated with it.'\n  PAC -Syu {t} || exit 1\nfi\n",
        new = q(&u.new), name = q(&u.name), ver = u.new.replace('\'', ""))
}

/// Bash that installs the updates (all, or just the named one) in a terminal.
pub fn script(items: &[Upd], only: Option<&str>) -> String {
    let sel: Vec<&Upd> = items.iter().filter(|u| only.map(|o| o == u.name).unwrap_or(true)).collect();
    let mut s = String::from("set -u\n");
    s.push_str(PAC);
    let others: Vec<String> = sel.iter().filter(|u| u.kind == "other").map(|u| q(&format!("{}/{}", u.repo, u.name))).collect();
    if only.is_none() {
        s.push_str(&format!("echo ':: System packages'\nPAC -Syu {} || exit 1\n", others.join(" ")));
        if sel.iter().any(|u| u.kind == "aur") {
            if let Some(h) = aur_helper() { s.push_str(&format!("echo ':: AUR packages'\n{} -Sua || true\n", h)); }
        }
        if sel.iter().any(|u| u.kind == "flatpak") { s.push_str("echo ':: Flatpak apps'\nflatpak update -y || true\n"); }
    } else {
        for u in &sel {
            match u.kind.as_str() {
                "aur" => if let Some(h) = aur_helper() { s.push_str(&format!("{} -S {}\n", h, q(&u.name))); },
                "flatpak" => s.push_str(&format!("flatpak update -y {}\n", q(&u.name))),
                _ => s.push_str(&one(u)),
            }
        }
    }
    s.push_str(&format!("{} --check-updates >/dev/null 2>&1\n", q(&paths::bin().to_string_lossy())));
    s
}

pub fn apply(items: &[Upd], only: Option<&str>) -> Option<String> {
    let term = sys::run_in_terminal(&format!("{}echo; read -r -p 'Done. Press Enter to close. ' _", script(items, only)));
    crate::apps::forget_index();
    term
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn order() {
        for (a, b, w) in [("1.0-1", "1.0-2", -1), ("2:1.0-1", "1.9-1", 1), ("1.10-1", "1.9-1", 1), ("1.0rc1-1", "1.0-1", -1), ("1.0a-1", "1.0-1", -1),
                          ("1.0.1-1", "1.0-1", 1), ("r12.abc-1", "r9.abc-1", 1), ("1.0-1", "1.0-1", 0), ("20240101-1", "20231231-5", 1)] {
            assert_eq!(vercmp(a, b), w, "{} vs {}", a, b);
            assert_eq!(vercmp(b, a), -w, "{} vs {}", b, a);
        }
    }
    #[test]
    fn other_repo() {
        let sl = parse_sl("cachyos helium 1.0-1\nomarchy helium 1.2-1\ncore linux 6.1-1\ncachyos linux 6.0-1\nextra old 1-1 [installed]\n");
        let inst: HashMap<String, String> = [("helium", "1.0-1"), ("linux", "6.0-1"), ("old", "1-1")].iter().map(|(a, b)| (a.to_string(), b.to_string())).collect();
        let u = compare(&sl, &inst, &HashSet::new());
        assert_eq!(u.len(), 2);
        assert_eq!((u[0].name.as_str(), u[0].repo.as_str(), u[0].kind.as_str()), ("helium", "omarchy", "other"));
        assert_eq!((u[1].name.as_str(), u[1].repo.as_str(), u[1].kind.as_str()), ("linux", "core", "repo"));
    }
    #[test]
    fn scripts() {
        let it = vec![Upd { name: "helium-browser".into(), old: "1".into(), new: "2".into(), repo: "omarchy".into(), kind: "other".into(), first: "cachyos".into() }];
        let all = script(&it, None);
        assert!(all.contains("PAC -Syu omarchy/helium-browser || exit 1"), "{}", all);
        assert!(script(&it, Some("helium-browser")).contains("PAC -S omarchy/helium-browser"));
    }
    /// Runs the real script against stand-ins for pacman, vercmp and sudo.
    #[test]
    fn single_package_with_old_lists() {
        use std::os::unix::fs::PermissionsExt;
        let d = std::env::temp_dir().join(format!("hyprsidius-test-{}", std::process::id()));
        std::fs::create_dir_all(&d).unwrap();
        for (n, body) in [("pacman", "case \"$1\" in -Si) echo \"Repository : x\"; echo \"Version         : $HAVE\";; *) echo \"RUN $*\";; esac"),
                          ("vercmp", "[ \"$1\" = \"$2\" ] && echo 0 || echo -1"), ("sudo", "exec \"$@\"")] {
            let f = d.join(n);
            std::fs::write(&f, format!("#!/bin/sh\n{}\n", body)).unwrap();
            std::fs::set_permissions(&f, std::fs::Permissions::from_mode(0o755)).unwrap();
        }
        let run = |kind: &str, have: &str| {
            let u = Upd { name: "helium".into(), old: "1-1".into(), new: "2-1".into(), repo: "omarchy".into(), kind: kind.into(), first: "cachyos".into() };
            let o = std::process::Command::new("bash").arg("-c").arg(format!("set -u\n{}{}", PAC, one(&u))).env("HAVE", have)
                .env("PATH", format!("{}:{}", d.display(), std::env::var("PATH").unwrap())).output().unwrap();
            String::from_utf8_lossy(&o.stdout).into_owned() + &String::from_utf8_lossy(&o.stderr)
        };
        assert_eq!(run("other", "2-1"), "RUN -S omarchy/helium\n");
        assert_eq!(run("repo", "2-1"), "RUN -S helium\n");
        let stale = run("other", "1-1");
        assert!(stale.ends_with("RUN -Syu omarchy/helium\n") && stale.starts_with("helium 2-1 needs"), "{}", stale);
        assert!(run("repo", "").ends_with("RUN -Syu helium\n"));
        let _ = std::fs::remove_dir_all(&d);
    }
}
