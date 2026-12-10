//! The accent colour: from the current Omarchy theme when it's a real colour that stands out, else Hyprsidius's own.

/// (accent, text on accent)
pub fn colours() -> (String, String) {
    let def = ("#7aa2f7".to_string(), "#0d0e12".to_string());
    let f = crate::paths::home().join(".config/omarchy/current/theme/colors.toml");
    let Ok(t) = std::fs::read_to_string(f) else { return def };
    let re = regex::Regex::new(r#"(?m)^\s*accent\s*=\s*"([^"]+)""#).unwrap();
    let Some(v) = re.captures(&t).map(|c| c[1].to_string()) else { return def };
    let Some(h) = regex::Regex::new(r"#?([0-9a-fA-F]{6})").unwrap().captures(&v).map(|c| c[1].to_lowercase()) else { return def };
    let p = |i: usize| u8::from_str_radix(&h[i..i + 2], 16).unwrap_or(0) as f64 / 255.0;
    let (r, g, b) = (p(0), p(2), p(4));
    let mx = r.max(g).max(b);
    let mn = r.min(g).min(b);
    let sat = if mx == 0.0 { 0.0 } else { (mx - mn) / mx };
    if sat > 0.25 && mx > 0.45 {
        let lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
        return (format!("#{}", h), if lum > 0.45 { "#0d0e12".into() } else { "#ffffff".into() });
    }
    def
}
