//! Rule matching, profiles and the generated Hyprland Lua (~/.config/hypr/hyprsidius-rules.lua).

use crate::config::{self, gb, gb_or, gs, Cfg};
use crate::ipc;
use crate::paths::{self, command, REQUIRE_LINE};
use crate::py::{self, lua_q, num, re_escape};
use crate::wsbehave::{self, selector};
use regex::Regex;
use serde_json::{json, Value};
use std::path::Path;

// ---------------------------------------------------------------- profiles and matching
pub fn active_profile(cfg: &Cfg, names: Option<Vec<String>>) -> String {
    let profiles = cfg.get("profiles").and_then(|v| v.as_object()).cloned().unwrap_or_default();
    let ov = cfg.get("profile_override").map(py::s).unwrap_or_default();
    if profiles.contains_key(&ov) {
        return ov;
    }
    let mut names = names.unwrap_or_else(ipc::current_monitor_names);
    names.sort();
    for (name, p) in &profiles {
        let mut m: Vec<String> = p.get("monitors").and_then(|v| v.as_array()).map(|a| a.iter().map(py::s).collect()).unwrap_or_default();
        m.sort();
        if m == names {
            return name.clone();
        }
    }
    String::new()
}

pub fn rule_in_profile(r: &Value, profile: &str) -> bool {
    let p = gs(r, "profile");
    p.is_empty() || p == profile
}

/// Whether the rule applies as the window opens: always with a window mode, else the "Apply when it opens" switch.
pub fn opens_with_rule(r: &Value) -> bool {
    gb(r, "on_open") || config::MODES[1..].contains(&gs(r, "mode").as_str())
}

pub fn rule_matches(r: &Value, c: &Value, profile: &str, opened: bool) -> bool {
    if gs(r, "class") != gs(c, "class") || !gb(r, "enabled") || !rule_in_profile(r, profile) {
        return false;
    }
    if opened && !opens_with_rule(r) {
        return false;
    }
    let t = gs(r, "title");
    if !t.is_empty() && !gs(c, "title").to_lowercase().contains(&t.to_lowercase()) {
        return false;
    }
    let ws = py::s(config::get(r, "workspace")).trim().to_string();
    let ws = if ws == "None" { String::new() } else { ws };
    let w = c.get("workspace").cloned().unwrap_or(json!({}));
    ws.is_empty() || ws == py::s(config::get(&w, "id")) || Some(ws.as_str()) == w.get("name").and_then(|v| v.as_str())
}

/// First enabled rule that fits this window, else the default rule (never on open).
pub fn match_rule(cfg: &Cfg, c: &Value, opened: bool, profile: Option<&str>) -> Option<Value> {
    let p = match profile { Some(p) => p.to_string(), None => active_profile(cfg, None) };
    let rules = cfg.get("rules").and_then(|v| v.as_array()).cloned().unwrap_or_default();
    for r in &rules {
        if rule_matches(r, c, &p, opened) {
            return Some(r.clone());
        }
    }
    if opened || rules.iter().any(|r| gs(r, "class") == gs(c, "class")) {
        return None;
    }
    let d = cfg.get("default").cloned().unwrap_or(Value::Null);
    if gb(&d, "enabled") { Some(d) } else { None }
}

// ---------------------------------------------------------------- modelines
/// CVT reduced-blanking (v1) modeline: non-TV timings make AMD/Intel send full-range RGB over HDMI.
pub fn cvt_rb(width: i64, height: i64, refresh: f64) -> String {
    let h_pixels = width - width % 8;
    let v_lines = height;
    let aspect = width as f64 / height as f64;
    let near = |x: f64| (aspect - x).abs() < 0.01;
    let vsync = if near(4.0 / 3.0) { 4 } else if near(16.0 / 9.0) { 5 } else if near(16.0 / 10.0) { 6 }
                else if near(5.0 / 4.0) || near(15.0 / 9.0) { 7 } else { 10 };
    let h_period_est = ((1_000_000.0 / refresh) - 460.0) / v_lines as f64;
    let vbi_lines = ((460.0 / h_period_est) as i64 + 1).max(3 + vsync + 6);
    let total_v = vbi_lines + v_lines;
    let total_h = h_pixels + 160;
    let clock = 0.25 * (((refresh * total_v as f64 * total_h as f64 / 1_000_000.0) / 0.25) as i64) as f64;
    format!("modeline {:.2} {} {} {} {} {} {} {} {} +hsync -vsync", clock, h_pixels, h_pixels + 48, h_pixels + 80, total_h,
            v_lines, v_lines + 3, v_lines + 3 + vsync, total_v)
}

// ---------------------------------------------------------------- Lua pieces
fn size_expr(r: &Value) -> String {
    if gs(r, "size_unit") == "%" {
        return format!("{{ \"monitor_w*{}\", \"monitor_h*{}\" }}", num(&json!(py::float(&r["width"]) / 100.0)),
                       num(&json!(py::float(&r["height"]) / 100.0)));
    }
    format!("{{ {}, {} }}", py::float(&r["width"]) as i64, py::float(&r["height"]) as i64)
}

fn move_expr(r: &Value) -> String {
    let axis = |off: &Value, unit: &str, mon: &str, win: &str, far: bool| -> String {
        let o = if unit == "%" { format!("{}*{}", mon, num(&json!(py::float(off) / 100.0))) } else { num(off) };
        if !far {
            return if unit == "%" { format!("\"{}\"", o) } else { o };
        }
        format!("\"{}-{}-{}\"", mon, win, o)
    };
    let anchor = gs(r, "anchor");
    let x = axis(&r["x"], &gs(r, "pos_unit"), "monitor_w", "window_w", anchor.ends_with("right"));
    let y = axis(&r["y"], &gs(r, "pos_unit"), "monitor_h", "window_h", anchor.starts_with("bottom"));
    format!("{{ {}, {} }}", x, y)
}

