//! Apps Hyprsidius installs, how to tell they're installed, and the scripts that install them.

use crate::config::{gb, gs};
use crate::paths;
use crate::py::{self, shquote};
use crate::sys;
use serde_json::{json, Value};
use std::collections::{HashMap, HashSet};
use std::sync::Mutex;
use std::time::Instant;

pub fn apps() -> Vec<Value> {
    let mut v = vec![json!({
        "id": "cachy-update", "name": "Cachy Update", "pkg": "cachy-update", "icon": "system-software-update",
        "summary": "CachyOS's update notifier: a tray icon that shows when repo and AUR updates are ready and installs them with a click, with pre and post update checks.",
        "extra_pkgs": ["xdg-terminal-exec"],
        "post": ["cachy-update --check --enable", "cachy-update --tray --enable", "TERMINAL_LIST"],
        "run": "cachy-update --tray", "autostart": "sleep 3 && cachy-update --tray",
        "autostart_label": "Start its tray icon with Hyprland"
    })];
    let simple = json!([
        {"id": "helium", "name": "Helium", "pkg": "helium-browser-bin", "summary": "Private, fast Chromium-based browser",
         "alts": ["helium-browser-beta-bin", "helium-bin", "helium-browser"], "bins": ["helium", "helium-browser"],
         "flatpaks": ["net.imput.helium"], "icons": ["helium", "helium-browser", "web-browser"]},
        {"id": "discord", "name": "Discord", "pkg": "discord", "summary": "Voice, video and text chat",
         "alts": ["discord-canary", "discord-ptb"], "bins": ["discord"], "flatpaks": ["com.discordapp.Discord"],
         "icons": ["discord", "com.discordapp.Discord"]},
        {"id": "spotify-launcher", "name": "Spotify", "pkg": "spotify-launcher",
         "summary": "Official Spotify client, kept up to date by spotify-launcher",
         "alts": ["spotify"], "bins": ["spotify-launcher", "spotify"], "flatpaks": ["com.spotify.Client"],
         "icons": ["spotify-launcher", "spotify", "com.spotify.Client"]},
        {"id": "starship", "name": "Starship", "pkg": "starship", "summary": "Fast, customisable shell prompt",
         "alts": [], "bins": ["starship"], "icons": ["utilities-terminal"]},
        {"id": "kitty", "name": "kitty", "pkg": "kitty", "summary": "GPU-accelerated terminal",
         "alts": ["kitty-git"], "bins": ["kitty"], "icons": ["kitty", "utilities-terminal"]},
        {"id": "gthumb", "name": "gThumb", "pkg": "gthumb",
         "summary": "Image viewer and editor: crop to any ratio (1:1, 4:3, 16:9, custom), rotate, resize, colours. Noir Glass styles it automatically",
         "alts": [], "bins": ["gthumb"], "flatpaks": ["org.gnome.gThumb"], "icons": ["org.gnome.gthumb", "org.gnome.gThumb", "gthumb"]}
    ]);
    for mut a in simple.as_array().unwrap().clone() {
        a["simple"] = json!(true);
        v.push(a);
    }
    v
}

