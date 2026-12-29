//! 'My terminal setup': your kitty, fish, Starship, fastfetch and btop look, saved and applied on any PC.

use crate::paths;
use crate::py::shquote;
use crate::sys;
use regex::Regex;
use std::path::{Path, PathBuf};

fn bundled() -> PathBuf { paths::app_dir().join("themes/my-terminal/config") }
fn saved() -> PathBuf { paths::config_dir().join("terminal-profile/config") }
fn backups() -> PathBuf { paths::config_dir().join("terminal-backups") }
const FONT: &str = "SpaceMono Nerd Font";
const PARTS: [&str; 8] = ["fish/config.fish", "fish/conf.d", "fish/functions", "starship.toml", "kitty", "fastfetch", "btop/btop.conf", "btop/themes"];

fn date(fmt: &str) -> String { sys::run_out(&["date", fmt]).unwrap_or_default().trim().to_string() }

pub fn source() -> PathBuf {
    let s = saved();
    if s.exists() && std::fs::read_dir(&s).map(|mut r| r.next().is_some()).unwrap_or(false) { s } else { bundled() }
}

pub fn describe() -> String {
    if source() == saved() {
        let when = sys::run_out(&["date", "-r", &saved().parent().unwrap().join("saved").to_string_lossy(), "+%d %b %Y, %H:%M"])
            .map(|s| s.trim().to_string()).filter(|s| !s.is_empty()).unwrap_or_else(|| "earlier".into());
        return format!("Saved from a PC on {} (includes your logos and pictures)", when);
    }
    "Your setup as built into Hyprsidius, logos included".into()
}

fn copy_tree(src: &Path, dst: &Path) {
    if src.is_dir() {
        for f in crate::wsbehave::rglob(src, "") {
            let n = f.file_name().unwrap().to_string_lossy();
            if n.ends_with(".hyprsidius-bak") || n.ends_with(".bak") || n.ends_with('~') { continue; }
            let out = dst.join(f.strip_prefix(src).unwrap());
            let _ = std::fs::create_dir_all(out.parent().unwrap());
            let _ = std::fs::copy(&f, &out);
        }
    } else if src.is_file() {
        let _ = std::fs::create_dir_all(dst.parent().unwrap());
        let _ = std::fs::copy(src, dst);
    }
}

pub fn save_from_this_pc() -> (bool, String) {
    let s = saved();
    let _ = std::fs::remove_dir_all(&s);
    let _ = std::fs::create_dir_all(&s);
    let mut n = 0;
    for part in PARTS {
        let src = paths::xdg_config().join(part);
        if src.exists() { copy_tree(&src, &s.join(part)); n += 1; }
    }
    let _ = std::fs::write(s.parent().unwrap().join("saved"), date("+%Y-%m-%d %H:%M:%S") + "\n");
    if n > 0 { (true, "Saved this PC's terminal setup".into()) } else { (false, "No terminal configs found on this PC".into()) }
}

pub fn export(path: &str) -> (bool, String) {
    let src = source();
    let ok = sys::run_ok(&["tar", "-czf", path, "-C", &src.parent().unwrap().to_string_lossy(), "--transform",
                           &format!("s,^{},config,", src.file_name().unwrap().to_string_lossy()), &src.file_name().unwrap().to_string_lossy()]);
    if ok { (true, format!("Exported to {}", Path::new(path).file_name().unwrap().to_string_lossy())) } else { (false, "Couldn't write that file".into()) }
}

pub fn import_file(path: &str) -> (bool, String) {
    let Some(list) = sys::run_out(&["tar", "-tvf", path]) else { return (false, "Not a Hyprsidius terminal setup file".into()) };
    if list.trim().is_empty() { return (false, "Not a Hyprsidius terminal setup file".into()); }
    let Some(plain) = sys::run_out(&["tar", "-tf", path]) else { return (false, "Not a Hyprsidius terminal setup file".into()) };
    let mut files = 0;
    let mut names = vec![];
    // the long listing gives each entry's type, the plain one its whole name (spaces included)
    for (l, name) in list.lines().zip(plain.lines()) {
        let kind = l.chars().next().unwrap_or('?');
        let name = name.to_string();
        let ok = (kind == '-' || kind == 'd') && name.starts_with("config") && !name.starts_with('/') && !name.split('/').any(|p| p == "..");
        if !ok { continue; }
        if kind == '-' { files += 1; }
        names.push(name);
    }
    if files == 0 { return (false, "That file has no terminal setup in it".into()); }
    let s = saved();
    let _ = std::fs::remove_dir_all(&s);
    let _ = std::fs::create_dir_all(s.parent().unwrap());
    let mut a: Vec<String> = vec!["tar".into(), "-xf".into(), path.into(), "-C".into(), s.parent().unwrap().to_string_lossy().into_owned(), "--no-same-owner".into(), "--".into()];
    a.extend(names);
    let av: Vec<&str> = a.iter().map(|x| x.as_str()).collect();
    if !sys::run_ok(&av) { return (false, "Couldn't read that file".into()); }
    let _ = std::fs::write(s.parent().unwrap().join("saved"), date("+%Y-%m-%d %H:%M:%S") + "\n");
    (true, "Setup loaded. Press Apply to use it on this PC".into())
}

