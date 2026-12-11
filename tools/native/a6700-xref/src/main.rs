//! a6700-xref: who references an address, without a linear sweep (F-214, F-215, F-229).
//!
//! Build: `cargo build --release --manifest-path tools/native/a6700-xref/Cargo.toml`
//! Test:  `cargo test --manifest-path tools/native/a6700-xref/Cargo.toml`
//!
//! ```text
//! a6700-xref thumb --image FILE --base 0x108000 --addr 0x11C6BD0 [--span N]
//! a6700-xref a64   --image FILE --base 0x0      --addr 0x4F1230  [--span N]
//! a6700-xref field  --image FILE --base 0x108000 --offset 0x64 [--window 12]
//! ```
//!
//! `field` (F-198) lists Thumb accesses whose displacement is built in a register: `movw`/`movs
//! rX,#OFF` then `ldr/str{b,h} rt,[rB,rX]` (no shift), and `add{w} rD,rN,#K` then `[rD,#OFF-K]`,
//! within `--window` instructions and with no branch in between. The register being rewritten in
//! between is not checked here; `a6700_refs writes/reads` verifies each hit with a decode.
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

/// One register-built field access (F-198): a builder instruction (`movw`/`movs rX,#OFF`, or
/// `add rD,rN,#K`) and the load/store within `window` instructions that uses the built register.
#[derive(Debug, PartialEq, Eq)]
struct FieldHit {
    site: u64,
    built_at: u64,
    kind: &'static str, // "movw-index" or "add"
    store: bool,
    width: u32,
    base: Option<u32>, // add: rN of the add
    imm: u64,          // movw/movs: the offset; add: K
}

fn is_t32(h: u16) -> bool {
    matches!(h >> 11, 0x1D | 0x1E | 0x1F)
}

/// Branches, calls and returns end the window (a leads-only pass: no data flow across them).
fn is_flow(h: u16, h2: Option<u16>) -> bool {
    if is_t32(h) {
        let h2 = h2.unwrap_or(0);
        return (h & 0xF800 == 0xF000 && h2 & 0x8000 != 0) || (h & 0xFFF0 == 0xE8D0 && h2 & 0xFFE0 == 0xF000);
    }
    h & 0xF800 == 0xE000 || h & 0xF000 == 0xD000 || h & 0xF500 == 0xB100 || h & 0xFF00 == 0x4700 || h & 0xFF00 == 0xBD00
}

/// Register-offset load/store with no shift: (is_store, width, base, index, rt).
fn reg_offset_access(h: u16, h2: Option<u16>) -> Option<(bool, u32, u32, u32)> {
    if h >> 12 == 5 {
        // T16 `op rt,[rn,rm]`: str strh strb ldrsb ldr ldrh ldrb ldrsh
        let (st, w) = [(true, 4), (true, 2), (true, 1), (false, 1), (false, 4), (false, 2), (false, 1), (false, 2)][((h >> 9) & 7) as usize];
        return Some((st, w, ((h >> 3) & 7) as u32, ((h >> 6) & 7) as u32));
    }
    let h2 = h2?;
    if !is_t32(h) || h2 & 0x0FF0 != 0 || h & 0xF == 15 {
        return None;
    }
    let (st, w) = match h & 0xFFF0 {
        0xF840 => (true, 4), 0xF820 => (true, 2), 0xF800 => (true, 1),
        0xF850 => (false, 4), 0xF830 => (false, 2), 0xF810 => (false, 1), 0xF910 => (false, 1), 0xF930 => (false, 2),
        _ => return None,
    };
    Some((st, w, (h & 0xF) as u32, (h2 & 0xF) as u32))
}

