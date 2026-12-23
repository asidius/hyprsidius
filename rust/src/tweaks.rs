//! Tweaks (CachyOS performance stack on Omarchy), Set up this PC, Folio fix, cursor, ArtCraft, mvpn, gaming helpers.

use crate::apps;
use crate::config::{self, gs};
use crate::osdetect::{self as O, BAZZITE, OMARCHY};
use crate::paths;
use crate::py::shquote;
use crate::sys;
use crate::tweak_scripts as S;
use regex::Regex;
use std::path::{Path, PathBuf};

pub const TWEAKS: [(&str, &str, &str); 9] = [
    ("repos", "CachyOS repositories", "Not recommended on Omarchy: mixing the two breaks updates. Adds CachyOS's optimised repos (znver4 on your Ryzen), puts them above Arch's (Omarchy's own repo stays first), switches on multilib, then updates so packages come from CachyOS builds."),
    ("gaming", "Gaming meta packages", "Steam, your GPU's 32-bit drivers, MangoHud, cachyos-gaming-meta and proton-cachyos-slr."),
    ("scheduler", "Schedulers (sched-ext)", "scx-scheds and scx-tools, plus scx_loader so game-performance can switch to gaming mode."),
    ("perf", "CachyOS system tuning", "cachyos-settings (sysctl, I/O schedulers, hugepages, game-performance), power-profiles-daemon, ananicy-cpp with rules, systemd-oomd. Turns off tlp or tuned if running."),
    ("swap", "zram swap, zswap off", "Compressed RAM swap above any swapfile (kept for hibernation), as CachyOS does. Stops swappiness 150 from pushing game memory to disk."),
    ("shader", "12 GB shader cache", "MESA_SHADER_CACHE_MAX_SIZE=12G in ~/.config/environment.d/gaming.conf."),
    ("vrr", "VRR for fullscreen games, no tearing", "misc.vrr = 3 and allow_tearing = false in ~/.config/hypr/looknfeel.lua, matching CachyOS."),
    ("kernel", "CachyOS kernel", "linux-cachyos as the default kernel."),
    ("eac", "Easy Anti-Cheat kernel", "linux-cachyos-eac for Fortnite, as a separate boot entry. Checks your BIOS settings first and tells you what to change. Needs the Limine boot loader; skipped on others."),
];
/// The steps that touch the boot setup; left out of "Without kernel changes".
pub const KERNEL_KEYS: [&str; 2] = ["kernel", "eac"];
/// Extra key for Set up this PC: the tweaks without KERNEL_KEYS.
pub const NO_KERNEL: &str = "nokernel";
pub const SETUPS: [&str; 2] = ["Full performance", "Without kernel changes"];
pub const SCHED_MODES: [(&str, &str); 2] = [("none", "None: BORE, like stock CachyOS (recommended)"), ("lavd", "scx_lavd all the time (auto power, performance while gaming)")];

fn cache() -> PathBuf { let p = paths::home().join(".cache/hyprsidius"); let _ = std::fs::create_dir_all(&p); p }
fn hs_bin() -> String { shquote(&paths::bin().to_string_lossy()) }
fn chmod_x(p: &Path) { use std::os::unix::fs::PermissionsExt; let _ = std::fs::set_permissions(p, std::fs::Permissions::from_mode(0o755)); }

fn step(k: &str) -> &'static str {
    match k { "repos" => S::STEP_REPOS, "gaming" => S::STEP_GAMING, "scheduler" => S::STEP_SCHEDULER, "perf" => S::STEP_PERF,
              "swap" => S::STEP_SWAP, "shader" => S::STEP_SHADER, "kernel" => S::STEP_KERNEL, "eac" => S::STEP_EAC, _ => S::STEP_VRR }
}

