//! AsiMusic on Arch-based Linux: YouTube Music in its own Chromium window and profile. Chromium, because Google
//! sign-in with a passkey doesn't work in the WebKit view a native build would use. It also gives media keys (MPRIS).

use crate::{paths, py::shquote, sys};

/// Chromium's app id for this window, so docks and bars match it to the launcher's name and icon.
const ID: &str = "chrome-music.youtube.com__-Default";

fn data() -> std::path::PathBuf { std::env::var_os("XDG_DATA_HOME").map(Into::into).unwrap_or_else(|| paths::home().join(".local/share")) }
fn desktop() -> std::path::PathBuf { data().join(format!("applications/{}.desktop", ID)) }

pub fn installed() -> bool { desktop().exists() && sys::which("chromium").is_some() }

fn entry(profile: &str) -> String {
    format!("[Desktop Entry]\nType=Application\nName=AsiMusic\nComment=YouTube Music\nIcon=asimusic\nCategories=AudioVideo;Audio;\nTerminal=false\n\
             StartupWMClass={ID}\nExec=chromium \"--user-data-dir={profile}\" --app=https://music.youtube.com --no-first-run --no-default-browser-check\n")
}

/// Writes the launcher and icon; installs Chromium in a terminal first if it isn't there. Returns what to tell the user.
pub fn install() -> (bool, String) {
    let icon = data().join("icons/hicolor/256x256/apps/asimusic.png");
    let write = || -> std::io::Result<()> {
        for f in [&icon, &desktop()] { std::fs::create_dir_all(f.parent().unwrap())?; }
        std::fs::copy(paths::app_dir().join("icons/asimusic.png"), &icon)?;
        std::fs::write(desktop(), entry(&data().join("asimusic").to_string_lossy()))
    };
    if write().is_err() { return (false, "Couldn't write AsiMusic's launcher".into()); }
    if sys::which("chromium").is_some() { return (true, "AsiMusic is in your app launcher".into()); }
    let body = "sudo pacman -S --needed --noconfirm chromium; echo; read -r -p 'Done. Press Enter to close. ' _";
    match sys::run_in_terminal(body) {
        Some(_) => (true, "Installing Chromium in the terminal. AsiMusic opens from your launcher after that".into()),
        None => (false, "No terminal found. Install the chromium package first".into()),
    }
}

/// Removes the launcher and AsiMusic's own profile (the sign-in). Chromium stays.
pub fn remove() {
    let _ = std::fs::remove_file(desktop());
    let _ = std::fs::remove_dir_all(data().join("asimusic"));
}

pub fn open() { sys::run_ok(&["sh", "-c", &format!("setsid -f gtk-launch {} >/dev/null 2>&1", shquote(ID))]); }
