//! Apps, Gaming, Terminal, ArtCraft and KDE apps pages.

use super::base::*;
use crate::config::{self as C, gb, gs};
use crate::osdetect as O;
use crate::{apps, defaults as D, kde, myterm, py, sys, terminal as T, tweaks};
use serde_json::{json, Map, Value};
use std::path::Path;

fn spawn_cmd(cmd: &str) { sys::spawn_detached(&["bash".into(), "-c".into(), cmd.into()]); }

fn icons_of(a: &Value) -> String {
    let l: Vec<String> = a.get("icons").and_then(|v| v.as_array()).map(|x| x.iter().map(py::s).collect()).unwrap_or_default();
    if !l.is_empty() { return l.join("|"); }
    Some(gs(a, "icon")).filter(|s| !s.is_empty()).unwrap_or("application-x-executable".into())
}

fn picks(d: &Map<String, Value>) -> Vec<String> {
    d.iter().filter(|(k, v)| k.starts_with("pick:") && py::truthy(v)).map(|(k, _)| k[5..].to_string()).collect()
}
fn drop_prefix(d: &mut Map<String, Value>, p: &str) { d.retain(|k, _| !k.starts_with(p)); }

fn simple_row(d: &Map<String, Value>, a: &Value) -> Value {
    let id = gs(a, "id");
    if let Some(st) = apps::status(a) {
        let how = match gs(&st, "via").as_str() {
            "pacman" => format!("package {} {}", gs(&st, "name"), st.get("version").filter(|v| py::truthy(v)).map(py::s).unwrap_or_default()).trim().to_string(),
            "flatpak" => format!("Flatpak {}", gs(&st, "name")),
            _ => gs(&st, "name"),
        };
        let acts_ = if gs(&st, "via") == "pacman" { json!([acti(&format!("remove:{}", id), "user-trash-symbolic", "Remove")]) } else { json!([]) };
        return info(&format!("app:{}", id), &gs(a, "name"), &format!("{} · Installed ({})", gs(a, "summary"), how),
                    vec![("icon", json!(icons_of(a))), ("badge", json!("Installed")), ("actions", acts_)]);
    }
    let wh = if apps::source(a) == "repo" { "official repos" } else { "AUR" };
    check(&format!("pick:{}", id), &gs(a, "name"), py::truthy(&v(d, &format!("pick:{}", id), json!(false))),
          &format!("{} · {} from the {}", gs(a, "summary"), gs(a, "pkg"), wh), true, Some(&icons_of(a)), Some(vec![actl(&format!("install:{}", id), "Install")]))
}

fn find_app(aid: &str) -> Option<Value> { apps::apps().into_iter().chain(apps::gaming_apps()).find(|a| gs(a, "id") == aid) }

fn go(cx: &mut Cx, aid: &str, action: &str) -> Value {
    let Some(a) = find_app(aid) else { return quiet() };
    let term = apps::app_job(&a, action);
    cx.job();
    toast_quiet(term_msg(term, &format!("{}: follow the steps", gs(&a, "name"))))
}

fn install_sel_label(n: usize) -> String { if n > 0 { format!("Install selected ({})", n) } else { "Install selected".into() } }