pub fn build_script(selected: &[&str], sched: &str) -> String {
    let sel: Vec<&str> = TWEAKS.iter().map(|t| t.0).filter(|k| selected.contains(k)).collect();
    let eac = sel.contains(&"eac");
    let (h1, h2) = S::HEAD.split_once("# @bios-check\n").unwrap();
    let mut out = vec![h1.to_string(), format!("HS_WHAT={}", shquote(&format!("tweaks {} {}", sched, sel.join(" ")))), format!("HS_BIN={}", hs_bin())];
    if eac { out.push(S::EAC_PRE.into()); out.push(S::BIOS_CHECK.into()); }
    else { out.push("\"$HS_BIN\" --resume-clear".into()); }  // this run replaces one that was waiting
    out.extend([h2.to_string(), format!("HS_APP={}", shquote(&paths::app_dir().to_string_lossy())),
                       format!("HS_SCHED={}", shquote(sched)),
                       format!("HS_GAME_PKGS=({})", game_pkgs().iter().map(|p| shquote(p)).collect::<Vec<_>>().join(" "))]);
    if !sel.contains(&"repos") {
        out.push(r#"grep -q '^\[cachyos' /etc/pacman.conf || { echo "CachyOS repos aren't added: package steps skipped."; STOP_PKGS=1; }"#.into());
    }
    if !sel.contains(&"repos") && (sel.contains(&"kernel") || eac) { out.push(S::SYNC.into()); }
    out.extend(sel.iter().map(|k| step(k).to_string()));
    out.push(S::TAIL.into());
    out.join("\n")
}

pub fn run(selected: &[&str], sched: &str) -> Option<String> {
    let p = cache().join("omarchy-tweaks.sh");
    let _ = std::fs::write(&p, build_script(selected, sched));
    chmod_x(&p);
    sys::run_in_terminal(&format!("bash {}; echo; read -r -p 'Press Enter to close. ' _", shquote(&p.to_string_lossy())))
}

pub fn run_undo(remove_repos: bool) -> Option<String> {
    let p = cache().join("omarchy-tweaks-undo.sh");
    let body = S::UNDO.replacen("set -uo pipefail\n", &format!("set -uo pipefail\nHS_BIN={}\n", hs_bin()), 1);
    let _ = std::fs::write(&p, format!("{}{}{}", body, if remove_repos { S::UNDO_REPOS } else { "" }, S::UNDO_TAIL));
    chmod_x(&p);
    sys::run_in_terminal(&format!("bash {}; echo; read -r -p 'Press Enter to close. ' _", shquote(&p.to_string_lossy())))
}

/// pacman.conf order: [options], [omarchy] (so its Hyprland and the plugins built for it win), [cachyos*], the rest; multilib on.
pub const ML_MARK: &str = "# hyprsidius: current Arch multilib, to match CachyOS";
const ML_SERVER: &str = "Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch";

pub fn pacman_reorder(text: &str) -> String {
    let mut lines: Vec<String> = text.split('\n').map(String::from).collect();
    let ml = Regex::new(r"^\s*#\s*\[multilib\]\s*$").unwrap();
    let inc = Regex::new(r"^\s*#\s*Include\s*=").unwrap();
    for i in 0..lines.len() {
        if ml.is_match(&lines[i]) {
            lines[i] = "[multilib]".into();
            for j in i + 1..(i + 4).min(lines.len()) {
                if inc.is_match(&lines[j]) { lines[j] = lines[j].trim_start_matches(['#', ' ', '\t']).to_string(); break; }
                if !lines[j].trim().is_empty() && !lines[j].trim_start().starts_with('#') { break; }
            }
        }
    }
    let sec = Regex::new(r"^\[([^\]]+)\]\s*$").unwrap();
    let mut head: Vec<String> = vec![];
    let mut sections: Vec<(String, Vec<String>)> = vec![];
    for l in lines {
        if let Some(m) = sec.captures(&l) { sections.push((m[1].to_string(), vec![l.clone()])); }
        else if let Some(s) = sections.last_mut() { s.1.push(l); } else { head.push(l); }
    }
    if sections.is_empty() { return text.to_string(); }
    // lib32 packages are pinned to the exact version of their 64-bit twin; Omarchy's delayed mirror falls behind CachyOS
    if sections.iter().any(|s| s.0.starts_with("cachyos")) {
        if let Some(m) = sections.iter_mut().find(|s| s.0 == "multilib") {
            if !m.1.iter().any(|l| l == ML_MARK) { m.1.splice(1..1, [ML_MARK.to_string(), ML_SERVER.to_string()]); }
        }
    }
    let body = |s: &(String, Vec<String>)| { let mut b = s.1.clone(); while b.len() > 1 && b.last().unwrap().trim().is_empty() { b.pop(); } b };
    let kind = |n: &str| if n == "options" { 0 } else if n == "omarchy" { 1 } else if n.starts_with("cachyos") { 2 } else { 3 };
    let mut out = head;
    while out.last().map(|l| l.trim().is_empty()).unwrap_or(false) { out.pop(); }
    for k in 0..4 {
        for s in sections.iter().filter(|s| kind(&s.0) == k) {
            if !out.is_empty() { out.push(String::new()); }
            out.extend(body(s));
        }
    }
    out.join("\n").trim_end_matches('\n').to_string() + "\n"
}

pub fn pacman_order_main(path: &str) -> i32 {
    let Ok(old) = std::fs::read_to_string(path) else { eprintln!("can't read {}", path); return 1 };
    let new = pacman_reorder(&old);
    let order = |t: &str| Regex::new(r"(?m)^\[([^\]]+)\]\s*$").unwrap().captures_iter(t).map(|c| c[1].to_string()).collect::<Vec<_>>().join(" ");
    if new == old { println!("pacman.conf already in the right order: {}", order(&old)); return 0; }
    let bak = format!("{}.hyprsidius-{}", path, sys::run_out(&["date", "+%Y%m%d-%H%M%S"]).unwrap_or_default().trim());
    if std::fs::copy(path, &bak).is_err() || std::fs::write(path, &new).is_err() { eprintln!("couldn't write {}", path); return 1; }
    println!("pacman.conf order: {} (old file: {})", order(&new), bak);
    0
}

/// Undo of the VRR step: remove Hyprsidius's block from looknfeel.lua.
pub fn strip_vrr(path: &str) -> i32 {
    let Ok(t) = std::fs::read_to_string(path) else { return 1 };
    let re = Regex::new(r"(?s)\n*-- hyprsidius-tweaks-vrr:.*?\n\}\)\n").unwrap();
    if std::fs::write(path, re.replace_all(&t, "\n").into_owned()).is_ok() { 0 } else { 1 }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn bash_ok(s: &str) {
        let p = std::env::temp_dir().join(format!("hs-test-{}-{}.sh", std::process::id(), s.len()));
        std::fs::write(&p, s).unwrap();
        let o = std::process::Command::new("bash").arg("-n").arg(&p).output().unwrap();
        let _ = std::fs::remove_file(&p);
        assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    }
    #[test]
    fn scripts_parse() {
        let all: Vec<&str> = TWEAKS.iter().map(|t| t.0).collect();
        bash_ok(&build_script(&all, "none"));
        for k in &all { bash_ok(&build_script(&[k], "lavd")); }
        bash_ok(&format!("{}{}{}", S::UNDO, S::UNDO_REPOS, S::UNDO_TAIL));
        let c = eac_cachy_script(O::CACHY_KDE);
        assert!(c.contains("--resume-arm") && !c.contains("@bios-check"));
        bash_ok(&c);
        let keys = ["tweaks", "steam", NO_KERNEL];
        bash_ok(&newpc_script(OMARCHY, &keys));
    }
    #[test]
    fn no_kernel_changes_boot_nothing() {
        let sel: Vec<&str> = TWEAKS.iter().map(|t| t.0).filter(|k| !KERNEL_KEYS.contains(k)).collect();
        assert_eq!(sel.len(), 7);
        let s = build_script(&sel, "none");
        for bad in ["omarchy-kernel", "omarchy-boot-rebuild", "omarchy-boot-cmdline", "linux-cachyos", "--resume-arm", "ENABLE_UKI"] { assert!(!s.contains(bad), "{}", bad); }
    }
    #[test]
    fn repo_order() {
        let t = "[options]\nArchitecture = auto\n\n[omarchy]\nServer = x\n\n[core]\nInclude = m\n\n#[multilib]\n#Include = m\n\n[cachyos]\nInclude = c\n";
        let n = pacman_reorder(t);
        let at = |s: &str| n.find(s).unwrap();
        assert!(at("[options]") < at("[omarchy]") && at("[omarchy]") < at("[cachyos]") && at("[cachyos]") < at("[core]"));
        assert!(n.contains(&format!("\n[multilib]\n{}\n{}\nInclude = m", ML_MARK, ML_SERVER)), "{}", n);
        assert_eq!(pacman_reorder(&n), n);
    }
}

// ---------------------------------------------------------------- gaming
fn pkg(name: &str) -> bool { sys::which("pacman").is_some() && sys::run_ok(&["pacman", "-Qq", name]) }
fn flatpak_has(app: &str) -> bool {
    sys::which("flatpak").is_some() && sys::run_out(&["flatpak", "list", "--app", "--columns=application"]).unwrap_or_default().split_whitespace().any(|x| x == app)
}
fn cachy_repos() -> bool { std::fs::read_to_string("/etc/pacman.conf").map(|t| t.lines().any(|l| l.starts_with("[cachyos"))).unwrap_or(false) }

pub fn proton_installed(os: &str) -> bool {
    if os == BAZZITE { flatpak_has("com.vysp3r.ProtonPlus") } else { pkg("proton-cachyos-slr") || pkg("proton-cachyos") }
}

pub fn proton_script(os: &str) -> String {
    if os == BAZZITE {
        return "flatpak install -y --user flathub com.vysp3r.ProtonPlus && echo && echo 'Open ProtonPlus, pick Steam, add Proton-CachyOS, then restart Steam.'".into();
    }
    if os == OMARCHY && !cachy_repos() { return String::new(); }
    "p=proton-cachyos-slr; pacman -Si $p >/dev/null 2>&1 || p=proton-cachyos; sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm $p protonplus && echo && echo 'Restart Steam, then pick proton-cachyos per game (Properties > Compatibility).'".into()
}

/// (title, why, option) best first.
pub fn launch_options(os: &str, gpu: Option<&str>) -> Vec<(String, String, String)> {
    let amd = gpu == Some("amd");
    let fsr = if amd { "PROTON_FSR4_UPGRADE=1 " } else { "" };
    let (mut rows, lead) = if os == BAZZITE {
        (vec![("Best default".to_string(), if amd { "FSR 4 for games with FSR 3.1 or newer".to_string() } else { "Plain Proton".into() }, format!("{}%command%", fsr)),
              ("With MangoHud".into(), "Same, plus your overlay".into(), format!("{}MANGOHUD=1 %command%", fsr))], fsr.to_string())
    } else {
        (vec![("Best default".to_string(), format!("{}performance mode while the game runs", if amd { "FSR 4 for games with FSR 3.1 or newer, and " } else { "" }), format!("{}game-performance %command%", fsr)),
              ("With MangoHud".into(), "Same, plus your overlay".into(), format!("{}game-performance mangohud %command%", fsr))], format!("{}game-performance ", fsr))
    };
    rows.push(("If a game hangs or the audio drifts".into(), "Turns off NTSYNC for that game".into(), format!("PROTON_NO_NTSYNC=1 {}%command%", lead)));
    rows
}

// ---------------------------------------------------------------- Set up this PC
pub fn newpc_step(k: &str) -> (&'static str, &'static str) {
    match k {
        "tweaks" => ("Omarchy tweaks", "The CachyOS performance stack from the Tweaks page"),
        "apps" => ("Your apps", "Discord, Helium, Spotify, Starship, kitty, fastfetch, Luciole (where available)"),
        "steam" => ("Steam and graphics libraries", "Steam, 32-bit Vulkan and your GPU's drivers from the official repos"),
        "proton" => ("Proton-CachyOS", "Plus ProtonPlus to manage other versions"),
        "mangohud" => ("MangoHud config", "Your overlay layout, aimed at the discrete GPU"),
        "terminal" => ("Your terminal setup", "kitty, fish, Starship and fastfetch the way you have them. After Noir Glass, so yours wins"),
        _ => ("Noir Glass for KDE", "Theme, panels, lock and login screen. Last, because it needs a logout"),
    }
}

pub fn newpc_plan(os: &str) -> Vec<&'static str> {
    match os {
        OMARCHY => vec!["tweaks", "steam", "proton", "mangohud", "terminal"],
        O::CACHY_HYPR => vec!["steam", "proton", "mangohud", "terminal"],
        O::CACHY_KDE => vec!["apps", "steam", "proton", "mangohud", "noirglass", "terminal"],
        BAZZITE => vec!["apps", "proton", "mangohud", "noirglass", "terminal"],
        _ => vec![],
    }
}

