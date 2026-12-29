//! Omarchy's shell (Quickshell bar, launcher, menus) on CachyOS Hyprland, in place of Noctalia.

use crate::config;
use crate::paths;
use crate::py::shquote;
use crate::rules::{shell_dir, shell_launch_cmd};
use crate::sys;
use regex::Regex;
use std::path::PathBuf;

const REPO: &str = "basecamp/omarchy";
const FALLBACK_TAG: &str = "v4.6.0";
const KEY: &str = "68B3537F39A313B3E574D06777193F152BDBE6A6";
const MARK: &str = "[hyprsidius-off] ";
const THEMES: [&str; 14] = ["gruvbox", "tokyo-night", "catppuccin", "everforest", "kanagawa", "nord", "rose-pine", "matte-black",
                            "ristretto", "ethereal", "hackerman", "miasma", "flexoki-light", "catppuccin-latte"];
const DEPS: [&str; 24] = ["git", "jq", "socat", "inotify-tools", "brightnessctl", "wl-clipboard", "libnotify", "ffmpegthumbnailer",
    "imagemagick", "grim", "slurp", "hyprpicker", "gum", "python-gobject", "qt6-base", "qt6-declarative",
    "qt6-multimedia", "qt6-svg", "qt6-wayland", "qt6-imageformats", "ttf-jetbrains-mono-nerd", "woff2-font-awesome", "fontconfig", "wireplumber"];

fn state() -> PathBuf { paths::home().join(".local/state/omarchy") }

pub fn themes() -> Vec<String> {
    let mut have: Vec<String> = std::fs::read_dir(shell_dir().join("themes")).map(|r| r.flatten()
        .filter(|e| e.path().join("colors.toml").exists()).map(|e| e.file_name().to_string_lossy().into_owned()).collect()).unwrap_or_default();
    have.sort();
    if have.is_empty() { return THEMES.iter().map(|s| s.to_string()).collect(); }
    let mut out: Vec<String> = THEMES.iter().filter(|t| have.iter().any(|h| h == *t)).map(|s| s.to_string()).collect();
    out.extend(have.into_iter().filter(|h| !THEMES.contains(&h.as_str())));
    out
}

pub fn installed() -> bool { shell_dir().join("shell/shell.qml").exists() }
pub fn active(cfg: &config::Cfg) -> bool { cfg.get("omarchy_shell").map(crate::py::truthy).unwrap_or(false) }

pub fn installed_tag() -> Option<String> {
    sys::run_out(&["git", "-C", &shell_dir().to_string_lossy(), "describe", "--tags", "--exact-match"]).map(|s| s.trim().to_string()).filter(|s| !s.is_empty())
}

pub fn latest_tag() -> String {
    let out = std::process::Command::new("curl").args(["-fsSL", "--max-time", "6", "-H", "Accept: application/vnd.github+json", "-H", "User-Agent: hyprsidius",
        &format!("https://api.github.com/repos/{}/tags?per_page=50", REPO)]).output();
    let Ok(o) = out else { return FALLBACK_TAG.into() };
    let Ok(serde_json::Value::Array(tags)) = serde_json::from_slice::<serde_json::Value>(&o.stdout) else { return FALLBACK_TAG.into() };
    let re = Regex::new(r"^v4\.\d+\.\d+$").unwrap();
    let mut good: Vec<String> = tags.iter().filter_map(|t| t.get("name").and_then(|n| n.as_str())).filter(|n| re.is_match(n)).map(String::from).collect();
    good.sort_by_key(|s| crate::misc::vtuple(s));
    good.pop().unwrap_or_else(|| FALLBACK_TAG.into())
}

pub fn theme_name() -> Option<String> {
    std::fs::read_to_string(state().join("current/theme.name")).ok().map(|s| s.trim().to_string()).filter(|s| !s.is_empty())
}

pub fn shell_running() -> bool { sys::run_ok(&["pgrep", "-f", &format!("quickshell.*{}/shell", shell_dir().to_string_lossy())]) }

