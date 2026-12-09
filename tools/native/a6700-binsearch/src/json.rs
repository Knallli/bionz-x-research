//! Tiny JSON writer (no dependencies). Output is parsed by the Python CLI, never compared as text.

pub fn s(v: &str) -> String {
    let mut o = String::with_capacity(v.len() + 2);
    o.push('"');
    for c in v.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o.push('"');
    o
}

pub fn hex(v: u64) -> String {
    format!("\"0x{:X}\"", v)
}

pub fn obj(fields: &[(&str, String)]) -> String {
    let body: Vec<String> = fields.iter().map(|(k, v)| format!("{}:{}", s(k), v)).collect();
    format!("{{{}}}", body.join(","))
}

pub fn arr(items: &[String]) -> String {
    format!("[{}]", items.join(","))
}