fn eac_cachy_script(os: &str) -> String {
    S::EAC_CACHY.replacen("# @bios-check\n", &format!("HS_WHAT={}\nHS_BIN={}\n{}", shquote(&format!("eac {}", os)), hs_bin(), S::BIOS_CHECK), 1)
}

pub fn eac_run(os: &str) -> Option<String> {
    if os == OMARCHY { return run(&["eac"], "none"); }
    let p = cache().join("eac.sh");
    let _ = std::fs::write(&p, eac_cachy_script(os));
    chmod_x(&p);
    sys::run_in_terminal(&format!("bash {}; echo; read -r -p 'Press Enter to close. ' _", shquote(&p.to_string_lossy())))
}

fn game_pkgs() -> Vec<String> {
    let mut pk = vec![];
    for a in apps::gaming_apps() {
        if ["g-steam", "g-vulkan32", "g-gpu", "g-mangohud"].contains(&gs(&a, "id").as_str()) {
            pk.push(gs(&a, "pkg"));
            pk.extend(a.get("extra_pkgs").and_then(|v| v.as_array()).map(|v| v.iter().map(crate::py::s).collect::<Vec<_>>()).unwrap_or_default());
        }
    }
    pk
}

fn steam_cmd() -> String {
    let pk = game_pkgs();
    format!("if grep -q '^\\[multilib\\]' /etc/pacman.conf; then sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm {}; else echo 'multilib is off: switch it on in /etc/pacman.conf'; false; fi",
            pk.iter().map(|p| shquote(p)).collect::<Vec<_>>().join(" "))
}

