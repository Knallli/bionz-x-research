//! One-pass reference index for a flat Thumb-2 image (a6700 CP `cpapp-b.bin`).
//!
//! Usage: a6700-index <image> <base> <out>
//!
//! The record definitions are the contract shared with the pure-Python fallback in
//! `tools/research/a6700_refs.py` (`build_index_python`); both must write identical bytes.
//! Every address in the index is `base + file offset` (the Ghidra address of the CP image).
//! Candidates come from a raw pattern scan at every 2-byte (Thumb) or 4-byte (words, A32)
//! position. A second pass sweeps the image by Thumb instruction length from `push {..,lr}`
//! prologue anchors, skipping literal pools (forward LDR literal targets) and TBB/TBH tables,
//! and every code-site record carries the decode confidence of its site (`conf` column): a
//! BL pattern that starts in the middle of another instruction or inside a pool is kept but
//! marked, and only decoded records create function-entry candidates.

use std::env;
use std::fs;
use std::io::Write;
use std::process::ExitCode;

const MAGIC: &[u8; 8] = b"A6IDX005";
const MOVT_WINDOW: usize = 24; // bytes after a MOVW that may hold its MOVT
const VCALL_WINDOW: usize = 16; // bytes searched backwards for each LDR of a virtual call
const NAME_MAX: usize = 256;
const FAR_ENTRY: usize = 0x10000; // an instruction further than this from its anchor is "unanchored"
const STRING_MAX: usize = 256; // longest inline ADR string marked as data
const TBB_WINDOW: usize = 16; // bytes searched backwards from TBB/TBH for `cmp rm,#imm8`

// decode confidence of a record's site
const CONF_DATA: u8 = 1; // inside a literal pool or branch table (0: mid-instruction)
const CONF_UNANCHORED: u8 = 2; // instruction boundary, but no prologue anchor within FAR_ENTRY
const CONF_DECODED: u8 = 3; // instruction boundary of the sweep from a prologue anchor
const DATA_POOL: u8 = 1;
const DATA_TABLE: u8 = 2;

// edge kinds
const K_BL: u32 = 0;
const K_BLX: u32 = 1;
const K_BW: u32 = 2;
const K_A32_BL: u32 = 3;
const K_A32_BLX: u32 = 4;
const K_TBB: u32 = 5; // case target of a TBB table (site = the TBB instruction)
const K_TBH: u32 = 6; // case target of a TBH table

// entry flags
const F_BL: u32 = 1;
const F_BW: u32 = 2;
const F_VSLOT: u32 = 4;
const F_PROLOGUE: u32 = 8;
const F_MOVW: u32 = 16;
const F_VSLOT_ANON: u32 = 64; // slot of a pointer run without RTTI (weak)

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

// Field accesses (FACC rows: offset, site, info, conf); see `field_rows` in a6700_refs.py.
// info = family | rn << 4 | rt << 8 | width << 12 | writeback << 16 | form << 18.
const FAM_WIDTH: [u32; 12] = [4, 1, 2, 4, 1, 2, 1, 2, 4, 4, 4, 4];

fn facc(fam: u32, rn: u32, rt: u32, wb: u32, form: u32) -> u32 {
    fam | rn << 4 | rt << 8 | FAM_WIDTH[fam as usize] << 12 | wb << 16 | form << 18
}

fn imm12_fam(top: u32) -> Option<u32> {
    Some(match top {
        0xF8C0 => 0, 0xF880 => 1, 0xF8A0 => 2, 0xF8D0 => 3, 0xF890 => 4, 0xF8B0 => 5,
        0xF990 => 6, 0xF9B0 => 7,
        _ => return None,
    })
}

fn imm8_fam(top: u32) -> Option<u32> {
    Some(match top {
        0xF840 => 0, 0xF800 => 1, 0xF820 => 2, 0xF850 => 3, 0xF810 => 4, 0xF830 => 5,
        0xF910 => 6, 0xF930 => 7,
        _ => return None,
    })
}

