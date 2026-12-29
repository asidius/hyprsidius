//! fastfetch logos, Starship prompt styles, and terminal colours that follow the wallpaper.

use crate::config;
use crate::palette::{hsv_to_rgb, rgb_to_hsv};
use crate::paths;
use crate::sys::{self, which};
use regex::Regex;
use serde_json::{json, Map, Value};
use std::path::{Path, PathBuf};

pub fn ff_dir() -> PathBuf { paths::xdg_config().join("fastfetch") }
fn ff_logos() -> PathBuf { ff_dir().join("logos") }
const IMAGE_EXT: [&str; 6] = ["png", "jpg", "jpeg", "webp", "gif", "bmp"];

pub const STARSHIP_PRESETS: [&str; 12] = ["bracketed-segments", "catppuccin-powerline", "gruvbox-rainbow", "jetpack", "nerd-font-symbols",
    "no-empty-icons", "no-nerd-font", "no-runtime-versions", "pastel-powerline", "plain-text-symbols", "pure-preset", "tokyo-night"];
pub fn starship_note(n: &str) -> Option<&'static str> {
    Some(match n {
        "no-nerd-font" | "plain-text-symbols" => "Works without a Nerd Font", "pure-preset" => "Minimal, two lines",
        "bracketed-segments" => "Plain [brackets] around each part",
        "nerd-font-symbols" | "catppuccin-powerline" | "gruvbox-rainbow" | "pastel-powerline" | "tokyo-night" | "jetpack" => "Needs a Nerd Font",
        _ => return None,
    })
}
const FF_COMMON: [&str; 16] = ["Arch", "CachyOS", "Arch_small", "Linux", "Hyprland", "Debian", "Fedora", "NixOS", "Manjaro",
                               "EndeavourOS", "Ubuntu", "Gentoo", "Void", "openSUSE", "Garuda", "Omarchy"];

pub fn have(cmd: &str) -> bool { which(cmd).is_some() }

fn is_image(p: &Path) -> bool {
    p.extension().map(|e| IMAGE_EXT.contains(&e.to_string_lossy().to_lowercase().as_str())).unwrap_or(false)
}

/// JSON with comments and trailing commas (as fastfetch allows) to plain JSON.
pub fn strip_jsonc(text: &str) -> String {
    let b: Vec<char> = text.chars().collect();
    let (mut out, mut i, n, mut instr) = (String::new(), 0, b.len(), false);
    while i < n {
        let c = b[i];
        if instr {
            out.push(c);
            if c == '\\' && i + 1 < n { out.push(b[i + 1]); i += 1; } else if c == '"' { instr = false; }
        } else if c == '"' {
            instr = true;
            out.push(c);
        } else if c == '/' && i + 1 < n && b[i + 1] == '/' {
            while i < n && b[i] != '\n' { i += 1; }
            continue;
        } else if c == '/' && i + 1 < n && b[i + 1] == '*' {
            let mut j = i + 2;
            while j + 1 < n && !(b[j] == '*' && b[j + 1] == '/') { j += 1; }
            i = if j + 1 >= n { n } else { j + 2 };
            continue;
        } else {
            out.push(c);
        }
        i += 1;
    }
    drop_trailing_commas(&out)
}

/// Commas before a closing bracket, leaving the ones inside strings alone.
fn drop_trailing_commas(text: &str) -> String {
    let (mut out, mut instr, mut esc) = (String::new(), false, false);
    for (i, c) in text.char_indices() {
        if instr {
            if esc { esc = false; } else if c == '\\' { esc = true; } else if c == '"' { instr = false; }
        } else if c == '"' {
            instr = true;
        } else if c == ',' && text[i + 1..].trim_start().starts_with(['}', ']']) {
            continue;
        }
        out.push(c);
    }
    out
}

/// A config that exists but can't be parsed: writing would replace it with nearly nothing.
fn ff_unreadable() -> bool {
    let p = ff_config_path();
    p.exists() && !std::fs::read_to_string(&p).ok().and_then(|t| serde_json::from_str::<Value>(&strip_jsonc(&t)).ok()).is_some_and(|v| v.is_object())
}

#[cfg(test)]
mod tests {
    #[test]
    fn commas_in_strings_stay() {
        assert_eq!(super::strip_jsonc("{\"a\": \"{1}, }\", // c\n \"b\": [1,],}"), "{\"a\": \"{1}, }\", \n \"b\": [1]}");
    }
}

pub fn ff_config_path() -> PathBuf {
    for n in ["config.jsonc", "config.json"] {
        if ff_dir().join(n).exists() { return ff_dir().join(n); }
    }
    ff_dir().join("config.jsonc")
}