// ================================================================ Apps
struct DefPick { key: &'static str, apps: Vec<D::App>, off: usize, start: i64, mimes: Option<&'static [&'static str]>, label: &'static str }

pub struct Apps { d: Map<String, Value>, dp: Vec<DefPick> }
impl Apps { pub fn new() -> Self { Apps { d: Map::new(), dp: vec![] } } }

impl Apps {
    fn defaults_sections(&mut self) -> Vec<Value> {
        let mut rows = vec![];
        self.dp.clear();
        for cat in D::CATEGORIES.iter() {
            let list = D::candidates(cat.mimes);
            let (cur, mixed) = D::current(cat.mimes);
            let names: Vec<String> = list.iter().map(D::label).collect();
            let ids: Vec<String> = list.iter().map(|a| a.id.clone()).collect();
            let mut extra: Vec<String> = vec![];
            if !list.is_empty() && cur.is_none() { extra.push("Not set: choose an app".into()); }
            else if !list.is_empty() && !mixed.is_empty() { extra.push("Mixed: choose one app for all".into()); }
            else if let Some(c) = &cur { if !ids.contains(c) { extra.push(format!("{} (not found)", c.trim_end_matches(".desktop"))); } }
            let sub = if list.is_empty() { "No installed app can open these" } else if mixed == "different" {
                "Different apps open some of these file types; saving sets this one for all of them" } else if mixed == "unset" {
                "Some of these file types have no default yet; saving sets this one for all of them" } else { "" };
            let start = match &cur { Some(c) if extra.is_empty() && ids.contains(c) => ids.iter().position(|x| x == c).unwrap() as i64, _ => 0 };
            let mut opts = extra.clone();
            opts.extend(names);
            if opts.is_empty() { opts.push("None".into()); }
            rows.push(choice(&format!("def:{}", cat.key), cat.label, &opts, py::int(&v(&self.d, &format!("def:{}", cat.key), json!(start))), sub, !list.is_empty(), Some(cat.icon), None));
            self.dp.push(DefPick { key: cat.key, apps: list, off: extra.len(), start, mimes: cat.mimes, label: cat.label });
        }
        rows.push(note("defnote", "Where this is stored", "~/.config/mimeapps.list (and ~/.config/xdg-terminals.list for the terminal), the same files other desktops use. Keybinds that start a specific app, like Super+W, are changed on the Keybinds page.", false, None));
        vec![sec("Default apps", rows, "Which app opens links, folders and files. Each list shows the apps installed that can open that kind of file. Applies on Save.", vec![actp("defsave", "Save")])]
    }
}

fn asimusic_section() -> Value {
    let inst = crate::asimusic::installed();
    let bar = if inst { vec![bi("asi:remove", "Remove", Some("danger")), bi("asi:open", "Open", None)] } else { vec![bi("asi:install", "Install", Some("primary"))] };
    sec("AsiMusic", vec![info("asi", if inst { "Installed" } else { "Not installed" }, "Its own window and sign-in; passkeys and media keys work", vec![("icon", json!(crate::paths::app_dir().join("icons/asimusic.png").to_string_lossy()))]), buttons("asib", bar)],
        "YouTube Music as its own app. Uses Chromium from the official repos.", vec![])
}

fn asimusic_act(cx: &mut Cx, rid: &str) -> Option<Value> {
    Some(match rid {
        "asi:install" => { let r = crate::asimusic::install(); cx.job(); toast(r.1) }
        "asi:remove" => { crate::asimusic::remove(); toast("AsiMusic removed") }
        "asi:open" => { crate::asimusic::open(); quiet() }
        _ => return None,
    })
}

impl Page for Apps {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let cfg = C::load_config();
        let mut out = vec![sec0("", vec![note("intro", "One-click installs", "Packages come from the official repos with pacman whenever they're there; the AUR is only used for packages the repos don't have.", false, None)])];
        out.push(asimusic_section());
        let all = apps::apps();
        for a in &all {
            if gb(a, "simple") { continue; }
            let id = gs(a, "id");
            let inst = apps::installed(a);
            let wh = if apps::source(a) == "repo" { "official repos (pacman)" } else { "AUR" };
            let mut rows = vec![info(&format!("head:{}", id), &gs(a, "pkg"),
                &if inst { format!("Installed, version {}", apps::version(a).unwrap_or("?".into())) } else { format!("Not installed · will install from the {}", wh) },
                vec![("icon", json!(Some(gs(a, "icon")).filter(|s| !s.is_empty()).unwrap_or("application-x-executable".into())))])];
            if inst && id == "cachy-update" && !crate::misc::cachy_update_tray_ok() {
                rows.push(note("cuwarn", "Clicking its tray icon won't open a terminal", "It needs xdg-terminal-exec and a terminal set for it (kitty).", true, Some(vec![actp("cufix", "Fix")])));
            }
            if py::truthy(a.get("autostart").unwrap_or(&Value::Null)) {
                let on = cfg.get("programs").and_then(|p| p.get(&id)).and_then(|p| p.get("autostart")).map(py::truthy).unwrap_or(true);
                rows.push(switch(&format!("auto:{}", id), &Some(gs(a, "autostart_label")).filter(|s| !s.is_empty()).unwrap_or("Start with Hyprland".into()), on, "", true));
            }
            let bar = if inst {
                let mut b = vec![bi(&format!("remove:{}", id), "Remove", Some("danger"))];
                if !gs(a, "run").is_empty() { b.push(bi(&format!("open:{}", id), "Open", None)); }
                b
            } else { vec![bi(&format!("install:{}", id), "Install", Some("primary"))] };
            rows.push(buttons(&format!("b:{}", id), bar));
            out.push(sec(&gs(a, "name"), rows, &gs(a, "summary"), vec![]));
        }
        let n = picks(&self.d).len();
        out.push(sec("More apps", all.iter().filter(|a| gb(a, "simple") && !gb(a, "gaming")).map(|a| simple_row(&self.d, a)).collect(),
            "Install only. Apps you already have, from pacman, the AUR or Flatpak, are marked as installed. Tick several to install them together with one password prompt.",
            vec![act("installsel", Some(&install_sel_label(n)), None, Some("primary"), None, n > 0)]));
        out.extend(self.defaults_sections());
        out
    }

