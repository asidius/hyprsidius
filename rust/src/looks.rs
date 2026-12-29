//! Hyprland themes Hyprsidius can install (Noir Glass), and monitor layout maths (port of layoutcalc.py).

use crate::paths;
use crate::py::shquote;
use serde_json::{json, Value};
use std::path::PathBuf;

pub struct Theme { pub id: &'static str, pub name: &'static str, pub dir: PathBuf, pub summary: &'static str, pub preview: &'static str,
                   pub marker: &'static str, pub module: PathBuf, pub border: Value }

pub fn themes() -> Vec<Theme> {
    vec![Theme {
        id: "noirglass", name: "Noir Glass", dir: paths::app_dir().join("themes/noirglass-hyprland"),
        summary: "Black frosted glass: translucent kitty, Luciole, GTK and Kvantum apps, Noctalia bar, dock, lock and login screens, thin white borders and 12 px corners.",
        preview: "base/wallpaper/noirglass-ridge.png", marker: "-- >>> Noir Glass (install.sh) >>>",
        module: paths::hypr_dir().join("noirglass/init.lua"),
        border: json!({"border_size": 1, "active": ["rgba(ffffff40)", "rgba(ffffff40)"], "gradient": false,
                       "angle": 45, "inactive": "rgba(ffffff14)", "rounding": 12, "gaps_in": 4, "gaps_out": 8}),
    }, Theme {
        id: "blackice", name: "Black ICE", dir: paths::app_dir().join("themes/blackice-hyprland"),
        summary: "Noir Glass in teal and near-black: the same glass desktop and Noctalia bar, dock, lock and login screens, with a teal accent on what is focused.",
        preview: "base/wallpaper/blackice-ridge.png", marker: "-- >>> Black ICE (install.sh) >>>",
        module: paths::hypr_dir().join("blackice/init.lua"),
        border: json!({"border_size": 1, "active": ["rgba(6ec8ccb3)", "rgba(6ec8ccb3)"], "gradient": false,
                       "angle": 45, "inactive": "rgba(cde1e41f)", "rounding": 12, "gaps_in": 4, "gaps_out": 8}),
    }]
}

/// Why this theme can't be installed here, or "".
pub fn theme_blocked(t: &Theme) -> &'static str {
    if crate::osdetect::is_ryoku() {
        return "Ryoku detected. This theme replaces the bar, terminal and GTK theme that Ryoku manages.";
    }
    if (t.id == "noirglass" || t.id == "blackice") && crate::osdetect::is_omarchy() {
        return "Omarchy detected. This theme replaces the bar, terminal and GTK theme, which clashes with Omarchy's own themes.";
    }
    ""
}

pub fn theme_installed(t: &Theme) -> bool {
    t.module.exists() && std::fs::read_to_string(paths::lua_conf()).map(|s| s.contains(t.marker)).unwrap_or(false)
}

pub fn installed_theme() -> Option<Theme> { themes().into_iter().find(theme_installed) }

/// Install, update monitors for, or remove a theme, then put Hyprsidius back in charge of overrides.
pub fn theme_job(t: &Theme, action: &str, opts: &[&str]) -> Option<String> {
    if (action == "install" || action == "config") && !theme_blocked(t).is_empty() { return None; }
    let script = if action == "uninstall" { "uninstall.sh" } else { "install.sh" };
    let mut args: Vec<String> = opts.iter().map(|s| s.to_string()).collect();
    if action == "config" { args.push("--config".into()); }
    // one look at a time: take the other one out first, so their Noctalia files don't stack
    let first: String = themes().iter().filter(|o| action == "install" && o.id != t.id && theme_installed(o))
        .map(|o| format!("(cd {} && bash uninstall.sh); ", shquote(&o.dir.to_string_lossy()))).collect();
    let body = format!("{}cd {} && bash {} {}; {}; echo; read -r -p 'Done. Press Enter to close. ' _",
                       first, shquote(&t.dir.to_string_lossy()), script, args.iter().map(|a| shquote(a)).collect::<Vec<_>>().join(" "),
                       paths::command(&["--post-theme"]));
    crate::sys::run_in_terminal(&body)
}

// ---------------------------------------------------------------- monitor layout
#[derive(Clone, Debug)]
pub struct Mon { pub name: String, pub x: f64, pub y: f64, pub w: f64, pub h: f64 }
impl Mon { fn rect(&self) -> (f64, f64, f64, f64) { (self.x, self.y, self.x + self.w, self.y + self.h) } }