pub fn gaming_apps() -> Vec<Value> {
    let mut apps: Vec<Value> = json!([
        {"id": "g-steam", "name": "Steam", "pkg": "steam", "summary": "Game store and launcher (needs multilib)",
         "bins": ["steam"], "flatpaks": ["com.valvesoftware.Steam"], "icons": ["steam"]},
        {"id": "g-vulkan32", "name": "32-bit Vulkan loader", "pkg": "lib32-vulkan-icd-loader",
         "extra_pkgs": ["vulkan-icd-loader"], "summary": "Vulkan for 32-bit games. Steam and Proton need it", "icons": ["applications-games"]},
        {"id": "g-gamemode", "name": "GameMode", "pkg": "gamemode", "extra_pkgs": ["lib32-gamemode"],
         "summary": "Switches the CPU to performance mode while a game runs. Launch option: gamemoderun %command%", "bins": ["gamemoderun"], "icons": ["applications-games"]},
        {"id": "g-mangohud", "name": "MangoHud", "pkg": "mangohud", "extra_pkgs": ["lib32-mangohud"],
         "summary": "FPS and temperature overlay. Launch option: mangohud %command%", "bins": ["mangohud"], "icons": ["applications-games"]},
        {"id": "g-goverlay", "name": "GOverlay", "pkg": "goverlay", "summary": "Settings app for MangoHud", "bins": ["goverlay"], "icons": ["goverlay", "applications-games"]},
        {"id": "g-gamescope", "name": "Gamescope", "pkg": "gamescope", "summary": "Game compositor: fixes resolution, scaling and frame limits per game",
         "bins": ["gamescope"], "icons": ["applications-games"]},
        {"id": "g-lutris", "name": "Lutris", "pkg": "lutris", "summary": "Games from other stores, emulators and Wine",
         "bins": ["lutris"], "flatpaks": ["net.lutris.Lutris"], "icons": ["lutris", "applications-games"]},
        {"id": "g-heroic", "name": "Heroic", "pkg": "heroic-games-launcher-bin", "alts": ["heroic-games-launcher"],
         "summary": "Epic, GOG and Amazon games launcher", "bins": ["heroic"], "flatpaks": ["com.heroicgameslauncher.hgl"], "icons": ["heroic", "applications-games"]},
        {"id": "g-protonup", "name": "ProtonUp-Qt", "pkg": "protonup-qt-bin", "alts": ["protonup-qt"],
         "summary": "Install and update GE-Proton and other Proton builds", "bins": ["protonup-qt"],
         "flatpaks": ["net.davidotek.pupgui2"], "icons": ["net.davidotek.pupgui2", "applications-games"]}
    ]).as_array().unwrap().clone();
    let gpu = gpu_vendor();
    let drv = match gpu.as_deref() {
        Some("nvidia") => Some(("nvidia-utils", vec!["lib32-nvidia-utils"], "NVIDIA Vulkan and OpenGL libraries")),
        Some("amd") => Some(("vulkan-radeon", vec!["lib32-vulkan-radeon", "lib32-mesa"], "AMD Vulkan driver (RADV)")),
        Some("intel") => Some(("vulkan-intel", vec!["lib32-vulkan-intel", "lib32-mesa"], "Intel Vulkan driver")),
        _ => None,
    };
    if let (Some(g), Some((pkg, extra, sum))) = (gpu, drv) {
        let label = if g == "nvidia" { "NVIDIA".to_string() } else { g.to_uppercase() };
        apps.insert(1, json!({"id": "g-gpu", "name": format!("{} graphics libraries (64 and 32-bit)", label), "pkg": pkg,
                              "extra_pkgs": extra, "summary": format!("{}. Needed for games to use your GPU", sum),
                              "icons": ["video-display"]}));
    }
    for a in apps.iter_mut() {
        a["simple"] = json!(true);
        a["gaming"] = json!(true);
    }
    apps
}

/// 'nvidia', 'amd', 'intel' or None, from lspci.
pub fn gpu_vendor() -> Option<String> {
    static C: std::sync::OnceLock<Option<String>> = std::sync::OnceLock::new();
    C.get_or_init(gpu_vendor_scan).clone()
}
fn gpu_vendor_scan() -> Option<String> {
    let out = sys::run_out(&["lspci"])?.to_lowercase();
    let gpus: Vec<&str> = out.lines().filter(|l| l.contains("vga") || l.contains("3d controller") || l.contains("display controller")).collect();
    for (key, words) in [("nvidia", &["nvidia"][..]), ("amd", &["amd", "ati ", "radeon"][..]), ("intel", &["intel"][..])] {
        if gpus.iter().any(|l| words.iter().any(|w| l.contains(w))) {
            return Some(key.into());
        }
    }
    None
}

pub fn multilib_enabled() -> bool {
    std::fs::read_to_string("/etc/pacman.conf").map(|t| t.lines().any(|l| l.trim() == "[multilib]")).unwrap_or(false)
}

struct Index { t: Option<Instant>, pkgs: HashMap<String, String>, flats: HashSet<String> }
static IDX: Mutex<Option<Index>> = Mutex::new(None);

fn index() -> (HashMap<String, String>, HashSet<String>) {
    let mut g = IDX.lock().unwrap();
    let i = g.get_or_insert_with(|| Index { t: None, pkgs: HashMap::new(), flats: HashSet::new() });
    if i.t.map(|t| t.elapsed().as_secs_f64() > 8.0).unwrap_or(true) {
        let mut pkgs = HashMap::new();
        if let Some(out) = sys::run_out(&["pacman", "-Q"]) {
            for line in out.lines() {
                let p: Vec<&str> = line.split_whitespace().collect();
                if p.len() >= 2 {
                    pkgs.insert(p[0].to_string(), p[1].to_string());
                }
            }
        }
        let mut flats = HashSet::new();
        if sys::which("flatpak").is_some() {
            if let Some(out) = sys::run_out(&["flatpak", "list", "--app", "--columns=application"]) {
                flats = out.split_whitespace().map(String::from).collect();
            }
        }
        *i = Index { t: Some(Instant::now()), pkgs, flats };
    }
    (i.pkgs.clone(), i.flats.clone())
}