    fn act(&mut self, cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        if let Some(r) = asimusic_act(cx, rid) { return Some(r); }
        let a = arg(rid).to_string();
        Some(match h(rid).as_str() {
            "install" => go(cx, &a, "install"),
            "remove" => go(cx, &a, "remove"),
            "installsel" => {
                let ids = picks(&self.d);
                let list: Vec<Value> = apps::apps().into_iter().filter(|x| ids.contains(&gs(x, "id"))).collect();
                if list.is_empty() { return Some(quiet()); }
                let term = apps::apps_job(&list, "install");
                cx.job();
                drop_prefix(&mut self.d, "pick:");
                toast(term_msg(term, &format!("Installing {} app{}", list.len(), if list.len() > 1 { "s" } else { "" })))
            }
            "open" => { if let Some(x) = find_app(&a) { spawn_cmd(&gs(&x, "run")); } quiet() }
            "auto" => {
                let mut c = C::load_config();
                let p = c.entry("programs").or_insert(json!({}));
                if p.get(&a).is_none() { p[&a] = json!({}); }
                p[&a]["autostart"] = json!(py::truthy(value));
                res_kw(commit(&c, Some("Saved")), false, vec![])
            }
            "cufix" => {
                let okk = crate::misc::cachy_update_fix_job().is_some();
                cx.job();
                toast_quiet(if okk { "Fixing in a terminal window" } else { "No terminal found. Install kitty or foot." })
            }
            "defsave" => {
                let mut changed = vec![];
                for p in &self.dp {
                    let i = py::int(&v(&self.d, &format!("def:{}", p.key), json!(p.start)));
                    if p.apps.is_empty() || i == p.start || (i as usize) < p.off { continue; }
                    let app = &p.apps[i as usize - p.off];
                    D::set_default(&app.id, p.mimes);
                    let (now, _) = D::current(p.mimes);
                    changed.push(format!("{}: {}{}", p.label, D::label(app), if now.as_deref() == Some(app.id.as_str()) { "" } else { " (another setting overrides it)" }));
                }
                drop_prefix(&mut self.d, "def:");
                toast(if changed.is_empty() { "Nothing changed".into() } else { format!("Saved {}", changed.join("; ")) })
            }
            _ => return None,
        })
    }
}

// ================================================================ Gaming
pub struct Gaming { d: Map<String, Value>, opts: Vec<(String, String, String)> }
impl Gaming { pub fn new() -> Self { Gaming { d: Map::new(), opts: vec![] } } }

