//! Colours from the wallpaper, for window borders and the terminal.

use crate::config::{gs, Cfg};
use crate::paths;
use serde_json::Value;

use std::path::{Path, PathBuf};
use std::sync::Mutex;

pub fn noctalia_dir() -> PathBuf { paths::xdg_config().join("noctalia") }
pub fn noctalia_state() -> PathBuf {
    let base = std::env::var_os("XDG_STATE_HOME").filter(|v| !v.is_empty()).map(PathBuf::from)
        .unwrap_or_else(|| paths::home().join(".local/state"));
    base.join("noctalia/settings.toml")
}

/// A TOML file as JSON, or an empty table.
pub fn read_toml(p: &Path) -> serde_json::Map<String, Value> {
    let Ok(text) = std::fs::read_to_string(p) else { return Default::default() };
    match text.parse::<toml::Table>() {
        Ok(t) => match serde_json::to_value(toml_to_json(toml::Value::Table(t))) { Ok(Value::Object(m)) => m, _ => Default::default() },
        Err(_) => Default::default(),
    }
}

pub fn toml_to_json(v: toml::Value) -> Value {
    match v {
        toml::Value::String(s) => Value::String(s),
        toml::Value::Integer(i) => Value::from(i),
        toml::Value::Float(f) => serde_json::Number::from_f64(f).map(Value::Number).unwrap_or(Value::Null),
        toml::Value::Boolean(b) => Value::Bool(b),
        toml::Value::Datetime(d) => Value::String(d.to_string()),
        toml::Value::Array(a) => Value::Array(a.into_iter().map(toml_to_json).collect()),
        toml::Value::Table(t) => Value::Object(t.into_iter().map(|(k, v)| (k, toml_to_json(v))).collect()),
    }
}

fn expanduser(p: &str) -> String {
    if p == "~" {
        return paths::home().to_string_lossy().into_owned();
    }
    match p.strip_prefix("~/") {
        Some(rest) => paths::home().join(rest).to_string_lossy().into_owned(),
        None => p.to_string(),
    }
}

const IMG: [&str; 7] = [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".avif"];

/// The image to take colours from: your chosen one, else Omarchy's or Noctalia's current wallpaper.
pub fn current_wallpaper(cfg: &Cfg) -> Option<String> {
    let app = cfg.get("appearance").cloned().unwrap_or(Value::Null);
    let pick = expanduser(&gs(&app, "palette_image"));
    if !pick.is_empty() && Path::new(&pick).is_file() {
        return Some(pick);
    }
    let prim = cfg.get("primary_monitor").map(crate::py::s).filter(|s| s != "None").unwrap_or_default();
    for link in [paths::home().join(".local/state/omarchy/current/background"), paths::xdg_config().join("omarchy/current/background")] {
        if let Ok(real) = std::fs::canonicalize(&link) {
            let r = real.to_string_lossy().into_owned();
            if real.is_file() && IMG.iter().any(|e| r.to_lowercase().ends_with(e)) {
                return Some(r);
            }
        }
    }
    let mut files: Vec<PathBuf> = std::fs::read_dir(noctalia_dir()).map(|rd| rd.flatten().map(|e| e.path())
        .filter(|p| p.extension().map(|e| e == "toml").unwrap_or(false)).collect()).unwrap_or_default();
    files.sort_by_key(|f| { let n = f.file_name().unwrap().to_string_lossy().into_owned(); (n != "config.toml", n) });
    files.push(noctalia_state());
    let mut path = String::new();
    for f in files {
        let t = read_toml(&f);
        let Some(Value::Object(wp)) = t.get("wallpaper") else { continue };
        for key in ["default", prim.as_str(), "monitors"] {
            let mut v = wp.get(key).cloned();
            if key == "monitors" {
                if let Some(Value::Object(m)) = &v { v = m.get(&prim).cloned(); }
            }
            if let Some(Value::Object(o)) = v {
                if let Some(p) = o.get("path").filter(|p| crate::py::truthy(p)) {
                    path = expanduser(&crate::py::s(p));
                }
            }
        }
        if let Some(Value::String(p)) = wp.get("path") {
            path = expanduser(p);
        }
    }
    if !path.is_empty() && Path::new(&path).is_file() { Some(path) } else { None }
}

pub fn wallpaper_signature(cfg: &Cfg) -> Option<(String, std::time::SystemTime)> {
    let p = current_wallpaper(cfg)?;
    let m = std::fs::metadata(&p).and_then(|m| m.modified()).ok()?;
    Some((p, m))
}

// ---- colorsys
pub fn rgb_to_hsv(r: f64, g: f64, b: f64) -> (f64, f64, f64) {
    let maxc = r.max(g).max(b);
    let minc = r.min(g).min(b);
    let v = maxc;
    if minc == maxc {
        return (0.0, 0.0, v);
    }
    let s = (maxc - minc) / maxc;
    let rc = (maxc - r) / (maxc - minc);
    let gc = (maxc - g) / (maxc - minc);
    let bc = (maxc - b) / (maxc - minc);
    let h = if r == maxc { bc - gc } else if g == maxc { 2.0 + rc - bc } else { 4.0 + gc - rc };
    ((h / 6.0).rem_euclid(1.0), s, v)
}

