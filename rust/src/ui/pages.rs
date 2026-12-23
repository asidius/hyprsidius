//! Which pages each setup gets, sidebar groups and descriptions, the Programs page, and the page registry.

use super::base::*;
use crate::osdetect as O;
use crate::procinfo as P;
use serde_json::{json, Map, Value};

pub const PAGES_HYPR: [&str; 19] = ["windows", "scenes", "wsbehave", "monitors", "look", "omarchyshell", "keybinds", "mouse", "apps",
    "gaming", "terminal", "artcraft", "power", "processes", "updates", "vpn", "tweaks", "system", "settings"];
pub const PAGES_KDE: [&str; 9] = ["noirglass", "kdeapps", "gaming", "terminal", "artcraft", "updates", "vpn", "tweaks", "system"];
pub const NAV_GROUPS: [&str; 4] = ["Desktop", "Input", "Apps and gaming", "System"];

pub fn title(k: &str) -> &'static str {
    match k { "windows" => "Windows", "scenes" => "Scenes", "wsbehave" => "Workspaces", "monitors" => "Monitors", "look" => "Look",
        "omarchyshell" => "Omarchy bar", "keybinds" => "Keybinds", "mouse" => "Mouse and focus", "apps" | "kdeapps" => "Apps", "gaming" => "Gaming",
        "terminal" => "Terminal", "artcraft" => "ArtCraft", "power" => "Power", "processes" => "Programs", "updates" => "Updates", "vpn" => "VPN", "tweaks" => "Tweaks",
        "system" => "System", "settings" => "Settings", "noirglass" => "Noir Glass", _ => "" }
}

/// (icon, group)
pub fn nav(k: &str) -> (&'static str, &'static str) {
    match k {
        "windows" => ("focus-windows-symbolic", "Desktop"), "scenes" => ("view-paged-symbolic", "Desktop"), "wsbehave" => ("view-grid-symbolic", "Desktop"),
        "monitors" => ("video-display-symbolic", "Desktop"), "look" | "noirglass" => ("color-select-symbolic|preferences-desktop-appearance-symbolic", "Desktop"),
        "omarchyshell" => ("user-desktop-symbolic", "Desktop"), "keybinds" => ("input-keyboard-symbolic", "Input"), "mouse" => ("input-mouse-symbolic", "Input"),
        "apps" | "kdeapps" => ("view-app-grid-symbolic", "Apps and gaming"), "gaming" => ("input-gaming-symbolic", "Apps and gaming"),
        "terminal" => ("utilities-terminal-symbolic", "Apps and gaming"), "artcraft" => ("applications-graphics-symbolic", "Apps and gaming"),
        "power" => ("system-shutdown-symbolic", "System"),
        "processes" => ("view-list-bullet-symbolic|view-list-symbolic|utilities-system-monitor-symbolic", "System"),
        "updates" => ("software-update-available-symbolic|system-software-update-symbolic|view-refresh-symbolic", "System"),
        "vpn" => ("network-vpn-symbolic", "System"), "tweaks" => ("applications-engineering-symbolic", "System"), "system" => ("computer-symbolic", "System"),
        _ => ("emblem-system-symbolic", "System"),
    }
}

pub fn desc(k: &str) -> &'static str {
    match k {
        "windows" => "Sizes and positions for each app's windows", "scenes" => "Save how your windows are laid out and bring it back",
        "wsbehave" => "How each workspace treats windows, and which apps open where", "monitors" => "Resolution, refresh rate, scaling and arrangement",
        "look" => "Borders, gaps, blur and colours", "omarchyshell" => "Omarchy's bar, launcher and menus in place of Noctalia",
        "noirglass" => "The Noir Glass theme and window borders", "keybinds" => "Every shortcut, and your own", "mouse" => "Pointer, scrolling and focus",
        "apps" | "kdeapps" => "Install the apps you use", "gaming" => "Gaming packages, Proton, MangoHud and launch options",
        "terminal" => "kitty, fish, Starship, fastfetch and their colours", "artcraft" => "Open-source creative apps", "power" => "Lock, screen off and sleep",
        "processes" => "What's running, and closing it", "updates" => "Updates from every repo, the AUR and Flatpak", "vpn" => "mvpn: Mullvad with split tunnelling", "tweaks" => "Performance repos, schedulers and fixes",
        "system" => "Set up this PC, USB replug and your setup", "settings" => "Hyprsidius itself: tray, updates, backups", _ => "",
    }
}