impl Page for Gaming {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let os = O::current(&C::load_config());
        let pacman_os = os != O::BAZZITE;
        let gpu = apps::gpu_vendor();
        let mut out = vec![];
        if pacman_os {
            if !apps::multilib_enabled() {
                out.push(sec0("", vec![note("multilib", "The multilib repository is off", "Steam and 32-bit libraries come from it. Uncomment [multilib] and its Include line in /etc/pacman.conf, then run sudo pacman -Syu.", true, None)]));
            }
            let n = picks(&self.d).len();
            let g = match gpu.as_deref() { Some("nvidia") => "NVIDIA", Some("amd") => "AMD", Some("intel") => "Intel", _ => "not detected" };
            out.push(sec("Gaming packages", apps::gaming_apps().iter().map(|a| simple_row(&self.d, a)).collect(),
                &format!("Tick what you want and install it with one password prompt. Official repos first; the AUR only for what the repos don't have. Detected graphics card: {}", g),
                vec![act("installsel", Some(&install_sel_label(n)), None, Some("primary"), None, n > 0)]));
        }
        let have = tweaks::proton_installed(&os);
        let cmd = tweaks::proton_script(&os);
        let mut acts_ = vec![];
        if !cmd.is_empty() { acts_.push(act("proton", Some(if have { "Reinstall" } else { "Install" }), None, if have { None } else { Some("primary") }, None, true)); }
        if os == O::BAZZITE && have { acts_.push(actl("protonplus", "Open ProtonPlus")); }
        let title = if have { if os == O::BAZZITE { "ProtonPlus installed" } else { "Installed" } } else { "Not installed" };
        let sub = if have && os != O::BAZZITE { "In Steam: game > Properties > Compatibility > proton-cachyos" } else if have { "Open ProtonPlus to add or update Proton-CachyOS" }
                  else if cmd.is_empty() { "Needs the CachyOS repos: run the Tweaks first" } else { "" };
        out.push(sec("Proton-CachyOS", vec![info("proton_st", title, sub, vec![("icon", json!("input-gaming-symbolic")), ("actions", json!(acts_))])],
            &format!("CachyOS's Proton build (FSR 4 upgrade, extra fixes). {}", if os == O::BAZZITE { "Installed with ProtonPlus from Flathub." } else { "proton-cachyos-slr from the CachyOS repo, plus ProtonPlus for other versions." }), vec![]));
        self.opts = tweaks::launch_options(&os, gpu.as_deref());
        let mut rows: Vec<Value> = self.opts.iter().enumerate().map(|(i, (t, why, o))| info(&format!("lo:{}", i), t, why,
            vec![("value", json!(o)), ("mono", json!(true)), ("actions", json!([acti(&format!("copy:{}", i), "edit-copy-symbolic", "Copy")]))])).collect();
        if gpu.as_deref() != Some("amd") { rows.push(note("nofsr", "No FSR 4 here", "FSR 4 needs an AMD Radeon card, so it's left out", false, None)); }
        if os == O::OMARCHY && sys::which("game-performance").is_none() { rows.push(note("nogp", "game-performance isn't installed yet", "It comes with cachyos-settings: run the Tweaks first", false, None)); }
        if os == O::BAZZITE { rows.push(note("bzgp", "No game-performance or gamemoderun on Bazzite", "Bazzite doesn't ship GameMode, and gamemoderun stops games launching there", false, None)); }
        out.push(sec("Steam launch options", rows, "Click to copy, then paste into Steam: game > Properties > Launch Options. Use them with proton-cachyos as the game's compatibility tool.", vec![]));
        let mh = apps::mangohud_conf();
        let (sub, lab, en) = if !mh.exists() { ("Not found in ~/.config/MangoHud yet", "Create config", true) } else {
            let same = std::fs::read_to_string(&mh).map(|t| t == apps::mangohud_conf_text()).unwrap_or(false);
            if same { ("Already there, and it matches this layout", "Already in place", false) } else { ("Already there, with different settings. Replacing it keeps a backup copy", "Replace with this", true) }
        };
        out.push(sec("MangoHud settings", vec![info("mh", "MangoHud.conf", sub, vec![("icon", json!("text-x-generic-symbolic")), ("actions", json!([act("mangohud", Some(lab), None, Some("primary"), None, en)]))])],
            "Creates ~/.config/MangoHud/MangoHud.conf with your overlay layout: FPS and frametime, CPU and GPU load and temperature, top centre, 180 FPS limit. It targets your discrete GPU.", vec![]));
        out
    }

    fn act(&mut self, cx: &mut Cx, rid: &str, _value: &Value) -> Option<Value> {
        Some(match h(rid).as_str() {
            "install" => go(cx, arg(rid), "install"),
            "remove" => go(cx, arg(rid), "remove"),
            "lo" | "copy" => { let o = self.opts.get(argi(rid))?.2.clone(); res_kw(Some(format!("Copied: {}", o)), false, vec![("copy", json!(o))]) }
            "installsel" => {
                let ids = picks(&self.d);
                let chosen: Vec<Value> = apps::gaming_apps().into_iter().filter(|a| ids.contains(&gs(a, "id"))).collect();
                if chosen.is_empty() { return Some(quiet()); }
                if !apps::multilib_enabled() { return Some(toast_quiet("Enable [multilib] in /etc/pacman.conf first, then run: sudo pacman -Syu")); }
                let term = apps::apps_job(&chosen, "install");
                cx.job();
                drop_prefix(&mut self.d, "pick:");
                toast(term_msg(term, &format!("Installing {} package group{}", chosen.len(), if chosen.len() > 1 { "s" } else { "" })))
            }
            "proton" => {
                let t = sys::run_in_terminal(&format!("{}; echo; read -r -p 'Press Enter to close. ' _", tweaks::proton_script(&O::current(&C::load_config()))));
                cx.job();
                toast_quiet(match t { Some(t) => format!("Installing in {}", t), None => "No terminal found".into() })
            }
            "protonplus" => { sys::spawn_detached(&["flatpak".into(), "run".into(), "com.vysp3r.ProtonPlus".into()]); quiet() }
            "mangohud" => toast(apps::write_mangohud_conf().1),
            _ => return None,
        })
    }
}