pub fn newpc_script(os: &str, keys: &[&str]) -> String {
    let hs = hs_bin();
    let mut out: Vec<String> = vec!["#!/usr/bin/env bash".into(), "set -u".into(), "say(){ printf '\\n\\033[1;97m== %s ==\\033[0m\\n' \"$*\"; }".into(),
        "warn(){ printf '\\033[1;33m  !!\\033[0m %s\\n' \"$*\"; FAILS+=(\"$*\"); }".into(), "FAILS=()".into(),
        format!("echo 'Setting up this PC for {}. Enter your password once.'", O::label(os)),
        "sudo -v || { echo 'No password given. Nothing was changed.'; exit 1; }".into(),
        "( while kill -0 $$ 2>/dev/null; do sudo -n true 2>/dev/null; sleep 45; done ) >/dev/null 2>&1 &".into()];
    let c = cache();
    for k in newpc_plan(os).into_iter().filter(|k| keys.contains(k)) {
        out.push(format!("say {}", shquote(newpc_step(k).0)));
        match k {
            "tweaks" => {
                let p = c.join("omarchy-tweaks.sh");
                let all: Vec<&str> = TWEAKS.iter().map(|t| t.0).filter(|k| !(keys.contains(&NO_KERNEL) && KERNEL_KEYS.contains(k))).collect();
                let _ = std::fs::write(&p, build_script(&all, "none"));
                out.push(format!("HS_NO_REBOOT=1 HS_RESUME={} bash {}; rc=$?", shquote(&format!("newpc {} {}", os, keys.join(" "))), shquote(&p.to_string_lossy())));
                out.push("[ $rc -ne 75 ] || exit 0  # rebooting into the BIOS, it carries on after login".into());
                out.push("[ $rc -eq 0 ] || warn 'tweaks reported problems (see their summary above)'".into());
            }
            "apps" => {
                let ids: Vec<String> = crate::kde::KDE_APPS.iter().filter(|a| !(a.id == "luciole" && os == BAZZITE)).map(|a| a.id.to_string()).collect();
                let p = c.join("kde-apps.sh");
                let _ = std::fs::write(&p, crate::kde::apps_script(&ids, os));
                out.push(format!("bash {} || warn 'some apps failed'", shquote(&p.to_string_lossy())));
            }
            "steam" => out.push(format!("{{ {}; }} || warn 'Steam packages failed'", steam_cmd())),
            "proton" => {
                let mut cmd = proton_script(os);
                if cmd.is_empty() {
                    cmd = "p=proton-cachyos-slr; pacman -Si $p >/dev/null 2>&1 || p=proton-cachyos; sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm $p protonplus".into();
                }
                out.push(format!("{{ {}; }} || warn 'Proton-CachyOS failed'", cmd));
            }
            "mangohud" => out.push(format!("{} --mangohud-conf || warn 'MangoHud config failed'", hs)),
            "terminal" => {
                let p = c.join("my-terminal.sh");
                let _ = std::fs::write(&p, crate::myterm::apply_script(os));
                out.push(format!("bash {} || warn 'terminal setup reported problems'", shquote(&p.to_string_lossy())));
            }
            _ => out.push(format!("(cd {} && bash ./install.sh) || warn 'Noir Glass reported problems'", shquote(&(if crate::kde::blackice_installed() { crate::kde::blackice_dir(os) } else { crate::kde::theme_dir(os) }).to_string_lossy()))),
        }
    }
    out.push("echo".into());
    out.push("if [ ${#FAILS[@]} -eq 0 ]; then printf '\\033[1;32mAll done.\\033[0m\\n'; else printf '\\033[1;33m%d step(s) need a look:\\033[0m\\n' \"${#FAILS[@]}\"; printf '  - %s\\n' \"${FAILS[@]}\"; fi".into());
    out.push(if os == BAZZITE { "echo 'Bazzite: reboot, then run Set up this PC again (or Noir Glass > Install) to finish layered packages.'".into() }
             else if keys.contains(&"noirglass") { "echo 'Log out and back in for Noir Glass.'".into() } else { "echo 'Reboot once so every change applies.'".into() });
    out.join("\n") + "\n"
}