pub fn ff_config() -> Map<String, Value> {
    std::fs::read_to_string(ff_config_path()).ok().and_then(|t| serde_json::from_str::<Value>(&strip_jsonc(&t)).ok())
        .and_then(|v| v.as_object().cloned()).unwrap_or_default()
}

fn pretty4(v: &Value) -> String {
    use serde::Serialize;
    let mut buf = Vec::new();
    let fmt = serde_json::ser::PrettyFormatter::with_indent(b"    ");
    let mut ser = serde_json::Serializer::with_formatter(&mut buf, fmt);
    v.serialize(&mut ser).unwrap();
    String::from_utf8(buf).unwrap()
}

pub fn ff_current_logo() -> String {
    match ff_config().get("logo") {
        None => "Default (your distro's logo)".into(),
        Some(Value::String(s)) => s.clone(),
        Some(l) => {
            let src = crate::py::s(l.get("source").unwrap_or(&json!("")));
            let kind = l.get("type").map(crate::py::s).unwrap_or_else(|| "auto".into());
            let p = Path::new(&src);
            if kind == "builtin" || (p.extension().is_none() && !src.contains('/')) {
                return if src.is_empty() { "Default (your distro's logo)".into() } else { format!("Built in: {}", src) };
            }
            let name = p.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
            if is_image(Path::new(&name)) { format!("Image: {}", name) } else { format!("Text file: {}", name) }
        }
    }
}

/// One copy of the original, kept next to it, never overwritten.
pub fn backup(path: &Path) {
    let bak = path.with_file_name(format!("{}.hyprsidius-bak", path.file_name().unwrap().to_string_lossy()));
    if path.exists() && !bak.exists() { let _ = std::fs::copy(path, bak); }
}

pub fn ff_write_logo(logo: Option<Value>) -> std::io::Result<()> {
    let p = ff_config_path();
    if ff_unreadable() { return Err(std::io::Error::other("your fastfetch config has an error, so it was left as it is")); }
    let mut cfg = ff_config();
    backup(&p);
    match logo { None => { cfg.shift_remove("logo"); } Some(l) => { cfg.insert("logo".into(), l); } }
    if !cfg.contains_key("$schema") {
        cfg.insert("$schema".into(), json!("https://github.com/fastfetch-cli/fastfetch/raw/dev/doc/json_schema.json"));
    }
    std::fs::create_dir_all(p.parent().unwrap())?;
    std::fs::write(p, pretty4(&Value::Object(cfg)) + "\n")
}

pub fn ff_logo_builtin(name: &str) -> std::io::Result<()> { ff_write_logo(Some(json!({"source": name, "type": "builtin"}))) }

fn copy_in(path: &str) -> std::io::Result<PathBuf> {
    std::fs::create_dir_all(ff_logos())?;
    let dst = ff_logos().join(Path::new(path).file_name().unwrap_or_default());
    let same = std::fs::canonicalize(path).ok() == std::fs::canonicalize(&dst).ok() && dst.exists();
    if !same { std::fs::copy(path, &dst)?; }
    Ok(dst)
}

pub fn ff_logo_ascii(path: &str) -> std::io::Result<PathBuf> {
    let dst = copy_in(path)?;
    ff_write_logo(Some(json!({"source": dst.to_string_lossy(), "type": "file"})))?;
    Ok(dst)
}

pub fn ff_logo_image(path: &str, protocol: &str, width: i64) -> Result<PathBuf, String> {
    if !is_image(Path::new(path)) { return Err("Pick a PNG, JPG, WebP or GIF image".into()); }
    let dst = copy_in(path).map_err(|e| e.to_string())?;
    ff_write_logo(Some(json!({"source": dst.to_string_lossy(), "type": protocol, "width": width}))).map_err(|e| e.to_string())?;
    Ok(dst)
}

/// (kind, source, logo): kind is 'default', 'builtin', 'ascii' or 'image'.
pub fn ff_current_parts() -> (String, String, Map<String, Value>) {
    let logo = match ff_config().get("logo") {
        None => return ("default".into(), String::new(), Map::new()),
        Some(Value::String(s)) => { let mut m = Map::new(); m.insert("source".into(), json!(s)); m }
        Some(Value::Object(m)) => m.clone(),
        Some(_) => Map::new(),
    };
    let src = logo.get("source").map(crate::py::s).unwrap_or_default();
    let kind = logo.get("type").map(crate::py::s).unwrap_or_else(|| "auto".into());
    if src.is_empty() { return ("default".into(), String::new(), logo); }
    if kind == "builtin" { return ("builtin".into(), src, logo); }
    let path = if let Some(r) = src.strip_prefix("~/") { paths::home().join(r) } else { PathBuf::from(&src) };
    if is_image(&path) { return ("image".into(), path.to_string_lossy().into_owned(), logo); }
    if path.exists() || src.contains('/') || path.extension().is_some() { return ("ascii".into(), path.to_string_lossy().into_owned(), logo); }
    ("builtin".into(), src, logo)
}