/// After copying: make the setup work on this PC (missing fish, logo, btop theme).
pub fn fixup() {
    let xc = paths::xdg_config();
    let k = xc.join("kitty/kitty.conf");
    if let Ok(t) = std::fs::read_to_string(&k) {
        let fish = sys::which("fish").map(|p| p.to_string_lossy().into_owned())
            .or_else(|| Path::new("/home/linuxbrew/.linuxbrew/bin/fish").exists().then(|| "/home/linuxbrew/.linuxbrew/bin/fish".to_string()));
        let rep = match fish { Some(f) => format!("shell {}", f), None => "shell .".into() };
        let t = Regex::new(r"(?m)^shell\s+\S+.*$").unwrap().replace_all(&t, rep.as_str()).into_owned();
        let _ = std::fs::write(&k, t);
    }
    if xc.join("fastfetch/config.jsonc").exists() {
        if let Some(serde_json::Value::Object(logo)) = crate::terminal::ff_config().get("logo") {
            let src = logo.get("source").map(crate::py::s).unwrap_or_default();
            let p = if let Some(r) = src.strip_prefix("~/") { paths::home().join(r) } else { PathBuf::from(&src) };
            if !src.is_empty() && (src.contains('/') || src.contains('.')) && !p.exists() { let _ = crate::terminal::ff_write_logo(None); }
        }
    }
    let b = xc.join("btop/btop.conf");
    if let Ok(t) = std::fs::read_to_string(&b) {
        if let Some(m) = Regex::new(r#"(?m)^color_theme\s*=\s*"([^"]*)""#).unwrap().captures(&t) {
            let th = m[1].to_string();
            if th != "Default" && th != "TTY" && !xc.join(format!("btop/themes/{}.theme", th)).exists() {
                let _ = std::fs::write(&b, t.replace(&m[0], "color_theme = \"Default\""));
            }
        }
    }
}

pub fn apply_script(os: &str) -> String {
    let src = source();
    let bk = backups().join(date("+%Y%m%d-%H%M%S"));
    let hs = shquote(&paths::bin().to_string_lossy());
    let pm = crate::osdetect::pkg_manager();
    let xc = paths::xdg_config();
    let q = |p: &Path| shquote(&p.to_string_lossy());
    let mut out: Vec<String> = vec!["set -u".into(), "say(){ printf '\\n\\033[1;97m:: %s\\033[0m\\n' \"$*\"; }".into(),
        "warn(){ printf '\\033[1;33m  !!\\033[0m %s\\n' \"$*\"; }".into(), "say 'Programs and font'".into()];
    if pm == "pacman" {
        out.push("sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm fish starship fastfetch kitty btop ttf-space-mono-nerd || warn 'some packages failed'".into());
    } else {
        if os == crate::osdetect::BAZZITE || pm == "rpm-ostree" {
            out.extend(["BREW=\"$(command -v brew || echo /home/linuxbrew/.linuxbrew/bin/brew)\"".into(),
                "[ -x \"$BREW\" ] && { for p in fish starship fastfetch btop; do command -v $p >/dev/null || \"$BREW\" install $p; done; } || warn \"Homebrew missing: install fish, starship, fastfetch yourself\"".into(),
                "command -v kitty >/dev/null || warn 'kitty is missing: install it from the Apps page (needs a reboot on Bazzite)'".into()]);
        } else if pm == "dnf" {
            out.push("sudo dnf install -y fish starship fastfetch kitty btop || warn 'some packages failed'".into());
        }
        out.push(format!("fc-list | grep -qi {} || {{ d=\"$HOME/.local/share/fonts/NerdFonts/SpaceMono\"; mkdir -p \"$d\"; t=\"$(mktemp)\"; curl -fsSL https://github.com/ryanoasis/nerd-fonts/releases/latest/download/SpaceMono.tar.xz -o \"$t\" && tar -xJf \"$t\" -C \"$d\" && fc-cache -f \"$d\" >/dev/null; rm -f \"$t\"; }}", shquote(FONT)));
    }
    out.extend(["say 'Backing up your current files'".into(), format!("mkdir -p {}", q(&bk))]);
    for part in PARTS {
        let p = xc.join(part);
        out.push(format!("[ -e {} ] && mkdir -p {} && cp -rL {} {}", q(&p), q(bk.join(part).parent().unwrap()), q(&p), q(&bk.join(part))));
    }
    out.extend([format!("echo '  kept in {}'", bk.to_string_lossy()), "say 'Applying your setup'".into(),
        format!("rm -f {} {}", q(&xc.join("fish/conf.d/noirglass.fish")), q(&xc.join("fish/conf.d/blackice.fish"))),
        format!("cp -r --remove-destination {}/. {}/", q(&src), q(&xc)),
        format!("{} --myterm-fixup || warn 'adjusting for this PC failed'", hs),
        "command -v fish >/dev/null && fish -c 'set -U fish_greeting \"\"' 2>/dev/null".into(),
        format!("{} --mangohud-conf >/dev/null 2>&1", hs),
        "say 'Done. Open a new kitty window to see it.'".into()]);
    out.join("\n") + "\n"
}

pub fn apply(os: &str) -> Option<String> {
    let p = paths::home().join(".cache/hyprsidius/my-terminal.sh");
    let _ = std::fs::create_dir_all(p.parent().unwrap());
    let _ = std::fs::write(&p, apply_script(os));
    sys::run_in_terminal(&format!("bash {}; echo; read -r -p 'Press Enter to close. ' _", shquote(&p.to_string_lossy())))
}

pub fn restore_backup() -> (bool, String) {
    let mut v: Vec<PathBuf> = std::fs::read_dir(backups()).map(|r| r.flatten().map(|e| e.path()).filter(|p| p.is_dir()).collect()).unwrap_or_default();
    v.sort();
    let Some(b) = v.last() else { return (false, "No backup yet".into()) };
    for f in crate::wsbehave::rglob(b, "") {
        let dst = paths::xdg_config().join(f.strip_prefix(b).unwrap());
        let _ = std::fs::create_dir_all(dst.parent().unwrap());
        let _ = std::fs::copy(&f, &dst);
    }
    (true, format!("Put back the files from {}", b.file_name().unwrap().to_string_lossy()))
}
