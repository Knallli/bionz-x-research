//! a6700-linklog: pick the link/OSAL model lines of a run that name one queue id and/or one length, with
//! the epoch of each line (F-205). Build: `cargo build --release`; test: `cargo test`.
//!
//!   a6700-linklog PATH... [--queue 0x80C2019F] [--len 0x10] [--epoch A..B] [--ext out,log,txt]
//!
//! PATH is a log file or a run folder (searched recursively for `--ext` files, default out,log,txt).
//! The match is format-agnostic because the machine models log in several shapes: a queue id matches as a
//! whole hex token with or without `0x` (any case); `--len N` matches `len 0xN`, `len=N`, `len:N`
//! (`0x` prefix = hex, otherwise decimal). The epoch of a line is the number after `epoch` on the line, else
//! the last `epoch` number seen earlier in the same file (shown as `~N`); lines before any epoch have none
//! and are dropped when `--epoch` is given. Output: `file:line: [epoch] text`.
use std::{env, fs, path::{Path, PathBuf}, process::exit};

fn is_hex(c: u8) -> bool { c.is_ascii_hexdigit() }

/// True when `line` holds `id` as a whole hex token (optional 0x, any case, leading zeros ignored).
fn has_queue(line: &str, id: u64) -> bool {
    let l = line.to_ascii_lowercase();
    let b = l.as_bytes();
    let mut i = 0;
    while i < b.len() {
        if is_hex(b[i]) && (i == 0 || !(is_hex(b[i - 1]) || b[i - 1].is_ascii_alphanumeric() && b[i - 1] != b'x' || b[i - 1] == b'_')) {
            let mut j = i;
            while j < b.len() && is_hex(b[j]) { j += 1; }
            let after_ok = j >= b.len() || !(b[j].is_ascii_alphanumeric() || b[j] == b'_');
            let tok = &l[i..j];
            if after_ok && u64::from_str_radix(tok, 16).ok() == Some(id) && (tok.len() >= 4 || id < 16) { return true; }
            i = j;
        } else { i += 1; }
    }
    false
}

fn parse_num(s: &str) -> Option<u64> {
    match s.strip_prefix("0x").or_else(|| s.strip_prefix("0X")) {
        Some(h) => u64::from_str_radix(h, 16).ok(),
        None => s.parse().ok(),
    }
}

fn has_len(line: &str, n: u64) -> bool {
    let l = line.to_ascii_lowercase();
    let mut rest = l.as_str();
    while let Some(p) = rest.find("len") {
        let t = rest[p + 3..].trim_start_matches(|c| c == ' ' || c == '=' || c == ':');
        let tok: String = t.chars().take_while(|c| c.is_ascii_alphanumeric()).collect();
        if parse_num(&tok) == Some(n) { return true; }
        rest = &rest[p + 3..];
    }
    false
}

fn line_epoch(line: &str) -> Option<u64> {
    let l = line.to_ascii_lowercase();
    let p = l.find("epoch")?;
    let t = l[p + 5..].trim_start_matches(|c: char| c == ' ' || c == '=' || c == ':');
    let d: String = t.chars().take_while(|c| c.is_ascii_digit()).collect();
    d.parse().ok()
}

struct Filter { queue: Option<u64>, len: Option<u64>, epoch: Option<(u64, u64)> }

fn scan(name: &str, text: &str, f: &Filter) -> Vec<String> {
    let mut out = vec![];
    let mut cur: Option<u64> = None;
    for (n, line) in text.lines().enumerate() {
        let own = line_epoch(line);
        if own.is_some() { cur = own; }
        let ep = own.or(cur);
        if f.queue.map_or(false, |q| !has_queue(line, q)) { continue; }
        if f.len.map_or(false, |l| !has_len(line, l)) { continue; }
        if let Some((a, b)) = f.epoch { if !ep.map_or(false, |e| e >= a && e <= b) { continue; } }
        let tag = match (own, ep) { (Some(e), _) => format!("{e}"), (None, Some(e)) => format!("~{e}"), _ => "-".into() };
        out.push(format!("{name}:{}: [{tag}] {}", n + 1, line.trim_end()));
    }
    out
}