pub fn forget_index() {
    if let Some(i) = IDX.lock().unwrap().as_mut() { i.t = None; }
}

fn strs(a: &Value, k: &str) -> Vec<String> {
    a.get(k).and_then(|v| v.as_array()).map(|v| v.iter().map(py::s).collect()).unwrap_or_default()
}

/// How an app is installed: {via: pacman|flatpak|other, name, version} or None.
pub fn status(a: &Value) -> Option<Value> {
    let (pkgs, flats) = index();
    let mut names = vec![gs(a, "pkg")];
    names.extend(strs(a, "alts"));
    for p in names {
        if let Some(v) = pkgs.get(&p) {
            return Some(json!({"via": "pacman", "name": p, "version": v}));
        }
    }
    for f in strs(a, "flatpaks") {
        if flats.contains(&f) {
            return Some(json!({"via": "flatpak", "name": f, "version": null}));
        }
    }
    for b in strs(a, "bins") {
        if let Some(p) = sys::which(&b) {
            return Some(json!({"via": "other", "name": p.to_string_lossy(), "version": null}));
        }
    }
    None
}

pub fn installed(a: &Value) -> bool { status(a).is_some() }

pub fn version(a: &Value) -> Option<String> {
    status(a).and_then(|s| s.get("version").and_then(|v| v.as_str().map(String::from)))
}

/// 'repo' if pacman can install it, 'aur' otherwise.
pub fn source(a: &Value) -> &'static str {
    static REPO: Mutex<Option<(Instant, HashSet<String>)>> = Mutex::new(None);
    let mut g = REPO.lock().unwrap();
    if g.as_ref().map(|(t, _)| t.elapsed().as_secs() > 300).unwrap_or(true) {
        // one listing of every repo package (local sync db) instead of a pacman call per app
        let set: HashSet<String> = sys::run_out(&["pacman", "-Sl"]).unwrap_or_default().lines()
            .filter_map(|l| l.split_whitespace().nth(1).map(String::from)).collect();
        *g = Some((Instant::now(), set));
    }
    if g.as_ref().unwrap().1.contains(&gs(a, "pkg")) { "repo" } else { "aur" }
}

