//! Message-queue id lookup across CP and AP (F-201): decode the id, find the code that builds it,
//! and list who sends on it in recorded runs.
//!
//!   a6700-trace qid ID [ID ...] [--thumb FILE[@BASE]]... [--a64 FILE[@BASE]]... [--symbols NM]
//!                      [--cp TRACE_DIR] [--ap TRACE_DIR] [--cp-symbols NM] [--ic LO..HI] [--limit N]
//!
//! Every code image the processor runs must be given: the CP image (`--thumb`), and on the AP the
//! rootfs binaries, kernel modules, `vmlinux.bin` and `av-cam.bin` (`--a64`). An id built only in an
//! image that was not given is invisible (E9771: the owner of 0x80C2019F was `av-cam.bin`).
//! The scan is a raw pattern search, not a disassembly, so linear-sweep desynchronisation (F-214)
//! cannot hide a hit:
//!   Thumb-2: `movw rd,#lo` and `movt rd,#hi` of the same register within 12 halfwords, either order;
//!   AArch64: `movz`/`movk` (W or X) of the same register, halfwords 0 and 1, within 6 instructions.
//! Ids below 0x10000 have no upper half and would match every `movw`: they are not scanned (use
//! `a6700_binsearch consts` for those). Trace directories give the senders of the id (see senders.rs).
use crate::chain::Syms;

/// Text decoding of an id by the rule re-derived from `osal_snd_msg` (E9770): a set bit 31 with
/// bits 30..28 not equal to 1 addresses the peer processor; the low 16 bits are the queue index.
pub fn decode(id: u32) -> String {
    let remote = id & 0x8000_0000 != 0 && (id >> 28) & 7 != 1;
    format!("0x{id:08X}: bit31 {}, bits30..28 {}, low16 (queue index) 0x{:X}: {} [I: rule from the osal_snd_msg decompile, E9770]",
            id >> 31, (id >> 28) & 7, id & 0xFFFF,
            if remote { "goes to the peer processor (remote form)" } else { "handled locally (local form)" })
}

fn h(d: &[u8], o: usize) -> Option<u16> { Some(u16::from_le_bytes(d.get(o..o + 2)?.try_into().ok()?)) }
fn w(d: &[u8], o: usize) -> Option<u32> { Some(u32::from_le_bytes(d.get(o..o + 4)?.try_into().ok()?)) }

/// (imm16, rd, is_movt) of a Thumb-2 movw/movt at halfword offset `o`.
fn t32_mov(d: &[u8], o: usize) -> Option<(u32, u32, bool)> {
    let (a, b) = (h(d, o)? as u32, h(d, o + 2)? as u32);
    let movt = match a & 0xFBF0 { 0xF240 => false, 0xF2C0 => true, _ => return None };
    if b & 0x8000 != 0 { return None; }
    let imm = ((a & 0xF) << 12) | (((a >> 10) & 1) << 11) | (((b >> 12) & 7) << 8) | (b & 0xFF);
    Some((imm, (b >> 8) & 0xF, movt))
}

/// Offsets of the first instruction of a movw/movt pair that builds `value` (Thumb-2).
pub fn scan_thumb(d: &[u8], value: u32) -> Vec<usize> {
    let (lo, hi) = (value & 0xFFFF, value >> 16);
    let mut out = vec![];
    let mut o = 0;
    while o + 4 <= d.len() {
        if let Some((imm, rd, movt)) = t32_mov(d, o) {
            let want = if movt { hi } else { lo };
            let other = if movt { lo } else { hi };
            if imm == want {
                for k in 2..=12 {
                    if let Some((i2, r2, m2)) = t32_mov(d, o + 2 * k) {
                        if r2 == rd && m2 != movt && i2 == other { out.push(o); break; }
                    }
                }
            }
        }
        o += 2;
    }
    out
}