/// Logos and images you already have: (label, path, 'image' or 'ascii').
pub fn ff_existing() -> Vec<(String, String, String)> {
    let mut seen = std::collections::HashSet::new();
    let mut out = vec![];
    let mut add = |p: PathBuf, label: Option<String>| {
        let Ok(real) = std::fs::canonicalize(&p) else { return };
        if !p.is_file() || !seen.insert(real) { return; }
        let kind = if is_image(&p) { "image" } else { "ascii" };
        out.push((label.unwrap_or_else(|| p.file_name().unwrap().to_string_lossy().into_owned()), p.to_string_lossy().into_owned(), kind.to_string()));
    };
    let (kind, src, _) = ff_current_parts();
    if kind == "ascii" || kind == "image" {
        let n = Path::new(&src).file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
        add(PathBuf::from(&src), Some(format!("{}  (in use)", n)));
    }
    let mut all = vec![];
    fn walk(d: &Path, out: &mut Vec<PathBuf>) {
        if let Ok(rd) = std::fs::read_dir(d) {
            for e in rd.flatten() { let p = e.path(); if p.is_dir() { walk(&p, out) } else { out.push(p) } }
        }
    }
    walk(&ff_dir(), &mut all);
    all.sort();
    for f in all {
        let ext = f.extension().map(|e| e.to_string_lossy().to_lowercase()).unwrap_or_default();
        if f.is_file() && (IMAGE_EXT.contains(&ext.as_str()) || ext == "txt" || ext == "ascii") { add(f, None); }
    }
    for base in [paths::home().join(".config/omarchy/branding"), paths::home().join(".local/share/omarchy"), PathBuf::from("/usr/share/omarchy")] {
        for name in ["about.txt", "screensaver.txt", "logo.txt"] {
            add(base.join(name), Some(format!("Omarchy {}", name.split('.').next().unwrap())));
        }
    }
    out
}

pub fn ff_logo_existing(path: &str) -> Result<(), String> {
    let (kind, src, logo) = ff_current_parts();
    if is_image(Path::new(path)) {
        let same = kind == "image" && std::fs::canonicalize(&src).ok() == std::fs::canonicalize(path).ok();
        let proto = if same { logo.get("type").map(crate::py::s).unwrap_or_else(|| "auto".into()) } else { "auto".into() };
        let w = if same { logo.get("width").map(crate::py::int).unwrap_or(28) } else { 28 };
        return ff_logo_image(path, &proto, w).map(|_| ());
    }
    ff_logo_ascii(path).map(|_| ()).map_err(|e| e.to_string())
}

pub fn ff_builtin_logos() -> Vec<String> {
    let names: Vec<String> = if have("fastfetch") {
        sys::run_out(&["fastfetch", "--list-logos", "autocompletion"]).unwrap_or_default().lines().map(|l| l.trim().to_string())
            .filter(|l| !l.is_empty() && !l.contains(' ')).collect()
    } else { vec![] };
    if names.is_empty() { return FF_COMMON.iter().map(|s| s.to_string()).collect(); }
    let first: Vec<String> = FF_COMMON.iter().filter_map(|c| names.iter().find(|n| n.to_lowercase() == c.to_lowercase()).cloned()).collect();
    let mut rest: Vec<String> = names.into_iter().filter(|n| !first.contains(n)).collect();
    rest.sort_by_key(|s| s.to_lowercase());
    first.into_iter().chain(rest).collect()
}

pub fn ff_preview_builtin(name: &str) -> String {
    let out = sys::run_out(&["fastfetch", "--logo", name, "--logo-type", "builtin", "--pipe", "true", "--structure", "Break"]).unwrap_or_default();
    out.lines().map(|l| l.trim_end()).collect::<Vec<_>>().join("\n").trim_matches('\n').to_string()
}

pub fn ff_preview_file(path: &str, lines: usize) -> String {
    let Ok(b) = std::fs::read(path) else { return String::new() };
    let text = Regex::new(r"\x1b\[[0-9;]*m").unwrap().replace_all(&String::from_utf8_lossy(&b), "").into_owned();
    text.lines().take(lines).map(|l| l.trim_end()).collect::<Vec<_>>().join("\n")
}

