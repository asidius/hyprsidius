//! Set up this PC and gaming helpers.

use crate::apps;
use crate::config::gs;
use crate::osdetect::{self as O, BAZZITE, OMARCHY};
use crate::paths;
use crate::py::shquote;
use crate::sys;
use std::path::{Path, PathBuf};

fn cache() -> PathBuf { let p = paths::home().join(".cache/hyprsidius"); let _ = std::fs::create_dir_all(&p); p }
fn hs_bin() -> String { shquote(&paths::bin().to_string_lossy()) }
fn chmod_x(p: &Path) { use std::os::unix::fs::PermissionsExt; let _ = std::fs::set_permissions(p, std::fs::Permissions::from_mode(0o755)); }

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
    if (os == OMARCHY || os == O::RYOKU) && !cachy_repos() { return String::new(); }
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
    if os == O::RYOKU && sys::which("game-performance").is_none() {  // Arch edition without cachyos-settings
        for r in rows.iter_mut() { r.2 = r.2.replace("game-performance ", ""); r.1 = r.1.replace(", and performance mode while the game runs", "").replace("performance mode while the game runs", "Plain Proton"); }
        return rows;
    }
    rows.push(("If a game hangs or the audio drifts".into(), "Turns off NTSYNC for that game".into(), format!("PROTON_NO_NTSYNC=1 {}%command%", lead)));
    rows
}

// ---------------------------------------------------------------- Set up this PC
pub fn newpc_step(k: &str) -> (&'static str, &'static str) {
    match k {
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
        OMARCHY => vec!["steam", "proton", "mangohud", "terminal"],
        O::CACHY_HYPR => vec!["steam", "proton", "mangohud", "terminal"],
        O::CACHY_KDE => vec!["apps", "steam", "proton", "mangohud", "noirglass", "terminal"],
        BAZZITE => vec!["apps", "proton", "mangohud", "noirglass", "terminal"],
        O::RYOKU if cachy_repos() => vec!["steam", "proton", "mangohud"],
        O::RYOKU => vec!["steam", "mangohud"],
        _ => vec![],
    }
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

