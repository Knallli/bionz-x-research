//! Backward value chain of one word (F-207): address -> rung content -> writer -> copy source -> ...
//!
//!   a6700-trace chain DIR ADDR [--rung R [--store S] [--ap] | --raw FILE [--raw-base PA]]
//!                      [--symbols NMFILE] [--copy NAME,...] [--copy-pc HEX,...] [--depth N]
//!                      [--stop-fn NAME,...] [--stop-pc HEX,...]
//!
//! Per hop it prints the word's content (from the rung RAM, via the read-only
//! `a6700_ram --serve` helper, or a flat RAM image), the first and last writer pc with their
//! function (symbols are nm-style `ADDR T NAME` lines), the store count and every distinct watched
//! writer. When the last writer sits in a copy routine (`--copy` names, default the memcpy family,
//! or `--copy-pc` entry addresses) and `insn.bin` holds a call of it before that store, the
//! copy's `r0`/`r1`/`r2` at its entry give destination, source and length (AAPCS), and the next
//! hop continues at `src + (ADDR - dst)`. The walk ends, with the reason printed, at: an address
//! in `mmio.bin` (device register: a model question), a writer in a stop function (default
//! `Backup`, `rcv_msg`: an input or a message from the other processor), a writer that computes
//! the value (use `a6700_trace slice` there), a missing call record, a copy whose source is
//! outside the call's range, a repeated address, or `--depth` (default 8).
//! Getter hop (F-207): with `--code FILE --code-base HEX` (a flat Thumb image, e.g. `cpapp-b.bin`),
//! a last writer that is not a copy routine is decoded back from its store: when the stored
//! register came from `bl G` (through plain `mov`s) and `G` is a getter (`movw`/`movt`/`bx lr` or
//! `ldr r0,[pc]`/`bx lr`) that returns the stored value, the value is an object address and the
//! walk continues at that object, [I] (the decode is bounded to 10 instructions before the store
//! and stops at anything it cannot classify).
//! Nothing is guessed: a hop with missing data says which table is missing.
use crate::{Table, writers};
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};

pub trait Mem { fn read(&mut self, pa: u64, n: usize) -> Result<Vec<u8>, String>; }

pub struct Raw { pub data: Vec<u8>, pub base: u64 }
impl Mem for Raw {
    fn read(&mut self, pa: u64, n: usize) -> Result<Vec<u8>, String> {
        let o = pa.checked_sub(self.base).map(|o| o as usize).filter(|o| o + n <= self.data.len())
            .ok_or(format!("PA 0x{pa:X}+0x{n:X} is outside the raw image"))?;
        Ok(self.data[o..o + n].to_vec())
    }
}
pub struct Helper { child: Child, tx: ChildStdin, rx: BufReader<ChildStdout> }
impl Helper {
    pub fn spawn(python: &str, rung: &str, store: Option<&str>, ap: bool) -> Result<Self, String> {
        let mut c = Command::new(python);
        c.args(["-m", "tools.research.a6700_ram", "--rung", rung, if ap { "--ap" } else { "--cp" }, "--serve"]);
        if let Some(s) = store { c.args(["--store", s]); }
        let mut child = c.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::inherit()).spawn()
            .map_err(|e| format!("cannot start {python} -m tools.research.a6700_ram ({e}); run from the repository root"))?;
        let tx = child.stdin.take().ok_or("no helper stdin")?;
        let mut rx = BufReader::new(child.stdout.take().ok_or("no helper stdout")?);
        let mut hello = String::new();
        rx.read_line(&mut hello).map_err(|e| e.to_string())?;
        if hello.trim() != "READY" { return Err(format!("a6700_ram --serve did not start (got {:?})", hello.trim())); }
        Ok(Helper { child, tx, rx })
    }
}
impl Drop for Helper { fn drop(&mut self) { let _ = self.child.kill(); let _ = self.child.wait(); } }
impl Mem for Helper {
    fn read(&mut self, pa: u64, n: usize) -> Result<Vec<u8>, String> {
        writeln!(self.tx, "{pa:x} {n:x}").and_then(|_| self.tx.flush()).map_err(|e| e.to_string())?;
        let mut l = String::new();
        self.rx.read_line(&mut l).map_err(|e| e.to_string())?;
        let l = l.trim();
        if let Some(h) = l.strip_prefix("OK ") {
            return (0..h.len() / 2).map(|i| u8::from_str_radix(&h[2 * i..2 * i + 2], 16).map_err(|e| e.to_string())).collect();
        }
        if l.starts_with("ABSENT") { return Err(format!("PA 0x{pa:X}: page not present in the snapshot")); }
        Err(format!("helper: {l}"))
    }
}