// ---------------------------------------------------------------- Starship
pub fn starship_presets() -> Vec<String> {
    if have("starship") {
        let n: Vec<String> = sys::run_out(&["starship", "preset", "--list"]).unwrap_or_default().lines().map(|l| l.trim().to_string())
            .filter(|l| !l.is_empty() && !l.contains(' ')).collect();
        if !n.is_empty() { return n; }
    }
    STARSHIP_PRESETS.iter().map(|s| s.to_string()).collect()
}

pub fn starship_config_path() -> PathBuf {
    std::env::var_os("STARSHIP_CONFIG").filter(|v| !v.is_empty()).map(PathBuf::from).unwrap_or_else(|| paths::home().join(".config/starship.toml"))
}

pub fn starship_backup() {
    let p = starship_config_path();
    if p.exists() {
        let stamp = sys::run_out(&["date", "+%Y%m%d-%H%M%S"]).unwrap_or_default();
        let _ = std::fs::copy(&p, p.with_file_name(format!("{}.hyprsidius-{}.bak", p.file_name().unwrap().to_string_lossy(), stamp.trim())));
    }
}

pub fn starship_apply_preset(name: &str) -> (bool, String) {
    if !have("starship") { return (false, "Starship isn't installed".into()); }
    if !starship_presets().iter().any(|p| p == name) { return (false, "Unknown preset".into()); }
    let p = starship_config_path();
    starship_backup();
    let _ = std::fs::create_dir_all(p.parent().unwrap());
    let keep = if p.exists() {
        let k = p.with_file_name(format!("{}.hyprsidius-tmp", p.file_name().unwrap().to_string_lossy()));
        let _ = std::fs::rename(&p, &k);
        Some(k)
    } else { None };
    let r = std::process::Command::new("starship").args(["preset", name, "-o"]).arg(&p).output();
    let ok = r.as_ref().map(|o| o.status.success()).unwrap_or(false) && p.exists();
    if !ok {
        if let Some(k) = &keep { let _ = std::fs::rename(k, &p); }
        let err = r.map(|o| String::from_utf8_lossy(&o.stderr).trim().lines().last().unwrap_or("starship failed").to_string()).unwrap_or_else(|_| "starship failed".into());
        return (false, err);
    }
    if let Some(k) = keep { let _ = std::fs::remove_file(k); }
    (true, format!("Starship now uses {}", name))
}

pub fn starship_apply_file(path: &str) -> (bool, String) {
    match std::fs::read(path) {
        Err(e) => return (false, format!("Not a valid starship.toml: {}", e)),
        Ok(b) => match String::from_utf8(b) {
            Err(e) => return (false, format!("Not a valid starship.toml: {}", e)),
            Ok(t) => if let Err(e) = t.parse::<toml::Table>() { return (false, format!("Not a valid starship.toml: {}", e)); }
        },
    }
    let p = starship_config_path();
    starship_backup();
    let _ = std::fs::create_dir_all(p.parent().unwrap());
    match std::fs::copy(path, &p) { Ok(_) => (true, "Your starship.toml is in use".into()), Err(e) => (false, e.to_string()) }
}

pub fn starship_current() -> String {
    let p = starship_config_path();
    if !p.exists() { return "Starship's default".into(); }
    let Ok(b) = std::fs::read(&p) else { return "Custom".into() };
    let t = String::from_utf8_lossy(&b);
    let first = t.lines().next().unwrap_or("");
    let name = p.file_name().unwrap().to_string_lossy();
    if first.starts_with('#') {
        let c: String = first.trim_start_matches(['#', ' ']).trim().chars().take(40).collect();
        format!("Custom file: {} ({})", name, c)
    } else { format!("Custom file: {}", name) }
}

fn has_init(files: &[PathBuf]) -> bool {
    files.iter().any(|f| f.is_file() && std::fs::read(f).map(|b| String::from_utf8_lossy(&b).contains("starship init")).unwrap_or(false))
}

