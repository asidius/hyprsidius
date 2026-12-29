//! Which setup this is: Omarchy, CachyOS Hyprland, CachyOS KDE or Bazzite.

use crate::config::Cfg;
use crate::paths;
use crate::sys::which;
use std::collections::HashMap;
use std::path::Path;

pub const OMARCHY: &str = "omarchy";
pub const CACHY_HYPR: &str = "cachyos-hyprland";
pub const CACHY_KDE: &str = "cachyos-kde";
pub const BAZZITE: &str = "bazzite";
pub const RYOKU: &str = "ryoku";
pub const ORDER: [&str; 5] = [OMARCHY, CACHY_HYPR, CACHY_KDE, BAZZITE, RYOKU];

pub fn label(k: &str) -> &'static str {
    match k { OMARCHY => "Omarchy", CACHY_HYPR => "CachyOS Hyprland", CACHY_KDE => "CachyOS KDE", BAZZITE => "Bazzite KDE", RYOKU => "Ryoku", _ => "" }
}
pub fn is_hyprland(k: &str) -> bool { k == OMARCHY || k == CACHY_HYPR || k == RYOKU }
pub fn is_kde(k: &str) -> bool { k == CACHY_KDE || k == BAZZITE }

pub fn os_release(path: &str) -> HashMap<String, String> {
    let mut out = HashMap::new();
    if let Ok(t) = std::fs::read_to_string(path) {
        for line in t.lines() {
            if let Some((k, v)) = line.split_once('=') {
                out.insert(k.trim().to_string(), v.trim().trim_matches('"').to_string());
            }
        }
    }
    out
}

fn which_real(cmd: &str) -> bool {
    let copy = paths::home().join(".local/share/hyprsidius/omarchy-shell");
    which(cmd).map(|p| !p.starts_with(&copy)).unwrap_or(false)
}

pub fn is_omarchy() -> bool {
    paths::home().join(".local/share/omarchy").exists() || Path::new("/usr/share/omarchy").exists()
        || which_real("omarchy-version") || which_real("omarchy-menu")
}

/// Ryoku ships /etc/ryoku-release on top of Arch or CachyOS, so os-release alone can't tell it apart.
pub fn is_ryoku() -> bool {
    Path::new(&std::env::var("HYPRSIDIUS_RYOKU_RELEASE").unwrap_or_else(|_| "/etc/ryoku-release".into())).exists()
}

/// On Ryoku in niri or another compositor: the Hyprland pages don't apply.
pub fn ryoku_without_hyprland() -> bool {
    desktop() != "hyprland" && !std::env::var("XDG_CURRENT_DESKTOP").unwrap_or_default().is_empty()
}

/// 'hyprland', 'kde' or '' for the session this runs in.
pub fn desktop() -> &'static str {
    let env = |k: &str| std::env::var(k).unwrap_or_default();
    let d = format!("{}:{}", env("XDG_CURRENT_DESKTOP"), env("XDG_SESSION_DESKTOP")).to_lowercase();
    if !env("HYPRLAND_INSTANCE_SIGNATURE").is_empty() || d.contains("hyprland") {
        return "hyprland";
    }
    if !env("KDE_FULL_SESSION").is_empty() || d.contains("kde") || d.contains("plasma") {
        return "kde";
    }
    ""
}

/// (os key, 'sure' or 'guess', reason).
pub fn detect() -> (&'static str, &'static str, String) {
    let rel = os_release("/etc/os-release");
    let g = |k: &str| rel.get(k).cloned().unwrap_or_default();
    let ids = ["ID", "ID_LIKE", "VARIANT_ID", "NAME"].iter().map(|k| g(k)).collect::<Vec<_>>().join(" ").to_lowercase();
    let pretty = |d: &str| rel.get("PRETTY_NAME").cloned().unwrap_or_else(|| d.to_string());
    if ids.contains("bazzite") {
        return (BAZZITE, "sure", format!("/etc/os-release says {}", pretty("Bazzite")));
    }
    if is_ryoku() {
        return (RYOKU, "sure", "/etc/ryoku-release is present".into());
    }
    if is_omarchy() {
        return (OMARCHY, "sure", "Omarchy's files are installed".into());
    }
    let de = desktop();
    let cachy = ids.contains("cachyos");
    let name = pretty("this Linux");
    let ostree = Path::new("/run/ostree-booted").exists();
    match de {
        "hyprland" => (CACHY_HYPR, if cachy { "sure" } else { "guess" }, format!("{}, Hyprland session", name)),
        "kde" if ostree => (BAZZITE, "guess", format!("{}, KDE on an image-based (rpm-ostree) system", name)),
        "kde" => (CACHY_KDE, if cachy { "sure" } else { "guess" }, format!("{}, KDE Plasma session", name)),
        _ if which("hyprctl").is_some() => (CACHY_HYPR, "guess", format!("{}, Hyprland is installed", name)),
        _ if ostree => (BAZZITE, "guess", format!("{}, image-based system", name)),
        _ => (CACHY_KDE, "guess", format!("{}, desktop not recognised", name)),
    }
}

/// Your manual choice when set, else what was detected.
pub fn current(cfg: &Cfg) -> String {
    let o = cfg.get("os_override").map(crate::py::s).unwrap_or_default().trim().to_string();
    if ORDER.contains(&o.as_str()) { o } else { detect().0.to_string() }
}

pub fn overridden(cfg: &Cfg) -> bool {
    let o = cfg.get("os_override").map(crate::py::s).unwrap_or_default().trim().to_string();
    ORDER.contains(&o.as_str()) && o != detect().0
}

pub fn pkg_manager() -> &'static str {
    if Path::new("/run/ostree-booted").exists() && which("rpm-ostree").is_some() {
        return "rpm-ostree";
    }
    for pm in ["pacman", "dnf"] {
        if which(pm).is_some() {
            return pm;
        }
    }
    ""
}
