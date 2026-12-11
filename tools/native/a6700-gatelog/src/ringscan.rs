//! Decoder for the CP ring-scan gate preset (F-232): `a6700-gatelog ring RUN [--side cp]
//! [--scan LABEL] [--slot LABEL]`.
//!
//! Input is the `pc_gates.log` of a run that used `tools/research/gate_presets/cp_ring_scan.gates.txt`
//! (a log-only `pc_gate_trace` gate set, default off). Per scan (hit of the scan gate at CP `0xBD25AE`,
//! `r0` = ring_state) it prints the ring base `[r0+4]`, the index pair `A = [base+0]`, `B = [base+4]`,
//! whether the ring is empty (`A == B`), the slot address the scan computes for `A+1` (see
//! [`scatter`]), and the slot address the slot gate (`0xBD2616`, `str r2,[r1]`) logged for that scan.
//! Hits past the plugin's dump limit (`max=`) carry no values and print `-`.

use std::fs::File;
use std::io::{BufRead, BufReader, Read};
use std::process::{Command, Stdio};

use crate::seqlog::resolve;

pub const DEFAULT_SCAN: &str = "CP_RING_SCAN";
pub const DEFAULT_SLOT: &str = "CP_RING_SLOT";

/// Slot address of `scan_first_index + 1` as computed by `0xBD25FE..0xBD2612` of the CP firmware:
/// `t = A+1; r4 = (t << 2) & 0x07FFFFE0; r3 = (r4 | (t & 7)); slot = base + (r3 << 5)` (32-bit wrap).
pub fn scatter(base: u32, a: u32) -> u32 {
    let t = a.wrapping_add(1);
    let r3 = ((t << 2) & 0x07FF_FFE0) | (t & 7);
    base.wrapping_add(r3 << 5)
}

#[derive(Debug, Default, Clone, PartialEq)]
pub struct Scan {
    pub icount: String,
    pub base: Option<u32>,
    pub a: Option<u32>,
    pub b: Option<u32>,
    pub slot_logged: Option<u32>,
}

fn kv(line: &str) -> Vec<(&str, &str)> {
    line.split_ascii_whitespace().skip(1).filter_map(|t| t.split_once('=')).collect()
}

fn get<'a>(p: &[(&'a str, &'a str)], k: &str) -> Option<&'a str> {
    p.iter().find(|(a, _)| *a == k).map(|(_, v)| *v)
}

/// Little-endian value of the first 4 bytes of a `data=<hex>` field, and of bytes 4..8 when present.
fn le_words(data: &str) -> (Option<u32>, Option<u32>) {
    let bytes: Option<Vec<u8>> = (0..data.len() / 2)
        .map(|i| u8::from_str_radix(data.get(2 * i..2 * i + 2)?, 16).ok())
        .collect();
    let w = |b: &[u8], o: usize| b.get(o..o + 4).map(|s| u32::from_le_bytes([s[0], s[1], s[2], s[3]]));
    match bytes {
        Some(b) if data.len() % 2 == 0 => (w(&b, 0), w(&b, 4)),
        _ => (None, None),
    }
}

fn hex32(s: &str) -> Option<u32> {
    u32::from_str_radix(s.trim_start_matches("0x"), 16).ok()
}

pub fn scans<R: BufRead>(rd: R, scan: &str, slot: &str) -> Vec<Scan> {
    let mut out: Vec<Scan> = Vec::new();
    for line in rd.lines().map_while(Result::ok) {
        let tag = line.split(' ').next().unwrap_or("");
        if !matches!(tag, "HIT" | "REGS" | "DEREF" | "DEREF2") {
            continue;
        }
        let p = kv(&line);
        let name = get(&p, "name").unwrap_or("");
        if name == scan {
            match tag {
                "HIT" => out.push(Scan { icount: get(&p, "icount").unwrap_or("-").to_string(), ..Scan::default() }),
                "DEREF" => {
                    if let (Some(s), Some(d)) = (out.last_mut(), get(&p, "data")) {
                        s.base = le_words(d).0;
                    }
                }
                "DEREF2" => {
                    if let (Some(s), Some(d)) = (out.last_mut(), get(&p, "data")) {
                        (s.a, s.b) = le_words(d);
                    }
                }
                _ => {}
            }
        } else if name == slot && tag == "REGS" {
            if let (Some(s), Some(r2)) = (out.last_mut(), get(&p, "r2")) {
                s.slot_logged = hex32(r2);
            }
        }
    }
    out
}

fn opt(v: Option<u32>) -> String {
    v.map_or("-".to_string(), |x| format!("0x{x:x}"))
}