pub fn starship_in_shell() -> Vec<&'static str> {
    let home = paths::home();
    let mut omarchy_bash = vec![];
    for base in [home.join(".local/share/omarchy/default/bash"), PathBuf::from("/usr/share/omarchy/default/bash")] {
        if base.is_dir() { omarchy_bash.extend(crate::wsbehave::rglob(&base, "")); }
    }
    let mut fish = vec![home.join(".config/fish/config.fish")];
    let mut confd: Vec<PathBuf> = std::fs::read_dir(home.join(".config/fish/conf.d")).map(|rd| rd.flatten().map(|e| e.path())
        .filter(|p| p.extension().map(|e| e == "fish").unwrap_or(false)).collect()).unwrap_or_default();
    confd.sort();
    fish.extend(confd);
    let mut bash = vec![home.join(".bashrc"), home.join(".bash_profile"), home.join(".profile")];
    bash.extend(omarchy_bash);
    let mut found = vec![];
    for (n, f) in [("fish", fish), ("bash", bash), ("zsh", vec![home.join(".zshrc")])] {
        if has_init(&f) { found.push(n); }
    }
    found
}

pub fn shell_line(sh: &str) -> (&'static str, &'static str) {
    match sh {
        "fish" => ("~/.config/fish/config.fish", "if status is-interactive\n    starship init fish | source\nend"),
        "zsh" => ("~/.zshrc", "eval \"$(starship init zsh)\""),
        _ => ("~/.bashrc", "eval \"$(starship init bash)\""),
    }
}

/// Installed shells that don't start Starship, fish first: (shell, rc file).
pub fn starship_missing_shells() -> Vec<(&'static str, &'static str)> {
    let have_init = starship_in_shell();
    ["fish", "bash", "zsh"].into_iter().filter(|sh| *sh == "bash" || have(sh)).filter(|sh| !have_init.contains(sh))
        .map(|sh| (sh, shell_line(sh).0)).collect()
}

pub fn starship_add_to_shell(sh: &str) -> (bool, String) {
    let (path, line) = shell_line(sh);
    let f = paths::home().join(path.trim_start_matches("~/"));
    let r = (|| -> std::io::Result<String> {
        std::fs::create_dir_all(f.parent().unwrap())?;
        backup(&f);
        let old = std::fs::read_to_string(&f).unwrap_or_default();
        if old.contains("starship init") { return Ok("Already set up".into()); }
        let sep = if old.trim().is_empty() { "" } else { "\n\n" };
        std::fs::write(&f, format!("{}{}# Starship prompt (added by Hyprsidius)\n{}\n", old.trim_end_matches('\n'), sep, line))?;
        Ok(format!("Added to {}. Open a new terminal to see it", path))
    })();
    match r { Ok(m) => (true, m), Err(e) => (false, e.to_string()) }
}

// ---------------------------------------------------------------- previews: terminal colours as coloured pieces
const XTERM: [&str; 16] = ["#000000", "#cd0000", "#00cd00", "#cdcd00", "#3b78ff", "#cd00cd", "#00cdcd", "#e5e5e5",
                           "#7f7f7f", "#ff0000", "#00ff00", "#ffff00", "#5c5cff", "#ff00ff", "#00ffff", "#ffffff"];

fn c256(n: i64) -> String {
    if n < 16 { return XTERM[n.max(0) as usize].into(); }
    if n >= 232 { let v = 8 + (n - 232) * 10; return format!("#{:02x}{:02x}{:02x}", v, v, v); }
    let n = n - 16;
    let lv = [0, 95, 135, 175, 215, 255];
    format!("#{:02x}{:02x}{:02x}", lv[(n / 36) as usize % 6], lv[((n / 6) % 6) as usize], lv[(n % 6) as usize])
}

/// Text with terminal colour codes, as lines of pieces: {t, fg, bg, b}.
pub fn ansi_spans(text: &str) -> Vec<Vec<Value>> {
    let re = Regex::new(r"\x1b\[([0-9;]*)m").unwrap();
    let mut lines: Vec<Vec<Value>> = vec![vec![]];
    let (mut fg, mut bg, mut bold): (Option<String>, Option<String>, bool) = (None, None, false);
    let mut pos = 0;
    let push = |chunk: &str, fg: &Option<String>, bg: &Option<String>, bold: bool, lines: &mut Vec<Vec<Value>>| {
        for (i, part) in chunk.split('\n').enumerate() {
            if i > 0 { lines.push(vec![]); }
            if !part.is_empty() {
                lines.last_mut().unwrap().push(json!({"t": part, "fg": fg.clone().unwrap_or_default(), "bg": bg.clone().unwrap_or_default(), "b": bold}));
            }
        }
    };
    for m in re.captures_iter(text) {
        let whole = m.get(0).unwrap();
        push(&text[pos..whole.start()], &fg, &bg, bold, &mut lines);
        pos = whole.end();
        let codes: Vec<i64> = m[1].split(';').map(|x| x.parse().unwrap_or(0)).collect();
        let mut i = 0;
        while i < codes.len() {
            let c = codes[i];
            match c {
                0 => { fg = None; bg = None; bold = false; }
                1 => bold = true,
                22 => bold = false,
                30..=37 => fg = Some(XTERM[(c - 30) as usize].into()),
                90..=97 => fg = Some(XTERM[(c - 82) as usize].into()),
                40..=47 => bg = Some(XTERM[(c - 40) as usize].into()),
                100..=107 => bg = Some(XTERM[(c - 92) as usize].into()),
                39 => fg = None,
                49 => bg = None,
                38 | 48 if i + 1 < codes.len() => {
                    let col = if codes[i + 1] == 5 && i + 2 < codes.len() { i += 2; Some(c256(codes[i])) }
                              else if codes[i + 1] == 2 && i + 4 < codes.len() {
                                  let v = format!("#{:02x}{:02x}{:02x}", codes[i + 2].min(255), codes[i + 3].min(255), codes[i + 4].min(255)); i += 4; Some(v)
                              } else { None };
                    if c == 38 { fg = col } else { bg = col }
                }
                _ => {}
            }
            i += 1;
        }
    }
    push(&text[pos..], &fg, &bg, bold, &mut lines);
    lines
}

