//! Icon lookup in the installed icon themes (freedesktop layout), cached: "name|name2|/path" gives the first found.

use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::Mutex;

const THEMES: [&str; 8] = ["Adwaita", "Papirus-Dark", "Papirus", "breeze-dark", "breeze", "Yaru", "hicolor", "ubuntu-mono-dark"];

fn bases() -> Vec<PathBuf> {
    let mut v = vec![crate::paths::home().join(".local/share/icons"), crate::paths::home().join(".icons")];
    for d in std::env::var("XDG_DATA_DIRS").unwrap_or("/usr/local/share:/usr/share".into()).split(':') { v.push(PathBuf::from(d).join("icons")); }
    v.push("/usr/share/icons".into());
    v.push(crate::paths::home().join(".local/share/flatpak/exports/share/icons"));
    v.push("/var/lib/flatpak/exports/share/icons".into());
    v
}

/// name -> best file, per theme, built once
struct Index { themes: Vec<HashMap<String, (u32, PathBuf)>>, pixmaps: HashMap<String, PathBuf> }

fn score(p: &std::path::Path) -> u32 {
    let s = p.to_string_lossy();
    let svg = s.ends_with(".svg");
    let size = s.split('/').find_map(|c| c.split('x').next().and_then(|n| n.parse::<u32>().ok())).unwrap_or(0);
    if s.contains("/scalable/") || s.contains("/symbolic/") { 1000 } else if svg { 900 } else { size.min(256) * 2 + if size >= 32 { 100 } else { 0 } }
}

fn walk(dir: &std::path::Path, out: &mut HashMap<String, (u32, PathBuf)>, depth: u32) {
    let Ok(rd) = std::fs::read_dir(dir) else { return };
    for e in rd.flatten() {
        let p = e.path();
        let ft = e.file_type().ok();
        if ft.map(|f| f.is_dir() || f.is_symlink() && p.is_dir()).unwrap_or(false) { if depth < 4 { walk(&p, out, depth + 1); } continue; }
        let name = e.file_name().to_string_lossy().into_owned();
        let Some(stem) = name.strip_suffix(".svg").or_else(|| name.strip_suffix(".png")) else { continue };
        let sc = score(&p);
        let ent = out.entry(stem.to_string()).or_insert((0, PathBuf::new()));
        if sc > ent.0 { *ent = (sc, p); }
    }
}

fn index() -> &'static Mutex<Option<Index>> { static I: Mutex<Option<Index>> = Mutex::new(None); &I }

fn build() -> Index {
    let mut themes = vec![];
    for t in THEMES {
        let mut m = HashMap::new();
        for b in bases() { let d = b.join(t); if d.is_dir() { walk(&d, &mut m, 0); } }
        if !m.is_empty() { themes.push(m); }
    }
    let mut pixmaps = HashMap::new();
    if let Ok(rd) = std::fs::read_dir("/usr/share/pixmaps") {
        for e in rd.flatten() {
            let n = e.file_name().to_string_lossy().into_owned();
            if let Some(stem) = n.strip_suffix(".svg").or_else(|| n.strip_suffix(".png")) { pixmaps.insert(stem.to_string(), e.path()); }
        }
    }
    Index { themes, pixmaps }
}

/// (file, symbolic) for "name|name2|/abs/path"; app icons fall back to application-x-executable.
pub fn find(names: &str) -> Option<(PathBuf, bool)> {
    let mut g = index().lock().unwrap();
    let ix = g.get_or_insert_with(build);
    let names: Vec<&str> = names.split('|').filter(|n| !n.is_empty()).collect();
    for n in &names {
        if n.starts_with('/') { if std::path::Path::new(n).exists() { return Some((n.into(), false)); } continue; }
        let tries: Vec<String> = if n.ends_with("-symbolic") { vec![n.to_string()] } else { vec![n.to_string(), format!("{}-symbolic", n)] };
        for t in &tries {
            for th in &ix.themes { if let Some((_, p)) = th.get(t) { return Some((p.clone(), t.ends_with("-symbolic"))); } }
            if let Some(p) = ix.pixmaps.get(t) { return Some((p.clone(), false)); }
        }
    }
    if names.last().map(|n| !n.ends_with("-symbolic") && !n.starts_with('/')).unwrap_or(false) {
        for th in &ix.themes { if let Some((_, p)) = th.get("application-x-executable") { return Some((p.clone(), false)); } }
    }
    None
}

thread_local! { static IMAGES: std::cell::RefCell<HashMap<String, Option<(slint::Image, bool)>>> = Default::default(); }

/// The icon as a Slint image (cached per name), and whether it's symbolic (drawn in a tint).
pub fn image(names: &str) -> Option<(slint::Image, bool)> {
    if names.is_empty() { return None; }
    IMAGES.with(|c| {
        if let Some(v) = c.borrow().get(names) { return v.clone(); }
        let app_icons = crate::paths::app_dir().join("icons");
        let v = find(names).or_else(|| {
            // Hyprsidius's own icons (the app icon, tray styles)
            names.split('|').find_map(|n| ["svg", "png"].iter().map(|e| app_icons.join(format!("{}.{}", n, e))).find(|p| p.exists())).map(|p| (p, false))
        }).and_then(|(p, sym)| slint::Image::load_from_path(&p).ok().map(|i| (i, sym || p.to_string_lossy().contains("-symbolic"))));
        c.borrow_mut().insert(names.to_string(), v.clone());
        v
    })
}

pub fn file(path: &str) -> slint::Image { slint::Image::load_from_path(std::path::Path::new(path)).unwrap_or_default() }