fn walk(p: &Path, exts: &[String], out: &mut Vec<PathBuf>) {
    if p.is_dir() {
        if let Ok(rd) = fs::read_dir(p) {
            let mut v: Vec<_> = rd.filter_map(|e| e.ok()).map(|e| e.path()).collect();
            v.sort();
            for c in v { walk(&c, exts, out); }
        }
    } else if p.extension().and_then(|e| e.to_str()).map_or(false, |e| exts.iter().any(|x| x == e)) { out.push(p.to_path_buf()); }
}

fn main() {
    let (mut paths, mut f) = (vec![], Filter { queue: None, len: None, epoch: None });
    let mut exts: Vec<String> = vec!["out".into(), "log".into(), "txt".into()];
    let mut it = env::args().skip(1);
    let die = |m: &str| -> ! { eprintln!("a6700-linklog: {m}"); exit(2) };
    while let Some(a) = it.next() {
        match a.as_str() {
            "--queue" => f.queue = Some(it.next().and_then(|s| parse_num(&s).or_else(|| u64::from_str_radix(&s, 16).ok())).unwrap_or_else(|| die("--queue needs a number"))),
            "--len" => f.len = Some(it.next().and_then(|s| parse_num(&s)).unwrap_or_else(|| die("--len needs a number"))),
            "--epoch" => {
                let s = it.next().unwrap_or_default();
                let (a, b) = s.split_once("..").unwrap_or_else(|| die("--epoch needs A..B"));
                f.epoch = Some((a.parse().unwrap_or_else(|_| die("--epoch A")), b.parse().unwrap_or_else(|_| die("--epoch B"))));
            }
            "--ext" => exts = it.next().unwrap_or_default().split(',').map(String::from).collect(),
            _ => paths.push(PathBuf::from(a)),
        }
    }
    if paths.is_empty() || (f.queue.is_none() && f.len.is_none() && f.epoch.is_none()) {
        die("usage: a6700-linklog PATH... [--queue ID] [--len N] [--epoch A..B] [--ext out,log,txt]");
    }
    let mut files = vec![];
    for p in &paths {
        if !p.exists() { die(&format!("{}: no such file or folder", p.display())); }
        walk(p, &exts, &mut files);
    }
    let (mut hits, mut scanned) = (0, 0);
    for fp in &files {
        let Ok(bytes) = fs::read(fp) else { continue };
        scanned += 1;
        for l in scan(&fp.display().to_string(), &String::from_utf8_lossy(&bytes), &f) { println!("{l}"); hits += 1; }
    }
    eprintln!("{hits} line(s) in {scanned} file(s)");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn queue_matches_whole_token_only() {
        assert!(has_queue("send dst 0x80C2019F len 0x10", 0x80C2019F));
        assert!(has_queue("src=80c2019f", 0x80C2019F));
        assert!(!has_queue("x 0x80C2019F1", 0x80C2019F));
        assert!(!has_queue("0x180C2019F", 0x80C2019F));
    }

    #[test]
    fn len_forms() {
        assert!(has_len("msg len 0x10 x", 16));
        assert!(has_len("msg len=16", 16));
        assert!(has_len("LEN:0x10", 16));
        assert!(!has_len("len 0x100", 16));
    }

    #[test]
    fn epoch_carries_forward_and_filters() {
        let t = "epoch 35000 tick\nq 0x80C2019F len 0x10\nepoch=35020\nq 0x80C2019F len 0x18\nq 0x80C2019F len 0x10 epoch 36000";
        let f = Filter { queue: Some(0x80C2019F), len: Some(16), epoch: Some((34000, 35010)) };
        let r = scan("f", t, &f);
        assert_eq!(r.len(), 1);
        assert!(r[0].starts_with("f:2: [~35000]"));
        let f = Filter { queue: Some(0x80C2019F), len: None, epoch: Some((35020, 36000)) };
        assert_eq!(scan("f", t, &f).len(), 2);
    }
}
