//! Small pieces of Python behaviour the generated files depend on, reproduced exactly, so the Rust build
//! writes byte-for-byte the same Lua, scripts and commands as the Python one did.

use serde_json::Value;

/// Python's `f"{x:g}"`: six significant digits, trailing zeros dropped, exponent form outside 1e-4..1e6.
pub fn fmt_g(x: f64) -> String {
    if x.is_nan() {
        return "nan".into();
    }
    if x.is_infinite() {
        return if x > 0.0 { "inf".into() } else { "-inf".into() };
    }
    if x == 0.0 {
        return if x.is_sign_negative() { "-0".into() } else { "0".into() };
    }
    let sci = format!("{:.5e}", x); // d.ddddde±x
    let (mant, exp) = sci.split_once('e').unwrap();
    let exp: i32 = exp.parse().unwrap();
    if !(-4..6).contains(&exp) {
        let m = strip_zeros(mant);
        let sign = if exp < 0 { '-' } else { '+' };
        format!("{}e{}{:02}", m, sign, exp.abs())
    } else {
        let decimals = (5 - exp).max(0) as usize;
        strip_zeros(&format!("{:.*}", decimals, x))
    }
}

fn strip_zeros(s: &str) -> String {
    if s.contains('.') {
        s.trim_end_matches('0').trim_end_matches('.').to_string()
    } else {
        s.to_string()
    }
}

/// Python's `str(float)`/`repr` is not needed; core's `_num`: whole numbers without a point, else `:g`.
pub fn num(v: &Value) -> String {
    let f = float(v);
    if f == f.trunc() && f.is_finite() {
        format!("{}", f as i64)
    } else {
        fmt_g(f)
    }
}

/// `float(v)` for JSON values: numbers, numeric strings, booleans.
pub fn float(v: &Value) -> f64 {
    match v {
        Value::Number(n) => n.as_f64().unwrap_or(0.0),
        Value::String(s) => s.trim().parse().unwrap_or(0.0),
        Value::Bool(b) => *b as i64 as f64,
        _ => 0.0,
    }
}

/// `int(v)`: numbers truncated, strings parsed.
pub fn int(v: &Value) -> i64 {
    match v {
        Value::Number(n) => n.as_i64().unwrap_or_else(|| n.as_f64().unwrap_or(0.0).trunc() as i64),
        Value::String(s) => s.trim().parse::<i64>().unwrap_or_else(|_| s.trim().parse::<f64>().unwrap_or(0.0) as i64),
        Value::Bool(b) => *b as i64,
        _ => 0,
    }
}

/// Python truthiness.
pub fn truthy(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Number(n) => n.as_f64().map(|f| f != 0.0).unwrap_or(false),
        Value::String(s) => !s.is_empty(),
        Value::Array(a) => !a.is_empty(),
        Value::Object(o) => !o.is_empty(),
    }
}

/// `str(v)` for JSON values (as Python would print them).
pub fn s(v: &Value) -> String {
    match v {
        Value::Null => "None".into(),
        Value::Bool(b) => if *b { "True".into() } else { "False".into() },
        Value::Number(n) => {
            if let Some(i) = n.as_i64() {
                i.to_string()
            } else {
                py_float_str(n.as_f64().unwrap_or(0.0))
            }
        }
        Value::String(t) => t.clone(),
        other => other.to_string(),
    }
}

/// Python's `str(float)`: shortest repr, always with a point or exponent.
pub fn py_float_str(f: f64) -> String {
    if f.is_finite() && f == f.trunc() && f.abs() < 1e16 {
        return format!("{:.1}", f);
    }
    let r = format!("{}", f);
    if r.contains('e') || r.contains('.') { r } else { format!("{}.0", r) }
}

/// `lua_q`: a Lua string literal, with control characters turned into spaces.
pub fn lua_q(v: &str) -> String {
    let mut t = String::with_capacity(v.len() + 2);
    t.push('"');
    for ch in v.chars() {
        match ch {
            '\\' => t.push_str("\\\\"),
            '"' => t.push_str("\\\""),
            c if (c as u32) < 32 || c as u32 == 127 => t.push(' '),
            c => t.push(c),
        }
    }
    t.push('"');
    t
}

/// Python 3.7+ `re.escape`.
pub fn re_escape(v: &str) -> String {
    let mut t = String::with_capacity(v.len());
    for ch in v.chars() {
        if "()[]{}?*+-|^$\\.&~# \t\n\r\u{0b}\u{0c}".contains(ch) {
            t.push('\\');
        }
        t.push(ch);
    }
    t
}

/// `shlex.quote`.
pub fn shquote(v: &str) -> String {
    if v.is_empty() {
        return "''".into();
    }
    if v.chars().all(|c| c.is_ascii_alphanumeric() || "_@%+=:,./-".contains(c)) {
        return v.into();
    }
    format!("'{}'", v.replace('\'', "'\"'\"'"))
}

/// `str.isdigit()` (ASCII digits are all Hyprsidius ever meets).
pub fn isdigit(v: &str) -> bool {
    !v.is_empty() && v.chars().all(|c| c.is_ascii_digit())
}

/// An 8-character random id, like `uuid.uuid4().hex[:8]`.
pub fn short_id() -> String {
    let mut b = [0u8; 4];
    if let Ok(mut f) = std::fs::File::open("/dev/urandom") {
        use std::io::Read;
        let _ = f.read_exact(&mut b);
    } else {
        let n = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0);
        b = (n as u32).to_le_bytes();
    }
    b.iter().map(|x| format!("{:02x}", x)).collect()
}

/// Python's round(x) (ties to even) as an int.
pub fn round0(x: f64) -> i64 { x.round_ties_even() as i64 }
/// Python's round(x, 1).
pub fn round1(x: f64) -> f64 { round_n(x, 1) }
/// Python's round(x, n).
pub fn round_n(x: f64, n: i32) -> f64 {
    let p = 10f64.powi(n);
    let r = (x * p).round_ties_even() / p;
    // go through the shortest decimal form so 0.1 + 0.2 style noise doesn't leak
    format!("{:.*}", n as usize, r).parse().unwrap_or(r)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn g_format() {
        for (x, want) in [(0.6, "0.6"), (1.0, "1"), (0.75, "0.75"), (1e-5, "1e-05"), (123456.0, "123456"),
                          (1234567.0, "1.23457e+06"), (0.1234567, "0.123457"), (-2.5, "-2.5"), (0.0001, "0.0001")] {
            assert_eq!(fmt_g(x), want, "{x}");
        }
    }
    #[test]
    fn quoting() {
        assert_eq!(shquote("a b"), "'a b'");
        assert_eq!(shquote("/usr/bin/x"), "/usr/bin/x");
        assert_eq!(shquote("it's"), "'it'\"'\"'s'");
        assert_eq!(re_escape("a.b-c d"), "a\\.b\\-c\\ d");
        assert_eq!(lua_q("a\"b\\c\nd"), "\"a\\\"b\\\\c d\"");
    }
}
