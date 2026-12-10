//! Default apps: which app opens links, folders, images and so on (freedesktop mimeapps.list).

use crate::misc::{data_dirs, desktop_entries};
use crate::paths;
use crate::py;
use serde_json::{Map, Value};
use std::path::PathBuf;

pub struct Category { pub key: &'static str, pub label: &'static str, pub icon: &'static str, pub mimes: Option<&'static [&'static str]> }
pub const CATEGORIES: [Category; 10] = [
    Category { key: "browser", label: "Web browser", icon: "web-browser", mimes: Some(&["x-scheme-handler/http", "x-scheme-handler/https", "text/html"]) },
    Category { key: "files", label: "File manager", icon: "system-file-manager", mimes: Some(&["inode/directory"]) },
    Category { key: "terminal", label: "Terminal", icon: "utilities-terminal", mimes: None },
    Category { key: "text", label: "Text editor", icon: "accessories-text-editor", mimes: Some(&["text/plain"]) },
    Category { key: "images", label: "Images", icon: "image-x-generic", mimes: Some(&["image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp", "image/svg+xml"]) },
    Category { key: "video", label: "Videos", icon: "video-x-generic", mimes: Some(&["video/mp4", "video/x-matroska", "video/webm", "video/quicktime"]) },
    Category { key: "music", label: "Music", icon: "audio-x-generic", mimes: Some(&["audio/mpeg", "audio/flac", "audio/ogg", "audio/x-wav", "audio/mp4"]) },
    Category { key: "pdf", label: "PDFs", icon: "x-office-document", mimes: Some(&["application/pdf"]) },
    Category { key: "email", label: "Email", icon: "mail-send", mimes: Some(&["x-scheme-handler/mailto"]) },
    Category { key: "archives", label: "Archives", icon: "package-x-generic", mimes: Some(&["application/zip", "application/x-tar", "application/x-7z-compressed", "application/vnd.rar", "application/x-compressed-tar"]) },
];

#[derive(Clone)]
pub struct App { pub id: String, pub name: String }

pub fn label(a: &App) -> String {
    let stem = a.id.trim_end_matches(".desktop").rsplit('.').next().unwrap_or("").to_string();
    if a.name.to_lowercase().replace(' ', "").contains(&stem.to_lowercase()) { a.name.clone() } else { format!("{} ({})", a.name, stem) }
}

fn list_files() -> Vec<PathBuf> {
    let xc = paths::xdg_config();
    let desks: Vec<String> = std::env::var("XDG_CURRENT_DESKTOP").unwrap_or_default().split(':').filter(|d| !d.trim().is_empty()).map(|d| d.trim().to_lowercase()).collect();
    let mut v: Vec<PathBuf> = desks.iter().map(|d| xc.join(format!("{}-mimeapps.list", d))).collect();
    v.push(xc.join("mimeapps.list"));
    v.push(PathBuf::from("/etc/xdg/mimeapps.list"));
    for d in data_dirs() {
        for dk in &desks { v.push(d.join(format!("applications/{}-mimeapps.list", dk))); }
        v.push(d.join("applications/mimeapps.list"));
    }
    v
}

fn read_section(path: &PathBuf, section: &str) -> Vec<(String, String)> {
    let Ok(t) = std::fs::read_to_string(path) else { return vec![] };
    let mut on = false;
    let mut out = vec![];
    for l in t.lines() {
        let s = l.trim();
        if s.starts_with('[') { on = s == format!("[{}]", section); continue; }
        if on { if let Some((k, v)) = s.split_once('=') { out.push((k.trim().to_string(), v.trim().to_string())); } }
    }
    out
}

fn installed(id: &str, entries: &[(String, Map<String, Value>)]) -> bool { entries.iter().any(|(i, _)| i == id) }

/// The app that opens this kind of file now, if any.
pub fn default_for(mime: &str) -> Option<String> {
    let entries = desktop_entries();
    for f in list_files() {
        for (k, v) in read_section(&f, "Default Applications") {
            if k == mime {
                if let Some(id) = v.split(';').map(str::trim).find(|i| !i.is_empty() && installed(i, &entries)) { return Some(id.to_string()); }
            }
        }
    }
    None
}

/// Apps that can open these kinds of files (or terminals when mimes is None).
pub fn candidates(mimes: Option<&[&str]>) -> Vec<App> {
    let entries = desktop_entries();
    let mut out: Vec<App> = vec![];
    let name = |m: &Map<String, Value>, id: &str| m.get("Name").map(py::s).unwrap_or_else(|| id.to_string());
    match mimes {
        None => for (id, m) in &entries {
            if m.get("Categories").map(py::s).unwrap_or_default().split(';').any(|c| c == "TerminalEmulator") && !out.iter().any(|a| &a.id == id) {
                out.push(App { id: id.clone(), name: name(m, id) });
            }
        },
        Some(ms) => for mt in ms {
            let mut ids: Vec<String> = vec![];
            for f in list_files() {
                for (k, v) in read_section(&f, "Added Associations") {
                    if &k == mt { ids.extend(v.split(';').map(str::trim).filter(|s| !s.is_empty()).map(String::from)); }
                }
            }
            for (id, m) in &entries {
                if m.get("MimeType").map(py::s).unwrap_or_default().split(';').any(|x| x == *mt) { ids.push(id.clone()); }
            }
            for id in ids {
                if out.iter().any(|a| a.id == id) { continue; }
                if let Some((_, m)) = entries.iter().find(|(i, _)| *i == id) {
                    if m.get("Hidden").map(|v| py::s(v).eq_ignore_ascii_case("true")).unwrap_or(false) { continue; }
                    out.push(App { id: id.clone(), name: name(m, &id) });
                }
            }
        },
    }
    out
}

pub fn current_terminal() -> Option<String> {
    std::fs::read_to_string(crate::misc::terminal_list()).ok()?.lines().map(str::trim).find(|l| !l.is_empty() && !l.starts_with('#')).map(|l| l.trim_start_matches('+').to_string())
}

/// (app id, "", "different" or "unset") for a category.
pub fn current(mimes: Option<&[&str]>) -> (Option<String>, &'static str) {
    let Some(ms) = mimes else { return (current_terminal(), "") };
    let ids: Vec<Option<String>> = ms.iter().map(|m| default_for(m)).collect();
    let first = ids.iter().flatten().next().cloned();
    let distinct: std::collections::HashSet<&String> = ids.iter().flatten().collect();
    if distinct.len() > 1 { return (first, "different"); }
    if first.is_some() && ids.iter().any(|i| i.is_none()) { return (first, "unset"); }
    (first, "")
}

pub fn set_default(id: &str, mimes: Option<&[&str]>) {
    let Some(ms) = mimes else {
        let f = crate::misc::terminal_list();
        let others: Vec<String> = std::fs::read_to_string(&f).unwrap_or_default().lines().filter(|l| !l.trim().is_empty() && l.trim().trim_start_matches('+') != id).map(String::from).collect();
        let _ = std::fs::write(&f, std::iter::once(id.to_string()).chain(others).collect::<Vec<_>>().join("\n") + "\n");
        return;
    };
    let set: Vec<(String, String)> = ms.iter().map(|m| (m.to_string(), format!("{};", id))).collect();
    let _ = crate::misc::write_defaults(&set);
    // desktop-specific lists win over mimeapps.list: update any that exist
    let xc = paths::xdg_config();
    for d in std::env::var("XDG_CURRENT_DESKTOP").unwrap_or_default().split(':').filter(|d| !d.trim().is_empty()) {
        let f = xc.join(format!("{}-mimeapps.list", d.trim().to_lowercase()));
        if f.exists() { let _ = crate::misc::write_defaults_in(&f, &set); }
    }
}