pub fn newpc_run(os: &str, keys: &[&str]) -> Option<String> {
    let p = cache().join("new-pc.sh");
    let _ = std::fs::write(&p, newpc_script(os, keys));
    chmod_x(&p);
    sys::run_in_terminal(&format!("bash {}; echo; read -r -p 'Press Enter to close. ' _", shquote(&p.to_string_lossy())))
}

// ---------------------------------------------------------------- Folio drive mounting fix
fn folio_mark() -> PathBuf { paths::home().join(".cache/hyprsidius/folio-built") }
fn vt(s: &str) -> Vec<i64> { let v = crate::misc::vtuple(s); if v.is_empty() { vec![0] } else { v } }

pub fn folio_package_version() -> Option<String> {
    let out = sys::run_out(&["pacman", "-Q", "folio"])?;
    out.split_whitespace().nth(1).map(|v| v.split('-').next().unwrap_or("").to_string())
}

fn folio_built() -> Option<String> {
    let v = std::fs::read_to_string(folio_mark()).ok()?.trim().to_string();
    let pkg = folio_package_version()?;
    if vt(&v) > vt(&pkg) { Some(v) } else { None }
}

pub fn folio_latest_tag() -> String {
    let out = std::process::Command::new("curl").args(["-fsSL", "--max-time", "6", "-H", "User-Agent: hyprsidius", "https://api.github.com/repos/omacom/folio/tags?per_page=30"]).output();
    let re = Regex::new(r"^v?\d+\.\d+\.\d+$").unwrap();
    let mut good: Vec<String> = out.ok().and_then(|o| serde_json::from_slice::<serde_json::Value>(&o.stdout).ok()).and_then(|v| v.as_array().cloned()).unwrap_or_default()
        .iter().filter_map(|t| t.get("name").and_then(|n| n.as_str())).filter(|n| re.is_match(n)).map(String::from).collect();
    good.sort_by_key(|s| vt(s));
    good.pop().unwrap_or_else(|| "v0.8.5".into())
}