/// (imm16, rd, shift halfword, is_movk) of an AArch64 movz/movk.
fn a64_mov(x: u32) -> Option<(u32, u32, u32, bool)> {
    let movk = match x & 0x7F80_0000 { 0x5280_0000 => false, 0x7280_0000 => true, _ => return None };
    Some(((x >> 5) & 0xFFFF, x & 31, (x >> 21) & 3, movk))
}

pub fn scan_a64(d: &[u8], value: u32) -> Vec<usize> {
    let (lo, hi) = (value & 0xFFFF, value >> 16);
    let mut out = vec![];
    let mut o = 0;
    while o + 4 <= d.len() {
        if let Some((imm, rd, hw, _)) = a64_mov(w(d, o).unwrap()) {
            if (hw == 0 && imm == lo) || (hw == 1 && imm == hi) {
                for k in 1..=6 {
                    if let Some(x) = w(d, o + 4 * k) {
                        if let Some((i2, r2, h2, _)) = a64_mov(x) {
                            if r2 == rd && ((hw == 0 && h2 == 1 && i2 == hi) || (hw == 1 && h2 == 0 && i2 == lo)) { out.push(o); break; }
                        }
                    }
                }
            }
        }
        o += 4;
    }
    out
}

struct Image { path: String, base: u64, data: Vec<u8>, a64: bool }

fn parse_image(spec: &str, a64: bool) -> Result<Image, String> {
    let (p, base) = match spec.rsplit_once('@') { Some((p, b)) => (p, crate::num(b)?), None => (spec, 0) };
    Ok(Image { path: p.to_string(), base, data: std::fs::read(p).map_err(|e| format!("{p}: {e}"))?, a64 })
}

