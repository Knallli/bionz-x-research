//! Sequence tools over `pc_gates.log` files (F-205): `diff` of two runs and `any-reg` search.
//!
//!   a6700-gatelog diff RUN_A RUN_B [--side ap|cp] [--regs x0,x30] [--context N]
//!   a6700-gatelog any-reg RUN VALUE [--side ap|cp]
//!
//! RUN is a run directory (`RUN/<side>/pc_gates.log[.gz]`, side defaults to ap) or a log file.
//! A HIT line starts an entry; the REGS line that follows it supplies the registers.

use std::fs::File;
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

#[derive(Debug, Clone, PartialEq)]
pub struct Entry {
    pub name: String,
    pub icount: String,
    pub regs: Vec<(String, String)>,
}

fn kv(line: &str) -> Vec<(&str, &str)> {
    line.split_ascii_whitespace().skip(1).filter_map(|t| t.split_once('=')).collect()
}

/// Entries (one per HIT line) with the registers of the REGS line that follows.
pub fn entries<R: BufRead>(rd: R) -> Vec<Entry> {
    let mut out: Vec<Entry> = Vec::new();
    for line in rd.lines().map_while(Result::ok) {
        let tag = line.split(' ').next().unwrap_or("");
        match tag {
            "HIT" => {
                let p = kv(&line);
                let get = |k: &str| p.iter().find(|(a, _)| *a == k).map(|(_, v)| v.to_string()).unwrap_or_default();
                out.push(Entry { name: get("name"), icount: get("icount"), regs: vec![] });
            }
            "REGS" => {
                if let Some(last) = out.last_mut() {
                    let p = kv(&line);
                    let name_ok = p.iter().any(|(k, v)| *k == "name" && *v == last.name);
                    if name_ok && last.regs.is_empty() {
                        last.regs = p.iter().filter(|(k, _)| *k != "name" && *k != "hit")
                            .map(|(k, v)| (k.to_string(), v.to_string())).collect();
                    }
                }
            }
            _ => {}
        }
    }
    out
}

pub fn resolve(run: &str, side: &str) -> Result<PathBuf, String> {
    let p = Path::new(run);
    if p.is_file() {
        return Ok(p.to_path_buf());
    }
    for name in ["pc_gates.log", "pc_gates.log.gz"] {
        let f = p.join(side).join(name);
        if f.is_file() {
            return Ok(f);
        }
    }
    Err(format!("{run}: no {side}/pc_gates.log[.gz] (give a run directory or a log file)"))
}

fn load(path: &Path) -> Result<Vec<Entry>, String> {
    let src: Box<dyn Read> = if path.extension().is_some_and(|e| e == "gz") {
        let mut c = Command::new("gzip").arg("-dc").arg(path).stdout(Stdio::piped()).spawn()
            .map_err(|e| format!("cannot run gzip: {e}"))?;
        Box::new(c.stdout.take().unwrap())
    } else {
        Box::new(File::open(path).map_err(|e| format!("{}: {e}", path.display()))?)
    };
    Ok(entries(BufReader::with_capacity(1 << 20, src)))
}

fn key(e: &Entry, regs: &[String]) -> String {
    let mut s = e.name.clone();
    for r in regs {
        let v = e.regs.iter().find(|(k, _)| k == r).map(|(_, v)| v.as_str()).unwrap_or("-");
        s.push_str(&format!(" {r}={v}"));
    }
    s
}

pub fn diff_text(a: &[Entry], b: &[Entry], regs: &[String], ctx: usize) -> String {
    let (ka, kb): (Vec<_>, Vec<_>) = (a.iter().map(|e| key(e, regs)).collect(), b.iter().map(|e| key(e, regs)).collect());
    let mut o = format!("A: {} hits, B: {} hits\n", a.len(), b.len());
    let first = ka.iter().zip(&kb).position(|(x, y)| x != y);
    let at = match first {
        Some(i) => i,
        None if ka.len() == kb.len() => {
            o.push_str("identical sequences\n");
            return o;
        }
        None => ka.len().min(kb.len()),
    };
    o.push_str(&format!("first divergence at hit index {at}\n"));
    let lo = at.saturating_sub(ctx);
    for i in lo..(at + ctx + 1) {
        let (x, y) = (ka.get(i), kb.get(i));
        if x.is_none() && y.is_none() {
            break;
        }
        let mark = if x == y { ' ' } else { '*' };
        o.push_str(&format!("{mark}{i:6} A {:<70} icount {}\n", x.map_or("<end>", |s| s.as_str()),
                            a.get(i).map_or("-", |e| e.icount.as_str())));
        if x != y {
            o.push_str(&format!("{mark}{i:6} B {:<70} icount {}\n", y.map_or("<end>", |s| s.as_str()),
                                b.get(i).map_or("-", |e| e.icount.as_str())));
        }
    }
    o
}

