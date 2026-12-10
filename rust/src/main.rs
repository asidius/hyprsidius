//! Hyprsidius: set up and tune Omarchy, CachyOS (Hyprland or KDE) and Bazzite.

mod actions;
mod apps;
mod config;
mod hooks;
mod ipc;
mod keybinds;
mod misc;
mod mouse;
mod osdetect;
mod palette;
mod paths;
mod place;
mod py;
mod rules;
mod sys;
mod wsbehave;

use std::time::Duration;

const HELP: &str = "Hyprsidius - set up and tune Omarchy, CachyOS (Hyprland or KDE) and Bazzite.

  hyprsidius --save-active          save the focused window's size and position
  hyprsidius --apply-active         restore the focused window's saved layout
  hyprsidius --scene-save NAME [WS] save floating windows on a workspace as a scene
  hyprsidius --scene-save-current   save the current workspace as a scene
  hyprsidius --scene-restore NAME   restore a scene
  hyprsidius --profile NAME|auto    force a layout profile, or go back to automatic
  hyprsidius --rules                rewrite the generated Hyprland rules and reload
";

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let a: Vec<&str> = args.iter().map(|s| s.as_str()).collect();
    let code = run(&a);
    std::process::exit(code);
}

fn run(a: &[&str]) -> i32 {
    match a {
        ["--version"] => { println!("{}", paths::VERSION); 0 }
        ["--dump-lua"] => { print!("{}", rules::build_lua(&config::load_config(), None)); 0 }
        ["--dump-lua", p] => { print!("{}", rules::build_lua(&config::load_config(), Some(p))); 0 }
        ["--dump-config"] => { println!("{}", serde_json::to_string_pretty(&serde_json::Value::Object(config::load_config())).unwrap()); 0 }
        ["--palette", p] => { println!("{:?}", palette::from_image(p)); 0 }
        ["--detect"] => { let (k, s, w) = osdetect::detect(); println!("{} ({}): {}", k, s, w); 0 }
        ["--rules"] => {
            let c = config::load_config();
            let p = rules::active_profile(&c, None);
            if rules::write_rules(&c, Some(&p)) { ipc::reload(); }
            0
        }
        ["--save-active"] => { actions::save_active(); 0 }
        ["--apply-active"] => { actions::apply_active(); 0 }
        ["--scene-save", name, rest @ ..] => { println!("Saved {} windows", actions::scene_save(name, rest.first().copied())); 0 }
        ["--scene-save-current"] => { actions::scene_save_current(); 0 }
        ["--scene-restore", name] => { actions::scene_restore(name, 30); 0 }
        ["--profile", name] => { actions::set_profile(name); 0 }
        ["--place-workspaces", rest @ ..] => {
            let login = rest.contains(&"--login");
            if login { std::thread::sleep(Duration::from_secs(1)); }
            place::place_workspaces(&config::load_config(), login);
            if login {
                for _ in 0..60 {
                    std::thread::sleep(Duration::from_secs(1));
                    place::tidy_workspaces(&config::load_config(), None);
                }
            }
            0
        }
        ["--x11-primary"] => { std::thread::sleep(Duration::from_secs(2)); if place::set_x11_primary(None) { 0 } else { 1 } }
        ["--ensure-terminal-list"] => {
            let ok = misc::ensure_terminal_list();
            let t = std::fs::read_to_string(misc::terminal_list()).ok().and_then(|t| t.split_whitespace().next().map(String::from));
            println!(":: Terminal for apps that open one: {}", if ok { t.unwrap_or_default() } else { "none found".into() });
            if ok { 0 } else { 1 }
        }
        ["--post-app"] => { rules::sync_rules(&config::load_config(), false); 0 }
        ["--mangohud-conf"] => { let (ok, m) = apps::write_mangohud_conf(); println!("{}", m); if ok { 0 } else { 1 } }
        ["--help"] | ["-h"] => { print!("{}", HELP); 0 }
        _ => { eprintln!("hyprsidius {}: not available in this build yet: {:?}", paths::VERSION, a); 2 }
    }
}
