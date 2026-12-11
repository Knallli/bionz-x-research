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

pub struct Opts { pub depth: usize, pub copy_names: Vec<String>, pub copy_pcs: Vec<u64>, pub stop_names: Vec<String>, pub stop_pcs: Vec<u64> }
impl Default for Opts {
    fn default() -> Self {
        let s = |l: &[&str]| l.iter().map(|x| x.to_string()).collect();
        Opts { depth: 8, copy_names: s(&["memcpy", "memmove", "__aeabi_memcpy", "__aeabi_memcpy4", "__aeabi_memcpy8", "__rt_memcpy"]),
               copy_pcs: vec![], stop_names: s(&["Backup", "rcv_msg"]), stop_pcs: vec![0xBCCE8C] }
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