pub fn any_reg_text(es: &[Entry], value: u64) -> String {
    let mut o = String::new();
    let mut n = 0;
    for (i, e) in es.iter().enumerate() {
        let hit: Vec<&str> = e.regs.iter()
            .filter(|(_, v)| u64::from_str_radix(v.trim_start_matches("0x"), 16).ok() == Some(value))
            .map(|(k, _)| k.as_str()).collect();
        if !hit.is_empty() {
            n += 1;
            o.push_str(&format!("{i:6} {} {} icount {}\n", e.name, hit.join(","), e.icount));
        }
    }
    o.push_str(&format!("{n} hit(s) with 0x{value:x} in a logged register\n"));
    o
}

fn num(s: &str) -> Result<u64, String> {
    let r = if let Some(h) = s.strip_prefix("0x") { u64::from_str_radix(h, 16) } else { s.parse() };
    r.map_err(|_| format!("not an integer: {s}"))
}

pub fn run(a: &[String]) -> Result<String, String> {
    let (mut pos, mut side, mut regs, mut ctx) = (Vec::new(), "ap".to_string(), vec!["x0".to_string(), "x30".to_string()], 3usize);
    let mut i = 1;
    while i < a.len() {
        match a[i].as_str() {
            "--side" | "--regs" | "--context" => {
                let v = a.get(i + 1).ok_or_else(|| format!("{} needs a value", a[i]))?;
                match a[i].as_str() {
                    "--side" => side = v.clone(),
                    "--regs" => regs = v.split(',').filter(|s| !s.is_empty()).map(String::from).collect(),
                    _ => ctx = num(v)? as usize,
                }
                i += 2;
            }
            _ => { pos.push(a[i].clone()); i += 1; }
        }
    }
    if side != "ap" && side != "cp" {
        return Err("--side is ap or cp".into());
    }
    match a[0].as_str() {
        "diff" => {
            if pos.len() != 2 { return Err("usage: a6700-gatelog diff RUN_A RUN_B [--side ap|cp] [--regs x0,x30] [--context N]".into()); }
            let (ea, eb) = (load(&resolve(&pos[0], &side)?)?, load(&resolve(&pos[1], &side)?)?);
            Ok(diff_text(&ea, &eb, &regs, ctx))
        }
        _ => {
            if pos.len() != 2 { return Err("usage: a6700-gatelog any-reg RUN VALUE [--side ap|cp]".into()); }
            Ok(any_reg_text(&load(&resolve(&pos[0], &side)?)?, num(&pos[1])?))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    const A: &str = "HIT name=L hits=1 icount=10\nREGS name=L hit=1 x0=0x1 x30=0x100\n\
HIT name=M hits=1 icount=20\nREGS name=M hit=1 x0=0x2 x30=0x200\n";
    const B: &str = "HIT name=L hits=1 icount=11\nREGS name=L hit=1 x0=0x1 x30=0x100\n\
HIT name=M hits=1 icount=25\nREGS name=M hit=1 x0=0x3 x30=0x200\n";

    #[test]
    fn diff_finds_first_divergence_on_selected_regs() {
        let (a, b) = (entries(Cursor::new(A)), entries(Cursor::new(B)));
        let r = diff_text(&a, &b, &["x0".into(), "x30".into()], 1);
        assert!(r.contains("first divergence at hit index 1"), "{r}");
        assert!(diff_text(&a, &b, &["x30".into()], 1).contains("identical sequences"));
    }

    #[test]
    fn any_reg_matches_hex_in_any_register() {
        let a = entries(Cursor::new(A));
        let r = any_reg_text(&a, 0x200);
        assert!(r.contains("M x30") && r.contains("1 hit(s)"), "{r}");
    }

    #[test]
    fn length_difference_is_a_divergence() {
        let a = entries(Cursor::new(A));
        let r = diff_text(&a, &a[..1], &["x0".into()], 0);
        assert!(r.contains("first divergence at hit index 1") && r.contains("<end>"), "{r}");
    }
}