// ================================================================ Terminal
const SOURCES: [&str; 4] = ["Ones I already have", "Built-in logo", "A new ASCII or text file", "A new image"];
const PROTOCOLS: [(&str, &str); 6] = [("auto", "Automatic"), ("kitty", "Kitty graphics (kitty, ghostty, WezTerm)"), ("kitty-direct", "Kitty graphics, direct"),
    ("sixel", "Sixel (foot, xterm)"), ("chafa", "Text blocks, any terminal"), ("iterm", "iTerm2 graphics")];

pub struct Terminal { d: Map<String, Value>, previews: Map<String, Value>, loading: bool, preset: Option<String>, ascii: String, image: String, busy: bool,
                      existing: Vec<(String, String, String)>, names: Vec<String> }
impl Terminal { pub fn new() -> Self { Terminal { d: Map::new(), previews: Map::new(), loading: false, preset: None, ascii: String::new(), image: String::new(), busy: false, existing: vec![], names: vec![] } } }

fn need(pkg: &str, name: &str, why: &str) -> Value {
    note(&format!("need:{}", pkg), &format!("{} isn't installed", name), why, true, Some(vec![actp(&format!("inst:{}|{}", pkg, name), "Install")]))
}
fn fname(p: &str) -> String { Path::new(p).file_name().map(|x| x.to_string_lossy().into_owned()).unwrap_or_default() }
fn or(s: String, d: &str) -> String { if s.is_empty() { d.into() } else { s } }