pub fn text(es: &[Scan]) -> String {
    let mut o = String::from("   idx icount          base        A      B      state   scatter(A+1)  logged-slot  check\n");
    let (mut nonempty, mut bad) = (0, 0);
    for (i, s) in es.iter().enumerate() {
        let state = match (s.a, s.b) {
            (Some(a), Some(b)) if a == b => "empty",
            (Some(_), Some(_)) => "ready",
            _ => "-",
        };
        let calc = match (s.base, s.a) {
            (Some(b), Some(a)) if state == "ready" => Some(scatter(b, a)),
            _ => None,
        };
        let check = match (calc, s.slot_logged) {
            (Some(c), Some(l)) if c == l => "ok",
            (Some(_), Some(_)) => "MISMATCH",
            (Some(_), None) => "no-slot-hit",
            _ => "",
        };
        if state == "ready" {
            nonempty += 1;
        }
        if check == "MISMATCH" {
            bad += 1;
        }
        let n = |v: Option<u32>| v.map_or("-".to_string(), |x| x.to_string());
        o.push_str(&format!("{i:6} {:<14} {:<11} {:<6} {:<6} {:<7} {:<13} {:<12} {check}\n", s.icount, opt(s.base),
                            n(s.a), n(s.b), state, opt(calc), opt(s.slot_logged)));
    }
    o.push_str(&format!("{} scan(s), {nonempty} non-empty, {bad} slot mismatch(es)\n", es.len()));
    o
}

pub fn run(a: &[String]) -> Result<String, String> {
    let (mut pos, mut side, mut scan, mut slot) =
        (Vec::new(), "cp".to_string(), DEFAULT_SCAN.to_string(), DEFAULT_SLOT.to_string());
    let mut i = 1;
    while i < a.len() {
        match a[i].as_str() {
            "--side" | "--scan" | "--slot" => {
                let v = a.get(i + 1).ok_or_else(|| format!("{} needs a value", a[i]))?.clone();
                match a[i].as_str() {
                    "--side" => side = v,
                    "--scan" => scan = v,
                    _ => slot = v,
                }
                i += 2;
            }
            _ => { pos.push(a[i].clone()); i += 1; }
        }
    }
    if pos.len() != 1 {
        return Err("usage: a6700-gatelog ring RUN [--side cp|ap] [--scan LABEL] [--slot LABEL]".into());
    }
    let path = resolve(&pos[0], &side)?;
    let src: Box<dyn Read> = if path.extension().is_some_and(|e| e == "gz") {
        let mut c = Command::new("gzip").arg("-dc").arg(&path).stdout(Stdio::piped()).spawn()
            .map_err(|e| format!("cannot run gzip: {e}"))?;
        Box::new(c.stdout.take().unwrap())
    } else {
        Box::new(File::open(&path).map_err(|e| format!("{}: {e}", path.display()))?)
    };
    Ok(text(&scans(BufReader::with_capacity(1 << 20, src), &scan, &slot)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    #[test]
    fn scatter_matches_recorded_slots() {
        // E9819: head 26 -> slot f(27) = 0x3F82C60; head 27 -> f(28) = 0x3F82C80 (base 0x3F82000).
        assert_eq!(scatter(0x3F8_2000, 26), 0x3F8_2C60);
        assert_eq!(scatter(0x3F8_2000, 27), 0x3F8_2C80);
        // E9813: base 0x3F80000, index+1 = 115 -> +0x3860.
        assert_eq!(scatter(0x3F8_0000, 114), 0x3F8_3860);
    }

    #[test]
    fn decodes_scan_pair_and_logged_slot() {
        let log = "HIT name=CP_RING_SCAN hits=1 icount=100\n\
REGS name=CP_RING_SCAN hit=1 r0=0x1 r1=0x2\n\
DEREF name=CP_RING_SCAN hit=1 addr=0x5 len=4 data=0020f803\n\
DEREF2 name=CP_RING_SCAN hit=1 addr=0x3f82000 len=8 data=1a0000001b000000\n\
HIT name=CP_RING_SLOT hits=1 icount=120\n\
REGS name=CP_RING_SLOT hit=1 r1=0x2 r2=0x3f82c60\n\
HIT name=CP_RING_SCAN hits=2 icount=200\n\
DEREF name=CP_RING_SCAN hit=2 addr=0x5 len=4 data=0020f803\n\
DEREF2 name=CP_RING_SCAN hit=2 addr=0x3f82000 len=8 data=1b0000001b000000\n";
        let s = scans(Cursor::new(log), DEFAULT_SCAN, DEFAULT_SLOT);
        assert_eq!(s.len(), 2);
        assert_eq!((s[0].base, s[0].a, s[0].b, s[0].slot_logged), (Some(0x03F8_2000), Some(26), Some(27), Some(0x3F8_2C60)));
        let t = text(&s);
        assert!(t.contains("ready") && t.contains("ok") && t.contains("empty"), "{t}");
        assert!(t.contains("2 scan(s), 1 non-empty, 0 slot mismatch"), "{t}");
    }
}
