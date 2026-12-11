//! a6700-xref: who references an address, without a linear sweep (F-214, F-215, F-229).
//!
//! Build: `cargo build --release --manifest-path tools/native/a6700-xref/Cargo.toml`
//! Test:  `cargo test --manifest-path tools/native/a6700-xref/Cargo.toml`
//!
//! ```text
//! a6700-xref thumb --image FILE --base 0x108000 --addr 0x11C6BD0 [--span N]
//! a6700-xref a64   --image FILE --base 0x0      --addr 0x4F1230  [--span N]
//! ```
//!
//! Every position is decoded independently (every 2 bytes for Thumb, every 4 for AArch64), so a
//! data block or an unaligned region cannot desynchronise the scan and hide a hit (F-214). The
//! price is that hits inside data are possible; each hit carries the raw encoding and the holder
//! address so the caller can judge. A target range is `[addr, addr + span)` (default span 1), so
//! a struct member such as `base + 0x10` is found with `--span 0x20`.
//!
//! thumb: aligned words in the range (struct holders, with the neighbouring words), `ldr rt,[pc,#]`
//! (T1, T2) whose literal is in the range, `movw`+`movt` pairs to the same register within 24
//! bytes, and `adr`. a64: `bl`/`b`, `adr`, `adrp`+`add` and `adrp`+`ldr/str` pairs (same
//! register, 16 instructions), `ldr xt,=literal` and 8-byte aligned words.
use std::env;
use std::fs;
use std::process::ExitCode;

#[derive(Debug, PartialEq, Eq)]
struct Hit {
    site: u64,
    kind: &'static str,
    detail: String,
}