/// nm-style symbols, sorted; `near` gives the function at or before an address.
pub struct Syms(Vec<(u64, String)>);
impl Syms {
    pub fn parse(t: &str) -> Self {
        let mut v: Vec<(u64, String)> = t.lines().filter_map(|l| {
            let p: Vec<&str> = l.split_whitespace().collect();
            if p.len() < 3 { return None; }
            Some((u64::from_str_radix(p[0].trim_start_matches("0x"), 16).ok()? & !1, p[2].to_string()))
        }).collect();
        v.sort();
        Syms(v)
    }
    pub fn near(&self, a: u64) -> Option<(&str, u64, u64)> { // name, start, offset
        let i = self.0.partition_point(|(s, _)| *s <= (a & !1)).checked_sub(1)?;
        let (s, n) = &self.0[i];
        (a - s <= 0x4000).then_some((n.as_str(), *s, a - s))
    }
    pub fn fmt(&self, a: u64) -> String {
        self.near(a).map_or(format!("0x{a:x}"), |(n, _, o)| if o == 0 { format!("0x{a:x} {n}") } else { format!("0x{a:x} {n}+0x{o:X}") })
    }
}

/// A flat Thumb code image (F-207 getter hop).
pub struct Code { pub data: Vec<u8>, pub base: u64 }
impl Code {
    fn h(&self, a: u64) -> Option<u16> {
        let o = a.checked_sub(self.base)? as usize;
        self.data.get(o..o + 2).map(|b| u16::from_le_bytes([b[0], b[1]]))
    }
    fn w(&self, a: u64) -> Option<u32> {
        let o = a.checked_sub(self.base)? as usize;
        self.data.get(o..o + 4).map(|b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }
}

fn t32(h: u16) -> bool { matches!(h >> 11, 0x1D | 0x1E | 0x1F) }
fn imm16(h1: u16, h2: u16) -> u32 { (((h1 & 0xF) as u32) << 12) | ((((h1 >> 10) & 1) as u32) << 11) | ((((h2 >> 12) & 7) as u32) << 8) | (h2 & 0xFF) as u32 }

/// The constant a getter returns in r0, when `f` is `movw r0[,movt r0]; bx lr` or `ldr r0,[pc,#]; bx lr`.
pub fn getter_value(c: &Code, f: u64) -> Option<u32> {
    let f = f & !1;
    let (h1, h2) = (c.h(f)?, c.h(f + 2)?);
    if h1 & 0xFBF0 == 0xF240 && h2 & 0x8F00 == 0 {
        let lo = imm16(h1, h2);
        let (t1, t2) = (c.h(f + 4)?, c.h(f + 6)?);
        if t1 & 0xFBF0 == 0xF2C0 && t2 & 0x8F00 == 0 && c.h(f + 8)? == 0x4770 { return Some((imm16(t1, t2) << 16) | lo); }
        if t1 == 0x4770 { return Some(lo); }
        return None;
    }
    if h1 & 0xF800 == 0x4800 && h1 & 0x0700 == 0 && h2 == 0x4770 {
        return c.w(((f + 4) & !3) + 4 * (h1 & 0xFF) as u64);
    }
    None
}

pub struct GetterHop { pub call_pc: u64, pub target: u64, pub value: u32 }

fn bl_target(pc: u64, h1: u16, h2: u16) -> Option<u64> {
    if h1 & 0xF800 != 0xF000 || h2 & 0xD000 != 0xD000 { return None; }
    let (s, j1, j2) = (((h1 >> 10) & 1) as i64, ((h2 >> 13) & 1) as i64, ((h2 >> 11) & 1) as i64);
    let (i1, i2) = (1 - (j1 ^ s), 1 - (j2 ^ s));
    let imm = (s << 24) | (i1 << 23) | (i2 << 22) | (((h1 & 0x3FF) as i64) << 12) | (((h2 & 0x7FF) as i64) << 1);
    let imm = (imm << 39) >> 39;
    Some((pc as i64 + 4 + imm) as u64)
}

/// Does this instruction leave every register unchanged (stores, compares, nop)?
fn writes_no_register(h: u16, h2: u16) -> bool {
    if t32(h) {
        let store = matches!(h & 0xFFF0, 0xF8C0 | 0xF8A0 | 0xF880 | 0xF840 | 0xF820 | 0xF800);
        let cmp_imm = h & 0xFFF0 == 0xF1B0 && h2 & 0x8F00 == 0x0F00;
        return store || cmp_imm;
    }
    let imm_store_or_cmp = matches!(h & 0xF800, 0x6000 | 0x7000 | 0x8000 | 0x9000 | 0x2800);
    let reg_store = h >> 12 == 5 && (h >> 9) & 7 < 3;
    imm_store_or_cmp || reg_store || h & 0xFFC0 == 0x4280 || h == 0xBF00
}

/// F-207 getter hop: the call that produced the register stored by the instruction at `store_pc`.
pub fn getter_hop(c: &Code, syms: &Syms, store_pc: u64) -> Result<Option<GetterHop>, String> {
    let store_pc = store_pc & !1;
    let Some((_, fs, _)) = syms.near(store_pc) else { return Err("no symbol for the writer's function (give --symbols)".into()) };
    // Decode forward from the function start; a literal pool inside the function can desync it,
    // so a failed alignment retries from up to 20 halfwords before the store (resync, [I]).
    let decode_to = |from: u64| -> Result<Vec<(u64, u16, u16)>, String> {
        let mut ins = vec![];
        let mut a = from;
        while a <= store_pc {
            let h = c.h(a).ok_or(format!("0x{a:x} is outside the code image"))?;
            let h2 = if t32(h) { c.h(a + 2).unwrap_or(0) } else { 0 };
            ins.push((a, h, h2));
            a += if t32(h) { 4 } else { 2 };
        }
        Ok(ins)
    };
    let mut ins = decode_to(fs)?;
    if ins.last().map(|x| x.0) != Some(store_pc) {
        let from_fs = ins.last().map(|x| x.0);
        ins = (1..=20u64).rev().filter_map(|k| store_pc.checked_sub(2 * k)).filter(|s| *s >= fs)
            .find_map(|s| decode_to(s).ok().filter(|v| v.last().map(|x| x.0) == Some(store_pc)))
            .ok_or(format!("the writer pc 0x{store_pc:x} is not an instruction start from 0x{fs:x} (ends at {:?}) and no resync start within 40 bytes fits", from_fs))?;
    }
    let Some(&(_, h, h2)) = ins.last() else { return Ok(None) };
    let mut reg = if h & 0xF800 == 0x6000 { (h & 7) as u16 } else if matches!(h & 0xFFF0, 0xF8C0 | 0xF840) { h2 >> 12 } else { return Ok(None) };
    for &(pc, h, h2) in ins.iter().rev().skip(1).take(10) {
        if let Some(t) = bl_target(pc, h, h2) {
            if reg == 0 {
                let Some(v) = getter_value(c, t) else { return Ok(None) };
                return Ok(Some(GetterHop { call_pc: pc, target: t, value: v }));
            }
            if matches!(reg, 1 | 2 | 3 | 12) { return Ok(None); }
            continue;
        }
        if h & 0xFF00 == 0x4600 && !t32(h) {
            if ((h & 7) | ((h >> 4) & 8)) == reg { reg = (h >> 3) & 0xF; }
            continue;
        }
        if writes_no_register(h, h2) { continue; }
        return Ok(None);
    }
    Ok(None)
}

pub struct Opts { pub depth: usize, pub copy_names: Vec<String>, pub copy_pcs: Vec<u64>, pub stop_names: Vec<String>, pub stop_pcs: Vec<u64>, pub code: Option<Code> }
impl Default for Opts {
    fn default() -> Self {
        let s = |l: &[&str]| l.iter().map(|x| x.to_string()).collect();
        Opts { depth: 8, copy_names: s(&["memcpy", "memmove", "__aeabi_memcpy", "__aeabi_memcpy4", "__aeabi_memcpy8", "__rt_memcpy"]),
               copy_pcs: vec![], stop_names: s(&["Backup", "rcv_msg"]), stop_pcs: vec![0xBCCE8C], code: None }
    }
}

pub struct Inputs<'a> { pub dir: &'a std::path::Path, pub syms: &'a Syms, pub mem: &'a mut dyn Mem }