/// ('missing'|'ok'|'built'|'needed', detail).
pub fn folio_state() -> (&'static str, String) {
    let Some(pkg) = folio_package_version() else { return ("missing", "Folio isn't installed".into()) };
    if let Some(b) = folio_built() { return ("built", format!("Folio {} (built by Hyprsidius) is in place over the {} package", b, pkg)); }
    if vt(&pkg) >= vec![0, 8, 5] { return ("ok", format!("Folio {} already lists and mounts drives", pkg)); }
    ("needed", format!("Folio {} only lists drives that are already mounted", pkg))
}

pub fn folio_run(tag: &str) -> Option<String> {
    let d = paths::home().join(".cache/hyprsidius/folio-build");
    let q = |p: &Path| shquote(&p.to_string_lossy());
    let s = [
        "set -e".to_string(),
        format!("echo ':: Building Folio {} (adds drive mounting from the sidebar)'", tag),
        "sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm base-devel cmake git qt6-base qt6-declarative qt6-multimedia qt6-wayland qt6-svg glib2 fontconfig wayland zlib".into(),
        format!("rm -rf {}", q(&d)),
        format!("git clone --depth 1 --branch {} https://github.com/omacom/folio.git {}", shquote(tag), q(&d)),
        format!("cd {} && bin/build", q(&d)),
        format!("sudo install -Dm755 {} /usr/bin/folio", q(&d.join("build/folio"))),
        format!("mkdir -p {} && echo {} > {}", q(folio_mark().parent().unwrap()), shquote(tag.trim_start_matches('v')), q(&folio_mark())),
        "pkill -x folio || true".into(),
        format!("rm -rf {}", q(&d)),
        "echo; echo ':: Done. Open Folio: your drives are under Devices, click one to mount it.'".into(),
        "echo '   A newer Folio package from Omarchy will replace this build on a normal update.'".into(),
    ].join("\n");
    let p = cache().join("folio-fix.sh");
    let _ = std::fs::write(&p, s + "\n");
    sys::run_in_terminal(&format!("bash {} || echo '!! The build stopped, see above'; echo; read -r -p 'Press Enter to close. ' _", q(&p)))
}

// ---------------------------------------------------------------- Omarchy's cursor on other setups
fn default_index() -> PathBuf { paths::home().join(".local/share/icons/default/index.theme") }

pub fn cursor_installed() -> bool {
    [PathBuf::from("/usr/share/icons"), paths::home().join(".local/share/icons"), paths::home().join(".icons")].iter().any(|d| d.join("Adwaita/cursors").is_dir())
}

