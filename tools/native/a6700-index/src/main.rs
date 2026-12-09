//! One-pass reference index for a flat Thumb-2 image (a6700 CP `cpapp-b.bin`).
//!
//! Usage: a6700-index <image> <base> <out>
//!
//! The record definitions are the contract shared with the pure-Python fallback in
//! `tools/research/a6700_refs.py` (`build_index_python`); both must write identical bytes.
//! Every address in the index is `base + file offset` (the Ghidra address of the CP image).
//! Everything is a raw pattern scan at every 2-byte (Thumb) or 4-byte (words, A32) position,
//! so data that looks like code yields false records; the Python query layer labels them.

use std::env;
use std::fs;
use std::io::Write;
use std::process::ExitCode;

const MAGIC: &[u8; 8] = b"A6IDX001";
const MOVT_WINDOW: usize = 24; // bytes after a MOVW that may hold its MOVT
const VCALL_WINDOW: usize = 16; // bytes searched backwards for each LDR of a virtual call
const NAME_MAX: usize = 256;

// edge kinds
const K_BL: u32 = 0;
const K_BLX: u32 = 1;
const K_BW: u32 = 2;
const K_A32_BL: u32 = 3;
const K_A32_BLX: u32 = 4;

// entry flags
const F_BL: u32 = 1;
const F_BW: u32 = 2;
const F_VSLOT: u32 = 4;
const F_PROLOGUE: u32 = 8;
const F_MOVW: u32 = 16;
const F_A32BLX: u32 = 32;

struct Img<'a> {
    d: &'a [u8],
    base: u32,
    n: usize,
}

impl<'a> Img<'a> {
    fn hw(&self, off: usize) -> u32 {
        u16::from_le_bytes([self.d[off], self.d[off + 1]]) as u32
    }
    fn word(&self, off: usize) -> u32 {
        u32::from_le_bytes([self.d[off], self.d[off + 1], self.d[off + 2], self.d[off + 3]])
    }
    fn in_img(&self, v: u32) -> bool {
        let a = (v & !1) as u64;
        a >= self.base as u64 && a < self.base as u64 + self.n as u64
    }
    fn va(&self, off: usize) -> u32 {
        self.base.wrapping_add(off as u32)
    }
    /// Word at Ghidra address `a` if all four bytes are inside the image.
    fn word_at(&self, a: u32) -> Option<u32> {
        let a = a as u64;
        let b = self.base as u64;
        if a < b || a + 4 > b + self.n as u64 {
            return None;
        }
        Some(self.word((a - b) as usize))
    }
}

fn sext(v: u32, bits: u32) -> i64 {
    let s = 64 - bits;
    ((v as i64) << s) >> s
}

fn thumb_ldr_imm(img: &Img, p: usize, limit: usize) -> Option<(u32, u32, u32)> {
    // (rt, rn, imm) of `ldr rt,[rn,#imm]` (T1 16-bit or T3 32-bit) ending at or before `limit`.
    let h = img.hw(p);
    if (h & 0xF800) == 0x6800 && p + 2 <= limit {
        return Some((h & 7, (h >> 3) & 7, ((h >> 6) & 0x1F) * 4));
    }
    if (h & 0xFFF0) == 0xF8D0 && p + 4 <= limit {
        let h2 = img.hw(p + 2);
        return Some((h2 >> 12, h & 0xF, h2 & 0xFFF));
    }
    None
}