fn lastw_row(dir: &std::path::Path, addr: u64) -> Result<Option<(u64, u64, u64, u64, u64, u64)>, String> {
    let Some(t) = Table::load(dir, "lastw")? else { return Ok(None) };
    let w = addr & !3;
    let i = t.lower_bound(0, w);
    if i < t.n && t.u64(i, 0) == w {
        Ok(Some((t.u64(i, 8), t.u64(i, 32), t.u64(i, 16), t.u64(i, 24), t.u32(i, 48), t.u8(i, 52))))
    } else { Ok(None) }
}

fn in_mmio(dir: &std::path::Path, addr: u64) -> Result<bool, String> {
    let Some(t) = Table::load(dir, "mmio")? else { return Ok(false) };
    Ok((0..t.n).any(|i| t.u64(i, 0) == addr & !3 || t.u64(i, 0) == addr))
}

/// Registers r0..r3 at the last execution of `fn_start` at or before `ic`.
fn entry_regs(dir: &std::path::Path, fn_start: u64, ic: u64) -> Result<Option<[u32; 4]>, String> {
    let Some(t) = Table::load(dir, "insn")? else { return Err("insn.bin missing (run with insn recording to see copy sources)".into()) };
    let mut best: Option<(u64, [u32; 4])> = None;
    for i in 0..t.n {
        let (pc, rec_ic) = (t.u64(i, 0) & !1, t.u64(i, 8));
        if pc == fn_start && rec_ic <= ic && best.map_or(true, |(b, _)| rec_ic >= b) {
            best = Some((rec_ic, [t.u32(i, 24) as u32, t.u32(i, 28) as u32, t.u32(i, 32) as u32, t.u32(i, 36) as u32]));
        }
    }
    Ok(best.map(|b| b.1))
}