pub fn cursor_in_use(os: &str) -> bool {
    if O::is_kde(os) {
        return sys::run_out(&["kreadconfig6", "--file", "kcminputrc", "--group", "Mouse", "--key", "cursorTheme"]).map(|s| s.trim() == "Adwaita").unwrap_or(false);
    }
    std::fs::read_to_string(default_index()).map(|t| t.contains("Inherits=Adwaita")).unwrap_or(false)
}

pub fn cursor_script(os: &str) -> String {
    let mut s = vec!["set -e".to_string()];
    if os == BAZZITE {
        s.push("if [ ! -d /usr/share/icons/Adwaita/cursors ]; then rpm-ostree install -y adwaita-cursor-theme; echo 'Restart, then press Use Omarchy cursor again.'; read -r -p 'Press Enter to close. ' _; exit 0; fi".into());
    } else {
        s.push("pacman -Q adwaita-cursors >/dev/null 2>&1 || sudo pacman -S --needed --noconfirm adwaita-cursors".into());
    }
    let di = default_index();
    s.extend([format!("mkdir -p {}", di.parent().unwrap().to_string_lossy()),
              format!("printf '[Icon Theme]\\nInherits=Adwaita\\n' > {}", di.to_string_lossy()),
              "command -v gsettings >/dev/null && gsettings set org.gnome.desktop.interface cursor-theme Adwaita || true".into(),
              "command -v gsettings >/dev/null && gsettings set org.gnome.desktop.interface cursor-size 24 || true".into()]);
    if O::is_kde(os) {
        s.extend(["kwriteconfig6 --file kcminputrc --group Mouse --key cursorTheme Adwaita".into(), "kwriteconfig6 --file kcminputrc --group Mouse --key cursorSize 24".into(),
                  "command -v plasma-apply-cursortheme >/dev/null && plasma-apply-cursortheme Adwaita || true".into()]);
    } else {
        s.extend(["hyprctl setcursor Adwaita 24 >/dev/null || true".into(), format!("{} --rules >/dev/null 2>&1 || true", paths::bin().to_string_lossy())]);
    }
    s.push("echo; echo 'Cursor set. Apps already open pick it up when restarted.'; read -r -p 'Press Enter to close. ' _".into());
    s.join("\n")
}

pub fn cursor_apply(os: &str) -> Option<String> {
    if O::is_hyprland(os) {
        let mut cfg = config::load_config();
        cfg.insert("cursor_adwaita".into(), serde_json::json!(true));
        let _ = config::save_config(&cfg);
    }
    sys::run_in_terminal(&cursor_script(os))
}

// ---------------------------------------------------------------- ArtCraft
pub const ARTCRAFT_URL: &str = "https://getartcraft.com/linux";
pub const ARTCRAFT_APPS: [(&str, &str, &str); 2] = [("ai.storyteller.artcraft-launcher", "ArtCraft Launcher", "Installs and updates all the ArtCraft apps"),
                                                    ("ai.storyteller.pdfcraft", "PdfCraft", "PDF workbench: read, organize, combine, split, secure")];

pub fn artcraft_installed() -> Vec<String> {
    if sys::which("flatpak").is_none() { return vec![]; }
    sys::run_out(&["flatpak", "list", "--user", "--app", "--columns=application"]).unwrap_or_default().split_whitespace().map(String::from).collect()
}

pub fn artcraft_install(ids: &[&str]) -> Option<String> {
    let need = if sys::which("flatpak").is_some() { "" } else if sys::which("pacman").is_some() {
        "sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm flatpak || exit 1\n" } else { "echo 'Install flatpak first'; exit 1\n" };
    sys::run_in_terminal(&format!("{}flatpak remote-add --user --if-not-exists artcraft-oci https://getartcraft.com/artcraft-oci.flatpakrepo || exit 1\nflatpak install --user -y artcraft-oci {}", need, ids.join(" ")))
}

pub fn artcraft_update() -> Option<String> {
    let have = artcraft_installed();
    let ids: Vec<&str> = ARTCRAFT_APPS.iter().map(|a| a.0).filter(|a| have.iter().any(|h| h == a)).collect();
    let list = if ids.is_empty() { ARTCRAFT_APPS[0].0.to_string() } else { ids.join(" ") };
    sys::run_in_terminal(&format!("flatpak update --user -y {}", list))
}

// ---------------------------------------------------------------- mvpn
fn mvpn_src() -> PathBuf { paths::app_dir().join("extras/mvpn") }
const MVPN_LIB: &str = "/usr/local/lib/mvpn";
pub const MVPN_LOG: &str = "/var/log/mvpn-install.log";