/// A sample prompt (good and failed command) for a preset, as coloured pieces. Empty when it can't be made.
pub fn starship_preview(name: &str) -> Vec<Vec<Value>> {
    if !have("starship") { return vec![]; }
    let d = std::env::temp_dir().join(format!("hyprsidius-prev-{}-{}", std::process::id(), name));
    let _ = std::fs::remove_dir_all(&d);
    let r = (|| -> Option<Vec<Vec<Value>>> {
        let conf = d.join("s.toml");
        let proj = d.join("home/projects/demo");
        std::fs::create_dir_all(&proj).ok()?;
        std::fs::write(proj.join("main.py"), "").ok()?;
        if !std::process::Command::new("starship").args(["preset", name, "-o"]).arg(&conf).output().ok()?.status.success() { return None; }
        let mut out = vec![];
        for status in ["0", "1"] {
            let o = std::process::Command::new("starship").args(["prompt", "--path"]).arg(&proj).arg("--logical-path").arg(&proj)
                .args(["--status", status, "--terminal-width", "80"]).env("STARSHIP_CONFIG", &conf).env("STARSHIP_CACHE", &d)
                .env("HOME", d.join("home")).env("PWD", &proj).env_remove("NO_COLOR").current_dir(&proj).output().ok()?;
            out.extend(ansi_spans(String::from_utf8_lossy(&o.stdout).trim_end_matches('\n')));
        }
        Some(out)
    })();
    let _ = std::fs::remove_dir_all(&d);
    r.unwrap_or_default()
}

// ---------------------------------------------------------------- colours that follow the wallpaper
fn colour_state_file() -> PathBuf { paths::home().join(".cache/hyprsidius/term-colours.json") }
const SS_ACCENTS: [&str; 14] = ["red", "peach", "yellow", "green", "sapphire", "lavender", "teal", "sky", "blue", "mauve", "pink", "maroon", "flamingo", "rosewater"];
const SS_SPAN: f64 = 5.0;
type Rgb = (i64, i64, i64);

fn rgb_of(c: &str) -> Option<Rgb> {
    let m = Regex::new(r"([0-9a-fA-F]{6})").unwrap().captures(c)?;
    let h = &m[1];
    Some((i64::from_str_radix(&h[0..2], 16).ok()?, i64::from_str_radix(&h[2..4], 16).ok()?, i64::from_str_radix(&h[4..6], 16).ok()?))
}

fn rnd(x: f64) -> i64 { x.round_ties_even() as i64 }

fn light_tone(path: &str) -> Option<Rgb> {
    let img = image::open(path).ok()?.resize(96, 96, image::imageops::FilterType::Triangle).to_rgb8();
    let (mut tot, mut col, mut lit) = (0.0, 0.0, 0.0);
    let mut acc = [0.0f64; 3];
    for p in img.pixels() {
        let (r, g, b) = (p[0] as f64 / 255.0, p[1] as f64 / 255.0, p[2] as f64 / 255.0);
        let (_, s, v) = rgb_to_hsv(r, g, b);
        tot += 1.0;
        if s >= 0.25 && v >= 0.2 { col += 1.0; }
        if v > 0.6 { lit += 1.0; acc[0] += r; acc[1] += g; acc[2] += b; }
    }
    if tot == 0.0 || col / tot >= 0.04 || lit / tot < 0.02 { return None; }
    Some((rnd(acc[0] / lit * 255.0), rnd(acc[1] / lit * 255.0), rnd(acc[2] / lit * 255.0)))
}