pub fn noctalia_packages() -> Vec<String> {
    sys::run_out(&["pacman", "-Qq"]).unwrap_or_default().split_whitespace().filter(|p| p.contains("noctalia")).map(String::from).collect()
}
pub fn noctalia_running() -> bool { sys::run_ok(&["pgrep", "-f", "noctalia"]) }

fn config_files() -> Vec<PathBuf> {
    let rules = paths::rules_file();
    let mut v: Vec<PathBuf> = crate::wsbehave::rglob(&paths::hypr_dir(), "").into_iter().filter(|f| {
        let ext = f.extension().map(|e| e.to_string_lossy().into_owned()).unwrap_or_default();
        (ext == "lua" || ext == "conf") && *f != rules && !f.components().any(|c| c.as_os_str() == "noirglass" || c.as_os_str() == "blackice")
    }).collect();
    v.sort();
    v
}

fn comment(f: &std::path::Path) -> &'static str { if f.extension().map(|e| e == "lua").unwrap_or(false) { "--" } else { "#" } }

fn is_start_line(line: &str) -> bool {
    let s = line.trim();
    let low = s.to_lowercase();
    if !low.contains("noctalia") || s.starts_with("--") || s.starts_with('#') { return false; }
    if s.matches('(').count() != s.matches(')').count() { return false; }
    if low.contains("bind") || low.contains("ipc") { return false; }
    Regex::new(r"exec|hyprland\.start|^\s*(qs|quickshell|noctalia)").unwrap().is_match(s)
}

pub fn noctalia_start_lines() -> Vec<(PathBuf, usize, String)> {
    let mut found = vec![];
    for f in config_files() {
        if let Ok(b) = std::fs::read(&f) {
            for (i, ln) in String::from_utf8_lossy(&b).lines().enumerate() {
                if is_start_line(ln) { found.push((f.clone(), i, ln.trim().to_string())); }
            }
        }
    }
    found
}

pub fn noctalia_off() -> usize {
    let mut n = 0;
    for f in config_files() {
        let Ok(b) = std::fs::read(&f) else { continue };
        let text = String::from_utf8_lossy(&b).into_owned();
        let mut lines: Vec<String> = text.split_inclusive('\n').map(String::from).collect();
        let mut changed = false;
        for ln in lines.iter_mut() {
            if is_start_line(ln) {
                let lead = &ln[..ln.len() - ln.trim_start().len()];
                *ln = format!("{}{} {}{}", lead, comment(&f), MARK, ln.trim_start());
                changed = true;
                n += 1;
            }
        }
        if changed {
            let bak = f.with_file_name(format!("{}.pre-omarchy-shell", f.file_name().unwrap().to_string_lossy()));
            if !bak.exists() { let _ = std::fs::copy(&f, &bak); }
            let _ = std::fs::write(&f, lines.concat());
        }
    }
    let units = sys::run_out(&["systemctl", "--user", "list-unit-files", "--no-legend", "noctalia*"]).unwrap_or_default();
    let mut were = disabled_units();
    for u in units.split_whitespace().filter(|u| u.starts_with("noctalia")) {
        // note the ones that were on, so switching back turns on exactly those
        if sys::run_ok(&["systemctl", "--user", "is-enabled", "--quiet", u]) && !were.iter().any(|w| w == u) { were.push(u.to_string()); }
        if !were.is_empty() {
            let _ = std::fs::create_dir_all(paths::config_dir());
            let _ = std::fs::write(units_file(), were.join("\n") + "\n");
        }
        sys::run_ok(&["systemctl", "--user", "disable", "--now", u]);
        n += 1;
    }
    sys::run_ok(&["pkill", "-f", "noctalia"]);
    n
}

fn units_file() -> PathBuf { paths::config_dir().join("noctalia-units") }

fn disabled_units() -> Vec<String> {
    std::fs::read_to_string(units_file()).unwrap_or_default().split_whitespace().map(String::from).collect()
}

/// Uninstalling: give back everything switching to Omarchy's shell turned off.
pub fn restore() {
    if active(&config::load_config()) { switch_off(); } else if units_file().exists() { noctalia_on(); }
}