/// (offset, info) rows of one Thumb instruction; `h2` is used only when `ln == 4`.
fn field_rows(h: u32, h2: u32, ln: usize, out: &mut Vec<(u32, u32)>) {
    if ln == 2 {
        let t = h >> 11;
        let e = match t {
            0x0C => Some((0, 4)), 0x0D => Some((3, 4)), 0x0E => Some((1, 1)),
            0x0F => Some((4, 1)), 0x10 => Some((2, 2)), 0x11 => Some((5, 2)),
            _ => None,
        };
        if let Some((fam, sc)) = e {
            out.push((((h >> 6) & 31) * sc, facc(fam, (h >> 3) & 7, h & 7, 0, 0)));
        } else if t == 0x18 || t == 0x19 {
            let rn = (h >> 8) & 7;
            let fam = if t == 0x18 { 10 } else { 11 };
            let wb = if fam == 10 || (h >> rn) & 1 == 0 { 1 } else { 0 };
            let mut i = 0;
            for r in 0..8 {
                if (h >> r) & 1 != 0 {
                    out.push((4 * i, facc(fam, rn, r, wb, 4)));
                    i += 1;
                }
            }
        }
        return;
    }
    let rn = h & 0xF;
    if rn == 15 || rn == 13 {
        return;
    }
    let top = h & 0xFFF0;
    if let Some(fam) = imm12_fam(top) {
        out.push((h2 & 0xFFF, facc(fam, rn, h2 >> 12, 0, 1)));
        return;
    }
    if let Some(fam) = imm8_fam(top) {
        if (h2 & 0x0E00) == 0x0E00 {
            out.push((h2 & 0xFF, facc(fam, rn, h2 >> 12, (h2 >> 8) & 1, 2)));
        } else if (h2 & 0x0D00) == 0x0900 {
            // F-096: post-indexed `[rN],#+-imm` accesses offset 0 (form 5 "post").
            out.push((0, facc(fam, rn, h2 >> 12, 1, 5)));
        }
        return;
    }
    let pm = h & 0xFF70;
    if pm == 0xE860 || pm == 0xE870 {
        // F-096: strd/ldrd post-indexed.
        let fam = if pm == 0xE860 { 8 } else { 9 };
        out.push((0, facc(fam, rn, h2 >> 12, 1, 5)));
        out.push((4, facc(fam, rn, (h2 >> 8) & 0xF, 1, 5)));
        return;
    }
    let m = h & 0xFFD0;
    if m == 0xE9C0 || m == 0xE9D0 {
        let fam = if m == 0xE9C0 { 8 } else { 9 };
        let imm = (h2 & 0xFF) * 4;
        let wb = (h >> 5) & 1;
        out.push((imm, facc(fam, rn, h2 >> 12, wb, 3)));
        out.push((imm + 4, facc(fam, rn, (h2 >> 8) & 0xF, wb, 3)));
    } else if m == 0xE880 || m == 0xE890 {
        let fam = if m == 0xE880 { 10 } else { 11 };
        let wb = (h >> 5) & 1;
        let mut i = 0;
        for r in 0..16 {
            if (h2 >> r) & 1 != 0 {
                out.push((4 * i, facc(fam, rn, r, wb, 4)));
                i += 1;
            }
        }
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
    let nh = n / 2;

    // ---- pass 1: raw candidates at every halfword (offsets, not addresses)
    let mut raw_edges: Vec<(u32, usize, u32)> = Vec::new(); // dst, src off, kind
    let mut raw_movs: Vec<(u32, usize, u32, usize)> = Vec::new(); // value, movw off, rd, movt off
    let mut raw_ldrs: Vec<(u32, usize, u32, u32)> = Vec::new(); // value, off, lit, rt
    let mut prologues: Vec<usize> = Vec::new();
    let mut blx_regs: Vec<usize> = Vec::new();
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
            let hit = match h2 & 0x5000 {
                0x5000 => Some((pc as i64 + imm, K_BL)),
                0x4000 if (h2 & 1) == 0 => Some(((pc & !3) as i64 + imm, K_BLX)),
                0x1000 => Some((pc as i64 + imm, K_BW)),
                _ => None,
            };
            if let Some((dst, kind)) = hit {
                if dst >= base as i64 && dst < base as i64 + n as i64 {
                    raw_edges.push((dst as u32, off, kind));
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
                        raw_movs.push((v, off, rd, off + k));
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
                    raw_ldrs.push((v, off, a, rt));
                }
            }
        }
        // prologues: push {..., lr} / stmdb sp!, {..., lr} without sp and pc
        if (h1 & 0xFF00) == 0xB500 || (four && h1 == 0xE92D && (h2 & 0xE000) == 0x4000) {
            prologues.push(off);
        }
        if (h1 & 0xFF87) == 0x4780 {
            blx_regs.push(off);
        }
        off += 2;
    }

    // ---- pass 2: boundary sweep from prologue anchors (instruction starts, pools, tables)
    let mut blt = vec![0u8; nh];
    for e in &raw_edges {
        if e.2 == K_BL {
            blt[((e.0 - base) >> 1) as usize] = 1;
        }
    }
    let mut bnd = vec![0u8; nh];
    let mut dat = vec![0u8; nh];
    let abase = (base & 3) as usize;
    let mut pos = 0usize;
    let mut last_anchor: i64 = -(FAR_ENTRY as i64) - 1;
    let mut ai = 0usize;
    let na = prologues.len();
    let mut next_a = if na > 0 { prologues[0] } else { n + 1 };
    let mut tables: Vec<(usize, usize, bool)> = Vec::new(); // instruction offset, cases, tbh
    let mut faccs: Vec<[u32; 4]> = Vec::new(); // offset, site, info, conf
    let mut frow: Vec<(u32, u32)> = Vec::new();
    while pos + 2 <= n {
        if pos >= next_a {
            while ai < na && prologues[ai] <= pos {
                let a = prologues[ai];
                ai += 1;
                if a == pos {
                    last_anchor = a as i64;
                } else if blt[a >> 1] != 0 {
                    // covered by the previous instruction but also a BL target: resync
                    pos = a;
                    last_anchor = a as i64;
                }
            }
            next_a = if ai < na { prologues[ai] } else { n + 1 };
        }
        let i = pos >> 1;
        if dat[i] != 0 {
            pos += 2;
            continue;
        }
        bnd[i] = if pos as i64 - last_anchor <= FAR_ENTRY as i64 { CONF_DECODED } else { CONF_UNANCHORED };
        let h = img.hw(pos);
        let ln = if (h >> 8) >= 0xE8 { 4 } else { 2 };
        if ln == 4 && pos + 4 > n {
            break;
        }
        let t5 = h >> 11;
        if (0x0C..=0x11).contains(&t5) || t5 == 0x18 || t5 == 0x19
            || (ln == 4 && ((h >> 9) == 0x74 || (h >> 9) == 0x7C))
        {
            frow.clear();
            field_rows(h, if ln == 4 { img.hw(pos + 2) } else { 0 }, ln, &mut frow);
            for &(fo, info) in &frow {
                faccs.push([fo, img.va(pos), info, bnd[i] as u32]);
            }
        }
        if (h & 0xF800) == 0x4800 {
            let a = ((pos + 4 + abase) & !3) - abase + ((h & 0xFF) * 4) as usize;
            if pos < a && a + 4 <= n {
                dat[a >> 1] = DATA_POOL;
                dat[(a >> 1) + 1] = DATA_POOL;
            }
        } else if (h & 0xF800) == 0xA000 {
            let a = ((pos + 4 + abase) & !3) - abase + ((h & 0xFF) * 4) as usize;
            mark_string(&img, &mut dat, pos, a, abase);
        } else if ln == 4 && (h & 0xFBFF) == 0xF20F && (img.hw(pos + 2) & 0x8000) == 0 {
            let h2 = img.hw(pos + 2);
            let imm = (((h >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xFF);
            let a = ((pos + 4 + abase) & !3) - abase + imm as usize;
            mark_string(&img, &mut dat, pos, a, abase);
        } else if ln == 4 {
            let h2 = img.hw(pos + 2);
            if (h & 0xFF7F) == 0xF85F && (h & 0x80) != 0 {
                let a = ((pos + 4 + abase) & !3) - abase + (h2 & 0xFFF) as usize;
                if pos < a && a + 4 <= n {
                    dat[a >> 1] = DATA_POOL;
                    dat[(a >> 1) + 1] = DATA_POOL;
                }
            } else if h == 0xE8DF && (h2 & 0xFFE0) == 0xF000 {
                // TBB/TBH [pc, rm]: the table follows; its size from `cmp rm,#imm8` before it
                let rm = h2 & 0xF;
                let mut count = 0usize;
                let mut d = 2;
                while d <= TBB_WINDOW && d <= pos {
                    let q = pos - d;
                    if bnd[q >> 1] != 0 && (img.hw(q) & 0xFF00) == (0x2800 | (rm << 8)) {
                        count = (img.hw(q) & 0xFF) as usize + 1;
                        break;
                    }
                    d += 2;
                }
                if count > 0 {
                    tables.push((pos, count, (h2 & 0x10) != 0));
                    let tlen = count * if (h2 & 0x10) != 0 { 2 } else { 1 };
                    let mut t = pos + 4;
                    let stop = (n & !1).min(t + ((tlen + 1) & !1));
                    while t < stop {
                        dat[t >> 1] = DATA_TABLE;
                        t += 2;
                    }
                }
            }
        }
        pos += ln;
    }
    let conf = |off: usize| -> u32 {
        let i = off >> 1;
        if dat[i] != 0 {
            CONF_DATA as u32
        } else {
            bnd[i] as u32
        }
    };

    // ---- records with their decode confidence
    let mut edges: Vec<[u32; 4]> = raw_edges.iter().map(|e| [e.0, img.va(e.1), e.2, conf(e.1)]).collect();
    let mut movs: Vec<[u32; 4]> =
        raw_movs.iter().map(|m| [m.0, img.va(m.1), m.2, conf(m.1).min(conf(m.3))]).collect();
    let mut ldrs: Vec<[u32; 5]> = raw_ldrs.iter().map(|l| [l.0, img.va(l.1), l.2, l.3, conf(l.1)]).collect();
    let prol: Vec<[u32; 2]> = prologues.iter().map(|p| [img.va(*p), conf(*p)]).collect();

    // virtual call: ldr rV,[rObj,#0]; ldr rF,[rV,#off]; blx rF, each on a decoded boundary
    let back_ldr = |end: usize, ok: &dyn Fn(u32, u32, u32) -> bool| -> Option<(usize, u32, u32)> {
        let mut d = 2;
        while d <= VCALL_WINDOW && d <= end {
            let p = end - d;
            if bnd[p >> 1] != 0 && dat[p >> 1] == 0 {
                if let Some((rt, rn, imm)) = thumb_ldr_imm(&img, p, end) {
                    if ok(rt, rn, imm) {
                        return Some((p, imm, rn));
                    }
                }
            }
            d += 2;
        }
        None
    };
    let mut vcalls: Vec<[u32; 6]> = Vec::new();
    for &off in &blx_regs {
        if bnd[off >> 1] == 0 || dat[off >> 1] != 0 {
            continue;
        }
        let rf = (img.hw(off) >> 3) & 0xF;
        if let Some((p, voff, rv)) = back_ldr(off, &|rt, _rn, _imm| rt == rf) {
            if let Some((q, _, robj)) = back_ldr(p, &|rt, _rn, imm| rt == rv && imm == 0) {
                let c = bnd[off >> 1].min(bnd[p >> 1]).min(bnd[q >> 1]) as u32;
                vcalls.push([voff, img.va(off), img.va(p), img.va(q), (robj << 8) | (rv << 4) | rf, c]);
            }
        }
    }

    // TBB/TBH case targets: table base = instruction + 4, target = base + 2 * entry
    for &(tpos, count, tbh) in &tables {
        let tb = tpos + 4;
        for k in 0..count {
            let e = if tbh {
                if tb + 2 * k + 2 > n {
                    break;
                }
                img.hw(tb + 2 * k) as usize
            } else {
                if tb + k + 1 > n {
                    break;
                }
                data[tb + k] as usize
            };
            let t = tb + 2 * e;
            if t < n {
                edges.push([img.va(t), img.va(tpos), if tbh { K_TBH } else { K_TBB }, bnd[tpos >> 1] as u32]);
            }
        }
    }

    // A32 BL / BLX immediates at word positions (never decoded: the sweep is Thumb only)
    let mut off = 0usize;
    while off + 4 <= n {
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
                let c = if dat[off >> 1] != 0 { CONF_DATA as u32 } else { CONF_UNANCHORED as u32 };
                edges.push([dst as u32, img.va(off), kind, c]);
            }
        }
        off += 4;
    }

    // aligned words and vtable runs
    let mut words: Vec<[u32; 2]> = Vec::new(); // value, addr
    let mut vtables: Vec<[u32; 5]> = Vec::new(); // start, count, tinfo, name off, name len
    let mut names: Vec<u8> = Vec::new();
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

    // function-entry candidates: decoded records and vtable slots only
    let mut entries: Vec<[u32; 2]> = Vec::new();
    for e in &edges {
        if e[3] != CONF_DECODED as u32 {
            continue;
        }
        match e[2] {
            K_BL => entries.push([e[0], F_BL]),
            K_BW => entries.push([e[0], F_BW]),
            _ => {}
        }
    }
    for p in &prol {
        if p[1] >= CONF_UNANCHORED as u32 {
            entries.push([p[0], F_PROLOGUE]);
        }
    }
    for m in &movs {
        if m[0] & 1 == 1 && m[3] == CONF_DECODED as u32 {
            entries.push([m[0] & !1, F_MOVW]);
        }
    }
    for vt in &vtables {
        let bit = if vt[4] != 0 { F_VSLOT } else { F_VSLOT_ANON };
        for i in 0..vt[1] {
            let w = img.word_at(vt[0] + 4 * i).unwrap();
            entries.push([w & !1, bit]);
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

    // literal pool / branch table ranges
    let mut ranges: Vec<[u32; 3]> = Vec::new();
    let mut i = 0usize;
    while i < nh {
        let k = dat[i];
        if k == 0 {
            i += 1;
            continue;
        }
        let mut j = i;
        while j < nh && dat[j] == k {
            j += 1;
        }
        ranges.push([img.va(2 * i), img.va(2 * j), k as u32]);
        i = j;
    }

    edges.sort_unstable();
    edges.dedup();
    movs.sort_unstable();
    words.sort_unstable();
    ldrs.sort_unstable();
    vcalls.sort_unstable();
    faccs.sort_unstable();

    let mut out = Vec::new();
    out.extend_from_slice(MAGIC);
    out.extend_from_slice(&base.to_le_bytes());
    out.extend_from_slice(&(n as u32).to_le_bytes());
    out.extend_from_slice(&10u32.to_le_bytes());
    section(&mut out, b"EDGE", 4, &edges);
    section(&mut out, b"MOVW", 4, &movs);
    section(&mut out, b"WORD", 2, &words);
    section(&mut out, b"LDRL", 5, &ldrs);
    section(&mut out, b"PROL", 2, &prol);
    section(&mut out, b"VCAL", 6, &vcalls);
    section(&mut out, b"VTAB", 5, &vtables);
    section(&mut out, b"ENTR", 2, &merged);
    section(&mut out, b"DATA", 3, &ranges);
    section(&mut out, b"FACC", 4, &faccs);
    out.extend_from_slice(b"NAME");
    out.extend_from_slice(&(names.len() as u32).to_le_bytes());
    out.extend_from_slice(&names);
    while out.len() % 4 != 0 {
        out.push(0);
    }
    out
}

/// ADR to a printable NUL-terminated string ahead of `pos`: inline data up to the next word.
fn mark_string(img: &Img, dat: &mut [u8], pos: usize, a: usize, abase: usize) {
    let n = img.n;
    if !(pos < a && a < n) {
        return;
    }
    let mut k = 0usize;
    while k < STRING_MAX && a + k < n {
        let c = img.d[a + k];
        if c == 0 {
            break;
        }
        if !((0x20..=0x7E).contains(&c) || c == 9 || c == 10 || c == 13) {
            return;
        }
        k += 1;
    }
    if k == 0 || k == STRING_MAX || a + k >= n {
        return;
    }
    let end = (n & !1).min(((a + k + 1 + abase + 3) & !3) - abase);
    let mut t = a & !1;
    while t < end {
        dat[t >> 1] = DATA_POOL;
        t += 2;
    }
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