/// Immediate-offset load/store: (is_store, width, base, disp). Thumb T16 imm5 and T32 imm12.
fn imm_access(h: u16, h2: Option<u16>) -> Option<(bool, u32, u32, u64)> {
    let imm5 = ((h >> 6) & 31) as u64;
    let b16 = ((h >> 3) & 7) as u32;
    match h & 0xF800 {
        0x6000 => return Some((true, 4, b16, imm5 * 4)),
        0x6800 => return Some((false, 4, b16, imm5 * 4)),
        0x7000 => return Some((true, 1, b16, imm5)),
        0x7800 => return Some((false, 1, b16, imm5)),
        0x8000 => return Some((true, 2, b16, imm5 * 2)),
        0x8800 => return Some((false, 2, b16, imm5 * 2)),
        _ => {}
    }
    let h2 = h2?;
    if !is_t32(h) || h & 0xF == 15 || h & 0xF == 13 {
        return None;
    }
    let (st, w) = match h & 0xFFF0 {
        0xF8C0 => (true, 4), 0xF8A0 => (true, 2), 0xF880 => (true, 1),
        0xF8D0 => (false, 4), 0xF8B0 => (false, 2), 0xF890 => (false, 1), 0xF990 => (false, 1), 0xF9B0 => (false, 2),
        _ => return None,
    };
    Some((st, w, (h & 0xF) as u32, (h2 & 0xFFF) as u64))
}

fn field_scan(d: &[u8], base: u64, offset: u64, window: usize) -> Vec<FieldHit> {
    let mut hits = Vec::new();
    let mut p = 0;
    while p + 2 <= d.len() {
        let h1 = u16le(d, p).unwrap();
        let h2 = u16le(d, p + 2);
        // builder: (register, kind, K, length)
        let mut b: Option<(u32, &'static str, u64, usize)> = None;
        if h1 & 0xF800 == 0x2000 && ((h1 & 0xFF) as u64) == offset && offset != 0 {
            b = Some((((h1 >> 8) & 7) as u32, "movw-index", offset, 2)); // movs rd,#imm8
        } else if let Some(h2) = h2 {
            if is_t32(h1) && h2 & 0x8000 == 0 {
                let (i, imm3, imm8) = (((h1 >> 10) & 1) as u64, ((h2 >> 12) & 7) as u64, (h2 & 0xFF) as u64);
                let rd = ((h2 >> 8) & 0xF) as u32;
                let rn = (h1 & 0xF) as u32;
                if h1 & 0xFBF0 == 0xF240 && rd != 15 {
                    let v = (((h1 & 0xF) as u64) << 12) | (i << 11) | (imm3 << 8) | imm8;
                    if v == offset && offset != 0 {
                        b = Some((rd, "movw-index", v, 4));
                    }
                } else if h1 & 0xFBF0 == 0xF200 && rn != 15 && rd != 15 {
                    let k = (i << 11) | (imm3 << 8) | imm8; // addw rd,rn,#imm12
                    if k != 0 && k <= offset {
                        b = Some((rd, "add", k, 4));
                    }
                } else if h1 & 0xFBE0 == 0xF100 && rn != 15 && rd != 15 && (h2 & 0x0F00) != 0x0F00 {
                    // add{s}.w rd,rn,#modified-immediate (small immediates only: imm8 form)
                    if i == 0 && imm3 == 0 && imm8 != 0 && imm8 <= offset {
                        b = Some((rd, "add", imm8, 4));
                    }
                }
            }
        }
        if let Some((rd, kind, k, blen)) = b {
            let add_rn = if kind == "add" { Some(((h1 & 0xF) as u32, rd)) } else { None };
            let mut q = p + blen;
            for _ in 0..window {
                let (Some(a1), a2) = (u16le(d, q), u16le(d, q + 2)) else { break };
                let len = if is_t32(a1) { 4 } else { 2 };
                if is_flow(a1, a2) {
                    break;
                }
                if kind == "movw-index" {
                    if let Some((st, w, bs, ix)) = reg_offset_access(a1, a2) {
                        if ix == rd && bs != rd {
                            hits.push(FieldHit { site: base + q as u64, built_at: base + p as u64, kind, store: st, width: w, base: None, imm: k });
                            break;
                        }
                    }
                } else if let Some((st, w, bs, disp)) = imm_access(a1, a2) {
                    if bs == rd && k + disp == offset {
                        hits.push(FieldHit { site: base + q as u64, built_at: base + p as u64, kind, store: st, width: w, base: add_rn.map(|x| x.0), imm: k });
                        break;
                    }
                }
                q += len;
            }
        }
        p += 2;
    }
    hits.sort_by_key(|h| (h.site, h.built_at));
    hits
}

fn num(s: &str) -> Result<u64, String> {
    let t = s.trim();
    let r = if let Some(h) = t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) { u64::from_str_radix(h, 16) } else { t.parse() };
    r.map_err(|_| format!("not a number: {s}"))
}