/// (accent, second accent) from this setup's wallpaper, and the wallpaper's path.
pub fn wallpaper_accents() -> Option<(Rgb, Rgb, String)> {
    let cfg = config::load_config();
    let wp = if crate::osdetect::is_hyprland(&crate::osdetect::current(&cfg)) { crate::palette::current_wallpaper(&cfg) } else { crate::kde::plasma_wallpaper() }?;
    if let Some(low) = light_tone(&wp) {
        let f = |x: i64| rnd(x as f64 * 0.78);
        return Some((low, (f(low.0), f(low.1), f(low.2)), wp));
    }
    let pal = crate::palette::from_image(&wp)?;
    let a = rgb_of(&pal[0])?;
    let mut b = rgb_of(&pal[1])?;
    let n = |c: Rgb| (c.0 as f64 / 255.0, c.1 as f64 / 255.0, c.2 as f64 / 255.0);
    let (ha, sa, va) = { let c = n(a); rgb_to_hsv(c.0, c.1, c.2) };
    let hb = { let c = n(b); rgb_to_hsv(c.0, c.1, c.2).0 };
    let d = (ha - hb).abs();
    if sa > 0.15 && d.min(1.0 - d) > 0.12 {
        let c = hsv_to_rgb((ha + 0.07).rem_euclid(1.0), sa, va);
        b = (rnd(c.0 * 255.0), rnd(c.1 * 255.0), rnd(c.2 * 255.0));
    }
    Some((a, b, wp))
}

fn mix(a: Rgb, b: Rgb, t: f64) -> Rgb {
    let (ha, sa, va) = rgb_to_hsv(a.0 as f64 / 255.0, a.1 as f64 / 255.0, a.2 as f64 / 255.0);
    let (hb, sb, vb) = rgb_to_hsv(b.0 as f64 / 255.0, b.1 as f64 / 255.0, b.2 as f64 / 255.0);
    let dh = (hb - ha + 0.5).rem_euclid(1.0) - 0.5;
    let r = hsv_to_rgb((ha + dh * t).rem_euclid(1.0), sa + (sb - sa) * t, va + (vb - va) * t);
    (rnd(r.0 * 255.0), rnd(r.1 * 255.0), rnd(r.2 * 255.0))
}

pub fn hex(c: Rgb) -> String { format!("#{:02x}{:02x}{:02x}", c.0, c.1, c.2) }

fn colours_state() -> Map<String, Value> {
    std::fs::read_to_string(colour_state_file()).ok().and_then(|t| serde_json::from_str::<Value>(&t).ok()).and_then(|v| v.as_object().cloned()).unwrap_or_default()
}

fn ff_recolour(node: &mut Value, code: &str) {
    match node {
        Value::Object(m) => for (k, v) in m.iter_mut() {
            if (k == "keyColor" || k == "outputColor") && v.is_string() { *v = json!(code); } else { ff_recolour(v, code); }
        },
        Value::Array(a) => for v in a { ff_recolour(v, code) },
        _ => {}
    }
}

pub fn fastfetch_apply_colours(a: Rgb, b: Rgb) -> bool {
    if !ff_config_path().exists() || ff_unreadable() { return false; }
    let mut cfg = ff_config();
    let code = format!("38;2;{};{};{}", a.0, a.1, a.2);
    let code2 = format!("38;2;{};{};{}", b.0, b.1, b.2);
    backup(&ff_config_path());
    if let Some(m) = cfg.get_mut("modules") { ff_recolour(m, &code); }
    let disp = cfg.entry("display").or_insert(json!({}));
    if !disp.is_object() { *disp = json!({}); }
    let col = disp.as_object_mut().unwrap().entry("color").or_insert(json!({}));
    if !col.is_object() { *col = json!({}); }
    let cm = col.as_object_mut().unwrap();
    cm.insert("keys".into(), json!(code));
    cm.insert("title".into(), json!(code2));
    cm.insert("separator".into(), json!(code2));
    if let Some(Value::Object(logo)) = cfg.get_mut("logo") {
        let src = logo.get("source").map(crate::py::s).unwrap_or_default().to_lowercase();
        if logo.get("type").map(crate::py::s).as_deref() != Some("kitty") && !IMAGE_EXT.iter().any(|e| src.ends_with(&format!(".{}", e))) {
            logo.insert("color".into(), json!({"1": code, "2": code2}));
        }
    }
    std::fs::write(ff_config_path(), pretty4(&Value::Object(cfg)) + "\n").is_ok()
}