fn match_expr(r: &Value, floating: Option<bool>) -> String {
    let mut m = vec![format!("class = {}", lua_q(&format!("^({})$", re_escape(&gs(r, "class")))))];
    let t = gs(r, "title");
    if !t.is_empty() {
        m.push(format!("title = {}", lua_q(&format!("(?i).*{}.*", re_escape(&t)))));
    }
    let ws = ws_str(r);
    if !ws.is_empty() {
        m.push(format!("workspace = {}", lua_q(&ws)));
    }
    if let Some(f) = floating {
        m.push(format!("float = {}", if f { "true" } else { "false" }));
    }
    format!("{{ {} }}", m.join(", "))
}

fn ws_str(r: &Value) -> String {
    match r.get("workspace") { Some(Value::Null) | None => String::new(), Some(v) => py::s(v).trim().to_string() }
}

// ---------------------------------------------------------------- Omarchy's shell on another setup
pub fn shell_dir() -> std::path::PathBuf { paths::home().join(".local/share/hyprsidius/omarchy-shell") }

pub const SHELL_BINDS: [(&str, &str, &str); 12] = [
    ("SUPER + SPACE", "Omarchy menu", "omarchy-menu toggle root"),
    ("SUPER + ALT + SPACE", "Apps", "omarchy-shell omarchy.dock apps"),
    ("SUPER + ESCAPE", "System menu", "omarchy-menu toggle system"),
    ("SUPER + K", "Keybindings", "omarchy-menu toggle learn.keybindings"),
    ("SUPER + CTRL + SPACE", "Background switcher", "omarchy-menu toggle background"),
    ("SUPER + SHIFT + CTRL + SPACE", "Theme menu", "omarchy-menu toggle theme"),
    ("SUPER + CTRL + E", "Emojis", "omarchy-shell shell toggle omarchy.emojis"),
    ("SUPER + CTRL + C", "Capture menu", "omarchy-menu toggle capture"),
    ("SUPER + SHIFT + SPACE", "Toggle the bar", "omarchy-toggle-bar"),
    ("SUPER + comma", "Last notification", "omarchy-shell notifications act"),
    ("SUPER + SHIFT + comma", "Dismiss all notifications", "omarchy-shell notifications dismissAll"),
    ("SUPER + SHIFT + ALT + comma", "Notification history", "omarchy-shell notifications showHistory"),
];

pub fn shell_launch_cmd() -> String {
    let d = py::shquote(&shell_dir().to_string_lossy());
    format!("env OMARCHY_PATH={d} PATH={d}/bin:$PATH {d}/bin/omarchy-launch-shell")
}

fn omarchy_shell_lines(cfg: &Cfg) -> Vec<String> {
    let dir = shell_dir();
    if crate::osdetect::is_ryoku() || !cfg.get("omarchy_shell").map(py::truthy).unwrap_or(false) || !dir.join("shell/shell.qml").exists() {
        return vec![];
    }
    let d = dir.to_string_lossy().into_owned();
    let mut out = vec![
        "-- Omarchy's shell (bar, launcher, menus) in place of Noctalia".to_string(),
        format!("pcall(hl.env, \"OMARCHY_PATH\", {})", lua_q(&d)),
        "pcall(function()".into(),
        "  local p = os.getenv(\"PATH\") or \"/usr/local/bin:/usr/bin\"".into(),
        format!("  if not p:find({}, 1, true) then hl.env(\"PATH\", {} .. p) end", lua_q(&format!("{}/bin", d)), lua_q(&format!("{}/bin:", d))),
        "end)".into(),
        format!("pcall(hl.on, \"hyprland.start\", function() hl.exec_cmd({}) end)", lua_q(&shell_launch_cmd())),
    ];
    for (key, desc, cmd) in SHELL_BINDS {
        let full = format!("env OMARCHY_PATH={} PATH={}:$PATH {}", py::shquote(&d), py::shquote(&format!("{}/bin", d)), cmd);
        out.push(format!("hs_try({}, hl.unbind, {})", lua_q(&format!("free {}", key)), lua_q(key)));
        out.push(format!("hs_try({}, hl.bind, {}, hl.dsp.exec_cmd({}), {{ description = {} }})",
                         lua_q(&format!("Omarchy shell {}", key)), lua_q(key), lua_q(&full), lua_q(desc)));
    }
    out.push(String::new());
    out
}