pub fn cli(args: &[String]) -> Result<String, String> {
    let (mut ids, mut imgs, mut syms_f, mut cp, mut ap, mut cp_syms, mut win, mut limit) =
        (Vec::<u32>::new(), Vec::<Image>::new(), None::<String>, None::<String>, None::<String>, None::<String>, None, 20usize);
    let mut i = 0;
    while i < args.len() {
        let a = args[i].as_str();
        if !a.starts_with("--") { ids.push(crate::num(a)? as u32); i += 1; continue; }
        let v = args.get(i + 1).ok_or_else(|| format!("{a} needs a value"))?;
        match a {
            "--thumb" => imgs.push(parse_image(v, false)?),
            "--a64" => imgs.push(parse_image(v, true)?),
            "--symbols" => syms_f = Some(v.clone()),
            "--cp-symbols" => cp_syms = Some(v.clone()),
            "--cp" => cp = Some(v.clone()),
            "--ap" => ap = Some(v.clone()),
            "--ic" => win = Some(crate::senders::parse_window(v)?),
            "--limit" => limit = crate::num(v)? as usize,
            x => return Err(format!("unknown option {x}")),
        }
        i += 2;
    }
    if ids.is_empty() { return Err("usage: a6700-trace qid ID... [--thumb FILE[@BASE]] [--a64 FILE[@BASE]] [--symbols NM] [--cp DIR] [--ap DIR]".into()); }
    let load = |f: &Option<String>| -> Result<Syms, String> {
        Ok(Syms::parse(&match f { Some(p) => std::fs::read_to_string(p).map_err(|e| format!("{p}: {e}"))?, None => String::new() }))
    };
    let (syms, cpsyms) = (load(&syms_f)?, load(&cp_syms.clone().or(syms_f.clone()))?);
    let mut o = String::new();
    if imgs.is_empty() { o.push_str("no code image given (--thumb / --a64): construction sites not searched; every image the processor runs is needed\n"); }
    for id in ids {
        o.push_str(&format!("{}\n", decode(id)));
        if id < 0x10000 {
            o.push_str("  below 0x10000: no movw/movt pair to find; use `a6700_binsearch consts` for small ids\n");
        } else {
            for im in &imgs {
                let sites = if im.a64 { scan_a64(&im.data, id) } else { scan_thumb(&im.data, id) };
                for s in sites.iter().take(limit) {
                    let va = im.base + *s as u64;
                    let sym = if im.a64 { String::new() } else { format!(" {}", cpsyms.fmt(va)) };
                    o.push_str(&format!("  built at 0x{va:x} (file offset 0x{s:x}) in {} [{}]{sym}\n", im.path, if im.a64 { "AArch64 movz/movk" } else { "Thumb-2 movw/movt" }));
                }
                if sites.len() > limit { o.push_str(&format!("  ... {} more in {}\n", sites.len() - limit, im.path)); }
                if sites.is_empty() { o.push_str(&format!("  no construction site in {}\n", im.path)); }
            }
        }
        for (label, dir, sy) in [("CP", &cp, &cpsyms), ("AP", &ap, &syms)] {
            if let Some(d) = dir {
                let t = crate::Table::load(std::path::Path::new(d), "sends")?;
                match t {
                    None => o.push_str(&format!("  {label} senders: sends.bin missing in {d} (run with send= entries)\n")),
                    Some(t) => {
                        let v = crate::load_sends(&t);
                        let key = if id >= 0x10000 { id as u64 } else { id as u64 };
                        let txt = crate::senders::text(&v, Some(key), win, sy, limit);
                        o.push_str(&format!("  {label} senders ({d}):\n"));
                        for l in txt.lines() { o.push_str(&format!("    {l}\n")); }
                    }
                }
            }
        }
    }
    Ok(o.trim_end().to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn movw(rd: u32, imm: u32) -> [u8; 4] {
        let a = 0xF240 | ((imm >> 12) & 0xF) | (((imm >> 11) & 1) << 10);
        let b = (((imm >> 8) & 7) << 12) | (rd << 8) | (imm & 0xFF);
        [a as u8, (a >> 8) as u8, b as u8, (b >> 8) as u8]
    }
    fn movt(rd: u32, imm: u32) -> [u8; 4] {
        let mut m = movw(rd, imm);
        let a = (((m[1] as u32) << 8) | m[0] as u32) | 0x0080;     // 0xF240 -> 0xF2C0
        m[0] = a as u8;
        m[1] = (a >> 8) as u8;
        m
    }

    #[test]
    fn decodes_remote_and_local_forms() {
        assert!(decode(0x80C2019F).contains("remote form"));
        assert!(decode(0x1000_0786).contains("local form"));
        assert!(decode(0x0000_019F).contains("local form"));
    }

    #[test]
    fn finds_thumb_movw_movt_pair_in_either_order_and_same_register_only() {
        let mut d = vec![0u8; 8];
        d.extend(movw(3, 0x0786));
        d.extend([0x00, 0xBF]);                 // nop between
        d.extend(movt(3, 0x928C));
        d.extend(movt(5, 0x1234));              // other register, other value
        d.extend(movw(5, 0x0786));
        d.extend(movt(6, 0x928C));              // movt with no matching movw of register 6
        assert_eq!(scan_thumb(&d, 0x928C0786), vec![8]);
        assert!(scan_thumb(&d, 0x12340786).len() == 1);
    }

    #[test]
    fn finds_a64_movz_movk_pair() {
        let movz = |rd: u32, imm: u32, hw: u32| 0x5280_0000u32 | (hw << 21) | (imm << 5) | rd;
        let movk = |rd: u32, imm: u32, hw: u32| 0x7280_0000u32 | (hw << 21) | (imm << 5) | rd;
        let mut d = vec![];
        for x in [0xD503201Fu32, movz(8, 0x019F, 0), 0xD503201F, movk(8, 0x80C2, 1), movz(9, 0x80C2, 1), movk(10, 0x019F, 0)] {
            d.extend(x.to_le_bytes());
        }
        assert_eq!(scan_a64(&d, 0x80C2019F), vec![4]);
    }
}