pub fn noctalia_on() {
    let pat = Regex::new(&format!(r"(?m)^(\s*)(?:--|#) {}", regex::escape(MARK))).unwrap();
    for f in config_files() {
        let Ok(b) = std::fs::read(&f) else { continue };
        let t = String::from_utf8_lossy(&b).into_owned();
        if pat.is_match(&t) { let _ = std::fs::write(&f, pat.replace_all(&t, "$1").into_owned()); }
    }
    for u in disabled_units() { sys::run_ok(&["systemctl", "--user", "enable", "--now", &u]); }
    let _ = std::fs::remove_file(units_file());
    if !noctalia_packages().is_empty() && !noctalia_running() {
        let argv: Vec<String> = match sys::which("noctalia-shell") { Some(e) => vec![e.to_string_lossy().into_owned()], None => vec!["qs".into(), "-c".into(), "noctalia-shell".into()] };
        sys::spawn_detached(&argv);
    }
}

fn seed_theme(theme: &str) -> bool {
    let cur = state().join("current");
    let _ = std::fs::create_dir_all(&cur);
    let src = shell_dir().join("themes").join(theme);
    if !src.join("colors.toml").exists() { return false; }
    let dst = cur.join("theme");
    if dst.is_symlink() || dst.is_file() { let _ = std::fs::remove_file(&dst); } else if dst.exists() { let _ = std::fs::remove_dir_all(&dst); }
    if crate::kde::copy_dir(&src, &dst).is_err() { return false; }
    let _ = std::fs::write(cur.join("theme.name"), format!("{}\n", theme));
    let cfg = config::load_config();
    let bgs = dst.join("backgrounds");
    let _ = std::fs::create_dir_all(&bgs);
    if let Some(wp) = crate::palette::current_wallpaper(&cfg) {
        let wpp = PathBuf::from(&wp);
        if let Some(parent) = wpp.parent() {
            let mut imgs: Vec<PathBuf> = std::fs::read_dir(parent).map(|r| r.flatten().map(|e| e.path()).collect()).unwrap_or_default();
            imgs.sort();
            for img in imgs {
                let ext = img.extension().map(|e| e.to_string_lossy().to_lowercase()).unwrap_or_default();
                let t = bgs.join(img.file_name().unwrap());
                if ["png", "jpg", "jpeg", "webp"].contains(&ext.as_str()) && !t.exists() { let _ = std::os::unix::fs::symlink(&img, &t); }
            }
        }
        let link = cur.join("background");
        if link.is_symlink() || link.exists() { let _ = std::fs::remove_file(&link); }
        let _ = std::os::unix::fs::symlink(&wpp, &link);
    }
    true
}

pub fn set_theme(theme: &str) -> bool {
    let ok = seed_theme(theme);
    if ok && shell_running() {
        let d = shquote(&shell_dir().to_string_lossy());
        sys::bash(&format!("env OMARCHY_PATH={d} PATH={d}/bin:$PATH {d}/bin/omarchy-restart-shell"));
    }
    ok
}