// ---------------------------------------------------------------- the generated file
pub fn build_lua(cfg: &Cfg, profile: Option<&str>) -> String {
    let profile = match profile { Some(p) => p.to_string(), None => active_profile(cfg, None) };
    let mut out: Vec<String> = vec![
        "-- Generated by hyprsidius. Changes here are overwritten; use the Hyprsidius app.".into(),
        format!("-- Active profile: {}", if profile.is_empty() { "none" } else { &profile }),
        "".into(),
        "-- Runs a call; if Hyprland rejects it, says so in a notification instead of failing silently".into(),
        "local function hs_try(what, f, ...)".into(),
        "  local ok, err = pcall(f, ...)".into(),
        "  if not ok then".into(),
        "    local msg = (tostring(what) .. ': ' .. tostring(err)):gsub('[\"`$\\\\]', \"'\")".into(),
        "    pcall(hl.exec_cmd, 'notify-send -a Hyprsidius \"Hyprsidius: Hyprland rejected a setting\" \"' .. msg .. '\"')".into(),
        "  end".into(),
        "end".into(),
        "".into(),
    ];
    let empty = json!({});

    // monitors
    let monitors = cfg.get("monitors").and_then(|v| v.as_object()).cloned().unwrap_or_default();
    let mons: Vec<(&String, &Value)> = monitors.iter().filter(|(_, m)| gb(m, "managed")).collect();
    if !mons.is_empty() {
        out.push("-- Monitors".into());
    }
    let res_re = Regex::new(r"^(\d+)x(\d+)").unwrap();
    for (name, m) in &mons {
        if gb(m, "disabled") {
            out.push(format!("pcall(hl.monitor, {{ output = {}, disabled = true }})", lua_q(name)));
            continue;
        }
        let mut mode = gs(m, "mode");
        if gb(m, "full_range") {
            if let Some(c) = res_re.captures(&mode.clone()) {
                mode = cvt_rb(c[1].parse().unwrap_or(0), c[2].parse().unwrap_or(0), py::float(&m["refresh"]));
            }
        }
        let pos = gs(m, "position");
        let mut fields = vec![format!("output = {}", lua_q(name)), format!("mode = {}", lua_q(&mode)),
                              format!("position = {}", lua_q(if pos.is_empty() { "auto" } else { &pos })),
                              format!("scale = {}", num(&m["scale"]))];
        if py::int(&m["transform"]) != 0 {
            fields.push(format!("transform = {}", py::int(&m["transform"])));
        }
        if py::int(&m["bitdepth"]) == 10 {
            fields.push("bitdepth = 10".into());
        }
        out.push(format!("pcall(hl.monitor, {{ {} }})", fields.join(", ")));
        if py::int(&m["vrr"]) != 0 {
            out.push(format!("pcall(hl.monitor, {{ output = {}, vrr = {} }})", lua_q(name), py::int(&m["vrr"])));
        }
    }
    if !mons.is_empty() {
        out.push("".into());
    }

    // app scaling (GTK / XWayland)
    let a = cfg.get("app_scale").cloned().unwrap_or(Value::Null);
    if gb(&a, "managed") {
        let v = py::int(a.get("value").unwrap_or(&json!(1))).to_string();
        out.extend(["-- App scaling".into(), format!("pcall(hl.env, \"GDK_SCALE\", \"{}\")", v),
                    format!("pcall(hl.env, \"STEAM_FORCE_DESKTOPUI_SCALING\", \"{}.0\")", v),
                    "pcall(hl.config, { xwayland = { force_zero_scaling = true } })".into(), "".into()]);
    }

    if cfg.get("cursor_adwaita").map(py::truthy).unwrap_or(false) {
        out.extend(["-- Cursor".into(), "pcall(hl.env, \"XCURSOR_THEME\", \"Adwaita\")".into(),
                    "pcall(hl.env, \"XCURSOR_SIZE\", \"24\")".into(), "pcall(hl.env, \"HYPRCURSOR_SIZE\", \"24\")".into(), "".into()]);
    }

    // primary monitor
    let ws = cfg.get("workspaces").cloned().unwrap_or(json!({}));
    let prim = cfg.get("primary_monitor").filter(|v| py::truthy(v)).map(py::s);
    if let Some(p) = &prim {
        out.push("-- Primary monitor".into());
        out.push(format!("pcall(hl.config, {{ cursor = {{ default_monitor = {} }} }})", lua_q(p)));
        if gb_or(&Value::Object(cfg.clone()), "primary_ws1", true) && !gb(&ws, "managed") {
            out.push(format!("pcall(hl.workspace_rule, {{ workspace = \"1\", monitor = {}, default = true }})", lua_q(p)));
        }
        out.push(format!("pcall(hl.on, \"hyprland.start\", function() hl.exec_cmd({}) end)", lua_q(&command(&["--x11-primary"]))));
        out.push("".into());
    }

    // workspaces: which monitor each one lives on
    let map = crate::place::workspace_map(cfg, &ipc::current_monitor_names());
    // only 1-5 and gaming: take away the keys for 6 to 10, and keep the service running to enforce it
    out.push("-- Workspace lock".into());
    for (i, n) in ["6", "7", "8", "9", "0"].iter().enumerate() {
        for m in ["SUPER", "SUPER + SHIFT", "SUPER + SHIFT + ALT"] {
            out.push(format!("pcall(hl.unbind, {})", lua_q(&format!("{} + code:{}", m, 15 + i))));
            out.push(format!("pcall(hl.unbind, {})", lua_q(&format!("{} + {}", m, n))));
        }
    }
    out.push(format!("pcall(hl.on, \"hyprland.start\", function() hl.exec_cmd({}) end)", lua_q(&command(&["--daemon"]))));
    out.push(OMARCHY_GLOBAL_WORKSPACES.into());
    out.push("".into());
    if !map.is_empty() {
        out.push("-- Workspaces".into());
        let order = wsbehave::sorted_ws(map.keys().cloned());
        let mut firsts: Vec<(String, String)> = vec![];
        for w in &order {
            let mon = py::s(&map[w]);
            if !firsts.iter().any(|(m, _)| *m == mon) {
                firsts.push((mon, w.clone()));
            }
        }
        if let Some(p) = &prim {
            if firsts.iter().any(|(m, _)| m == p) && map.get("1").map(py::s).as_deref() == Some(p.as_str()) {
                for f in firsts.iter_mut() {
                    if &f.0 == p { f.1 = "1".into(); }
                }
            }
        }
        for w in &order {
            let mon = py::s(&map[w]);
            let first = firsts.iter().find(|(m, _)| *m == mon).map(|(_, w)| w.clone());
            let default = if first.as_deref() == Some(w.as_str()) { "true" } else { "false" };
            let keep = if py::isdigit(w) { "true" } else { "false" };
            out.push(format!("pcall(hl.workspace_rule, {{ workspace = {}, monitor = {}, persistent = {}, default = {} }})",
                             lua_q(&selector(w)), lua_q(&mon), keep, default));
        }
        out.push(format!("pcall(hl.on, \"hyprland.start\", function() hl.exec_cmd({}) end)", lua_q(&command(&["--place-workspaces", "--login"]))));
        out.push("".into());
    }
    if cfg.get("usb_replug_login").map(py::truthy).unwrap_or(false) && Path::new("/usr/local/lib/hyprsidius/usb-replug.sh").exists() {
        out.extend(["-- Replug USB after login".into(),
                    format!("pcall(hl.on, \"hyprland.start\", function() hl.exec_cmd({}) end)", lua_q(&command(&["--usb-replug-login", "6"]))),
                    "".into()]);
    }
    let key = cfg.get("usb_replug_key").map(py::s).filter(|s| s != "None").unwrap_or_default().trim().to_string();
    if !key.is_empty() {
        out.extend(["-- Replug USB shortcut".into(),
                    format!("hs_try({}, hl.bind, {}, hl.dsp.exec_cmd({}), {{ description = \"Replug USB devices\" }})",
                            lua_q(&format!("Replug USB shortcut {}", key)), lua_q(&key), lua_q(&command(&["--usb-replug"]))),
                    "".into()]);
    }
    let hdr = cfg.get("hdr").cloned().unwrap_or(json!({}));
    if gb(&hdr, "managed") {
        out.extend(["-- HDR".into(), format!("pcall(hl.config, {{ render = {{ cm_auto_hdr = {} }} }})", py::int(hdr.get("auto").unwrap_or(&json!(1)))), "".into()]);
    }

    let mo = crate::mouse::build(cfg.get("mouse").unwrap_or(&empty));
    if !mo.is_empty() {
        out.push("-- Mouse and focus".into());
        out.extend(mo);
        out.push("".into());
    }

    // the title bar in the theme's raised colour, see-through and blurred
    if crate::omtheme::enabled(cfg) {
        out.push("-- Glass title bar".into());
        out.push(GLASS_TITLEBAR.into());
        out.push("".into());
    }

    // appearance
    let ap = cfg.get("appearance").cloned().unwrap_or(json!({}));
    let bl = cfg.get("blur").cloned().unwrap_or(json!({}));
    if gb(&bl, "managed") && !crate::osdetect::is_ryoku() {   // Ryoku Settings owns the look
        out.push("-- Blur".into());
        out.push(format!("pcall(hl.config, {{ decoration = {{ blur = {{ enabled = {}, size = {}, passes = {} }} }} }})",
                         if gb_or(&bl, "enabled", true) { "true" } else { "false" },
                         py::int(bl.get("size").unwrap_or(&json!(6))), py::int(bl.get("passes").unwrap_or(&json!(3)))));
        out.push(format!("pcall(hl.config, {{ decoration = {{ blur = {{ brightness = {}, vibrancy = {} }} }} }})",
                         num(bl.get("brightness").unwrap_or(&json!(0.75))), num(bl.get("vibrancy").unwrap_or(&json!(0)))));
        out.push("".into());
    }
    if gb(&ap, "enabled") && !crate::osdetect::is_ryoku() {
        out.push("-- Borders and gaps".into());
        let active: Vec<String> = ap["active"].as_array().cloned().unwrap_or_default().iter().map(py::s).collect();
        let mut act: Vec<String> = active.iter().take(if gb(&ap, "gradient") { 2 } else { 1 }).cloned().collect();
        let mut inactive = gs(&ap, "inactive");
        if gs(&ap, "palette") == "wallpaper" {
            if let Some(wp) = crate::palette::current_wallpaper(cfg) {
                if let Some(pal) = crate::palette::from_image(&wp) {
                    act = if gb(&ap, "gradient") { vec![pal[0].clone(), pal[1].clone()] } else { vec![pal[0].clone()] };
                    inactive = pal[2].clone();
                }
            }
        }
        let grad = format!("{{ colors = {{ {} }}, angle = {} }}", act.iter().map(|c| lua_q(c)).collect::<Vec<_>>().join(", "), py::int(&ap["angle"]));
        for opt in [format!("general = {{ border_size = {} }}", py::int(&ap["border_size"])),
                    format!("general = {{ [\"col.active_border\"] = {} }}", grad),
                    format!("general = {{ [\"col.inactive_border\"] = {} }}", lua_q(&inactive)),
                    format!("general = {{ col = {{ active_border = {} }} }}", grad),
                    format!("general = {{ col = {{ inactive_border = {} }} }}", lua_q(&inactive)),
                    format!("general = {{ gaps_in = {}, gaps_out = {} }}", py::int(&ap["gaps_in"]), py::int(&ap["gaps_out"])),
                    format!("decoration = {{ rounding = {} }}", py::int(&ap["rounding"]))] {
            out.push(format!("pcall(hl.config, {{ {} }})", opt));
        }
        out.push("".into());
    }

    if gb_or(&Value::Object(cfg.clone()), "float_self", true) {
        out.extend(["-- Hyprsidius window floats".into(),
                    format!("pcall(hl.window_rule, {{ name = \"hyprsidius-self\", match = {{ class = {} }}, float = true, size = {{ \"monitor_w*0.62\", \"monitor_h*0.78\" }}, center = true }})",
                            lua_q(&format!("^{}$", re_escape(paths::APP_ID)))), "".into()]);
    }

    // before the per-app rules, so a rule that tiles an app still wins
    if cfg.get("float_all").map(py::truthy).unwrap_or(false) {
        out.extend(["-- Float everything, everywhere".into(), "pcall(hl.window_rule, { name = \"hyprsidius-float-all\", match = { class = \".*\" }, float = true })".into(), "".into()]);
    }

    let wb = cfg.get("ws_behaviour").cloned().unwrap_or(json!({}));
    let fs = wsbehave::build_float_sizes(&wb);
    if !fs.is_empty() {
        out.push("-- Default size for floating windows on a workspace".into());
        out.extend(fs);
        out.push("".into());
    }

    // window rules: reversed so the first rule in the app wins
    out.push("-- Window rules".into());
    let rules = cfg.get("rules").and_then(|v| v.as_array()).cloned().unwrap_or_default();
    for r in rules.iter().rev() {
        if !gb(r, "enabled") || !rule_in_profile(r, &profile) {
            continue;
        }
        let id = gs(r, "id");
        let name = lua_q(&format!("hyprsidius-{}", id));
        let mode = gs(r, "mode");
        if config::MODES[1..].contains(&mode.as_str()) {
            out.push(format!("pcall(hl.window_rule, {{ name = {}, match = {}, {} = true }})",
                             lua_q(&format!("hyprsidius-{}-mode", id)), match_expr(r, None), mode));
        }
        if opens_with_rule(r) && (mode.is_empty() || mode == "float") && (gb(r, "size") || gs(r, "position") != "none" || gb(r, "pin")) {
            let floaty = !ws_str(r).is_empty() || mode == "float";
            let mut eff: Vec<String> = if floaty { vec!["float = true".into()] } else { vec![] };
            if gb(r, "size") { eff.push(format!("size = {}", size_expr(r))); }
            match gs(r, "position").as_str() {
                "center" => eff.push("center = true".into()),
                "saved" => eff.push(format!("move = {}", move_expr(r))),
                _ => {}
            }
            if gb(r, "pin") { eff.push("pin = true".into()); }
            out.push(format!("pcall(hl.window_rule, {{ name = {}, match = {}, {} }})", name,
                             match_expr(r, if floaty { None } else { Some(true) }), eff.join(", ")));
        }
        let mut extras: Vec<(&str, String)> = vec![];
        if py::float(&r["opacity"]) < 1.0 { extras.push(("op", format!("opacity = {}", lua_q(&num(&r["opacity"]))))); }
        if gb(r, "no_anim") { extras.push(("na", "no_anim = true".into())); }
        if gb(r, "border") {
            extras.push(("bs", format!("border_size = {}", py::int(&r["border_size"]))));
            extras.push(("bc", format!("border_color = {}", lua_q(&gs(r, "border_color")))));
        }
        for (key, eff) in extras {
            out.push(format!("pcall(hl.window_rule, {{ name = {}, match = {}, {} }})",
                             lua_q(&format!("hyprsidius-{}-{}", id, key)), match_expr(r, None), eff));
        }
    }
    out.push("".into());

    // keyboard shortcuts
    let binds_cfg = cfg.get("binds").cloned().unwrap_or(json!({}));
    let mut binds: Vec<(String, String)> = vec![(gs(&binds_cfg, "save_active"), command(&["--save-active"])),
                                                (gs(&binds_cfg, "apply_active"), command(&["--apply-active"])),
                                                (gs(&binds_cfg, "scene_save"), command(&["--scene-save-current"]))];
    if let Some(Value::Object(sc)) = cfg.get("scenes") {
        for (sname, s) in sc {
            binds.push((gs(s, "bind"), command(&["--scene-restore", sname])));
        }
    }
    binds.retain(|(k, _)| !k.trim().is_empty());
    if !binds.is_empty() {
        out.push("-- Shortcuts".into());
        for (key, cmd) in &binds {
            let k = key.trim();
            out.push(format!("hs_try({}, hl.unbind, {})", lua_q(&format!("free {}", k)), lua_q(k)));
            out.push(format!("hs_try({}, hl.bind, {}, hl.dsp.exec_cmd({}))", lua_q(&format!("shortcut {}", k)), lua_q(k), lua_q(cmd)));
        }
    }

    if map.contains_key("gaming") || paths::hypr_dir().join("noirglass").exists() || paths::hypr_dir().join("blackice").exists() {
        let g = lua_q(r"(?i)^(fortnite.*|steam_app_.*|gamescope.*|.*\.exe)$");
        out.extend(["".into(), "-- The gaming workspace is never the start workspace and only shows while a game is on it".into(),
                    "pcall(hl.workspace_rule, { workspace = \"name:gaming\", persistent = false, default = false })".into(),
                    "".into(), "-- Steam games (steam_app_*) and Windows games (*.exe, any launcher) go to the gaming workspace".into(),
                    format!("pcall(hl.window_rule, {{ name = \"hyprsidius-games\", match = {{ class = {} }}, workspace = \"name:gaming\", content = \"game\" }})", g),
                    "pcall(hl.window_rule, { name = \"hyprsidius-games-title\", match = { title = \"^Fortnite$\" }, workspace = \"name:gaming\", content = \"game\" })".into()]);
    }
    let states = wsbehave::build_home_states(cfg, &rules);
    let mut wsb = wsbehave::build(&wb);
    wsb.extend(wsbehave::build_homes(cfg.get("app_homes").unwrap_or(&json!([]))));
    wsb.extend(states);
    if !wsb.is_empty() {
        out.push("".into());
        out.push("-- Workspace behaviour".into());
        out.extend(wsb);
    }

    let osl = omarchy_shell_lines(cfg);
    if !osl.is_empty() {
        out.push("".into());
        out.extend(osl);
    }
    let kb = crate::keybinds::build(cfg.get("keybinds").unwrap_or(&json!([])));
    if !kb.is_empty() {
        out.push("".into());
        out.push("-- Keybinds".into());
        out.extend(kb);
    }
    let starts = crate::apps::autostarts(cfg);
    if !starts.is_empty() {
        out.push("".into());
        out.push("-- Apps".into());
        for c in starts {
            out.push(format!("pcall(hl.on, \"hyprland.start\", function() hl.exec_cmd({}) end)", lua_q(&c)));
        }
    }
    out.join("\n") + "\n"
}