fn u16le(d: &[u8], p: usize) -> Option<u16> {
    d.get(p..p + 2).map(|b| u16::from_le_bytes([b[0], b[1]]))
}
fn u32le(d: &[u8], p: usize) -> Option<u32> {
    d.get(p..p + 4).map(|b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
}
fn u64le(d: &[u8], p: usize) -> Option<u64> {
    d.get(p..p + 8).map(|b| u64::from_le_bytes(b.try_into().unwrap()))
}

fn in_range(v: u64, lo: u64, span: u64) -> bool {
    v >= lo && v - lo < span
}

fn thumb_scan(d: &[u8], base: u64, lo: u64, span: u64) -> Vec<Hit> {
    let mut hits = Vec::new();
    let end = d.len();
    // aligned words
    let mut p = 0;
    while p + 4 <= end {
        let v = u32le(d, p).unwrap() as u64;
        if in_range(v, lo, span) {
            let ctx: Vec<String> = (-2i64..=2)
                .filter(|k| *k != 0)
                .filter_map(|k| {
                    let q = p as i64 + 4 * k;
                    if q < 0 { None } else { u32le(d, q as usize).map(|w| format!("{:+}:{:#X}", 4 * k, w)) }
                })
                .collect();
            hits.push(Hit {
                site: base + p as u64,
                kind: "word",
                detail: format!("= {:#X} (+{:#X}); holder struct start {:#X}; neighbours {}", v, v - lo,
                    (base + p as u64) & !0xF, ctx.join(" ")),
            });
        }
        p += 4;
    }
    // halfword scan
    let mut p = 0;
    while p + 2 <= end {
        let h1 = u16le(d, p).unwrap();
        let pc = base + p as u64;
        // ldr rt,[pc,#imm8*4] (T1)
        if h1 & 0xF800 == 0x4800 {
            let rt = (h1 >> 8) & 7;
            let a = ((pc + 4) & !3) + 4 * (h1 & 0xFF) as u64;
            let off = (a - base) as usize;
            if let Some(v) = u32le(d, off).map(u64::from) {
                if in_range(v, lo, span) {
                    hits.push(Hit { site: pc, kind: "ldr-literal", detail: format!("ldr r{rt},[pc] literal {:#X} = {:#X}", a, v) });
                }
            }
        }
        if let Some(h2) = u16le(d, p + 2) {
            // ldr.w rt,[pc,#+-imm12] (T2)
            if (h1 == 0xF8DF || h1 == 0xF85F) && (h2 >> 12) != 0xF {
                let rt = h2 >> 12;
                let imm = (h2 & 0xFFF) as u64;
                let b = (pc + 4) & !3;
                let a = if h1 == 0xF8DF { b + imm } else { b.wrapping_sub(imm) };
                if a >= base {
                    if let Some(v) = u32le(d, (a - base) as usize).map(u64::from) {
                        if in_range(v, lo, span) {
                            hits.push(Hit { site: pc, kind: "ldr-literal", detail: format!("ldr.w r{rt},[pc] literal {:#X} = {:#X}", a, v) });
                        }
                    }
                }
            }
            // adr.w rd,#+-imm12 (addw/subw rd,pc)
            if (h1 == 0xF20F || h1 == 0xF2AF) && h2 & 0x8000 == 0 {
                let rd = (h2 >> 8) & 0xF;
                let imm = (((h1 >> 10) & 1) << 11 | ((h2 >> 12) & 7) << 8 | (h2 & 0xFF)) as u64;
                let b = (pc + 4) & !3;
                let a = if h1 == 0xF20F { b + imm } else { b.wrapping_sub(imm) };
                if in_range(a, lo, span) {
                    hits.push(Hit { site: pc, kind: "adr", detail: format!("adr.w r{rd} = {:#X}", a) });
                }
            }
            // movw rd,#imm16 followed by movt rd within 24 bytes
            if h1 & 0xFBF0 == 0xF240 && h2 & 0x8000 == 0 {
                let rd = (h2 >> 8) & 0xF;
                let lo16 = (((h1 & 0xF) << 12) | (((h1 >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xFF)) as u64;
                let mut q = p + 4;
                while q + 4 <= end && q <= p + 24 {
                    let (t1, t2) = (u16le(d, q).unwrap(), u16le(d, q + 2).unwrap());
                    if t1 & 0xFBF0 == 0xF2C0 && t2 & 0x8000 == 0 && (t2 >> 8) & 0xF == rd {
                        let hi16 = (((t1 & 0xF) << 12) | (((t1 >> 10) & 1) << 11) | (((t2 >> 12) & 7) << 8) | (t2 & 0xFF)) as u64;
                        let v = hi16 << 16 | lo16;
                        if in_range(v, lo, span) {
                            hits.push(Hit { site: pc, kind: "movw/movt", detail: format!("r{rd} = {:#X} (movt at {:#X})", v, base + q as u64) });
                        }
                        break;
                    }
                    q += 2;
                }
            }
        }
        p += 2;
    }
    hits.sort_by_key(|h| h.site);
    hits
}

fn sext(v: u32, bits: u32) -> i64 {
    ((v as i64) << (64 - bits)) >> (64 - bits)
}

fn a64_scan(d: &[u8], base: u64, lo: u64, span: u64) -> Vec<Hit> {
    let mut hits = Vec::new();
    let n = d.len() / 4;
    let ins = |i: usize| u32le(d, 4 * i).unwrap();
    for i in 0..n {
        let w = ins(i);
        let pc = base + 4 * i as u64;
        if w & 0x7C00_0000 == 0x1400_0000 {
            let t = pc.wrapping_add((sext(w & 0x03FF_FFFF, 26) * 4) as u64);
            if in_range(t, lo, span) {
                hits.push(Hit { site: pc, kind: if w >> 31 == 1 { "bl" } else { "b" }, detail: format!("-> {:#X}", t) });
            }
        }
        if w & 0x9F00_0000 == 0x1000_0000 {
            let imm = sext(((w >> 5) & 0x7FFFF) << 2 | ((w >> 29) & 3), 21);
            let t = pc.wrapping_add(imm as u64);
            if in_range(t, lo, span) {
                hits.push(Hit { site: pc, kind: "adr", detail: format!("x{} = {:#X}", w & 31, t) });
            }
        }
        if w & 0x9F00_0000 == 0x9000_0000 {
            let rd = w & 31;
            let imm = sext(((w >> 5) & 0x7FFFF) << 2 | ((w >> 29) & 3), 21) << 12;
            let page = (pc & !0xFFF).wrapping_add(imm as u64);
            for j in i + 1..(i + 17).min(n) {
                let v = ins(j);
                let vpc = base + 4 * j as u64;
                let (rn, rdv) = ((v >> 5) & 31, v & 31);
                if v & 0xFF80_0000 == 0x9100_0000 && rn == rd {
                    // add xd, xn, #imm12 {, lsl #12}
                    let imm12 = ((v >> 10) & 0xFFF) as u64;
                    let t = page + if v & 0x0040_0000 != 0 { imm12 << 12 } else { imm12 };
                    if in_range(t, lo, span) {
                        hits.push(Hit { site: pc, kind: "adrp+add", detail: format!("x{rd} page {:#X}; add at {:#X} -> {:#X}", page, vpc, t) });
                    }
                } else if v & 0x3B00_0000 == 0x3900_0000 && rn == rd {
                    // ldr/str (unsigned offset), scaled by size
                    let sz = v >> 30;
                    let t = page + (((v >> 10) & 0xFFF) as u64) * (1u64 << sz);
                    if in_range(t, lo, span) {
                        hits.push(Hit { site: pc, kind: "adrp+ldst", detail: format!("x{rd} page {:#X}; access at {:#X} -> {:#X}", page, vpc, t) });
                    }
                }
                if v & 0x9F00_0000 == 0x9000_0000 && rdv == rd {
                    break; // register rebuilt
                }
            }
        }
        if w & 0xFF00_0000 == 0x5800_0000 {
            let a = pc.wrapping_add((sext((w >> 5) & 0x7FFFF, 19) * 4) as u64);
            if a >= base {
                if let Some(v) = u64le(d, (a - base) as usize) {
                    if in_range(v, lo, span) {
                        hits.push(Hit { site: pc, kind: "ldr-literal", detail: format!("x{} <- [{:#X}] = {:#X}", w & 31, a, v) });
                    }
                }
            }
        }
    }
    let mut p = 0;
    while p + 8 <= d.len() {
        let v = u64le(d, p).unwrap();
        if in_range(v, lo, span) {
            hits.push(Hit { site: base + p as u64, kind: "word64", detail: format!("= {:#X} (+{:#X})", v, v - lo) });
        }
        p += 8;
    }
    hits.sort_by_key(|h| h.site);
    hits
}

fn num(s: &str) -> Result<u64, String> {
    let t = s.trim();
    let r = if let Some(h) = t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) { u64::from_str_radix(h, 16) } else { t.parse() };
    r.map_err(|_| format!("not a number: {s}"))
}

fn run(args: &[String]) -> Result<(), String> {
    let usage = "usage: a6700-xref thumb|a64 --image FILE --base ADDR --addr ADDR [--span N]";
    let mode = args.first().ok_or(usage)?.as_str();
    if mode != "thumb" && mode != "a64" {
        return Err(usage.into());
    }
    let (mut image, mut base, mut addr, mut span) = (None, 0u64, None, 1u64);
    let mut i = 1;
    while i < args.len() {
        let val = args.get(i + 1).ok_or(format!("{} needs a value", args[i]))?;
        match args[i].as_str() {
            "--image" => image = Some(val.clone()),
            "--base" => base = num(val)?,
            "--addr" => addr = Some(num(val)?),
            "--span" => span = num(val)?.max(1),
            o => return Err(format!("unknown option {o}; {usage}")),
        }
        i += 2;
    }
    let image = image.ok_or("--image is required")?;
    let addr = addr.ok_or("--addr is required")?;
    let d = fs::read(&image).map_err(|e| format!("cannot read {image}: {e}"))?;
    let hits = if mode == "thumb" { thumb_scan(&d, base, addr, span) } else { a64_scan(&d, base, addr, span) };
    println!("{mode} references to {:#X}..{:#X} in {image} (base {:#X}, {} bytes): {} hit(s)", addr, addr + span, base, d.len(), hits.len());
    for h in &hits {
        println!("  {:#X}  {:<10} {}", h.site, h.kind, h.detail);
    }
    if mode == "thumb" && addr >= base && addr < base + d.len() as u64 {
        println!("  note: the target lies inside the image; raw scans can also hit data bytes (every hit is an independent decode, not a sweep)");
    }
    Ok(())
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().skip(1).collect();
    match run(&args) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("a6700-xref: {e}");
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn put16(v: &mut Vec<u8>, h: u16) { v.extend_from_slice(&h.to_le_bytes()); }

    #[test]
    fn thumb_movw_movt_found_after_odd_data() {
        // 4 stray bytes (would desync a sweep), then movw r8,#0x13a ; movt r8,#0x8f
        let mut d = vec![0xFF, 0xFF, 0xFF, 0xFF];
        // imm16 0x13a = imm4 0, i 0, imm3 1, imm8 0x3A -> h2 = 1<<12 | 8<<8 | 0x3A
        put16(&mut d, 0xF240); put16(&mut d, 0x1000 | 0x0800 | 0x3A);
        put16(&mut d, 0xF2C0); put16(&mut d, 0x0800 | 0x8F);
        let hits = thumb_scan(&d, 0x1000, 0x008F_013A, 1);
        assert_eq!(hits.len(), 1, "{hits:?}");
        assert_eq!(hits[0].kind, "movw/movt");
        assert_eq!(hits[0].site, 0x1004);
    }

    #[test]
    fn thumb_ldr_literal_and_word() {
        // ldr r1,[pc,#0] at 0x2000: literal at align4(0x2004)+0 = 0x2004
        let mut d = Vec::new();
        put16(&mut d, 0x4900);
        put16(&mut d, 0xBF00);
        d.extend_from_slice(&0x0011_C6BDu32.to_le_bytes());
        let hits = thumb_scan(&d, 0x2000, 0x0011_C6BD, 1);
        let kinds: Vec<_> = hits.iter().map(|h| h.kind).collect();
        assert_eq!(kinds, vec!["ldr-literal", "word"]);
    }

    #[test]
    fn a64_bl_and_adrp_add() {
        let mut d = Vec::new();
        // 0x100: bl +0x20 -> 0x120
        d.extend_from_slice(&(0x9400_0000u32 | 8).to_le_bytes());
        // 0x104: adrp x0, page 0x5000 (pc page 0 -> +5 pages): immlo=5&3=1, immhi=1
        d.extend_from_slice(&(0x9000_0000u32 | (1 << 29) | (1 << 5)).to_le_bytes());
        // 0x108: add x0,x0,#0x34
        d.extend_from_slice(&(0x9100_0000u32 | (0x34 << 10)).to_le_bytes());
        let hits = a64_scan(&d, 0x100, 0x120, 1);
        assert_eq!(hits.len(), 1);
        assert_eq!(hits[0].kind, "bl");
        let hits = a64_scan(&d, 0x100, 0x5034, 1);
        assert_eq!(hits.len(), 1, "{hits:?}");
        assert_eq!(hits[0].kind, "adrp+add");
        assert_eq!(hits[0].site, 0x104);
    }
}