pub fn hsv_to_rgb(h: f64, s: f64, v: f64) -> (f64, f64, f64) {
    if s == 0.0 {
        return (v, v, v);
    }
    let i = (h * 6.0).trunc();
    let f = h * 6.0 - i;
    let (p, q, t) = (v * (1.0 - s), v * (1.0 - s * f), v * (1.0 - s * (1.0 - f)));
    match (i as i64).rem_euclid(6) {
        0 => (v, t, p), 1 => (q, v, p), 2 => (p, v, t), 3 => (p, q, v), 4 => (t, p, v), _ => (v, p, q),
    }
}

fn hexs(c: (f64, f64, f64), a: u8) -> String {
    let x = |v: f64| (v * 255.0).round_ties_even() as i64;
    format!("rgba({:02x}{:02x}{:02x}{:02x})", x(c.0), x(c.1), x(c.2), a)
}

static CACHE: Mutex<Option<(String, std::time::SystemTime, [String; 3])>> = Mutex::new(None);

/// (accent, second accent, inactive) as 'rgba(rrggbbaa)' strings, or None if the image can't be read.
pub fn from_image(path: &str) -> Option<[String; 3]> {
    let mtime = std::fs::metadata(path).and_then(|m| m.modified()).ok()?;
    if let Some((p, t, r)) = CACHE.lock().unwrap().as_ref() {
        if p == path && *t == mtime {
            return Some(r.clone());
        }
    }
    let img = image::open(path).ok()?;
    let small = img.resize(96, 96, image::imageops::FilterType::Triangle).to_rgb8();
    let mut bins = [[0.0f64; 4]; 12];
    let mut tot = [0.0f64; 4];
    let mut lit = [0.0f64; 4];
    for p in small.pixels() {
        let (r, g, b) = (p[0] as f64 / 255.0, p[1] as f64 / 255.0, p[2] as f64 / 255.0);
        tot[0] += r; tot[1] += g; tot[2] += b; tot[3] += 1.0;
        let (h, s, v) = rgb_to_hsv(r, g, b);
        if v > 0.6 { lit[0] += r; lit[1] += g; lit[2] += b; lit[3] += 1.0; }
        if s < 0.25 || v < 0.2 { continue; }
        let bn = &mut bins[((h * 12.0) as usize) % 12];
        bn[0] += 1.0; bn[1] += r; bn[2] += g; bn[3] += b;
    }
    let visible = |c: (f64, f64, f64)| { let (h, s, v) = rgb_to_hsv(c.0, c.1, c.2); hsv_to_rgb(h, s, v.max(0.72)) };
    let shade = |c: (f64, f64, f64), dh: f64, dv: f64| { let (h, s, v) = rgb_to_hsv(c.0, c.1, c.2); hsv_to_rgb((h + dh).rem_euclid(1.0), s, v * dv) };
    let n_px = tot[3].max(1.0);
    let avg = (tot[0] / n_px, tot[1] / n_px, tot[2] / n_px);
    let coloured: f64 = bins.iter().map(|b| b[0]).sum();
    let mut ranked: Vec<usize> = (0..12).collect();
    ranked.sort_by(|a, b| bins[*b][0].partial_cmp(&bins[*a][0]).unwrap()); // stable, like Python's sorted
    let (a, b);
    if coloured / n_px >= 0.04 {
        let mean = |k: usize| { let c = bins[k]; (c[1] / c[0], c[2] / c[0], c[3] / c[0]) };
        let first = ranked[0];
        let second = ranked[1..].iter().copied().find(|k| bins[*k][0] >= bins[first][0] * 0.25
            && (*k as i64 - first as i64).abs().min(12 - (*k as i64 - first as i64).abs()) >= 1);
        a = visible(mean(first));
        b = match second { Some(s) => visible(mean(s)), None => shade(a, 0.04, 0.8) };
    } else if lit[3] / n_px >= 0.02 {
        a = (lit[0] / lit[3], lit[1] / lit[3], lit[2] / lit[3]);
        b = shade(a, 0.0, 0.78);
    } else {
        a = hsv_to_rgb(0.0, 0.0, 0.85);
        b = hsv_to_rgb(0.0, 0.0, 0.6);
    }
    let (ih, is, iv) = rgb_to_hsv(avg.0, avg.1, avg.2);
    let ina = hsv_to_rgb(ih, is * 0.5, iv.max(0.25).min(0.4));
    let res = [hexs(a, 0xee), hexs(b, 0xee), hexs(ina, 0xaa)];
    *CACHE.lock().unwrap() = Some((path.to_string(), mtime, res.clone()));
    Some(res)
}