// ---------------------------------------------------------------- the include line and syncing
const INCLUDE_LINES: [&str; 4] = [REQUIRE_LINE, "require(\"hypr-floatsize-rules\")", "-- hyprsidius rules", "-- hypr-floatsize rules"];

pub fn has_rules_include(old: bool) -> bool {
    let want = if old { "require(\"hypr-floatsize-rules\")" } else { REQUIRE_LINE };
    std::fs::read_to_string(paths::lua_conf()).map(|t| t.lines().any(|l| l.trim() == want)).unwrap_or(false)
}

/// Write the generated Lua. True if the file's content changed.
pub fn write_rules(cfg: &Cfg, profile: Option<&str>) -> bool {
    let f = paths::rules_file();
    let _ = std::fs::create_dir_all(f.parent().unwrap());
    let new = build_lua(cfg, profile);
    if std::fs::read_to_string(&f).ok().as_deref() == Some(new.as_str()) {
        return false;
    }
    std::fs::write(&f, new).is_ok()
}

pub fn set_rules_include(on: bool) -> std::io::Result<()> {
    // Ryoku: drop a line an earlier version put in hyprland.lua
    if paths::lua_conf() != paths::main_lua() {
        if let Ok(t) = std::fs::read_to_string(paths::main_lua()) {
            if t.lines().any(|l| INCLUDE_LINES.contains(&l.trim())) {
                let kept: Vec<&str> = t.lines().filter(|l| !INCLUDE_LINES.contains(&l.trim())).collect();
                std::fs::write(paths::main_lua(), kept.join("\n") + "\n")?;
            }
        }
    }
    let f = paths::lua_conf();
    let old = std::fs::read_to_string(&f)?;
    let mut lines = crate::sys::tidy(old.lines().filter(|l| !INCLUDE_LINES.contains(&l.trim())).map(String::from).collect());
    let mut changed = false;
    if on {
        changed = write_rules(&config::load_config(), None);
        lines.extend(["".into(), "-- hyprsidius rules".into(), REQUIRE_LINE.into()]);
    }
    let text = lines.join("\n") + "\n";
    if text != old {
        std::fs::write(&f, &text)?;
        changed = true;
    }
    if changed {
        ipc::reload();
    }
    Ok(())
}