fn overlaps(a: &Mon, b: &Mon) -> bool {
    let (ax1, ay1, ax2, ay2) = a.rect();
    let (bx1, by1, bx2, by2) = b.rect();
    ax1 < bx2 - 1.0 && bx1 < ax2 - 1.0 && ay1 < by2 - 1.0 && by1 < ay2 - 1.0
}
/// Shares an edge (so the cursor can cross between them).
fn touches(a: &Mon, b: &Mon) -> bool {
    let (ax1, ay1, ax2, ay2) = a.rect();
    let (bx1, by1, bx2, by2) = b.rect();
    let vert = ((ax2 - bx1).abs() < 2.0 || (bx2 - ax1).abs() < 2.0) && ay1 < by2 && by1 < ay2;
    let horiz = ((ay2 - by1).abs() < 2.0 || (by2 - ay1).abs() < 2.0) && ax1 < bx2 && bx1 < ax2;
    vert || horiz
}

pub fn snap(mons: &mut [Mon], i: usize) {
    let m = mons[i].clone();
    let others: Vec<Mon> = mons.iter().enumerate().filter(|(j, _)| *j != i).map(|x| x.1.clone()).collect();
    if others.is_empty() { mons[i].x = 0.0; mons[i].y = 0.0; return; }
    let mut best: Option<(f64, f64, f64)> = None;
    for o in &others {
        let ys = [o.y, o.y + (o.h - m.h) / 2.0, o.y + o.h - m.h];
        let xs = [o.x, o.x + (o.w - m.w) / 2.0, o.x + o.w - m.w];
        let mut cands: Vec<(f64, f64)> = ys.iter().map(|y| (o.x + o.w, *y)).collect();
        cands.extend(ys.iter().map(|y| (o.x - m.w, *y)));
        cands.extend(xs.iter().map(|x| (*x, o.y + o.h)));
        cands.extend(xs.iter().map(|x| (*x, o.y - m.h)));
        for (cx, cy) in cands {
            let test = Mon { name: m.name.clone(), x: cx, y: cy, w: m.w, h: m.h };
            if others.iter().any(|k| overlaps(&test, k)) { continue; }
            let d = (cx - m.x).hypot(cy - m.y);
            if best.map(|b| d < b.0).unwrap_or(true) { best = Some((d, cx, cy)); }
        }
    }
    if let Some(b) = best { mons[i].x = b.1; mons[i].y = b.2; }
}

pub fn normalize(mons: &mut [Mon]) {
    let x1 = mons.iter().map(|m| m.x).fold(f64::INFINITY, f64::min);
    let y1 = mons.iter().map(|m| m.y).fold(f64::INFINITY, f64::min);
    for m in mons.iter_mut() { m.x = (m.x - x1).round_ties_even(); m.y = (m.y - y1).round_ties_even(); }
}

fn order(mons: &[Mon]) -> Vec<usize> {
    let mut o: Vec<usize> = (0..mons.len()).collect();
    o.sort_by(|a, b| (mons[*a].x, mons[*a].y).partial_cmp(&(mons[*b].x, mons[*b].y)).unwrap());
    o
}

/// Side by side in their current left-to-right order.
pub fn line_up(mons: &mut [Mon], align: &str) {
    let o = order(mons);
    let hmax = mons.iter().map(|m| m.h).fold(0.0, f64::max);
    let mut x = 0.0;
    for i in o {
        let m = &mut mons[i];
        m.x = x;
        m.y = if align == "top" { 0.0 } else if align == "center" { (hmax - m.h) / 2.0 } else { hmax - m.h };
        x += m.w;
    }
    normalize(mons);
}

/// Reverse the left-to-right order.
pub fn swap(mons: &mut [Mon]) {
    let o = order(mons);
    let mut x = 0.0;
    for i in o.into_iter().rev() { mons[i].x = x; x += mons[i].w; }
    normalize(mons);
}

/// Monitors not touching any other (the cursor couldn't reach them).
pub fn gaps(mons: &[Mon]) -> Vec<String> {
    if mons.len() < 2 { return vec![]; }
    mons.iter().enumerate().filter(|(i, m)| !mons.iter().enumerate().any(|(j, o)| j != *i && touches(m, o))).map(|x| x.1.name.clone()).collect()
}
