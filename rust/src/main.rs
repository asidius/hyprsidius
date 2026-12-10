//! Hyprsidius: set up and tune Omarchy, CachyOS (Hyprland or KDE) and Bazzite.

mod apps;
mod config;
mod ipc;
mod keybinds;
mod mouse;
mod palette;
mod paths;
mod py;
mod rules;
mod sys;
mod wsbehave;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let a: Vec<&str> = args.iter().map(|s| s.as_str()).collect();
    let code = match a.as_slice() {
        ["--version"] => { println!("{}", paths::VERSION); 0 }
        ["--dump-lua"] => { print!("{}", rules::build_lua(&config::load_config(), None)); 0 }
        ["--dump-lua", p] => { print!("{}", rules::build_lua(&config::load_config(), Some(p))); 0 }
        ["--dump-config"] => { println!("{}", serde_json::to_string_pretty(&serde_json::Value::Object(config::load_config())).unwrap()); 0 }
        ["--palette", p] => { println!("{:?}", palette::from_image(p)); 0 }
        ["--rules"] => { rules::sync_rules(&config::load_config(), true); 0 }
        _ => { eprintln!("hyprsidius {}: not ported yet: {:?}", paths::VERSION, a); 2 }
    };
    std::process::exit(code);
}