/// True if nothing that loads a theme comes after our require line.
pub fn include_is_last() -> bool {
    let Ok(t) = std::fs::read_to_string(paths::lua_conf()) else { return true };
    let lines: Vec<&str> = t.lines().map(str::trim).collect();
    let Some(i) = lines.iter().rposition(|l| *l == REQUIRE_LINE) else { return true };
    !lines[i + 1..].iter().any(|l| (l.contains("dofile(") || l.contains("require(")) && !l.starts_with("--"))
}

/// Index just past the {...} that opens at text[start] (skips strings and comments).
fn jsonc_block(text: &str, start: usize) -> Option<usize> {
    let b = text.as_bytes();
    let (mut depth, mut i, n) = (0i32, start, b.len());
    while i < n {
        let c = b[i];
        if c == b'"' {
            i += 1;
            while i < n && b[i] != b'"' {
                i += if b[i] == b'\\' { 2 } else { 1 };
            }
        } else if text[i..].starts_with("//") {
            i = i + text[i..].find('\n')?;
        } else if text[i..].starts_with("/*") {
            i = i + text[i..].find("*/")? + 1;
        } else if c == b'{' {
            depth += 1;
        } else if c == b'}' {
            depth -= 1;
            if depth == 0 {
                return Some(i + 1);
            }
        }
        i += 1;
    }
    None
}