impl Terminal {
    fn colours(&self) -> Value {
        sec("Colours", vec![
            switch("follow", "Follow the wallpaper", C::load_config().get("term_colours").map(py::truthy).unwrap_or(false), "Recolours fastfetch's keys and logo text, and Starship's prompt segments", !self.busy),
            info("now", "Recolour now", "Uses the current wallpaper once", vec![("actions", json!([actl("recolour", "Recolour")]))]),
        ], "Fastfetch and Starship take their colours from your wallpaper and change when the wallpaper does. Turning it off puts Starship back as it was.", vec![])
    }
    fn myterm(&self) -> Value {
        sec("My terminal setup", vec![
            info("mt", "Setup", &myterm::describe(), vec![]),
            buttons("mt1", vec![bi("mt_save", "Save this PC's setup", None), bi("mt_export", "Export…", None), bi("mt_import", "Import…", None)]),
            buttons("mt2", vec![bi("mt_undo", "Put my old files back", None), bi("mt_apply", "Apply to this PC", Some("primary"))]),
        ], "Your kitty, fish, Starship, fastfetch and btop look, on any PC: SpaceMono Nerd Font, 80% blurred kitty, Catppuccin powerline prompt, fastfetch boxes. Your current files are backed up before anything changes.", vec![])
    }
    fn fastfetch(&mut self) -> Value {
        let mut rows = vec![];
        let have = T::have("fastfetch");
        if !have { rows.push(need("fastfetch", "fastfetch", "Needed to show a logo in the terminal.")); }
        rows.push(info("ffcur", "In use now", &T::ff_current_logo(), vec![]));
        let (kind, src_now, logo) = T::ff_current_parts();
        if kind == "builtin" { rows.push(mono("ffcurprev", json!(or(T::ff_preview_builtin(&src_now), "(install fastfetch to preview)")), false, None)); }
        self.existing = T::ff_existing();
        let k = py::int(&v(&self.d, "ff_src", json!(if self.existing.is_empty() { 1 } else { 0 })));
        rows.push(choice("ff_src", "Logo from", &strs(&SOURCES), k, "", true, None, None));
        let mut ex_img = false;
        if k == 0 {
            let ei = py::int(&v(&self.d, "ff_ex", json!(0)));
            let labels: Vec<String> = if self.existing.is_empty() { vec!["None found".into()] } else { self.existing.iter().map(|e| e.0.clone()).collect() };
            rows.push(choice("ff_ex", "Your logos and images", &labels, ei, "", true, None, None));
            if !self.existing.is_empty() {
                let (_l, path, ekind) = &self.existing[(ei as usize).min(self.existing.len() - 1)];
                ex_img = ekind == "image";
                rows.push(if ex_img { image("ffexpic", path, 110) } else { mono("ffexprev", json!(or(T::ff_preview_file(path, 24), "(empty file)")), false, None) });
            }
        } else if k == 1 {
            self.names = T::ff_builtin_logos();
            let b = py::int(&v(&self.d, "ff_b", json!(0)));
            let opts = if self.names.is_empty() { vec!["None".to_string()] } else { self.names.clone() };
            rows.push(choice("ff_b", "Logo", &opts, b, "", true, None, None));
            let pv = if have { or(self.names.get(b as usize).map(|n| T::ff_preview_builtin(n)).unwrap_or_default(), "(no preview)") } else { "Install fastfetch to preview".into() };
            rows.push(mono("ffbprev", json!(pv), false, None));
        } else if k == 2 {
            let a = self.ascii.clone();
            rows.push(info("ffa", "ASCII or text file", &if a.is_empty() { "Choose a .txt file with your artwork".into() } else { fname(&a) }, vec![("actions", json!([actl("ff_pick_a", "Choose…")]))]));
            if !a.is_empty() { rows.push(mono("ffaprev", json!(or(T::ff_preview_file(&a, 24), "(empty file)")), false, None)); }
        } else {
            let i = self.image.clone();
            rows.push(info("ffi", "Image", &if i.is_empty() { "PNG, JPG, WebP or GIF. Needs a terminal that shows pictures".into() } else { fname(&i) }, vec![("actions", json!([actl("ff_pick_i", "Choose…")]))]));
            if !i.is_empty() { rows.push(image("ffipic", &i, 140)); }
        }
        if k == 3 || (k == 0 && ex_img) {
            let lt = logo.get("type").map(py::s).unwrap_or_default();
            let pi = PROTOCOLS.iter().position(|p| p.0 == lt).unwrap_or(0);
            rows.push(choice("ff_proto", "Show it with", &PROTOCOLS.iter().map(|p| p.1.to_string()).collect::<Vec<_>>(), py::int(&v(&self.d, "ff_proto", json!(pi))), "", true, None, None));
            let w = logo.get("width").filter(|x| py::truthy(x)).map(py::float).unwrap_or(28.0);
            rows.push(spin("ff_w", "Width", py::float(&v(&self.d, "ff_w", json!(w))), 8.0, 120.0, 2.0, 0, "Characters", true, None));
        }
        let okk = k == 1 || (k == 0 && !self.existing.is_empty()) || (k == 2 && !self.ascii.is_empty()) || (k == 3 && !self.image.is_empty());
        rows.push(buttons("ffb", vec![bi("ff_default", "Default logo", None), bi("try:ff", "Try it in a terminal", None), bie("ff_apply", "Use this logo", Some("primary"), okk)]));
        sec("fastfetch logo", rows, "The picture beside your system info when you run fastfetch.", vec![])
    }
    fn starship(&mut self, cx: &mut Cx) -> Value {
        let mut rows = vec![];
        let have = T::have("starship");
        if !have { rows.push(need("starship", "Starship", "Needed for the prompt styles.")); }
        rows.push(info("stcur", "In use now", &T::starship_current(), vec![]));
        if have {
            for (sh, rc) in T::starship_missing_shells() {
                rows.push(note(&format!("sh:{}", sh), &format!("{} doesn't start Starship", sh), &format!("Only needed if you use {}. Adds the start-up line to {}", sh, rc), false,
                               Some(vec![actp(&format!("st_add:{}", sh), &format!("Add to {}", sh))])));
            }
        }
        let presets = T::starship_presets();
        if !self.preset.as_ref().map(|p| presets.contains(p)).unwrap_or(false) { self.preset = presets.first().cloned(); }
        if !presets.is_empty() && self.previews.is_empty() && !self.loading {
            self.loading = true;
            let ps = presets.clone();
            cx.bg("terminal", move || ps.iter().map(|n| (n.clone(), T::starship_preview(n))).collect::<Vec<_>>(), |p, cx, r| {
                let me = p.as_any().downcast_mut::<Terminal>().unwrap();
                me.previews = r.into_iter().map(|(n, s)| (n, if s.iter().all(|l| l.is_empty()) { json!("(preview needs Starship installed)") } else { json!(s) })).collect();
                me.loading = false;
                cx.dirty("terminal");
            });
        }
        for n in &presets {
            rows.push(option(&format!("st:{}", n), n, Some(n) == self.preset.as_ref(), self.previews.get(n).cloned().unwrap_or(json!("…")), T::starship_note(n)));
        }
        rows.push(buttons("stb", vec![bi("st_file", "Use my own file…", None), bi("try:sh", "Try it in a terminal", None), bie("st_use", "Use this style", Some("primary"), !presets.is_empty())]));
        sec("Starship prompt", rows, "Pick a ready-made style, or use your own starship.toml. A copy of your current file is kept before anything changes.", vec![])
    }
}

fn picked(v: &Value) -> Option<String> { match v { Value::String(s) if !s.is_empty() => Some(s.clone()), _ => None } }

impl Page for Terminal {
    fn reset(&mut self) { self.ascii.clear(); self.image.clear(); }
    crate::page_common!();
    fn sections(&mut self, cx: &mut Cx) -> Vec<Value> { vec![self.colours(), self.myterm(), self.fastfetch(), self.starship(cx)] }