pub fn install_script(tag: &str, theme: &str) -> String {
    let d = shquote(&shell_dir().to_string_lossy());
    let deps = DEPS.join(" ");
    let lc = shell_launch_cmd();
    format!(r#"set -o pipefail
step() {{ printf '\n\e[1;36m== %s\e[0m\n' "$1"; }}
fail() {{ printf '\n\e[1;31m%s\e[0m\n' "$1"; read -r -p 'Press Enter to close. ' _; exit 1; }}
step "Packages from the official repos"
have=""; for p in {deps}; do pacman -Si "$p" >/dev/null 2>&1 && have="$have $p"; done
sudo pacman -S --needed --noconfirm $have || fail "Installing packages failed"
step "Omarchy's files ({tag})"
mkdir -p "$(dirname {d})"
if [ -d {d}/.git ]; then
  git -C {d} fetch --depth 1 origin tag {tag} && git -C {d} checkout -q {tag} || fail "Updating Omarchy's files failed"
else
  git clone -q --depth 1 --branch {tag} https://github.com/{REPO} {d} || fail "Downloading Omarchy's files failed"
fi
step "Quickshell from Omarchy's package repo (added last, so it never overrides CachyOS or Arch packages)"
if ! grep -q '^\[omarchy\]' /etc/pacman.conf; then
  sudo pacman-key --add {d}/default/pacman/keys/{KEY}.asc && sudo pacman-key --lsign-key {KEY} || fail "Adding Omarchy's signing key failed"
  sudo cp /etc/pacman.conf /etc/pacman.conf.pre-omarchy-shell
  printf '\n[omarchy]\nServer = https://pkgs.omarchy.org/stable/$arch\n' | sudo tee -a /etc/pacman.conf >/dev/null
fi
sudo pacman -Syu --needed --noconfirm omarchy/quickshell || fail "Installing Quickshell failed"
step "Theme, Hyprland lines, Noctalia off"
{on} || fail "Switching over failed"
step "Starting Omarchy's bar"
if pgrep -f 'quickshell.*omarchy-shell/shell' >/dev/null; then
  env OMARCHY_PATH={d} PATH={d}/bin:$PATH {d}/bin/omarchy-restart-shell >/dev/null 2>&1
else
  setsid -f bash -c {lcq} >/dev/null 2>&1 < /dev/null
fi
sleep 2
pgrep -f 'quickshell.*omarchy-shell/shell' >/dev/null && echo "Running. SUPER+SPACE opens the menu, SUPER+ALT+SPACE the apps." \
  || echo "It didn't start. Run: {lc}   to see why."
echo; read -r -p 'Done. Press Enter to close. ' _
"#, on = paths::command(&["--omarchy-shell-on", theme]), lcq = shquote(&lc))
}

pub fn install(tag: &str, theme: &str) -> Option<String> { sys::run_in_terminal(&install_script(tag, theme)) }

fn rewrite_rules() {
    let cfg = config::load_config();
    let p = crate::rules::active_profile(&cfg, None);
    if crate::rules::write_rules(&cfg, Some(&p)) { crate::ipc::reload(); }
}

pub fn switch_on(theme: Option<&str>) -> (bool, String) {
    if !installed() { return (false, "Omarchy's shell isn't downloaded".into()); }
    if theme_name().is_none() || theme.is_some() { seed_theme(theme.unwrap_or("gruvbox")); }
    let mut cfg = config::load_config();
    cfg.insert("omarchy_shell".into(), serde_json::json!(true));
    let _ = config::save_config(&cfg);
    let n = noctalia_off();
    rewrite_rules();
    (true, format!("Switched; {} Noctalia start line(s)/service(s) turned off", n))
}

pub fn switch_off() -> (bool, String) {
    let mut cfg = config::load_config();
    cfg.insert("omarchy_shell".into(), serde_json::json!(false));
    let _ = config::save_config(&cfg);
    rewrite_rules();
    let d = shell_dir().to_string_lossy().into_owned();
    sys::run_ok(&["pkill", "-f", &format!("quickshell.*{}/shell", d)]);
    sys::run_ok(&["pkill", "-f", &format!("{}/bin/omarchy-launch-shell", d)]);
    noctalia_on();
    (true, if noctalia_packages().is_empty() { "Omarchy's bar stopped (Noctalia isn't installed)".into() } else { "Back on Noctalia".into() })
}

pub fn remove_noctalia() -> Option<String> {
    let pk = noctalia_packages();
    if pk.is_empty() { return None; }
    sys::run_in_terminal(&format!("sudo pacman -Rns {}; echo; read -r -p 'Press Enter to close. ' _", pk.iter().map(|p| shquote(p)).collect::<Vec<_>>().join(" ")))
}

pub fn uninstall() -> (bool, String) {
    switch_off();
    let _ = std::fs::remove_dir_all(shell_dir());
    (true, "Omarchy's shell removed. Quickshell and the [omarchy] repo line stay (pacman.conf.pre-omarchy-shell has the old file)".into())
}