/// Omarchy reads GDK_SCALE from ~/.config/hypr/monitors.lua: write our value there (one line).
pub fn sync_gdk_scale(cfg: &Cfg, path: Option<&Path>) -> bool {
    let a = cfg.get("app_scale").cloned().unwrap_or(Value::Null);
    let f = path.map(|p| p.to_path_buf()).unwrap_or_else(|| paths::xdg_config().join("hypr/monitors.lua"));
    if !gb(&a, "managed") || !f.exists() {
        return false;
    }
    let line = format!("hl.env(\"GDK_SCALE\", \"{}\")  -- set by Hyprsidius", py::int(a.get("value").unwrap_or(&json!(1))));
    let Ok(text) = std::fs::read_to_string(&f) else { return false };
    let mut lines: Vec<String> = text.lines().map(String::from).collect();
    let pat = Regex::new(r#"^\s*(--\s*)?hl\.env\(\s*["']GDK_SCALE["'][^)]*\)"#).unwrap();
    let hits: Vec<usize> = (0..lines.len()).filter(|i| pat.is_match(&lines[*i])).collect();
    let live: Vec<usize> = hits.iter().copied().filter(|i| !lines[*i].trim_start().starts_with("--")).collect();
    if let Some(&i) = live.first() {
        if lines[i] == line { return false; }
        lines[i] = line;
    } else if let Some(&i) = hits.first() {
        lines[i] = line;
    } else {
        lines.extend(["".into(), line]);
    }
    std::fs::write(&f, lines.join("\n") + "\n").is_ok()
}

/// A Steam launcher entry of our own that sets the scale for Steam itself.
pub fn sync_steam_scale(cfg: &Cfg) {
    let a = cfg.get("app_scale").cloned().unwrap_or(Value::Null);
    let mine = paths::home().join(".local/share/applications/steam.desktop");
    let marker = "# hyprsidius-app-scale";
    if !gb(&a, "managed") {
        if std::fs::read_to_string(&mine).map(|t| t.contains(marker)).unwrap_or(false) {
            let _ = std::fs::remove_file(&mine);
        }
        return;
    }
    let Some(src) = ["/usr/share/applications/steam.desktop", "/usr/local/share/applications/steam.desktop"]
        .iter().map(Path::new).find(|p| p.exists()) else { return };
    let v = py::int(a.get("value").unwrap_or(&json!(1)));
    let env = format!("env GDK_SCALE={v} STEAM_FORCE_DESKTOPUI_SCALING={v}.0");
    let Ok(text) = std::fs::read_to_string(src) else { return };
    let out: Vec<String> = text.lines().map(|l| match l.strip_prefix("Exec=") { Some(r) => format!("Exec={} {}", env, r), None => l.to_string() }).collect();
    let _ = std::fs::create_dir_all(mine.parent().unwrap());
    let _ = std::fs::write(&mine, out.join("\n") + &format!("\n{}\n", marker));
}

/// Newer Omarchy gives every monitor its own block of workspaces (11-20 on the second) and rearranges them on
/// each reload. Turn that off and point Super+1..5 at the one shared set.
const OMARCHY_GLOBAL_WORKSPACES: &str = r#"if o and o.workspaces then
  o.workspaces.reconcile = function() end
  o.workspaces.workspace_id = function(_, slot) return slot end
  for n = 1, 5 do
    local key, ws = "code:" .. (n + 9), tostring(n)
    for mods, what in pairs({ ["SUPER"] = hl.dsp.focus({ workspace = ws }),
      ["SUPER + SHIFT"] = hl.dsp.window.move({ workspace = ws }),
      ["SUPER + SHIFT + ALT"] = hl.dsp.window.move({ workspace = ws, follow = false }) }) do
      pcall(hl.unbind, mods .. " + " .. key)
      pcall(o.bind, mods .. " + " .. key, "Workspace " .. ws, what)
    end
  end
  -- moving a whole workspace to another monitor would renumber it
  for _, dir in ipairs({ "LEFT", "RIGHT", "UP", "DOWN" }) do pcall(hl.unbind, "SUPER + SHIFT + ALT + " .. dir) end
end"#;

const GLASS_TITLEBAR: &str = r##"do
  local f = io.open((os.getenv("HOME") or "") .. "/.local/state/omarchy/current/theme/colors.toml")
  if f and hl.plugin and hl.plugin.hyprbars then
    local text = f:read("*a")
    local c = text:match('\nlighter_background%s*=%s*"#(%x%x%x%x%x%x)"')
    if c then pcall(hl.config, { plugin = { hyprbars = { bar_color = "rgba(" .. c .. "b8)", bar_blur = true } } }) end
  end
  if f then f:close() end
end"##;

/// Omarchy's shell bar draws 1-5 on every screen: swap in a widget that shows each monitor's own.
pub fn sync_omarchy_bar(cfg: &Cfg) {
    if crate::sys::which("omarchy").is_none() { return; }
    let conf = paths::xdg_config().join("omarchy");
    // switched off on the Workspaces page: hand the bar back to Omarchy
    if cfg.get("bar_symbols").and_then(|b| b.get("on")).map(|v| !py::truthy(v)).unwrap_or(false) {
        let shell = std::fs::read_to_string(conf.join("shell.json")).unwrap_or_default();
        if bar_has(&shell, "hyprsidius.workspaces") {
            if !bar_has(&shell, "omarchy.workspaces") { crate::sys::run_ok(&["omarchy", "plugin", "enable", "omarchy.workspaces", "--before", "hyprsidius.workspaces"]); }
            // only drop ours once theirs is really back
            if bar_has(&std::fs::read_to_string(conf.join("shell.json")).unwrap_or_default(), "omarchy.workspaces") {
                crate::sys::run_ok(&["omarchy", "plugin", "disable", "hyprsidius.workspaces"]);
            }
        }
        return;
    }
    let dir = conf.join("plugins/hyprsidius.workspaces");
    let files = [("manifest.json", include_str!("../../app/omarchy-bar/manifest.json")), ("Widget.qml", include_str!("../../app/omarchy-bar/Widget.qml"))];
    let mut changed = false;
    for (name, body) in files {
        if std::fs::read_to_string(dir.join(name)).map(|t| t == body).unwrap_or(false) { continue; }
        if std::fs::create_dir_all(&dir).and_then(|_| std::fs::write(dir.join(name), body)).is_err() { return; }
        changed = true;
    }
    let shell = std::fs::read_to_string(conf.join("shell.json")).unwrap_or_default();
    let ours = bar_has(&shell, "hyprsidius.workspaces");
    if ours && !changed { return; }
    crate::sys::run_ok(&["omarchy-shell", "shell", "rescanPlugins"]);
    if !ours { crate::sys::run_ok(&["omarchy", "plugin", "enable", "hyprsidius.workspaces", "--before", "omarchy.workspaces"]); }
    // only drop theirs once ours is really on the bar
    if bar_has(&std::fs::read_to_string(conf.join("shell.json")).unwrap_or_default(), "hyprsidius.workspaces") {
        crate::sys::run_ok(&["omarchy", "plugin", "disable", "omarchy.workspaces"]);
    }
}

/// Is this widget placed on the bar? The rest of shell.json may name it too.
fn bar_has(shell: &str, id: &str) -> bool {
    let v: serde_json::Value = serde_json::from_str(shell).unwrap_or_default();
    v["bar"]["layout"].as_object().map(|l| l.values().filter_map(|s| s.as_array()).flatten().any(|w| w["id"] == id || *w == id)).unwrap_or(false)
}

/// Waybar: write your workspace placement into its hyprland/workspaces module. True if it changed.
pub fn sync_waybar_workspaces(cfg: &Cfg, reload: bool) -> bool {
    sync_omarchy_bar(cfg);
    let map = crate::place::workspace_map(cfg, &ipc::current_monitor_names());
    if map.is_empty() {
        return false;
    }
    let Some(path) = [paths::xdg_config().join("waybar/config.jsonc"), paths::xdg_config().join("waybar/config")].into_iter().find(|p| p.exists()) else { return false };
    let Ok(text) = std::fs::read_to_string(&path) else { return false };
    let Some(m) = Regex::new(r#""hyprland/workspaces"\s*:\s*\{"#).unwrap().find(&text) else { return false };
    let Some(end) = jsonc_block(&text, m.end() - 1) else { return false };
    let block = &text[m.start()..end];
    let mut nums: Vec<&String> = map.keys().filter(|w| py::isdigit(w)).collect();
    nums.sort_by_key(|w| w.parse::<i64>().unwrap_or(0));
    let items = nums.iter().map(|w| format!("\"{}\": [\"{}\"]", w, py::s(&map[*w]))).collect::<Vec<_>>().join(", ");
    let new_pw = format!("\"persistent-workspaces\": {{ {} }}", items);
    let nb = match Regex::new(r#""persistent-workspaces"\s*:\s*\{"#).unwrap().find(block) {
        Some(pm) => {
            let Some(pe) = jsonc_block(block, pm.end() - 1) else { return false };
            format!("{}{}{}", &block[..pm.start()], new_pw, &block[pe..])
        }
        None => {
            let k = m.end() - m.start();
            format!("{}\n    {},{}", &block[..k], new_pw, &block[k..])
        }
    };
    let nb = Regex::new(r#"("all-outputs"\s*:\s*)true"#).unwrap().replace_all(&nb, "${1}false").to_string();
    if nb == block {
        return false;
    }
    let backup = path.with_file_name(format!("{}.pre-hyprsidius", path.file_name().unwrap().to_string_lossy()));
    if !backup.exists() && std::fs::copy(&path, &backup).is_err() {
        return false;
    }
    if std::fs::write(&path, format!("{}{}{}", &text[..m.start()], nb, &text[end..])).is_err() {
        return false;
    }
    if reload {
        crate::sys::run_ok(&["pkill", "-SIGUSR2", "-x", "waybar"]);
    }
    true
}

/// The hyprland/workspaces module's byte range in a Waybar config.
fn waybar_block(text: &str) -> Option<(usize, usize)> {
    let m = Regex::new(r#""hyprland/workspaces"\s*:\s*\{"#).unwrap().find(text)?;
    Some((m.start(), jsonc_block(text, m.end() - 1)?))
}

/// A `"persistent-workspaces": {...}` entry's byte range in a block.
fn persistent(block: &str) -> Option<(usize, usize)> {
    let m = Regex::new(r#""persistent-workspaces"\s*:\s*\{"#).unwrap().find(block)?;
    Some((m.start(), jsonc_block(block, m.end() - 1)?))
}

/// Put back the two settings we change, as they were in `orig`. Everything else you edited since stays.
fn unpatch_waybar(text: &str, orig: &str) -> Option<String> {
    let (start, end) = waybar_block(text)?;
    let (ostart, oend) = waybar_block(orig)?;
    let (mut block, old) = (text[start..end].to_string(), &orig[ostart..oend]);
    if let Some((a, b)) = persistent(&block) {
        match persistent(old) {
            Some((c, d)) => block.replace_range(a..b, &old[c..d]),
            None => {
                // ours: take its comma and its line with it
                let after = block[b..].trim_start();
                let (from, to) = if after.starts_with(',') {
                    (block[..a].trim_end().len(), block.len() - after.len() + 1)
                } else {
                    (block[..a].trim_end().trim_end_matches(',').len(), b)
                };
                block.replace_range(from..to, "");
            }
        }
    }
    if Regex::new(r#""all-outputs"\s*:\s*true"#).unwrap().is_match(old) {
        block = Regex::new(r#"("all-outputs"\s*:\s*)false"#).unwrap().replace_all(&block, "${1}true").into_owned();
    }
    Some(format!("{}{}{}", &text[..start], block, &text[end..]))
}

/// Undo `sync_waybar_workspaces` (uninstalling).
pub fn restore_waybar() {
    for name in ["waybar/config.jsonc", "waybar/config"] {
        let path = paths::xdg_config().join(name);
        let backup = path.with_file_name(format!("{}.pre-hyprsidius", path.file_name().unwrap().to_string_lossy()));
        let (Ok(text), Ok(orig)) = (std::fs::read_to_string(&path), std::fs::read_to_string(&backup)) else { continue };
        let Some(new) = unpatch_waybar(&text, &orig) else { continue };
        if std::fs::write(&path, new).is_ok() {
            let _ = std::fs::remove_file(&backup);
            crate::sys::run_ok(&["pkill", "-SIGUSR2", "-x", "waybar"]);
        }
    }
}

#[cfg(test)]
mod waybar_tests {
    use super::unpatch_waybar;

    #[test]
    fn restore_undoes_only_our_changes() {
        // added by us; a later edit elsewhere survives
        let orig = "{\n  \"height\": 30,\n  \"hyprland/workspaces\": {\n    \"all-outputs\": true\n  }\n}\n";
        let ours = "{\n  \"height\": 40,\n  \"hyprland/workspaces\": {\n    \"persistent-workspaces\": { \"1\": [\"DP-1\"] },\n    \"all-outputs\": false\n  }\n}\n";
        assert_eq!(unpatch_waybar(ours, orig).unwrap(), orig.replace("30", "40"));
        // replaced by us
        let orig = "{\"hyprland/workspaces\": {\"persistent-workspaces\": {\"*\": 5}}}";
        let ours = "{\"hyprland/workspaces\": {\"persistent-workspaces\": { \"1\": [\"DP-1\"] }}}";
        assert_eq!(unpatch_waybar(ours, orig).unwrap(), orig);
    }
}

/// Keep our rules file loaded last. True if it fixed something.
pub fn guard_include() -> bool {
    if !paths::lua_conf().exists() || !paths::rules_file().exists() || config::load_config().get("integration_off").map(py::truthy).unwrap_or(false) {
        return false;
    }
    sync_waybar_workspaces(&config::load_config(), true);
    if has_rules_include(false) && include_is_last() {
        return false;
    }
    set_rules_include(true).is_ok()
}

/// Regenerate the Lua file and reload. True if the include line was just added.
pub fn sync_rules(cfg: &Cfg, ensure_include: bool) -> bool {
    if !paths::lua_conf().exists() {
        return false;
    }
    let mut added = false;
    if !has_rules_include(false) {
        if !ensure_include {
            return false;
        }
        let _ = set_rules_include(true);
        added = true;
    } else if !include_is_last() {
        let _ = set_rules_include(true);
    }
    if write_rules(cfg, None) || added {
        ipc::reload();
    }
    sync_waybar_workspaces(cfg, true);
    sync_steam_scale(cfg);
    sync_gdk_scale(cfg, None);
    added
}