pub fn words(k: &str) -> &'static str {
    match k {
        "windows" => "float size rules position class", "scenes" => "layout save restore", "wsbehave" => "workspace gaming home apps move block",
        "monitors" => "display scale scaling resolution refresh rate hz hdr gdk primary vrr",
        "look" => "theme colour color border gaps blur rounding opacity animation wallpaper", "omarchyshell" => "bar launcher quickshell noctalia menu",
        "keybinds" => "shortcut hotkey keys screenshot", "mouse" => "cursor sensitivity focus follow scroll", "apps" => "install packages",
        "kdeapps" => "install packages discord spotify helium", "gaming" => "steam proton mangohud launch options fsr gamemode",
        "terminal" => "fastfetch starship kitty fish prompt colours btop logo", "artcraft" => "art flatpak pdf", "power" => "lock idle sleep suspend screen off",
        "processes" => "kill task manager running close force quit", "updates" => "upgrade pacman repo aur flatpak notify omarchy cachyos newer version", "vpn" => "mullvad mvpn split tunnel", "tweaks" => "cachyos repo scheduler performance folio cursor undo",
        "system" => "usb replug dongle audio tray update setup backup", "settings" => "tray icon updates autostart glass opacity backup export import",
        "noirglass" => "theme kde borders colours wallpaper", _ => "",
    }
}

pub fn page_keys(os: &str) -> Vec<&'static str> {
    let mut keys: Vec<&str> = if O::is_hyprland(os) { PAGES_HYPR.iter().copied().filter(|k| *k != "omarchyshell" || (os == O::CACHY_HYPR && crate::omarchy::active(&crate::config::load_config()))).collect() }
                              else { PAGES_KDE.iter().copied().filter(|k| *k != "vpn" || os == O::CACHY_KDE).collect() };
    if !crate::updates::available() || os == O::BAZZITE { keys.retain(|k| *k != "updates"); }
    keys.sort_by_key(|k| NAV_GROUPS.iter().position(|g| *g == nav(k).1).unwrap_or(99));
    keys
}

// ---------------------------------------------------------------- Programs
pub struct Programs { d: Map<String, Value>, bg: bool }
impl Programs { pub fn new() -> Self { Programs { d: Map::new(), bg: false } } }

fn prow(a: &Value, is_app: bool, total: u64) -> Value {
    let titles: Vec<String> = a.get("titles").and_then(|v| v.as_array()).map(|x| x.iter().map(crate::py::s).collect()).unwrap_or_default();
    let sub = if is_app { titles.first().map(|t| format!("{}{}", t, if titles.len() > 1 { format!("  +{}", titles.len() - 1) } else { String::new() })).unwrap_or_default() }
              else { crate::config::gs(a, "cmd") };
    let icon = if is_app { P::app_info(&crate::config::gs(a, "cls")).1 } else { String::new() };
    let rss = a["rss"].as_u64().unwrap_or(0);
    let pid = a["pid"].as_i64().unwrap_or(0);
    let mut search = vec![crate::config::gs(a, "name"), crate::config::gs(a, "cls")];
    search.extend(titles.iter().cloned());
    search.push(crate::config::gs(a, "cmd"));
    json!({"id": format!("p{}", pid), "type": "process", "title": crate::config::gs(a, "name"), "subtitle": sub.chars().take(300).collect::<String>(),
           "icon": if icon.is_empty() { if is_app { "application-x-executable" } else { "system-run" }.to_string() } else { icon },
           "pills": if is_app && !crate::config::gs(a, "workspace").is_empty() { json!([format!("Workspace {}", crate::config::gs(a, "workspace"))]) } else { json!([]) },
           "pid": pid, "mem": P::human(rss), "ratio": (rss as f64 / total.max(1) as f64 * 4.0).min(1.0), "self": pid == std::process::id() as i64,
           "search": search.join(" ")})
}