fn run(args: &[String]) -> Result<(), String> {
    let usage = "usage: a6700-xref thumb|a64 --image FILE --base ADDR --addr ADDR [--span N] | field --image FILE --base ADDR --offset N [--window N]";
    let mode = args.first().ok_or(usage)?.as_str();
    if mode != "thumb" && mode != "a64" && mode != "field" {
        return Err(usage.into());
    }
    let (mut image, mut base, mut addr, mut span) = (None, 0u64, None, 1u64);
    let mut window = 12usize;
    let mut i = 1;
    while i < args.len() {
        let val = args.get(i + 1).ok_or(format!("{} needs a value", args[i]))?;
        match args[i].as_str() {
            "--image" => image = Some(val.clone()),
            "--base" => base = num(val)?,
            "--addr" => addr = Some(num(val)?),
            "--span" => span = num(val)?.max(1),
            "--offset" => addr = Some(num(val)?),
            "--window" => window = num(val)? as usize,
            o => return Err(format!("unknown option {o}; {usage}")),
        }
        i += 2;
    }
    let image = image.ok_or("--image is required")?;
    let addr = addr.ok_or("--addr is required")?;
    let d = fs::read(&image).map_err(|e| format!("cannot read {image}: {e}"))?;
    if mode == "field" {
        let hits = field_scan(&d, base, addr, window);
        println!("field accesses at offset {:#X} built in registers in {image} (base {:#X}, window {window}): {} hit(s)", addr, base, hits.len());
        for h in &hits {
            println!("  {:#X}  field {:#X} {} {} {} {:#X}", h.site, h.built_at, h.kind, if h.store { "store" } else { "load" }, h.width, h.imm);
        }
        return Ok(());
    }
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
    fn field_movw_register_offset_store_and_add_form() {
        // movw r3,#0x64 ; strb r1,[r0,r3]  -> store, width 1
        let mut d = Vec::new();
        put16(&mut d, 0xF240); put16(&mut d, 0x0300 | 0x64);
        put16(&mut d, 0x54C1); // strb r1,[r0,r3]: 0101 010 011 000 001
        // add.w r2,r0,#0x60 ; ldr r1,[r2,#4] -> offset 0x64 load
        put16(&mut d, 0xF200); put16(&mut d, 0x0200 | 0x60);
        put16(&mut d, 0x6851); // ldr r1,[r2,#4]
        let hits = field_scan(&d, 0x1000, 0x64, 12);
        assert_eq!(hits.len(), 2, "{hits:?}");
        assert_eq!((hits[0].site, hits[0].built_at, hits[0].kind, hits[0].store, hits[0].width), (0x1004, 0x1000, "movw-index", true, 1));
        assert_eq!((hits[1].site, hits[1].kind, hits[1].store, hits[1].width, hits[1].imm), (0x100A, "add", false, 4, 0x60));
    }

    #[test]
    fn field_stops_at_branch_and_ignores_other_offsets_and_shifts() {
        let mut d = Vec::new();
        put16(&mut d, 0xF240); put16(&mut d, 0x0300 | 0x64);
        put16(&mut d, 0xE7FE); // b . ends the window
        put16(&mut d, 0x54C1);
        // movw r3,#0x65 ; strb r1,[r0,r3] (other offset)
        put16(&mut d, 0xF240); put16(&mut d, 0x0300 | 0x65);
        put16(&mut d, 0x54C1);
        // movw r3,#0x64 ; str.w r1,[r0,r3,lsl #2] (shifted: not offset 0x64)
        put16(&mut d, 0xF240); put16(&mut d, 0x0300 | 0x64);
        put16(&mut d, 0xF840); put16(&mut d, 0x1020 | 3);
        assert!(field_scan(&d, 0x2000, 0x64, 12).is_empty());
        // wide store without shift: str.w r1,[r0,r3]
        let mut e = Vec::new();
        put16(&mut e, 0xF240); put16(&mut e, 0x0300 | 0x64);
        put16(&mut e, 0xF840); put16(&mut e, 0x1000 | 3);
        let h = field_scan(&e, 0x2000, 0x64, 12);
        assert_eq!(h.len(), 1);
        assert_eq!((h[0].width, h[0].store), (4, true));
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