pub fn walk(inp: &mut Inputs, start: u64, o: &Opts) -> Result<String, String> {
    let mut out = String::new();
    let mut addr = start;
    let mut seen = vec![];
    for hop in 0..o.depth {
        if seen.contains(&addr) { out.push_str(&format!("end: address 0x{addr:x} repeats (cycle)\n")); return Ok(out); }
        seen.push(addr);
        out.push_str(&format!("hop {hop}: 0x{addr:x}\n"));
        match inp.mem.read(addr & !3, 4) {
            Ok(b) => out.push_str(&format!("  rung content: 0x{:08x}\n", u32::from_le_bytes(b.try_into().unwrap()))),
            Err(e) => out.push_str(&format!("  rung content: unavailable ({e})\n")),
        }
        if in_mmio(inp.dir, addr)? { out.push_str("  end: the address is in mmio.bin (device register: a model question)\n"); return Ok(out); }
        let Some((last_pc, first_pc, last_val, last_ic, count, size)) = lastw_row(inp.dir, addr)? else {
            out.push_str("  end: no store to this word in the window (written before it, or outside lastw)\n");
            return Ok(out);
        };
        out.push_str(&format!("  writers: last {} (value 0x{last_val:x}, size {size}), first {}, {count} store(s)\n", inp.syms.fmt(last_pc), inp.syms.fmt(first_pc)));
        if let Some(w) = Table::load(inp.dir, "watch")? {
            let mut st = vec![];
            for i in 0..w.n {
                let f = w.u32(i, 4);
                if f & 1 == 1 { st.push(writers::Store { addr: w.u64(i, 8), size: (f >> 8) & 0xFF, pc: w.u64(i, 16), value: w.u64(i, 24), ic: w.u64(i, 32) }); }
            }
            let t = writers::text(&[], &st, addr & !3, (addr & !3) + 4, true);
            for l in t.lines().filter(|l| l.starts_with("  pc") || l.contains("distinct")) { out.push_str(&format!("  {l}\n")); }
        }
        let name_hit = |names: &[String], pcs: &[u64], pc: u64| -> Option<String> {
            let f = inp.syms.near(pc);
            if let Some((n, s, _)) = f { if names.iter().any(|x| n.contains(x.as_str())) || pcs.iter().any(|p| p & !1 == s) { return Some(n.to_string()); } }
            pcs.iter().any(|p| p & !1 == pc & !1).then(|| format!("0x{pc:x}"))
        };
        if let Some(n) = name_hit(&o.stop_names, &o.stop_pcs, last_pc) {
            out.push_str(&format!("  end: written by {n} (an input or a message: Backup item or receive)\n"));
            // F-207 (2): the call arguments are the Backup item id / receive queue id (AAPCS r0..r3 at the entry)
            let start_fn = inp.syms.near(last_pc).map(|x| x.1).unwrap_or(last_pc & !1);
            match entry_regs(inp.dir, start_fn, last_ic) {
                Err(e) => out.push_str(&format!("  call arguments unknown: {e}\n")),
                Ok(None) => out.push_str(&format!("  call arguments unknown: no call of 0x{start_fn:x} before ic {last_ic} in insn.bin\n")),
                Ok(Some(r)) => out.push_str(&format!("  call arguments at the last entry of {n} (0x{start_fn:x}) before ic {last_ic}: r0=0x{:x} r1=0x{:x} r2=0x{:x} r3=0x{:x} (item id or queue id is one of them; [I] which register by the callee's signature)\n", r[0], r[1], r[2], r[3])),
            }
            return Ok(out);
        }
        let Some(copy) = name_hit(&o.copy_names, &o.copy_pcs, last_pc) else {
            if let Some(c) = &o.code {
                match getter_hop(c, inp.syms, last_pc) {
                    Ok(Some(g)) if g.value == last_val as u32 => {
                        out.push_str(&format!("  getter hop: the stored value 0x{:x} is returned by {} (called at 0x{:x}); continuing at that object address [I]\n", g.value, inp.syms.fmt(g.target), g.call_pc));
                        addr = g.value as u64;
                        continue;
                    }
                    Ok(Some(g)) => out.push_str(&format!("  getter seen: {} (called at 0x{:x}) returns 0x{:x}, but the stored value is 0x{last_val:x}; not followed\n", inp.syms.fmt(g.target), g.call_pc, g.value)),
                    Ok(None) => out.push_str("  getter hop: no `bl` getter feeds the stored register within 10 instructions (or an unclassified instruction came first)\n"),
                    Err(e) => out.push_str(&format!("  getter hop unavailable: {e}\n")),
                }
            }
            out.push_str("  end: the last writer computes the value (not a copy routine); continue with `a6700-trace slice` or `a6700_trace slice` at that pc\n");
            return Ok(out);
        };
        let start_fn = inp.syms.near(last_pc).map(|x| x.1).unwrap_or(last_pc & !1);
        match entry_regs(inp.dir, start_fn, last_ic) {
            Err(e) => { out.push_str(&format!("  end: copy routine {copy}, source unknown: {e}\n")); return Ok(out); }
            Ok(None) => { out.push_str(&format!("  end: copy routine {copy}, but no call of it before ic {last_ic} in insn.bin\n")); return Ok(out); }
            Ok(Some([dst, src, len, _])) => {
                out.push_str(&format!("  copy {copy}: dst 0x{dst:x} src 0x{src:x} len 0x{len:x} (r0..r2 at its entry)\n"));
                let (a, d, l) = (addr, dst as u64, len as u64);
                if a < d || a >= d + l { out.push_str("  end: the address is outside the copy's destination range (a later copy or a different call wrote it)\n"); return Ok(out); }
                addr = src as u64 + (a - d);
            }
        }
    }
    out.push_str(&format!("end: depth {} reached; rerun from 0x{addr:x}\n", o.depth));
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    fn table(kind_rec: usize, recs: &[Vec<u8>]) -> Vec<u8> {
        let mut d = b"A6700TR1".to_vec();
        d.extend([0u8; 8]);
        d.extend(2u32.to_le_bytes());
        d.extend((kind_rec as u32).to_le_bytes());
        d.extend((recs.len() as u64).to_le_bytes());
        for r in recs { d.extend(r); }
        d
    }
    fn put64(r: &mut [u8], o: usize, v: u64) { r[o..o + 8].copy_from_slice(&v.to_le_bytes()); }
    fn put32(r: &mut [u8], o: usize, v: u32) { r[o..o + 4].copy_from_slice(&v.to_le_bytes()); }

    #[test]
    fn follows_a_copy_to_its_source_then_stops_at_a_backup_read() {
        let dir = std::env::temp_dir().join(format!("a6700chain{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        // word 0x2004 last written at pc 0x1010 (inside memcpy 0x1000); word 0x3014 written inside Backup_nread (0x5000)
        let mut a = vec![0u8; 56]; put64(&mut a, 0, 0x2004); put64(&mut a, 8, 0x1010); put64(&mut a, 16, 0x320); put64(&mut a, 24, 50); put64(&mut a, 32, 0x1010); put32(&mut a, 48, 1); a[52] = 4;
        let mut b = vec![0u8; 56]; put64(&mut b, 0, 0x3014); put64(&mut b, 8, 0x5008); put64(&mut b, 16, 7); put64(&mut b, 24, 20); put64(&mut b, 32, 0x5008); put32(&mut b, 48, 1); b[52] = 4;
        fs::write(dir.join("lastw.bin"), table(56, &[a, b])).unwrap();
        // memcpy entry at ic 40: dst 0x2000, src 0x3010, len 0x10
        let mut i = vec![0u8; 288]; put64(&mut i, 0, 0x1000); put64(&mut i, 8, 40); put32(&mut i, 24, 0x2000); put32(&mut i, 28, 0x3010); put32(&mut i, 32, 0x10);
        fs::write(dir.join("insn.bin"), table(288, &[i])).unwrap();
        let syms = Syms::parse("1000 T memcpy\n5000 T Backup_nread\n");
        let mut mem = Raw { data: vec![0x20, 0x03, 0, 0, 0, 0, 0, 0], base: 0x2004 };
        let mut inp = Inputs { dir: &dir, syms: &syms, mem: &mut mem };
        let t = walk(&mut inp, 0x2004, &Opts::default()).unwrap();
        assert!(t.contains("rung content: 0x00000320"), "{t}");
        assert!(t.contains("copy memcpy: dst 0x2000 src 0x3010 len 0x10"), "{t}");
        assert!(t.contains("hop 1: 0x3014") && t.contains("written by Backup_nread"), "{t}");
        fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn getter_hop_follows_a_bl_getter_to_the_object_address() {
        // 0x1000: fn writer { bl 0x2000 ; mov r4,r0 ; str r4,[r1,#8] }    0x2000: movw r0,#0x1234 ; movt r0,#0x20 ; bx lr
        fn put(img: &mut [u8], a: usize, hs: &[u16]) { for (i, h) in hs.iter().enumerate() { img[a + 2 * i..a + 2 * i + 2].copy_from_slice(&h.to_le_bytes()); } }
        let mut img = vec![0u8; 0x2100];
        // bl from 0x1000 to 0x2000: offset 0xFFC, imm11 = 0x7FE, S=0, J1=J2=1
        put(&mut img, 0x1000, &[0xF000, 0xF800 | 0x7FE, 0x4604, 0x608C]); // mov r4,r0 ; str r4,[r1,#8]
        put(&mut img, 0x2000, &[0xF241, 0x2034, 0xF2C0, 0x0020, 0x4770]); // movw r0,#0x1234 ; movt r0,#0x20 ; bx lr
        let mut c = Code { data: img, base: 0 };
        assert_eq!(getter_value(&c, 0x2000), Some(0x0020_1234));
        let syms = Syms::parse("1000 T writer\n2000 T get_obj\n");
        let h = getter_hop(&c, &syms, 0x1006).unwrap().expect("getter");
        assert_eq!((h.call_pc, h.target, h.value), (0x1000, 0x2000, 0x0020_1234));
        // a getter that does not feed the store (r1 stored instead) is not reported
        put(&mut c.data, 0x1004, &[0x4604, 0x600B]); // mov r4,r0 ; str r3,[r1]
        assert!(getter_hop(&c, &syms, 0x1006).unwrap().is_none());
    }

    #[test]
    fn computed_value_and_missing_tables_end_the_walk_with_a_reason() {
        let dir = std::env::temp_dir().join(format!("a6700chain2{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let mut a = vec![0u8; 56]; put64(&mut a, 0, 0x100); put64(&mut a, 8, 0x9000); put32(&mut a, 48, 2);
        fs::write(dir.join("lastw.bin"), table(56, &[a])).unwrap();
        let syms = Syms::parse("9000 T compute\n");
        let mut mem = Raw { data: vec![], base: 0 };
        let mut inp = Inputs { dir: &dir, syms: &syms, mem: &mut mem };
        let t = walk(&mut inp, 0x100, &Opts::default()).unwrap();
        assert!(t.contains("unavailable") && t.contains("computes the value"), "{t}");
        let t = walk(&mut inp, 0x500, &Opts::default()).unwrap();
        assert!(t.contains("no store to this word"), "{t}");
        fs::remove_dir_all(&dir).ok();
    }
}
