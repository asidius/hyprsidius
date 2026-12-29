//! The "hyprsidius" Omarchy theme: the apps' own dark palette, turned to the wallpaper's hue.

use crate::config::{self, Cfg};
use crate::{palette, paths, sys};
use std::path::{Path, PathBuf};

pub const NAME: &str = "hyprsidius";

/// The design colours, made for an aqua wallpaper (accent hue about 182 degrees).
const BASE: [(&str, &str); 33] = [
    ("accent", "6ec8cc"), ("selection", "202d2f"), ("muted", "4a5d60"), ("splash_accent", "6ec8cc"), ("splash_foreground", "e4ebeb"),
    ("background", "010405"), ("dark_background", "010405"), ("darker_background", "000203"), ("lighter_background", "080f10"),
    ("foreground", "e4ebeb"), ("dark_foreground", "829194"), ("light_foreground", "cdd8d9"), ("bright_foreground", "f4f9f9"),
    ("red", "ff7d88"), ("yellow", "efc27a"), ("orange", "f0a27a"), ("green", "8ed9a0"), ("cyan", "6ec8cc"), ("blue", "78aecb"),
    ("magenta", "a9a6d8"), ("brown", "8a6a55"), ("bright_red", "ff9aa2"), ("bright_yellow", "f7d39a"), ("bright_green", "a9e8b8"),
    ("bright_cyan", "93dde0"), ("bright_blue", "9cc8df"), ("bright_magenta", "c2bfea"), ("cursor", "6ec8cc"),
    // app and dock icons: without these Omarchy picks its own reds and oranges
    ("icon_main", "6ec8cc"), ("icon_main_end", "3f8f96"), ("icon_mark", "cdd8d9"), ("icon_red", "93dde0"), ("icon_orange", "93dde0"),
];
/// Meanings (error, warning, success) keep their colour whatever the wallpaper.
const FIXED: [&str; 9] = ["red", "yellow", "orange", "green", "brown", "bright_red", "bright_yellow", "bright_green", "magenta"];

/// colors.toml for a wallpaper accent given as rrggbb.
pub fn colours(accent: &str) -> String {
    let rgb = |h: &str| { let n = u32::from_str_radix(h, 16).unwrap_or(0); (((n >> 16) & 255) as f64 / 255.0, ((n >> 8) & 255) as f64 / 255.0, (n & 255) as f64 / 255.0) };
    let (r, g, b) = rgb(accent);
    let (hue, sat, _) = palette::rgb_to_hsv(r, g, b);
    let (br, bg, bb) = rgb("6ec8cc");
    let base_hue = palette::rgb_to_hsv(br, bg, bb).0;
    let mut turn = hue - base_hue;
    if turn > 0.5 { turn -= 1.0; }
    if turn < -0.5 { turn += 1.0; }
    let grey = sat < 0.12;
    // close to aqua: use the design exactly
    if turn.abs() < 25.0 / 360.0 { turn = 0.0; }
    let mut out = String::from("# Written by Hyprsidius from your wallpaper\nmode = \"dark\"\n\n");
    for (key, hex) in BASE {
        let (r, g, b) = rgb(hex);
        let (h, s, v) = palette::rgb_to_hsv(r, g, b);
        let c = if FIXED.contains(&key) || (turn == 0.0 && !grey) { (r, g, b) }
                else { palette::hsv_to_rgb((h + turn).rem_euclid(1.0), if grey { s * 0.15 } else { s }, v) };
        let x = |v: f64| (v * 255.0).round() as u8;
        out += &format!("{} = \"#{:02x}{:02x}{:02x}\"\n", key, x(c.0), x(c.1), x(c.2));
    }
    out
}

fn state_dir() -> PathBuf {
    let new = paths::home().join(".local/state/omarchy/current");
    if new.exists() { new } else { paths::xdg_config().join("omarchy/current") }
}