    fn act(&mut self, cx: &mut Cx, rid: &str, value: &Value) -> Option<Value> {
        Some(match h(rid).as_str() {
            "inst" => {
                let (pkg, name) = arg(rid).split_once('|').unwrap_or((arg(rid), arg(rid)));
                let term = apps::apps_job(&[json!({"id": pkg, "name": name, "pkg": pkg})], "install");
                cx.job();
                toast_quiet(term_msg(term, &format!("Installing {}", name)))
            }
            "try" => {
                let cmd = if rid == "try:ff" { "fastfetch" } else { "$SHELL -i" };
                let okk = sys::run_in_terminal(&format!("{}; echo; read -r -p 'Press Enter to close. ' _", cmd)).is_some();
                if okk { quiet() } else { toast_quiet("No terminal found. Install kitty or foot.") }
            }
            "follow" => {
                let want = py::truthy(value);
                self.busy = true;
                cx.bg("terminal", move || T::set_follow_colours(want), |p, cx, r| {
                    p.as_any().downcast_mut::<Terminal>().unwrap().busy = false;
                    cx.toast(r.1);
                    cx.dirty("terminal");
                });
                ok()
            }
            "recolour" => toast_quiet(T::sync_colours().1),
            "mt_save" => toast(myterm::save_from_this_pc().1),
            "mt_export" => match picked(value) { None => pick("mt_export", "Export terminal setup", &["Terminal setup (*.tgz)"], true, "hyprsidius-terminal.tgz", None),
                                                 Some(p) => toast_quiet(myterm::export(&p).1) },
            "mt_import" => match picked(value) { None => pick("mt_import", "Choose a terminal setup file", &["Terminal setup (*.tgz *.tar.gz)"], false, "", None),
                                                 Some(p) => toast(myterm::import_file(&p).1) },
            "mt_undo" => { let (okk, msg) = myterm::restore_backup(); toast_quiet(format!("{}{}", msg, if okk { ". Open a new terminal" } else { "" })) }
            "mt_apply" => toast_quiet(match myterm::apply(&O::current(&C::load_config())) { Some(t) => format!("Applying in {}", t), None => "No terminal found".into() }),
            "ff_pick_a" => match picked(value) { None => pick("ff_pick_a", "Choose an ASCII art file", &["Text (*.txt *.ascii)", "All files (*)"], false, "", None),
                                                 Some(p) => { self.ascii = p; ok() } },
            "ff_pick_i" => match picked(value) { None => pick("ff_pick_i", "Choose an image", &["Images (*.png *.jpg *.jpeg *.webp *.gif)"], false, "", Some(&crate::paths::home().join("Pictures").to_string_lossy())),
                                                 Some(p) => { self.image = p; ok() } },
            "ff_apply" => {
                let k = py::int(&v(&self.d, "ff_src", json!(if self.existing.is_empty() { 1 } else { 0 })));
                let proto = PROTOCOLS[(py::int(&v(&self.d, "ff_proto", json!(0))) as usize).min(5)].0;
                let w = py::int(&v(&self.d, "ff_w", json!(28)));
                let r: Result<(), String> = match k {
                    0 => match self.existing.get(py::int(&v(&self.d, "ff_ex", json!(0))) as usize) {
                        Some((_l, path, kind)) => if kind == "image" { T::ff_logo_image(path, proto, w).map(|_| ()) } else { T::ff_logo_existing(path) },
                        None => Err("nothing chosen".into()) },
                    1 => self.names.get(py::int(&v(&self.d, "ff_b", json!(0))) as usize).map(|n| T::ff_logo_builtin(n).map_err(|e| e.to_string())).unwrap_or(Err("nothing chosen".into())),
                    2 => T::ff_logo_ascii(&self.ascii).map(|_| ()).map_err(|e| e.to_string()),
                    _ => T::ff_logo_image(&self.image, proto, w).map(|_| ()),
                };
                match r { Ok(()) => toast("fastfetch logo saved"), Err(e) => toast_quiet(format!("Couldn't apply: {}", e)) }
            }
            "ff_default" => match T::ff_write_logo(None) { Ok(()) => toast("fastfetch uses its default logo"), Err(e) => toast_quiet(format!("Couldn't apply: {}", e)) },
            "st" => { self.preset = Some(arg(rid).to_string()); ok() }
            "st_add" => toast(T::starship_add_to_shell(arg(rid)).1),
            "st_use" => toast(T::starship_apply_preset(&self.preset.clone().unwrap_or_default()).1),
            "st_file" => match picked(value) { None => pick("st_file", "Choose a starship.toml", &["Starship config (*.toml)"], false, "", None),
                                               Some(p) => toast(T::starship_apply_file(&p).1) },
            _ => return None,
        })
    }
}