fn read_name(img: &Img, a: u32) -> Option<Vec<u8>> {
    let off = (a as u64).checked_sub(img.base as u64)? as usize;
    if off >= img.n {
        return None;
    }
    let mut out = Vec::new();
    for i in 0..NAME_MAX {
        if off + i >= img.n {
            return None;
        }
        let c = img.d[off + i];
        if c == 0 {
            break;
        }
        if !(0x21..=0x7E).contains(&c) {
            return None;
        }
        out.push(c);
        if i + 1 == NAME_MAX {
            return None;
        }
    }
    if out.len() < 2 {
        return None;
    }
    let c0 = out[0];
    if c0 == b'N' || c0.is_ascii_digit() {
        Some(out)
    } else {
        None
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().collect();
    if args.len() != 4 {
        eprintln!("usage: a6700-index <image> <base> <out>");
        return ExitCode::from(2);
    }
    let base = {
        let s = args[2].trim();
        let r = if let Some(h) = s.strip_prefix("0x").or_else(|| s.strip_prefix("0X")) {
            u32::from_str_radix(h, 16)
        } else {
            s.parse::<u32>()
        };
        match r {
            Ok(v) => v,
            Err(_) => {
                eprintln!("bad base {s}");
                return ExitCode::from(2);
            }
        }
    };
    let data = match fs::read(&args[1]) {
        Ok(d) => d,
        Err(e) => {
            eprintln!("{}: {e}", args[1]);
            return ExitCode::from(1);
        }
    };
    let out = build(&data, base);
    let tmp = format!("{}.tmp", args[3]);
    if let Err(e) = fs::File::create(&tmp).and_then(|mut f| f.write_all(&out)) {
        eprintln!("{tmp}: {e}");
        return ExitCode::from(1);
    }
    if let Err(e) = fs::rename(&tmp, &args[3]) {
        eprintln!("{}: {e}", args[3]);
        return ExitCode::from(1);
    }
    ExitCode::SUCCESS
}

fn build(data: &[u8], base: u32) -> Vec<u8> {
    let img = Img { d: data, base, n: data.len() };
    let n = img.n;
    let mut edges: Vec<[u32; 3]> = Vec::new(); // dst, src, kind
    let mut movs: Vec<[u32; 3]> = Vec::new(); // value, site, rd
    let mut words: Vec<[u32; 2]> = Vec::new(); // value, addr
    let mut ldrs: Vec<[u32; 4]> = Vec::new(); // value, site, lit, rt
    let mut prologues: Vec<u32> = Vec::new();
    let mut vcalls: Vec<[u32; 5]> = Vec::new(); // off, blx, slot ldr, vptr ldr, regs
    let mut vtables: Vec<[u32; 5]> = Vec::new(); // start, count, tinfo, name off, name len
    let mut names: Vec<u8> = Vec::new();

    let mut off = 0usize;
    while off + 2 <= n {
        let h1 = img.hw(off);
        let pc = img.va(off).wrapping_add(4);
        let four = off + 4 <= n;
        let h2 = if four { img.hw(off + 2) } else { 0 };
        // BL / BLX / B.W (T4)
        if four && (h1 & 0xF800) == 0xF000 && (h2 & 0x8000) != 0 {
            let s = (h1 >> 10) & 1;
            let j1 = (h2 >> 13) & 1;
            let j2 = (h2 >> 11) & 1;
            let i1 = (!(j1 ^ s)) & 1;
            let i2 = (!(j2 ^ s)) & 1;
            let imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1);
            let imm = sext(imm, 25);
            let op = h2 & 0x5000;
            let hit = match op {
                0x5000 => Some((pc as i64 + imm, K_BL)),
                0x4000 if (h2 & 1) == 0 => Some(((pc & !3) as i64 + imm, K_BLX)),
                0x1000 => Some((pc as i64 + imm, K_BW)),
                _ => None,
            };
            if let Some((dst, kind)) = hit {
                if dst >= base as i64 && dst < base as i64 + n as i64 {
                    edges.push([dst as u32, img.va(off), kind]);
                }
            }
        }
        // MOVW / MOVT pair to the same register
        if four && (h1 & 0xFBF0) == 0xF240 && (h2 & 0x8000) == 0 {
            let rd = (h2 >> 8) & 0xF;
            let lo = ((h1 & 0xF) << 12) | (((h1 >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xFF);
            let mut k = 4;
            while k <= MOVT_WINDOW && off + k + 4 <= n {
                let t1 = img.hw(off + k);
                let t2 = img.hw(off + k + 2);
                if (t1 & 0xFBF0) == 0xF2C0 && (t2 & 0x8000) == 0 && ((t2 >> 8) & 0xF) == rd {
                    let hi = ((t1 & 0xF) << 12) | (((t1 >> 10) & 1) << 11) | (((t2 >> 12) & 7) << 8) | (t2 & 0xFF);
                    let v = (hi << 16) | lo;
                    if img.in_img(v) {
                        movs.push([v, img.va(off), rd]);
                    }
                    break;
                }
                k += 2;
            }
        }
        // LDR literal T1 / T2
        let lit = if (h1 & 0xF800) == 0x4800 {
            Some(((pc & !3).wrapping_add((h1 & 0xFF) * 4), (h1 >> 8) & 7))
        } else if four && (h1 & 0xFF7F) == 0xF85F {
            let imm = h2 & 0xFFF;
            let a = if (h1 >> 7) & 1 == 1 { (pc & !3).wrapping_add(imm) } else { (pc & !3).wrapping_sub(imm) };
            Some((a, h2 >> 12))
        } else {
            None
        };
        if let Some((a, rt)) = lit {
            if let Some(v) = img.word_at(a) {
                if img.in_img(v) {
                    ldrs.push([v, img.va(off), a, rt]);
                }
            }
        }
        // prologues: push {..., lr} / stmdb sp!, {..., lr} without sp and pc
        if (h1 & 0xFF00) == 0xB500 || (four && h1 == 0xE92D && (h2 & 0xE000) == 0x4000) {
            prologues.push(img.va(off));
        }
        // virtual call: ldr rV,[rObj,#0]; ldr rF,[rV,#off]; blx rF
        if (h1 & 0xFF87) == 0x4780 {
            let rf = (h1 >> 3) & 0xF;
            if let Some((p, voff, rv)) = back_ldr(&img, off, |rt, _rn, _imm| rt == rf) {
                if let Some((q, _, robj)) = back_ldr(&img, p, |rt, _rn, imm| rt == rv && imm == 0) {
                    vcalls.push([voff, img.va(off), img.va(p), img.va(q), (robj << 8) | (rv << 4) | rf]);
                }
            }
        }
        // A32 BL / BLX immediate at word positions
        if off % 4 == 0 && four {
            let w = img.word(off);
            let apc = img.va(off) as i64 + 8;
            let imm = sext(w & 0xFF_FFFF, 24) << 2;
            let hit = if (w & 0xFF00_0000) == 0xEB00_0000 {
                Some((apc + imm, K_A32_BL))
            } else if (w & 0xFE00_0000) == 0xFA00_0000 {
                Some((apc + imm + (((w >> 24) & 1) << 1) as i64, K_A32_BLX))
            } else {
                None
            };
            if let Some((dst, kind)) = hit {
                if dst >= base as i64 && dst < base as i64 + n as i64 {
                    edges.push([dst as u32, img.va(off), kind]);
                }
            }
        }
        off += 2;
    }

    // aligned words and vtable runs
    let is_cp = |v: u32| (v & 1) == 1 && img.in_img(v);
    let mut off = 0usize;
    let mut run_start: Option<usize> = None;
    while off + 4 <= n + 4 {
        let v = if off + 4 <= n { Some(img.word(off)) } else { None };
        if let Some(v) = v {
            if img.in_img(v) {
                words.push([v, img.va(off)]);
            }
        }
        let cp = v.map(is_cp).unwrap_or(false);
        if cp && run_start.is_none() {
            run_start = Some(off);
        }
        if !cp {
            if let Some(s) = run_start.take() {
                let count = ((off - s) / 4) as u32;
                let mut tinfo = 0u32;
                let mut name: Option<Vec<u8>> = None;
                if s >= 4 {
                    let t = img.word(s - 4);
                    if let Some(np) = img.word_at(t.wrapping_add(4)) {
                        if img.in_img(t) {
                            if let Some(nm) = read_name(&img, np) {
                                tinfo = t;
                                name = Some(nm);
                            }
                        }
                    }
                }
                if count >= 3 || name.is_some() {
                    let (no, nl) = match name {
                        Some(nm) => {
                            let o = names.len() as u32;
                            names.extend_from_slice(&nm);
                            (o, nm.len() as u32)
                        }
                        None => (0, 0),
                    };
                    vtables.push([img.va(s), count, tinfo, no, nl]);
                }
            }
        }
        if off + 4 > n {
            break;
        }
        off += 4;
    }

    // function-entry candidates
    let mut entries: Vec<[u32; 2]> = Vec::new();
    for e in &edges {
        let f = match e[2] {
            K_BL => F_BL,
            K_BLX | K_A32_BL => continue,
            K_BW => F_BW,
            _ => F_A32BLX,
        };
        entries.push([e[0], f]);
    }
    for p in &prologues {
        entries.push([*p, F_PROLOGUE]);
    }
    for m in &movs {
        if m[0] & 1 == 1 {
            entries.push([m[0] & !1, F_MOVW]);
        }
    }
    for vt in &vtables {
        for i in 0..vt[1] {
            let w = img.word_at(vt[0] + 4 * i).unwrap();
            entries.push([w & !1, F_VSLOT]);
        }
    }
    entries.sort_unstable();
    let mut merged: Vec<[u32; 2]> = Vec::new();
    for e in entries {
        match merged.last_mut() {
            Some(last) if last[0] == e[0] => last[1] |= e[1],
            _ => merged.push(e),
        }
    }

    edges.sort_unstable();
    movs.sort_unstable();
    words.sort_unstable();
    ldrs.sort_unstable();
    vcalls.sort_unstable();

    let mut out = Vec::new();
    out.extend_from_slice(MAGIC);
    out.extend_from_slice(&base.to_le_bytes());
    out.extend_from_slice(&(n as u32).to_le_bytes());
    out.extend_from_slice(&8u32.to_le_bytes());
    section(&mut out, b"EDGE", 3, &edges);
    section(&mut out, b"MOVW", 3, &movs);
    section(&mut out, b"WORD", 2, &words);
    section(&mut out, b"LDRL", 4, &ldrs);
    let pro: Vec<[u32; 1]> = prologues.iter().map(|p| [*p]).collect();
    section(&mut out, b"PROL", 1, &pro);
    section(&mut out, b"VCAL", 5, &vcalls);
    section(&mut out, b"VTAB", 5, &vtables);
    section(&mut out, b"ENTR", 2, &merged);
    out.extend_from_slice(b"NAME");
    out.extend_from_slice(&(names.len() as u32).to_le_bytes());
    out.extend_from_slice(&names);
    while out.len() % 4 != 0 {
        out.push(0);
    }
    out
}

/// Nearest `ldr rt,[rn,#imm]` that ends at or before `end` and starts within VCALL_WINDOW bytes.
fn back_ldr(img: &Img, end: usize, ok: impl Fn(u32, u32, u32) -> bool) -> Option<(usize, u32, u32)> {
    let mut d = 2;
    while d <= VCALL_WINDOW && d <= end {
        let p = end - d;
        if let Some((rt, rn, imm)) = thumb_ldr_imm(img, p, end) {
            if p + 2 <= img.n && ok(rt, rn, imm) {
                return Some((p, imm, rn));
            }
        }
        d += 2;
    }
    None
}

/// Column-major section: tag, ncols, nrows, then each column as nrows little-endian u32.
fn section<const C: usize>(out: &mut Vec<u8>, tag: &[u8; 4], ncols: u32, rows: &[[u32; C]]) {
    out.extend_from_slice(tag);
    out.extend_from_slice(&ncols.to_le_bytes());
    out.extend_from_slice(&(rows.len() as u32).to_le_bytes());
    for c in 0..C {
        for r in rows {
            out.extend_from_slice(&r[c].to_le_bytes());
        }
    }
}
