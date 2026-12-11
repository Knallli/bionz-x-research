//! a6700-decomp: decompile functions through the read-only `force_decompile` endpoint of the Ghidra
//! servers and save one `.c` file per function (F-200). Build: `cargo build --release`; test: `cargo test`.
//!
//!   a6700-decomp ADDR... [--out DIR] [--ports 8093,8091,8089,8090] [--host 127.0.0.1] [--program P] [--print]
//! (`--program` is needed on port 8089, which has many programs open.)
//!
//! Each address is asked of the ports in order (default: the derived project on 8093 first, because it
//! carries the annotation ledger, then the shared servers); the first server that has a function there
//! wins. The result names the port, function and file, or the reason each server refused. Servers must be
//! running (`python -m tools.research.ghidra_mcp status --all`); the tool never starts or modifies one.
use std::{env, fs, io::{Read, Write}, net::TcpStream, path::PathBuf, process::exit, time::Duration};

/// Value of the JSON string field `key` at the top level of `body` (unescaped), if present.
fn json_str(body: &str, key: &str) -> Option<String> {
    let pat = format!("\"{key}\":\"");
    let start = body.find(&pat)? + pat.len();
    let mut out = String::new();
    let mut it = body[start..].chars();
    while let Some(c) = it.next() {
        match c {
            '"' => return Some(out),
            '\\' => match it.next()? {
                'n' => out.push('\n'),
                'r' => out.push('\r'),
                't' => out.push('\t'),
                '"' => out.push('"'),
                '\\' => out.push('\\'),
                '/' => out.push('/'),
                'u' => {
                    let h: String = it.by_ref().take(4).collect();
                    out.push(char::from_u32(u32::from_str_radix(&h, 16).ok()?).unwrap_or('?'));
                }
                o => out.push(o),
            },
            c => out.push(c),
        }
    }
    None
}

fn http_get(host: &str, port: u16, path: &str) -> Result<String, String> {
    let mut s = TcpStream::connect((host, port)).map_err(|e| format!("port {port}: not reachable ({e})"))?;
    s.set_read_timeout(Some(Duration::from_secs(120))).ok();
    write!(s, "GET {path} HTTP/1.0\r\nHost: {host}\r\nConnection: close\r\n\r\n").map_err(|e| e.to_string())?;
    let mut buf = Vec::new();
    s.read_to_end(&mut buf).map_err(|e| format!("port {port}: {e}"))?;
    let text = String::from_utf8_lossy(&buf).into_owned();
    Ok(text.split_once("\r\n\r\n").map(|x| x.1.to_string()).unwrap_or(text))
}

/// Ok((function name, code)) or the server's refusal.
fn decompile(host: &str, port: u16, addr: &str, program: &str) -> Result<(String, String), String> {
    let body = http_get(host, port, &format!("/force_decompile?address={addr}{}", if program.is_empty() { String::new() } else { format!("&program={program}") }))?;
    if let Some(e) = json_str(&body, "error") { return Err(format!("port {port}: {e}")); }
    match (json_str(&body, "decompiled"), json_str(&body, "name")) {
        (Some(c), n) => Ok((n.unwrap_or_else(|| "function".into()), c)),
        _ => Err(format!("port {port}: no decompiled text in the reply")),
    }
}

fn safe(n: &str) -> String { n.chars().map(|c| if c.is_ascii_alphanumeric() || c == '_' { c } else { '_' }).collect() }

fn main() {
    let mut addrs = vec![];
    let (mut out, mut host, mut print) = (PathBuf::from("."), "127.0.0.1".to_string(), false);
    let mut program = String::new();
    let mut ports: Vec<u16> = vec![8093, 8091, 8089, 8090];
    let mut it = env::args().skip(1);
    while let Some(a) = it.next() {
        match a.as_str() {
            "--out" => out = PathBuf::from(it.next().unwrap_or_default()),
            "--host" => host = it.next().unwrap_or_default(),
            "--print" => print = true,
            "--program" => program = it.next().unwrap_or_default(),
            "--ports" => ports = it.next().unwrap_or_default().split(',').filter_map(|p| p.parse().ok()).collect(),
            _ => addrs.push(a),
        }
    }
    if addrs.is_empty() || ports.is_empty() {
        eprintln!("usage: a6700-decomp ADDR... [--out DIR] [--ports 8093,8091,8089,8090] [--host H] [--program P] [--print]");
        exit(2);
    }
    if !print { fs::create_dir_all(&out).unwrap_or_else(|e| { eprintln!("{}: {e}", out.display()); exit(2) }); }
    let mut failed = 0;
    for a in &addrs {
        let mut why = vec![];
        let mut done = false;
        for &p in &ports {
            match decompile(&host, p, a, &program) {
                Ok((name, code)) => {
                    if print { println!("// {a} {name} (port {p})\n{code}"); }
                    else {
                        let f = out.join(format!("{}_{}.c", a.trim_start_matches("0x").to_lowercase(), safe(&name)));
                        fs::write(&f, code).unwrap_or_else(|e| { eprintln!("{}: {e}", f.display()); exit(2) });
                        println!("{a} {name} port {p} -> {}", f.display());
                    }
                    done = true;
                    break;
                }
                Err(e) => why.push(e),
            }
        }
        if !done { failed += 1; println!("{a}: no server has a function there: {}", why.join("; ")); }
    }
    if failed > 0 { exit(1); }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{io::BufRead, net::TcpListener, thread};

    #[test]
    fn json_string_unescapes() {
        let b = r#"{"name":"f","decompiled":"a\nb \"q\" A \\x"}"#;
        assert_eq!(json_str(b, "decompiled").unwrap(), "a\nb \"q\" A \\x");
        assert_eq!(json_str(b, "name").unwrap(), "f");
        assert!(json_str(b, "error").is_none());
    }

    fn serve(reply: &'static str) -> u16 {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = l.local_addr().unwrap().port();
        thread::spawn(move || {
            let (mut s, _) = l.accept().unwrap();
            let mut line = String::new();
            std::io::BufReader::new(s.try_clone().unwrap()).read_line(&mut line).unwrap();
            assert!(line.contains("/force_decompile?address=0x10"));
            write!(s, "HTTP/1.0 200 OK\r\n\r\n{reply}").unwrap();
        });
        port
    }

    #[test]
    fn decompile_reads_reply_and_error() {
        let p = serve(r#"{"status":"success","name":"VDF_X","decompiled":"void f(void){}"}"#);
        assert_eq!(decompile("127.0.0.1", p, "0x10", "").unwrap(), ("VDF_X".into(), "void f(void){}".into()));
        let p = serve(r#"{"error":"Function not found: '0x10'"}"#);
        assert!(decompile("127.0.0.1", p, "0x10", "").unwrap_err().contains("Function not found"));
    }
}
