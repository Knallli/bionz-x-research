//! Tabulate one label of a `pc_gate_trace` log (`pc_gates.log`, plain or `.gz`) in one stream.
//!
//! Usage: a6700-gatelog LABEL [LOG|-]   (tabulate; JSON)
//!        a6700-gatelog diff RUN_A RUN_B [--side ap|cp] [--regs x0,x30] [--context N]   (F-205)
//!        a6700-gatelog any-reg RUN VALUE [--side ap|cp]                                 (F-205)
//!        a6700-gatelog ring RUN [--side cp] [--scan LABEL] [--slot LABEL]               (F-232)
//!
//! The JSON written to stdout is the contract shared with the pure-Python fallback
//! (`tools/research/a6700_gate_hits.py`, `tabulate_lines`); both must give the same result.
//! A `.gz` log is read through `gzip -dc`. Counted per label:
//! * HIT lines: count, largest `hits=`, first/last `icount`, and the values of `pc`, `base`,
//!   `vcpu`;
//! * REGS lines: every `key=value` except `name` and `hit`;
//! * DEREF / DEREF2 lines: the `data` value (keys `deref`, `deref2`);
//! * the GATE line (plugin exit, authoritative hit count) and the EXIT `total_icount`.
//! The hit icounts are binned into HIST_BINS equal bins between the first and last icount.

mod ringscan;
mod seqlog;

use std::collections::BTreeMap;
use std::env;
use std::fs::File;
use std::io::{self, BufRead, BufReader, Read, Write};
use std::process::{Command, ExitCode, Stdio};

const HIST_BINS: u64 = 64;