// ================================================================ ArtCraft
pub struct ArtCraft { d: Map<String, Value> }
impl ArtCraft { pub fn new() -> Self { ArtCraft { d: Map::new() } } }
impl Page for ArtCraft {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let have = tweaks::artcraft_installed();
        let rows = tweaks::ARTCRAFT_APPS.iter().map(|(fid, name, why)| {
            let inst = have.iter().any(|x| x == fid);
            info(&format!("ac:{}", fid), name, &format!("{}{}", why, if inst { " · installed" } else { "" }),
                 vec![("icon", json!("applications-graphics-symbolic")), ("badge", if inst { json!("Installed") } else { Value::Null }),
                      ("actions", json!([act(&format!("acinst:{}", fid), Some(if inst { "Reinstall" } else { "Install" }), None, if inst { None } else { Some("primary") }, None, true)]))])
        }).collect();
        let mut more = vec![];
        if tweaks::ARTCRAFT_APPS.iter().any(|a| have.iter().any(|x| x == a.0)) { more.push(info("acupd", "Update ArtCraft apps", "", vec![("actions", json!([actl("acupdate", "Update")]))])); }
        more.push(info("acurl", "ArtCraft on Linux", tweaks::ARTCRAFT_URL, vec![("actions", json!([actl("acopen", "Open")]))]));
        vec![sec("ArtCraft", rows, "Open-source creative apps (image, vector, video, PDF and more). The launcher installs and updates the rest. Installed from ArtCraft's own Flatpak repository, for your user only.", vec![]),
             sec0("", more)]
    }
    fn act(&mut self, cx: &mut Cx, rid: &str, _value: &Value) -> Option<Value> {
        Some(match h(rid).as_str() {
            "acinst" => { let okk = tweaks::artcraft_install(&[arg(rid)]).is_some(); cx.job(); toast_quiet(if okk { "Installing in a terminal" } else { "No terminal found" }) }
            "acupdate" => { tweaks::artcraft_update(); cx.job(); quiet() }
            "acopen" => res_kw(None, false, vec![("open_url", json!(tweaks::ARTCRAFT_URL))]),
            _ => return None,
        })
    }
}

// ================================================================ KDE apps
pub struct KdeApps { d: Map<String, Value> }
impl KdeApps { pub fn new() -> Self { KdeApps { d: Map::new() } } }
impl Page for KdeApps {
    crate::page_common!();
    fn sections(&mut self, _cx: &mut Cx) -> Vec<Value> {
        let cur = O::current(&C::load_config());
        let how = if cur == O::BAZZITE { "Flathub for Discord and Spotify, Homebrew for Starship and fastfetch, rpm-ostree for kitty and Helium (those two need a reboot)" }
                  else { "Official repos first, the AUR only for Helium" };
        let rows = kde::KDE_APPS.iter().map(|a| {
            let have = kde::app_installed(a);
            let blocked = a.id == "luciole" && cur == O::BAZZITE;
            check(&format!("k:{}", a.id), a.name, py::truthy(&v(&self.d, &format!("k:{}", a.id), json!(!have && !blocked))),
                  &format!("{}{}", if have { "Installed · " } else { "" }, a.summary), !blocked, None, None)
        }).collect();
        let mut out = vec![sec("Your apps", rows, how, vec![actp("kinstall", "Install selected")])];
        if cur != O::BAZZITE { out.push(asimusic_section()); }
        out
    }
    fn act(&mut self, cx: &mut Cx, rid: &str, _value: &Value) -> Option<Value> {
        if let Some(r) = asimusic_act(cx, rid) { return Some(r); }
        if rid != "kinstall" { return None; }
        let cur = O::current(&C::load_config());
        let ids: Vec<String> = kde::KDE_APPS.iter().filter(|a| {
            let default = !kde::app_installed(a) && !(a.id == "luciole" && cur == O::BAZZITE);
            py::truthy(&v(&self.d, &format!("k:{}", a.id), json!(default)))
        }).map(|a| a.id.to_string()).collect();
        if ids.is_empty() { return Some(toast_quiet("Nothing ticked")); }
        let t = kde::install_apps(&ids, &cur);
        cx.job();
        Some(toast_quiet(match t { Some(t) => format!("Installing in {}", t), None => "No terminal found".into() }))
    }
}