/// Bash that installs packages in one go: official repos with pacman first, the rest from the AUR.
pub fn install_script(pkgs: &[String]) -> String {
    let q = pkgs.iter().map(|p| shquote(p)).collect::<Vec<_>>().join(" ");
    format!(r#"sudo -v || exit 1
REPO=(); AUR=()
for p in {q}; do
  if pacman -Q "$p" >/dev/null 2>&1; then echo ":: $p is already installed"
  elif pacman -Si "$p" >/dev/null 2>&1; then REPO+=("$p")
  else AUR+=("$p"); fi
done
if [ ${{#REPO[@]}} -gt 0 ]; then
  echo ":: From the official repos (pacman): ${{REPO[*]}}"
  sudo pacman -S --needed --noconfirm "${{REPO[@]}}" || exit 1
fi
if [ ${{#AUR[@]}} -gt 0 ]; then
  H="$(command -v paru || command -v yay)"
  if [ -z "$H" ]; then
    echo ":: Installing the paru AUR helper from the repos first"
    sudo pacman -S --needed --noconfirm paru && H=paru
  fi
  [ -n "$H" ] || {{ echo "!! Not in the repos and no AUR helper available: ${{AUR[*]}}"; exit 1; }}
  echo ":: From the AUR ($H): ${{AUR[*]}}"
  "$H" -S --needed --noconfirm "${{AUR[@]}}" || exit 1
fi"#)
}

/// Install or remove several apps in one terminal window, with one password prompt.
pub fn apps_job(list: &[Value], action: &str) -> Option<String> {
    forget_index();
    let mut steps = vec![];
    if action == "install" {
        let mut pkgs = vec![];
        for a in list {
            pkgs.push(gs(a, "pkg"));
            pkgs.extend(strs(a, "extra_pkgs"));
        }
        steps.push(install_script(&pkgs));
        for a in list {
            for c in strs(a, "post") {
                let c = if c == "TERMINAL_LIST" { paths::command(&["--ensure-terminal-list"]) } else { c };
                steps.push(format!("{} || true", c));
            }
            if !gs(a, "run").is_empty() {
                steps.push(format!("(setsid -f {} >/dev/null 2>&1 || true)", gs(a, "run")));
            }
        }
    } else {
        let names: Vec<String> = list.iter().map(|a| match status(a) {
            Some(st) if gs(&st, "via") == "pacman" => gs(&st, "name"),
            _ => gs(a, "pkg"),
        }).collect();
        steps.push(format!("sudo pacman -Rns --noconfirm {}", names.iter().map(|n| shquote(n)).collect::<Vec<_>>().join(" ")));
    }
    let body = format!("(\n{}\n) && echo && echo ':: Done' || echo '!! Something failed, see above'; {}; echo; read -r -p 'Press Enter to close. ' _",
                       steps.join("\n"), paths::command(&["--post-app"]));
    sys::run_in_terminal(&body)
}

pub fn app_job(a: &Value, action: &str) -> Option<String> { apps_job(std::slice::from_ref(a), action) }

/// Autostart commands of installed apps that are switched on.
pub fn autostarts(cfg: &crate::config::Cfg) -> Vec<String> {
    let progs = cfg.get("programs").cloned().unwrap_or(json!({}));
    apps().into_iter().filter(|a| !gs(a, "autostart").is_empty()
        && progs.get(gs(a, "id")).map(|p| crate::config::gb_or(p, "autostart", true)).unwrap_or(true)
        && installed(a)).map(|a| gs(&a, "autostart")).collect()
}

// ---------------------------------------------------------------- MangoHud
const MANGOHUD_HEAD: &str = "fps_limit_method=late\nfps_limit=180\nfps\nframetime\ncpu_stats\ncpu_temp\ngpu_stats\ngpu_temp\n";
const MANGOHUD_TAIL: &str = "\nposition=top-center\nlegacy_layout=true\nround_corners=6\nbackground_alpha=0.4\nfont_size=14\n";

pub fn mangohud_conf() -> std::path::PathBuf { paths::xdg_config().join("MangoHud/MangoHud.conf") }

/// PCI address of the discrete GPU, or None.
pub fn discrete_gpu_address(root: &str) -> Option<String> {
    let mut entries: Vec<_> = std::fs::read_dir(root).ok()?.flatten().map(|e| e.path())
        .filter(|p| { let n = p.file_name().unwrap().to_string_lossy().into_owned();
                      n.starts_with("card") && n[4..].chars().next().map(|c| c.is_ascii_digit()).unwrap_or(false) }).collect();
    entries.sort();
    let mut cards = vec![];
    for d in entries {
        let dev = d.join("device");
        let Ok(class) = std::fs::read_to_string(dev.join("class")) else { continue };
        if !class.starts_with("0x03") { continue; }
        let Ok(vendor) = std::fs::read_to_string(dev.join("vendor")) else { continue };
        let vram: i64 = std::fs::read_to_string(dev.join("mem_info_vram_total")).ok().and_then(|s| s.trim().parse().ok()).unwrap_or(0);
        let name = dev.canonicalize().ok().and_then(|p| p.file_name().map(|n| n.to_string_lossy().into_owned())).unwrap_or_default();
        cards.push((vendor.trim() == "0x10de", vram, name));
    }
    cards.sort();
    cards.reverse();
    let (nvidia, vram, addr) = cards.first()?.clone();
    if cards.len() == 1 && !nvidia && vram < 3 * 1024 * 1024 * 1024 {
        return None;
    }
    Some(addr)
}

pub fn mangohud_conf_text() -> String {
    let addr = discrete_gpu_address("/sys/class/drm");
    format!("{}{}{}", MANGOHUD_HEAD, addr.map(|a| format!("pci_dev={}\n", a)).unwrap_or_default(), MANGOHUD_TAIL)
}

pub fn write_mangohud_conf() -> (bool, String) {
    let f = mangohud_conf();
    let r = (|| -> std::io::Result<String> {
        std::fs::create_dir_all(f.parent().unwrap())?;
        let text = mangohud_conf_text();
        let mut note = String::new();
        if f.exists() {
            if std::fs::read_to_string(&f).ok().as_deref() == Some(text.as_str()) {
                return Ok("MangoHud config is already in place".into());
            }
            let stamp = sys::run_out(&["date", "+%Y%m%d-%H%M%S"]).unwrap_or_default();
            let bak = f.with_file_name(format!("MangoHud.conf.hyprsidius-{}.bak", stamp.trim()));
            std::fs::copy(&f, &bak)?;
            note = format!(" (old one saved as {})", bak.file_name().unwrap().to_string_lossy());
        }
        std::fs::write(&f, text)?;
        Ok(format!("MangoHud config created{}", note))
    })();
    match r { Ok(m) => (true, m), Err(e) => (false, format!("Couldn't write the MangoHud config: {}", e)) }
}

pub fn is_simple(a: &Value) -> bool { gb(a, "simple") }