fn kv(line: &str) -> Vec<(&str, &str)> {
    line.split_ascii_whitespace()
        .skip(1)
        .filter_map(|t| t.split_once('='))
        .filter(|(k, _)| !k.is_empty() && k.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_'))
        .collect()
}

fn esc(s: &str) -> String {
    let mut o = String::with_capacity(s.len() + 2);
    o.push('"');
    for c in s.chars() {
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

fn main() -> ExitCode {
    let args: Vec<String> = env::args().collect();
    if matches!(args.get(1).map(String::as_str), Some("diff" | "any-reg")) {
        return match seqlog::run(&args[1..]) {
            Ok(t) => { print!("{t}"); ExitCode::SUCCESS }
            Err(e) => { eprintln!("a6700-gatelog: {e}"); ExitCode::from(2) }
        };
    }
    if args.get(1).map(String::as_str) == Some("ring") {
        return match ringscan::run(&args[1..]) {
            Ok(t) => { print!("{t}"); ExitCode::SUCCESS }
            Err(e) => { eprintln!("a6700-gatelog: {e}"); ExitCode::from(2) }
        };
    }
    if args.len() < 2 || args.len() > 3 {
        eprintln!("usage: a6700-gatelog LABEL [LOG|-]");
        return ExitCode::from(2);
    }
    let label = args[1].as_str();
    let path = args.get(2).map(String::as_str).unwrap_or("-");
    let mut child = None;
    let src: Box<dyn Read> = if path == "-" {
        Box::new(io::stdin())
    } else if path.ends_with(".gz") {
        match Command::new("gzip").arg("-dc").arg(path).stdout(Stdio::piped()).spawn() {
            Ok(mut c) => {
                let out = c.stdout.take().unwrap();
                child = Some(c);
                Box::new(out)
            }
            Err(e) => {
                eprintln!("a6700-gatelog: cannot run gzip: {e}");
                return ExitCode::from(3);
            }
        }
    } else {
        match File::open(path) {
            Ok(f) => Box::new(f),
            Err(e) => {
                eprintln!("a6700-gatelog: {path}: {e}");
                return ExitCode::from(2);
            }
        }
    };
    let mut rd = BufReader::with_capacity(1 << 20, src);
    let mut buf: Vec<u8> = Vec::with_capacity(512);
    let mut hit_lines: u64 = 0;
    let mut max_hits: u64 = 0;
    let mut icounts: Vec<u64> = Vec::new();
    let mut values: BTreeMap<String, BTreeMap<String, u64>> = BTreeMap::new();
    let mut gate: Option<Vec<(String, String)>> = None;
    let mut exit_total: Option<u64> = None;
    let mut lines: u64 = 0;
    loop {
        buf.clear();
        match rd.read_until(b'\n', &mut buf) {
            Ok(0) => break,
            Ok(_) => {}
            Err(e) => {
                eprintln!("a6700-gatelog: read error: {e}");
                return ExitCode::from(2);
            }
        }
        lines += 1;
        let line = String::from_utf8_lossy(&buf);
        let line = line.trim_end_matches(['\n', '\r']);
        let tag = line.split(' ').next().unwrap_or("");
        if tag == "EXIT" {
            for (k, v) in kv(line) {
                if k == "total_icount" {
                    exit_total = v.parse().ok();
                }
            }
            continue;
        }
        if !matches!(tag, "HIT" | "REGS" | "DEREF" | "DEREF2" | "GATE") {
            continue;
        }
        let pairs = kv(line);
        if !pairs.iter().any(|(k, v)| *k == "name" && *v == label) {
            continue;
        }
        let mut bump = |key: &str, val: &str| {
            *values.entry(key.to_string()).or_default().entry(val.to_string()).or_insert(0) += 1;
        };
        match tag {
            "HIT" => {
                hit_lines += 1;
                for (k, v) in &pairs {
                    match *k {
                        "hits" => max_hits = max_hits.max(v.parse().unwrap_or(0)),
                        "icount" => {
                            if let Ok(ic) = v.parse::<u64>() {
                                icounts.push(ic);
                            }
                        }
                        "pc" | "base" | "vcpu" => bump(k, v),
                        _ => {}
                    }
                }
            }
            "REGS" => {
                for (k, v) in &pairs {
                    if *k != "name" && *k != "hit" {
                        bump(k, v);
                    }
                }
            }
            "DEREF" | "DEREF2" => {
                let v = pairs.iter().find(|(k, _)| *k == "data").map(|p| p.1).unwrap_or("-");
                bump(if tag == "DEREF" { "deref" } else { "deref2" }, v);
            }
            _ => gate = Some(pairs.iter().map(|(k, v)| (k.to_string(), v.to_string())).collect()),
        }
    }
    if let Some(mut c) = child {
        let st = c.wait();
        if !matches!(st, Ok(s) if s.success()) {
            eprintln!("a6700-gatelog: gzip failed: {st:?}");
            return ExitCode::from(3);
        }
    }
    let mut o = String::new();
    o.push_str(&format!("{{\"label\": {}, \"lines\": {lines}, \"hit_lines\": {hit_lines}, \"max_hits\": {max_hits}", esc(label)));
    let (lo, hi) = (icounts.iter().min().copied(), icounts.iter().max().copied());
    let opt = |v: Option<u64>| v.map_or("null".to_string(), |x| x.to_string());
    o.push_str(&format!(", \"first_icount\": {}, \"last_icount\": {}", opt(icounts.first().copied()), opt(icounts.last().copied())));
    o.push_str(&format!(", \"exit_total_icount\": {}", opt(exit_total)));
    o.push_str(", \"gate\": ");
    match &gate {
        None => o.push_str("null"),
        Some(p) => {
            o.push('{');
            o.push_str(&p.iter().map(|(k, v)| format!("{}: {}", esc(k), esc(v))).collect::<Vec<_>>().join(", "));
            o.push('}');
        }
    }
    o.push_str(", \"hist\": ");
    match (lo, hi) {
        (Some(lo), Some(hi)) => {
            let span = hi - lo + 1;
            let mut bins = vec![0u64; HIST_BINS as usize];
            for &ic in &icounts {
                let b = ((ic - lo) as u128 * HIST_BINS as u128 / span as u128) as usize;
                bins[b] += 1;
            }
            let bs: Vec<String> = bins.iter().map(u64::to_string).collect();
            o.push_str(&format!("{{\"lo\": {lo}, \"hi\": {hi}, \"bins\": [{}]}}", bs.join(", ")));
        }
        _ => o.push_str("null"),
    }
    o.push_str(", \"values\": {");
    let vs: Vec<String> = values
        .iter()
        .map(|(k, m)| {
            let inner: Vec<String> = m.iter().map(|(v, n)| format!("{}: {n}", esc(v))).collect();
            format!("{}: {{{}}}", esc(k), inner.join(", "))
        })
        .collect();
    o.push_str(&vs.join(", "));
    o.push_str("}}\n");
    let _ = io::stdout().write_all(o.as_bytes());
    ExitCode::SUCCESS
}