const BG_ROW_SUB: &str = "Your processes without a window, biggest first";

impl Page for Programs {
    fn live(&self) -> u64 { 3 }
    fn reset(&mut self) { self.bg = false; }
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let (total, used) = P::mem_total();
        let apps = P::open_apps();
        let gb = 1024f64.powi(3);
        let rows = vec![
            json!({"id": "mem", "type": "stat", "title": "Memory in use", "value": format!("{:.1}", used as f64 / gb),
                   "unit": if total > 0 { format!("/ {:.0} GB", total as f64 / gb) } else { String::new() }, "ratio": if total > 0 { used as f64 / total as f64 } else { 0.0 },
                   "note": if total > 0 { format!("{:.0}% in use · apps count their fair share of shared memory · ✕ asks to quit, red stops it at once", used as f64 / total as f64 * 100.0) } else { String::new() }}),
            json!({"id": "bg", "type": "switch", "title": "Show background programs", "subtitle": BG_ROW_SUB, "value": self.bg}),
        ];
        let mut secs = vec![sec0("", rows)];
        let ar: Vec<Value> = apps.iter().map(|a| prow(a, true, total)).collect();
        secs.push(sec0(&format!("Open apps · {}", apps.len()), if ar.is_empty() { vec![json!({"id": "none", "type": "info", "title": "Nothing open"})] } else { ar }));
        if self.bg {
            let skip: Vec<i64> = apps.iter().map(|a| a["pid"].as_i64().unwrap_or(0)).collect();
            let bg = P::background(&skip);
            secs.push(sec0(&format!("Background · {}", bg.len()), bg.iter().map(|a| prow(a, false, total)).collect()));
        }
        secs
    }
    fn search_rows(&mut self, _cx: &mut Cx) -> Vec<Value> {
        vec![sec0("", vec![json!({"id": "bg", "type": "switch", "title": "Show background programs", "subtitle": BG_ROW_SUB})])]
    }
    fn act(&mut self, _cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        if rid == "bg" { self.bg = crate::py::truthy(value); return Some(ok()); }
        if let Some(n) = rid.strip_prefix('p').and_then(|x| x.split(':').next()).and_then(|x| x.parse::<i64>().ok()) {
            let (_, msg) = P::kill(n, crate::py::s(value) == "force");
            return Some(toast(msg));
        }
        Some(quiet())
    }
}

pub fn make(key: &str) -> Option<Box<dyn Page>> {
    use super::{p_apps as A, p_desktop as D, p_input as I, p_system as S, p_windows as W};
    Some(match key {
        "windows" => Box::new(W::Windows::new()), "scenes" => Box::new(W::Scenes::new()), "wsbehave" => Box::new(D::Workspaces::new()),
        "monitors" => Box::new(D::Monitors::new()), "look" => Box::new(D::Look::new()), "omarchyshell" => Box::new(S::OmarchyShell::new()),
        "keybinds" => Box::new(I::Keybinds::new()), "mouse" => Box::new(I::Mouse::new()), "apps" => Box::new(A::Apps::new()), "kdeapps" => Box::new(A::KdeApps::new()),
        "gaming" => Box::new(A::Gaming::new()), "terminal" => Box::new(A::Terminal::new()), "artcraft" => Box::new(A::ArtCraft::new()), "power" => Box::new(S::Power::new()),
        "processes" => Box::new(Programs::new()), "updates" => Box::new(S::Updates::new()), "vpn" => Box::new(S::Vpn::new()), "tweaks" => Box::new(S::Tweaks::new()), "system" => Box::new(S::System::new()),
        "settings" => Box::new(S::Settings::new()), "noirglass" => Box::new(S::NoirGlass::new()),
        _ => return None,
    })
}