fn current_name() -> String { std::fs::read_to_string(state_dir().join("theme.name")).unwrap_or_default().trim().to_string() }

fn theme_dir() -> PathBuf { paths::xdg_config().join("omarchy/themes").join(NAME) }

fn previous_file() -> PathBuf { theme_dir().join(".previous") }
fn key_file() -> PathBuf { theme_dir().join(".key") }

pub fn enabled(cfg: &Cfg) -> bool { cfg.get("wall_theme").map(crate::py::truthy).unwrap_or(true) }

/// Keep what the theme you had did besides colour: its Hyprland extras and its wallpapers.
fn keep_from(previous: &str) {
    if previous.is_empty() || previous == NAME { return; }
    let dst = theme_dir();
    let dirs = [paths::xdg_config().join("omarchy/themes").join(previous), PathBuf::from("/usr/share/omarchy/themes").join(previous)];
    let _ = std::fs::write(previous_file(), previous);
    let _ = std::fs::remove_file(dst.join("hyprland.lua"));
    if let Some(f) = dirs.iter().map(|d| d.join("hyprland.lua")).find(|f| f.is_file()) { let _ = std::fs::copy(f, dst.join("hyprland.lua")); }
    for d in &dirs {
        let Ok(rd) = std::fs::read_dir(d.join("backgrounds")) else { continue };
        let _ = std::fs::create_dir_all(dst.join("backgrounds"));
        for f in rd.flatten() {
            let to = dst.join("backgrounds").join(f.file_name());
            if !to.exists() { let _ = std::fs::copy(f.path(), to); }
        }
    }
}

/// Build and apply the theme if the wallpaper changed. `take` also switches to it from another theme.
/// Picking another theme in Omarchy afterwards is respected.
pub fn sync(take: bool) -> Result<bool, String> {
    let cfg = config::load_config();
    if !enabled(&cfg) || sys::which("omarchy-theme-set").is_none() { return Ok(false); }
    let now = current_name();
    let applied = key_file().exists();
    if !take && applied && now != NAME { return Ok(false); }
    let Some(wall) = palette::current_wallpaper(&cfg) else { return Err("No wallpaper found".into()) };
    let bytes = std::fs::read(&wall).map_err(|e| e.to_string())?;
    let key = format!("{:x} {}", md5::compute(&bytes), paths::VERSION);
    if now == NAME && std::fs::read_to_string(key_file()).map(|k| k == key).unwrap_or(false) { return Ok(false); }
    let accent = palette::from_image(&wall).map(|p| p[0].trim_start_matches("rgba(").chars().take(6).collect::<String>())
        .ok_or("Couldn't read the wallpaper")?;
    let dir = theme_dir();
    std::fs::create_dir_all(dir.join("backgrounds")).map_err(|e| e.to_string())?;
    keep_from(&now);
    // the wallpaper may live inside the theme being replaced: keep a copy under the same name
    if let Some(name) = Path::new(&wall).file_name() {
        let to = dir.join("backgrounds").join(name);
        if !to.exists() { let _ = std::fs::write(to, &bytes); }
    }
    std::fs::write(dir.join("colors.toml"), colours(&accent)).map_err(|e| e.to_string())?;
    // browsers build a whole toolbar palette from one seed: a true grey keeps it from turning teal
    std::fs::write(dir.join("chromium.theme"), "16,16,16\n").map_err(|e| e.to_string())?;
    if !sys::run_ok(&["env", "OMARCHY_THEME_SKIP_BACKGROUND=1", "omarchy-theme-set", NAME]) {
        return Err("omarchy-theme-set failed".into());
    }
    quiet_bar();
    let _ = std::fs::write(key_file(), key);
    Ok(true)
}