fn mvpn_version(gui: &Path) -> Option<String> {
    let t = std::fs::read(gui).ok()?;
    Regex::new(r#"(?m)^VERSION = "([^"]+)""#).unwrap().captures(&String::from_utf8_lossy(&t)).map(|c| c[1].to_string())
}
pub fn mvpn_bundled() -> Option<String> { mvpn_version(&mvpn_src().join("mvpn-gui.py")) }
pub fn mvpn_installed() -> Option<String> { mvpn_version(&Path::new(MVPN_LIB).join("mvpn-gui.py")) }
pub fn mvpn_update_available() -> bool {
    matches!((mvpn_installed(), mvpn_bundled()), (Some(i), Some(b)) if crate::misc::vtuple(&b) > crate::misc::vtuple(&i))
}
/// Log the official app out (frees its device slot), lift its blocking and uninstall it. Leaves mullvad-browser alone.
const REMOVE_OFFICIAL: &str = r#"mullvad lockdown-mode set off 2>/dev/null; mullvad disconnect 2>/dev/null; mullvad account logout 2>/dev/null
systemctl disable --now mullvad-daemon mullvad-early-boot-blocking 2>/dev/null
pkgs=$(pacman -Qq | grep -E '^mullvad-(vpn|daemon)' || true)
[ -n "$pkgs" ] && pacman -Rns --noconfirm $pkgs
! systemctl is-active -q mullvad-daemon"#;

pub fn remove_official_mullvad() -> (bool, String) {
    let code = std::process::Command::new("pkexec").args(["/bin/bash", "-c", REMOVE_OFFICIAL]).status().map(|s| s.code().unwrap_or(1)).unwrap_or(1);
    match code {
        0 => (true, "Official Mullvad app removed. You can install mvpn now".into()),
        126 | 127 => (false, "Cancelled".into()),
        _ => (false, "Couldn't remove the official Mullvad app".into()),
    }
}

pub fn official_mullvad_running() -> bool { sys::run_ok(&["systemctl", "is-active", "-q", "mullvad-daemon"]) }
fn mvpn_running() -> bool { sys::run_ok(&["pgrep", "-f", &format!("{}/mvpn-gui.py", MVPN_LIB)]) }

pub fn mvpn_open() -> bool {
    let exe = sys::which("mvpn-gui").unwrap_or_else(|| PathBuf::from("/usr/local/bin/mvpn-gui"));
    exe.exists() && sys::spawn_detached(&[exe.to_string_lossy().into_owned()])
}

/// Install or update (blocks). (ok, message)
pub fn mvpn_install() -> (bool, String) {
    if sys::which("pacman").is_none() { return (false, "mvpn needs pacman (Omarchy or CachyOS)".into()); }
    if sys::which("pkexec").is_none() { return (false, "pkexec is missing (install polkit)".into()); }
    let was_open = mvpn_running();
    let code = std::process::Command::new("pkexec").args(["/bin/bash", &mvpn_src().join("install.sh").to_string_lossy(), "--root"]).status().map(|s| s.code().unwrap_or(1)).unwrap_or(1);
    match code {
        3 => return (false, "The official Mullvad app is running. Remove it first; both can't control the network".into()),
        126 | 127 => return (false, "Cancelled".into()),
        0 => {}
        _ => return (false, format!("Install failed. Details in {}", MVPN_LOG)),
    }
    if was_open { sys::run_ok(&["pkill", "-f", &format!("{}/mvpn-gui.py", MVPN_LIB)]); }
    mvpn_open();
    (true, format!("mvpn {} installed and opening", mvpn_installed().unwrap_or_default()).replace("  ", " "))
}

pub fn mvpn_uninstall() -> (bool, String) {
    let script = Path::new(MVPN_LIB).join("uninstall.sh");
    if !script.exists() { return (false, "mvpn isn't installed".into()); }
    sys::run_ok(&["pkill", "-f", &format!("{}/mvpn-gui.py", MVPN_LIB)]);
    let code = std::process::Command::new("pkexec").args(["/bin/bash", &script.to_string_lossy(), "--root"]).status().map(|s| s.code().unwrap_or(1)).unwrap_or(1);
    if code == 126 || code == 127 { return (false, "Cancelled".into()); }
    let _ = std::fs::remove_file(paths::home().join(".config/autostart/mvpn-gui.desktop"));
    let gone = !Path::new(MVPN_LIB).exists();
    (code == 0 && gone, if gone { "mvpn removed".into() } else { "Uninstall failed".into() })
}
