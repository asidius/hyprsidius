//! KDE Plasma (CachyOS KDE and Bazzite): Noir Glass, your apps, and window border settings.

use crate::config::{self, gb};
use crate::osdetect::BAZZITE;
use crate::paths;
use crate::py::{self, shquote};
use crate::sys;
use regex::Regex;
use serde_json::{json, Map, Value};
use std::path::{Path, PathBuf};

fn data() -> PathBuf { paths::home().join(".local/share") }
pub fn user_themes() -> PathBuf { data().join("hyprsidius/user-themes") }
fn kwinrc() -> PathBuf { paths::xdg_config().join("kwinrc") }
const R: &str = "Round-Corners";

fn edition(os: &str) -> &'static str { if os == BAZZITE { "noirglass-kde-bazzite" } else { "noirglass-kde-cachy" } }

pub fn blackice_dir(os: &str) -> PathBuf { paths::app_dir().join("themes").join(edition(os).replace("noirglass", "blackice")) }

pub fn blackice_installed() -> bool { data().join("aurorae/themes/BlackICE").is_dir() }

/// Install one of the two looks; the other one is removed first, so they don't stack.
pub fn install_look(os: &str, black_ice: bool, panels: bool, lock: bool, login: bool, pkgs: bool) -> Option<String> {
    let other = if black_ice { (data().join("aurorae/themes/NoirGlass").is_dir(), theme_dir(os)) } else { (blackice_installed(), blackice_dir(os)) };
    let first = if other.0 { format!("(cd {} && bash ./uninstall.sh); ", shquote(&other.1.to_string_lossy())) } else { String::new() };
    let d = if black_ice { blackice_dir(os) } else { theme_dir(os) };
    let flags: Vec<&str> = [("--no-panels", !panels), ("--stock-lock", !lock), ("--no-login", !login), ("--no-pkgs", !pkgs)]
        .iter().filter(|(_, on)| *on).map(|(f, _)| *f).collect();
    let tail = if os == BAZZITE { "echo; echo 'Bazzite: if packages were layered, reboot, then press Install again in Hyprsidius to switch the blur and corner effects on.'" } else { "true" };
    sys::run_in_terminal(&format!("{}cd {} && bash ./install.sh {}; {}; echo; echo 'Log out and back in once.'; read -r -p 'Press Enter to close. ' _",
                                  first, shquote(&d.to_string_lossy()), flags.join(" "), tail))
}

pub fn theme_dir(os: &str) -> PathBuf {
    let mine = user_themes().join(edition(os));
    if mine.join("install.sh").exists() { mine } else { paths::app_dir().join("themes").join(edition(os)) }
}

pub fn is_imported(os: &str) -> bool { theme_dir(os).starts_with(user_themes()) }

pub fn theme_version(d: &Path) -> String {
    let t = std::fs::read(d.join("README.md")).map(|b| String::from_utf8_lossy(&b).into_owned()).unwrap_or_default();
    Regex::new(r"Noir Glass v?([0-9][0-9.]*)").unwrap().captures(&t).map(|c| c[1].to_string()).unwrap_or_else(|| "?".into())
}

pub fn copy_dir(src: &Path, dst: &Path) -> std::io::Result<()> {
    std::fs::create_dir_all(dst)?;
    for e in std::fs::read_dir(src)?.flatten() {
        let p = e.path();
        let t = dst.join(e.file_name());
        let ft = e.file_type()?;
        if ft.is_symlink() {
            let target = std::fs::read_link(&p)?;
            let _ = std::os::unix::fs::symlink(target, &t);
        } else if ft.is_dir() {
            copy_dir(&p, &t)?;
        } else {
            std::fs::copy(&p, &t)?;
        }
    }
    Ok(())
}

fn chmod_x(p: &Path) {
    use std::os::unix::fs::PermissionsExt;
    let _ = std::fs::set_permissions(p, std::fs::Permissions::from_mode(0o755));
}