/// Omarchy's bar draws modules that want attention in the error red: use the accent instead.
fn quiet_bar() {
    let cur = state_dir().join("theme");
    let (Ok(toml), Ok(colors)) = (std::fs::read_to_string(cur.join("shell.toml")), std::fs::read_to_string(cur.join("colors.toml"))) else { return };
    let pick = |k: &str| colors.lines().find_map(|l| l.strip_prefix(k)?.strip_prefix(" = ")).map(|v| v.trim().to_string());
    let (Some(red), Some(accent)) = (pick("red"), pick("accent")) else { return };
    let new: String = toml.lines().map(|l| if l.starts_with("active ") { l.replace(red.trim_matches('"'), accent.trim_matches('"')) } else { l.to_string() } + "\n").collect();
    if new != toml && std::fs::write(cur.join("shell.toml"), new).is_ok() { sys::run_ok(&["omarchy-restart-shell"]); }
}

/// Go back to the theme you had before.
pub fn revert() {
    let prev = std::fs::read_to_string(previous_file()).unwrap_or_default().trim().to_string();
    let _ = std::fs::remove_file(key_file());
    if current_name() == NAME && !prev.is_empty() {
        sys::run_ok(&["env", "OMARCHY_THEME_SKIP_BACKGROUND=1", "omarchy-theme-set", &prev]);
    }
}

/// "Dossier": a fixed theme in the MiniNord / MiniAgent look, shipped in app/themes.
pub const DOSSIER: &str = "dossier";
const DOSSIER_FILES: [&str; 6] = ["colors.toml", "hyprland.lua", "shell.toml", "chromium.theme", "preview.png", "backgrounds/dossier.png"];

pub fn dossier_on() -> bool { current_name() == DOSSIER }

/// Copy the theme into Omarchy and switch to it. The wallpaper theme is turned off so it can't take over.
pub fn dossier_apply() -> Result<(), String> {
    if sys::which("omarchy-theme-set").is_none() { return Err("This theme needs Omarchy".into()); }
    let src = paths::app_dir().join("themes/dossier-omarchy");
    let dst = paths::xdg_config().join("omarchy/themes").join(DOSSIER);
    std::fs::create_dir_all(dst.join("backgrounds")).map_err(|e| e.to_string())?;
    for f in DOSSIER_FILES {
        std::fs::copy(src.join(f), dst.join(f)).map_err(|e| format!("{}: {}", f, e))?;
    }
    let mut before = current_name();
    // coming from the wallpaper theme: go back to what was there before it
    if before == NAME { before = std::fs::read_to_string(previous_file()).unwrap_or_default().trim().to_string(); }
    if !before.is_empty() && before != DOSSIER { let _ = std::fs::write(dst.join(".previous"), before); }
    let mut cfg = config::load_config();
    let wall_was = enabled(&cfg);
    cfg.insert("wall_theme".into(), serde_json::json!(false));
    config::save_config(&cfg).map_err(|e| e.to_string())?;
    if !sys::run_ok(&["omarchy-theme-set", DOSSIER]) {
        cfg.insert("wall_theme".into(), serde_json::json!(wall_was));
        let _ = config::save_config(&cfg);
        return Err("omarchy-theme-set failed".into());
    }
    Ok(())
}

/// Back to the theme you had before Dossier.
pub fn dossier_revert() -> Result<(), String> {
    let file = paths::xdg_config().join("omarchy/themes").join(DOSSIER).join(".previous");
    let prev = std::fs::read_to_string(file).unwrap_or_default().trim().to_string();
    if prev.is_empty() { return Err("No earlier theme saved: pick one in Omarchy's theme menu".into()); }
    if !sys::run_ok(&["omarchy-theme-set", &prev]) { return Err("omarchy-theme-set failed".into()); }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn aqua_keeps_the_design_and_red_turns() {
        assert!(super::colours("7fd0e0").contains("background = \"#010405\""));
        let red = super::colours("d04040");
        assert!(red.contains("background = \"#050201\""), "{}", red);
        assert!(red.contains("green = \"#8ed9a0\""));
    }
}