/// Remove a [palettes.name] table (up to the next table or the end).
fn drop_table(text: &str, name: &str) -> String {
    let head = format!("[palettes.{}]", name);
    let mut out = vec![];
    let mut skip = false;
    for l in text.split_inclusive('\n') {
        let t = l.trim();
        if l.starts_with('[') { skip = t == head; }
        if !skip { out.push(l); }
    }
    out.concat()
}

fn table_body(text: &str, name: &str) -> String {
    let head = format!("[palettes.{}]", name);
    let mut out = String::new();
    let mut on = false;
    for l in text.lines() {
        if l.starts_with('[') { on = l.trim() == head; continue; }
        if on { out.push_str(l); out.push('\n'); }
    }
    out
}

pub fn starship_apply_colours(a: Rgb, b: Rgb) -> bool {
    let p = starship_config_path();
    let Ok(bytes) = std::fs::read(&p) else { return false };
    let mut text = String::from_utf8_lossy(&bytes).into_owned();
    let mut st = colours_state();
    let pre = Regex::new(r#"(?m)^palette\s*=\s*['"]([^'"]+)['"]"#).unwrap();
    let Some(m) = pre.captures(&text) else { return false };
    let cur = m[1].to_string();
    let orig = if cur == "hyprsidius" { st.get("starship_palette").map(crate::py::s).unwrap_or_default() } else { cur };
    let kv = Regex::new(r#"^\s*(\w+)\s*=\s*['"](#[0-9a-fA-F]{6})['"]"#).unwrap();
    let mut base: Vec<(String, String)> = vec![];
    for ln in table_body(&text, &orig).lines() {
        if let Some(c) = kv.captures(ln) { base.push((c[1].to_string(), c[2].to_string())); }
    }
    if base.is_empty() { return false; }
    for (i, k) in SS_ACCENTS.iter().enumerate() {
        if let Some(e) = base.iter_mut().find(|(kk, _)| kk == k) {
            e.1 = hex(mix(a, b, (i as f64 % (SS_SPAN + 1.0)) / SS_SPAN));
        }
    }
    text = drop_table(&text, "hyprsidius").trim_end().to_string() + "\n";
    text = Regex::new(r"(?m)^palette\s*=.*$").unwrap().replacen(&text, 1, "palette = 'hyprsidius'").into_owned();
    let block = format!("\n[palettes.hyprsidius]\n{}", base.iter().map(|(k, v)| format!("{} = \"{}\"\n", k, v)).collect::<String>());
    backup(&p);
    if std::fs::write(&p, text + &block).is_err() { return false; }
    st.insert("starship_palette".into(), json!(orig));
    let f = colour_state_file();
    let _ = std::fs::create_dir_all(f.parent().unwrap());
    let _ = std::fs::write(f, Value::Object(st).to_string());
    true
}

pub fn sync_colours() -> (bool, String) {
    let Some((a, b, wp)) = wallpaper_accents() else { return (false, "Couldn't read the wallpaper's colours".into()) };
    let mut done = vec![];
    if fastfetch_apply_colours(a, b) { done.push("fastfetch"); }
    if starship_apply_colours(a, b) { done.push("Starship"); }
    if done.is_empty() { return (false, "Nothing to recolour: no fastfetch config, and the prompt style has no palette".into()); }
    (true, format!("Recoloured {} from {} to {} ({})", done.join(" and "), hex(a), hex(b), wp.rsplit('/').next().unwrap_or("")))
}

pub fn restore_colours() {
    let p = starship_config_path();
    let st = colours_state();
    let Some(orig) = st.get("starship_palette").map(crate::py::s).filter(|s| !s.is_empty()) else { return };
    let Ok(t) = std::fs::read_to_string(&p) else { return };
    let t = Regex::new(r"(?m)^palette\s*=.*$").unwrap().replacen(&t, 1, format!("palette = '{}'", orig).as_str()).into_owned();
    let t = drop_table(&t, "hyprsidius").trim_end().to_string() + "\n";
    let _ = std::fs::write(&p, t);
}

pub fn set_follow_colours(on: bool) -> (bool, String) {
    let mut cfg = config::load_config();
    cfg.insert("term_colours".into(), json!(on));
    let _ = config::save_config(&cfg);
    if !crate::osdetect::is_hyprland(&crate::osdetect::current(&cfg)) { crate::kde::set_watcher(&cfg); }
    if on { return sync_colours(); }
    restore_colours();
    (true, "Starship is back on its own colours".into())
}