/// Use a Noir Glass zip you downloaded instead of the bundled version.
pub fn import_zip(path: &str, os: &str) -> (bool, String) {
    let Ok(f) = std::fs::File::open(path) else { return (false, "Not a zip file".into()) };
    let Ok(mut z) = zip::ZipArchive::new(f) else { return (false, "Not a zip file".into()) };
    for i in 0..z.len() {
        let Ok(e) = z.by_index(i) else { return (false, "Not a zip file".into()) };
        if e.enclosed_name().is_none() {
            return (false, "The zip has unsafe paths; not used".into());
        }
    }
    let tmp = paths::home().join(format!(".cache/hyprsidius/zip-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&tmp);
    if z.extract(&tmp).is_err() {
        let _ = std::fs::remove_dir_all(&tmp);
        return (false, "Couldn't unpack the zip".into());
    }
    let mut inst = crate::wsbehave::rglob(&tmp, "install.sh");
    inst.retain(|p| p.file_name().map(|n| n == "install.sh").unwrap_or(false));
    inst.sort_by_key(|p| p.components().count());
    let res = (|| {
        let Some(first) = inst.first() else { return (false, "That zip isn't a Noir Glass KDE theme (no install.sh and kde folder)".to_string()) };
        let src = first.parent().unwrap().to_path_buf();
        if !src.join("kde").is_dir() {
            return (false, "That zip isn't a Noir Glass KDE theme (no install.sh and kde folder)".into());
        }
        let head: String = std::fs::read(src.join("install.sh")).map(|b| String::from_utf8_lossy(&b).chars().take(400).collect()).unwrap_or_default();
        let baz = src.join("bash").is_dir() || head.contains("Bazzite");
        if baz != (os == BAZZITE) {
            return (false, format!("{}, but this PC needs the other one", if baz { "That's the Bazzite edition" } else { "That's the CachyOS edition" }));
        }
        let dst = user_themes().join(edition(os));
        let _ = std::fs::remove_dir_all(&dst);
        if copy_dir(&src, &dst).is_err() {
            return (false, "Couldn't copy the theme".into());
        }
        for d in [dst.clone(), dst.join("bin")] {
            if let Ok(rd) = std::fs::read_dir(&d) {
                for e in rd.flatten() {
                    let p = e.path();
                    if (d == dst && p.extension().map(|x| x == "sh").unwrap_or(false)) || (d != dst && p.is_file()) {
                        chmod_x(&p);
                    }
                }
            }
        }
        (true, format!("Noir Glass {} loaded. Press Install to use it", theme_version(&dst)))
    })();
    let _ = std::fs::remove_dir_all(&tmp);
    res
}

pub fn drop_import(os: &str) { let _ = std::fs::remove_dir_all(user_themes().join(edition(os))); }

pub fn noirglass_installed() -> bool {
    ["NoirGlass", "BlackICE"].iter().any(|n| data().join("aurorae/themes").join(n).is_dir() && data().join("plasma/desktoptheme").join(n).is_dir())
}

pub fn uninstall_noirglass(os: &str) -> Option<String> {
    let dir = if blackice_installed() { blackice_dir(os) } else { theme_dir(os) };
    sys::run_in_terminal(&format!("cd {} && bash ./uninstall.sh; echo; read -r -p 'Log out and back in. Press Enter to close. ' _", shquote(&dir.to_string_lossy())))
}

// ---------------------------------------------------------------- apps
pub struct KdeApp { pub id: &'static str, pub name: &'static str, pub summary: &'static str, pub bins: &'static [&'static str], pub flatpaks: &'static [&'static str] }
pub const KDE_APPS: [KdeApp; 7] = [
    KdeApp { id: "discord", name: "Discord", summary: "Chat and voice", bins: &["discord", "Discord"], flatpaks: &["com.discordapp.Discord"] },
    KdeApp { id: "helium", name: "Helium", summary: "Chromium-based browser with ad-blocking", bins: &["helium", "helium-browser"], flatpaks: &[] },
    KdeApp { id: "spotify", name: "Spotify", summary: "Music. spotify-launcher on CachyOS, the Flathub app on Bazzite", bins: &["spotify-launcher", "spotify"], flatpaks: &["com.spotify.Client"] },
    KdeApp { id: "starship", name: "Starship", summary: "Shell prompt", bins: &["starship"], flatpaks: &[] },
    KdeApp { id: "kitty", name: "kitty", summary: "Terminal", bins: &["kitty"], flatpaks: &[] },
    KdeApp { id: "fastfetch", name: "fastfetch", summary: "System info in the terminal", bins: &["fastfetch"], flatpaks: &[] },
    KdeApp { id: "luciole", name: "Luciole", summary: "Noctalia's Wayland file manager (Arch repos only; not packaged for Fedora)", bins: &["luciole"], flatpaks: &[] },
];

pub fn app_installed(a: &KdeApp) -> bool {
    if a.bins.iter().any(|b| sys::which(b).is_some() || Path::new(&format!("/home/linuxbrew/.linuxbrew/bin/{}", b)).exists()) {
        return true;
    }
    if !a.flatpaks.is_empty() && sys::which("flatpak").is_some() {
        let out = sys::run_out(&["flatpak", "list", "--app", "--columns=application"]).unwrap_or_default();
        return a.flatpaks.iter().any(|f| out.split_whitespace().any(|x| x == *f));
    }
    false
}

/// One bash script that installs the chosen apps the right way for this system.
pub fn apps_script(ids: &[String], os: &str) -> String {
    let q = |xs: &[&str]| xs.iter().map(|x| shquote(x)).collect::<Vec<_>>().join(" ");
    let has = |i: &str| ids.iter().any(|x| x == i);
    let pick = |m: &[(&'static str, &'static str)]| -> Vec<&'static str> { ids.iter().filter_map(|i| m.iter().find(|(k, _)| k == i).map(|(_, v)| *v)).collect() };
    let mut out: Vec<String> = vec!["set -u".into(), "say(){ printf '\\n\\033[1;97m:: %s\\033[0m\\n' \"$*\"; }".into(),
                                    "warn(){ printf '\\033[1;33m  !!\\033[0m %s\\n' \"$*\"; }".into()];
    if os == BAZZITE {
        let fp = pick(&[("discord", "com.discordapp.Discord"), ("spotify", "com.spotify.Client")]);
        let br = pick(&[("starship", "starship"), ("fastfetch", "fastfetch")]);
        let ly = pick(&[("kitty", "kitty"), ("helium", "helium-bin")]);
        if !fp.is_empty() { out.extend(["say 'Flathub apps'".into(), format!("flatpak install -y --user flathub {} || warn 'flatpak failed'", q(&fp))]); }
        if !br.is_empty() {
            out.extend(["say 'Homebrew (no reboot needed)'".into(), "BREW=\"$(command -v brew || echo /home/linuxbrew/.linuxbrew/bin/brew)\"".into(),
                        format!("[ -x \"$BREW\" ] && {{ \"$BREW\" install {} || warn \"brew failed\"; }} || warn \"Homebrew missing\"", q(&br))]);
        }
        if !ly.is_empty() {
            if ly.contains(&"helium-bin") {
                out.extend(["say 'Helium repository (COPR imput/helium)'".into(), "FV=\"$(rpm -E %fedora)\"".into(),
                            "f=/etc/yum.repos.d/_copr_imput-helium.repo".into(),
                            "[ -f \"$f\" ] || { t=\"$(mktemp)\"; curl -fsSL \"https://copr.fedorainfracloud.org/coprs/imput/helium/repo/fedora-$FV/imput-helium-fedora-$FV.repo\" -o \"$t\" && sudo install -m644 \"$t\" \"$f\"; rm -f \"$t\"; }".into()]);
            }
            out.extend(["say 'System packages (rpm-ostree; one reboot to use them)'".into(),
                        format!("sudo rpm-ostree install --idempotent --allow-inactive {} && echo 'Reboot to finish installing these.' || warn 'rpm-ostree failed'", q(&ly))]);
        }
        if has("luciole") { out.push("warn 'Luciole has no Fedora package; skipped. Dolphin is the file manager on KDE.'".into()); }
    } else {
        let repo = pick(&[("discord", "discord"), ("spotify", "spotify-launcher"), ("starship", "starship"), ("kitty", "kitty"), ("fastfetch", "fastfetch"), ("luciole", "luciole")]);
        let aur = pick(&[("helium", "helium-browser-bin")]);
        if !repo.is_empty() { out.extend(["say 'Official repos'".into(), format!("sudo pacman -S --needed --noconfirm {} || warn 'pacman failed'", q(&repo))]); }
        if !aur.is_empty() {
            out.extend(["say 'AUR'".into(), "AUR=\"\"; command -v paru >/dev/null && AUR=paru; [ -z \"$AUR\" ] && command -v yay >/dev/null && AUR=yay".into(),
                        "[ -z \"$AUR\" ] && sudo pacman -S --needed --noconfirm paru && AUR=paru".into(),
                        format!("[ -n \"$AUR\" ] && {{ $AUR -S --needed --noconfirm {} || warn \"AUR install failed\"; }} || warn \"no AUR helper\"", q(&aur))]);
        }
    }
    out.push("say 'Done'".into());
    out.join("\n")
}

pub fn install_apps(ids: &[String], os: &str) -> Option<String> {
    let p = paths::home().join(".cache/hyprsidius/kde-apps.sh");
    let _ = std::fs::create_dir_all(p.parent().unwrap());
    let _ = std::fs::write(&p, apps_script(ids, os));
    sys::run_in_terminal(&format!("bash {}; echo; read -r -p 'Press Enter to close. ' _", shquote(&p.to_string_lossy())))
}

// ---------------------------------------------------------------- borders (KDE Rounded Corners effect)
pub fn border_defaults() -> Value {
    let (on, off) = if blackice_installed() { ("#6ec8cc", "#cde1e4") } else { ("#a0a0a6", "#ffffff") };
    json!({"active_color": on, "active_alpha": 230, "active_width": 2, "inactive_color": off,
           "inactive_alpha": 28, "inactive_width": 1, "radius": 12, "follow_wallpaper": false})
}
const KEYS: [(&str, &str); 6] = [("active_color", "OutlineColor"), ("active_alpha", "ActiveOutlineAlpha"), ("active_width", "OutlineThickness"),
                                  ("inactive_color", "InactiveOutlineColor"), ("inactive_alpha", "InactiveOutlineAlpha"), ("inactive_width", "InactiveOutlineThickness")];

pub fn read_group(path: &Path, group: &str) -> Map<String, Value> {
    let mut vals = Map::new();
    let mut cur = String::new();
    let re = Regex::new(r"^\[(.+)\]$").unwrap();
    if let Ok(b) = std::fs::read(path) {
        for line in String::from_utf8_lossy(&b).lines() {
            if let Some(m) = re.captures(line.trim()) {
                cur = m[1].to_string();
            } else if cur == group {
                if let Some((k, v)) = line.split_once('=') {
                    vals.insert(k.trim().into(), json!(v.trim()));
                }
            }
        }
    }
    vals
}

fn to_hex(rgb: &str) -> Option<String> {
    let p: Vec<i64> = rgb.split(',').take(3).map(|x| x.trim().parse()).collect::<Result<_, _>>().ok()?;
    if p.len() < 3 { return None; }
    Some(format!("#{:02x}{:02x}{:02x}", p[0], p[1], p[2]))
}

fn to_rgb(hexs: &str) -> String {
    let h = hexs.trim_start_matches('#');
    (0..3).map(|i| i64::from_str_radix(h.get(i * 2..i * 2 + 2).unwrap_or("00"), 16).unwrap_or(0).to_string()).collect::<Vec<_>>().join(",")
}

/// What kwinrc says now, falling back to Noir Glass's values.
pub fn borders_current() -> Value {
    let v = read_group(&kwinrc(), R);
    let cfg = config::load_config().get("kde_borders").cloned().unwrap_or(json!({}));
    let mut out = border_defaults().as_object().unwrap().clone();
    if let Value::Object(c) = cfg {
        for (k, val) in c { if out.contains_key(&k) { out.insert(k, val); } }
    }
    for (k, key) in KEYS {
        if let Some(raw) = v.get(key) {
            let s = py::s(raw);
            let val = if k.ends_with("color") { to_hex(&s).map(Value::from) } else { s.parse::<f64>().ok().map(|f| json!(f as i64)) };
            out.insert(k.into(), val.unwrap_or_else(|| border_defaults()[k].clone()));
        }
    }
    if let Some(s) = v.get("Size").and_then(|x| py::s(x).parse::<f64>().ok()) {
        out.insert("radius".into(), json!(s as i64));
    }
    Value::Object(out)
}

fn kw(key: &str, value: &str) {
    sys::run_ok(&["kwriteconfig6", "--file", "kwinrc", "--group", R, "--key", key, value]);
}

pub fn reconfigure_kwin() -> bool {
    for cmd in [&["gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", "/KWin", "--method", "org.kde.KWin.reconfigure"][..],
                &["qdbus6", "org.kde.KWin", "/KWin", "reconfigure"][..], &["qdbus-qt6", "org.kde.KWin", "/KWin", "reconfigure"][..]] {
        if sys::which(cmd[0]).is_some() && sys::run_ok(cmd) {
            return true;
        }
    }
    false
}

/// Write the border settings to KWin and reload it.
pub fn apply_borders(b: &Value) -> (bool, String) {
    if sys::which("kwriteconfig6").is_none() {
        return (false, "kwriteconfig6 not found (is this KDE Plasma 6?)".into());
    }
    kw("ActiveOutlineUseCustom", "true");
    kw("InactiveOutlineUseCustom", "true");
    for (k, key) in KEYS {
        let v = if k.ends_with("color") { to_rgb(&py::s(&b[k])) } else { py::int(&b[k]).to_string() };
        kw(key, &v);
    }
    kw("Size", &py::int(&b["radius"]).to_string());
    kw("InactiveCornerRadius", &py::int(&b["radius"]).to_string());
    sys::run_ok(&["kwriteconfig6", "--file", "kwinrc", "--group", "Plugins", "--key", "kwin4_effect_shapecornersEnabled", "true"]);
    let mut cfg = config::load_config();
    cfg.insert("kde_borders".into(), b.clone());
    let _ = config::save_config(&cfg);
    let ok = reconfigure_kwin();
    (true, if ok { "Borders updated".into() } else { "Saved. Log out and in to see it (KWin didn't answer)".into() })
}

fn appletsrc_files() -> Vec<PathBuf> {
    let mut v: Vec<PathBuf> = std::fs::read_dir(paths::xdg_config()).map(|rd| rd.flatten().map(|e| e.path()).filter(|p| {
        let n = p.file_name().unwrap().to_string_lossy().into_owned();
        n.starts_with("plasma-") && n.ends_with("-appletsrc")
    }).collect()).unwrap_or_default();
    v.sort();
    v
}

/// The desktop wallpaper's image file from Plasma's config, or None.
pub fn plasma_wallpaper() -> Option<String> {
    let re = Regex::new(r"(?m)^Image=(.+)$").unwrap();
    for f in appletsrc_files() {
        let Ok(b) = std::fs::read(&f) else { continue };
        let text = String::from_utf8_lossy(&b);
        for m in re.captures_iter(&text) {
            let p = m[1].trim().trim_start_matches("file://");
            let p = if let Some(r) = p.strip_prefix("~/") { paths::home().join(r) } else { PathBuf::from(p) };
            if p.is_dir() {
                let mut imgs: Vec<PathBuf> = vec![];
                if let Ok(rd) = std::fs::read_dir(p.join("contents")) {
                    for d in rd.flatten().filter(|d| d.file_name().to_string_lossy().starts_with("images")) {
                        if let Ok(rd2) = std::fs::read_dir(d.path()) {
                            imgs.extend(rd2.flatten().map(|e| e.path()).filter(|x| x.is_file()));
                        }
                    }
                }
                imgs.sort_by_key(|x| std::cmp::Reverse(std::fs::metadata(x).map(|m| m.len()).unwrap_or(0)));
                if let Some(i) = imgs.first() { return Some(i.to_string_lossy().into_owned()); }
            } else if p.is_file() {
                return Some(p.to_string_lossy().into_owned());
            }
        }
    }
    None
}

fn rgba_hex(rgba: &str) -> Option<String> {
    Regex::new(r"^rgba\(([0-9a-f]{6})").unwrap().captures(rgba).map(|c| format!("#{}", &c[1]))
}

/// The current borders with colours from the wallpaper. None if it can't be read.
pub fn borders_from_wallpaper(b: Option<&Value>) -> Option<Value> {
    let wp = plasma_wallpaper()?;
    let pal = crate::palette::from_image(&wp)?;
    let mut b = b.cloned().unwrap_or_else(borders_current);
    if let Some(h) = rgba_hex(&pal[0]) { b["active_color"] = json!(h); }
    if let Some(h) = rgba_hex(&pal[2]) { b["inactive_color"] = json!(h); }
    Some(b)
}

fn unit_dir() -> PathBuf { paths::xdg_config().join("systemd/user") }
const PATH_UNIT: &str = "hyprsidius-kde-borders.path";
const SVC_UNIT: &str = "hyprsidius-kde-borders.service";

fn units(on: bool) {
    let run = |a: &[&str]| { let mut v = vec!["systemctl", "--user"]; v.extend_from_slice(a); sys::run_ok(&v) };
    if !on {
        run(&["disable", "--now", PATH_UNIT]);
        let _ = std::fs::remove_file(unit_dir().join(PATH_UNIT));
        let _ = std::fs::remove_file(unit_dir().join(SVC_UNIT));
        run(&["daemon-reload"]);
        return;
    }
    let _ = std::fs::create_dir_all(unit_dir());
    let mut files = appletsrc_files();
    if files.is_empty() { files.push(paths::xdg_config().join("plasma-org.kde.plasma.desktop-appletsrc")); }
    let watch = files.iter().map(|f| format!("PathChanged={}", f.to_string_lossy())).collect::<Vec<_>>().join("\n");
    let _ = std::fs::write(unit_dir().join(PATH_UNIT), format!("[Unit]\nDescription=Hyprsidius: colours follow the KDE wallpaper\n\n[Path]\n{}\n\n[Install]\nWantedBy=default.target\n", watch));
    let _ = std::fs::write(unit_dir().join(SVC_UNIT), format!("[Unit]\nDescription=Hyprsidius: colours from the wallpaper\n\n[Service]\nType=oneshot\nExecStartPre=/bin/sleep 1\nExecStart={} --kde-borders-sync\n",
                                                             paths::bin().to_string_lossy()));
    run(&["daemon-reload"]);
    run(&["enable", "--now", PATH_UNIT]);
}

pub fn watcher_needed(cfg: &config::Cfg) -> bool {
    cfg.get("kde_borders").map(|b| gb(b, "follow_wallpaper")).unwrap_or(false) || cfg.get("term_colours").map(py::truthy).unwrap_or(false)
}

pub fn set_watcher(cfg: &config::Cfg) { units(watcher_needed(cfg)); }

pub fn set_follow_wallpaper(on: bool) -> (bool, String) {
    let mut cfg = config::load_config();
    let mut b = config::merged(border_defaults(), cfg.get("kde_borders"));
    b["follow_wallpaper"] = json!(on);
    cfg.insert("kde_borders".into(), b);
    let _ = config::save_config(&cfg);
    units(watcher_needed(&cfg));
    if !on { return (true, "Borders keep the colours you set".into()); }
    sync_from_wallpaper()
}

pub fn sync_from_wallpaper() -> (bool, String) {
    let Some(mut b) = borders_from_wallpaper(None) else { return (false, "Couldn't read the wallpaper's colours".into()) };
    b["follow_wallpaper"] = json!(config::load_config().get("kde_borders").map(|x| gb(x, "follow_wallpaper")).unwrap_or(false));
    apply_borders(&b)
}
