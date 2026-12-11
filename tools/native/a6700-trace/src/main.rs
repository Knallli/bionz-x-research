//! Query the binary tables of the `window_trace` TCG plugin (emulators/qemu-a6700/tools/window_trace.c).
//!
//! Usage (DIR is a plugin output directory, for example `<run>/cp/trace`):
//!   a6700-trace who-wrote DIR LO HI [BEFORE_IC]   last-writer rows of words in [LO, HI) + watched stores
//!   a6700-trace callers   DIR LO HI               observed indirect edges whose target is in [LO, HI)
//!   a6700-trace ran       DIR LO HI [LO HI ...]   translated blocks overlapping each range
//!   a6700-trace rnw       DIR TOP                 words read before any store and never stored
//!   a6700-trace irqs      DIR                     per-INTID acknowledge / EOI / enable counts
//!   a6700-trace watch     DIR RANGE LIMIT         watch records (RANGE -1 = all, LIMIT 0 = all)
//!   a6700-trace mmio      DIR                     per I/O address table
//!   a6700-trace slice     DIR DECODE TARGET IDX   backward slice over insn.bin (TARGET reg:N | mem:ADDR,
//!                                                 IDX = record index; DECODE = insn.decode.txt written
//!                                                 by the Python CLI with Capstone)
//!   a6700-trace diff      DIR_A DIR_B LIMIT IGNORE_PROC   coverage, edge and last-writer differences
//!                                                 (LIMIT rows per list, 0 = all; IGNORE_PROC 1 merges
//!                                                 the AP process keys)
//!   a6700-trace sends     DIR ID LIMIT            send-log groups per (entry, r0) with callers; ID -1 =
//!                                                 all, else r0 == ID or r0 & 0xFFFF == ID (OSAL qid)
//! An argument `proc=N` (anywhere after DIR) keeps only records of process key N (cov, edges, watch;
//!   a6700-trace chain     DIR ADDR [--rung R [--store S] [--ap] | --raw FILE [--raw-base PA]] [--symbols NMFILE] [--code FILE --code-base HEX] [--depth N] ...
//!                                                 backward value chain of one word: content, writers, copy source, next hop (text; F-207; see chain.rs)
//!   a6700-trace writers   DIR LO HI [BEFORE_IC]    every distinct (pc, size, address) store in [LO, HI) from watch.bin with counts (text; F-208)
//!   a6700-trace senders   DIR [--queue ID] [--ic LO..HI] [--symbols NM] [--limit N]   sends.bin grouped by caller function (text; F-218; senders.rs)
//!   a6700-trace qid       [ID...] [--kernel-callers] [--rung R] [--no-auto] [--cp DIR] [--ap DIR] ...   id decode, construction sites in the automatic image set, waiting task, senders, kernel callers (text; F-201, F-205; qid.rs)
//!   An argument `ic=LO..HI` (anywhere) keeps only send records in that icount window (sends, senders, qid).
//!   a6700-trace cov-modules DIR MAPS               blocks, bytes, executions per module (text; MAPS = /proc maps style file,
//!                                                 e.g. from `a6700-ap-tasks --modules --write-maps`)
//!   a6700-trace cov-diff DIR_A DIR_B MAPS [LIMIT]   blocks only in A / only in B grouped by module; needs cov.bin only (text)
//! AP user addresses carry TTBR0 & ~ASID, kernel and CP records 0).
//! Numbers are decimal or 0x-hex. The JSON on stdout is the contract shared with the pure-Python
//! fallback (`tools/research/a6700_trace.py`, class `PyEngine`); both must give the same objects.
//!
//! Format versions 1 and 2 are read (2: cov 64 bytes with proc and code, edges and watch 48 with
//! proc); any other version is refused. A periodic dump directory (`<trace>/dumps/eEPOCH/`) holds
//! the sorted tables; its irq/watch/insn streams are the top directory's files, read up to the
//! counts in its `streams.txt`.

mod chain;
mod covmod;
mod elfx;
mod kcalls;
mod qid;
mod qimg;
mod senders;
mod waits;
mod writers;

use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

const MAGIC: &[u8; 8] = b"A6700TR1";
/// Record size per kind and format version (index 0: version 1, 1: version 2).
fn rec_size(kind: &str, version: u32) -> Option<usize> {
    let v2 = match version { 1 => false, 2 => true, _ => return None };
    Some(match kind {
        "cov" => if v2 { 64 } else { 40 },
        "edges" | "watch" => if v2 { 48 } else { 40 },
        "lastw" => 56,
        "rbw" => 32,
        "mmio" => 88,
        "irq" => 40,
        "insn" => 288,
        "sends" if v2 => 48,
        "writers" if v2 => 48,
        _ => return None,
    })
}
const STREAMS: [&str; 4] = ["irq", "watch", "insn", "sends"];
/// Largest translated block the plugin can record (TCG caps a block at 512 instructions).
const MAX_TB_BYTES: u64 = 4096;
const RAN_BLOCKS_MAX: usize = 8; // F-191: blocks listed per range by `ran` (`tbs` stays the full count)

struct Table {
    data: Vec<u8>,
    rec: usize,
    n: usize,
    version: u32,
}

/// Stream record count of a dump directory (its streams.txt), None outside a dump.
fn dump_stream_cap(dir: &Path, kind: &str) -> Option<usize> {
    let text = fs::read_to_string(dir.join("streams.txt")).ok()?;
    text.lines().find_map(|l| {
        let (k, v) = l.split_once(' ')?;
        if k == kind { v.trim().parse().ok() } else { None }
    })
}

impl Table {
    /// `kind` is the table name without `.bin` (cov, edges, ...).
    fn load(dir: &Path, kind: &str) -> Result<Option<Table>, String> {
        let mut p: PathBuf = dir.join(format!("{}.bin", kind));
        let mut cap = None;
        if !p.is_file() && STREAMS.contains(&kind) {
            if let Some(c) = dump_stream_cap(dir, kind) {
                // dumps/eEPOCH -> the run's trace directory holds the stream
                if let Some(top) = dir.parent().and_then(|d| d.parent()) {
                    p = top.join(format!("{}.bin", kind));
                    cap = Some(c);
                }
            }
        }
        let data = match fs::read(&p) {
            Ok(d) => d,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
            Err(e) => return Err(format!("{}: {}", p.display(), e)),
        };
        if data.len() < 32 || &data[..8] != MAGIC {
            return Err(format!("{}: not an a6700-trace table", p.display()));
        }
        let version = u32::from_le_bytes(data[16..20].try_into().unwrap());
        let rec = rec_size(kind, version)
            .ok_or_else(|| format!("{}: format version {} not supported (1 or 2)", p.display(), version))?;
        let rs = u32::from_le_bytes(data[20..24].try_into().unwrap()) as usize;
        if rs != rec {
            return Err(format!("{}: record size {} (expected {} for version {})", p.display(), rs, rec, version));
        }
        let count = u64::from_le_bytes(data[24..32].try_into().unwrap());
        let avail = (data.len() - 32) / rec;
        let mut n = if count == u64::MAX { avail } else { (count as usize).min(avail) };
        if let Some(c) = cap {
            n = n.min(c);
        }
        Ok(Some(Table { data, rec, n, version }))
    }
    /// Process key of record i (0 in version 1 tables).
    fn proc_at(&self, i: usize, off: usize) -> u64 {
        if self.version >= 2 { self.u64(i, off) } else { 0 }
    }
    fn u64(&self, i: usize, off: usize) -> u64 {
        let p = 32 + i * self.rec + off;
        u64::from_le_bytes(self.data[p..p + 8].try_into().unwrap())
    }
    fn u32(&self, i: usize, off: usize) -> u64 {
        let p = 32 + i * self.rec + off;
        u32::from_le_bytes(self.data[p..p + 4].try_into().unwrap()) as u64
    }
    fn u8(&self, i: usize, off: usize) -> u64 {
        self.data[32 + i * self.rec + off] as u64
    }
    /// First index whose u64 at `off` is >= key (tables are sorted by that field).
    fn lower_bound(&self, off: usize, key: u64) -> usize {
        let (mut lo, mut hi) = (0usize, self.n);
        while lo < hi {
            let mid = (lo + hi) / 2;
            if self.u64(mid, off) < key { lo = mid + 1 } else { hi = mid }
        }
        lo
    }
}

fn obj(fields: &[(&str, u64)]) -> String {
    let body: Vec<String> = fields.iter().map(|(k, v)| format!("\"{}\":{}", k, v)).collect();
    format!("{{{}}}", body.join(","))
}

fn arr(items: &[String]) -> String {
    format!("[{}]", items.join(","))
}

fn num(s: &str) -> Result<u64, String> {
    let r = if let Some(h) = s.strip_prefix("0x").or_else(|| s.strip_prefix("0X")) {
        u64::from_str_radix(h, 16)
    } else {
        s.parse::<u64>()
    };
    r.map_err(|_| format!("not a number: {}", s))
}

fn need(t: Result<Option<Table>, String>, name: &str) -> Result<Table, String> {
    t?.ok_or_else(|| format!("{} missing (plugin option off, or the run ended before exit)", name))
}

fn lastw_row(t: &Table, i: usize) -> String {
    obj(&[("addr", t.u64(i, 0)), ("last_pc", t.u64(i, 8)), ("last_val", t.u64(i, 16)),
          ("last_ic", t.u64(i, 24)), ("first_pc", t.u64(i, 32)), ("first_ic", t.u64(i, 40)),
          ("count", t.u32(i, 48)), ("last_size", t.u8(i, 52)), ("last_off", t.u8(i, 53))])
}

fn watch_row(t: &Table, i: usize) -> String {
    obj(&[("range", t.u32(i, 0)), ("flags", t.u32(i, 4)), ("addr", t.u64(i, 8)), ("pc", t.u64(i, 16)),
          ("value", t.u64(i, 24)), ("ic", t.u64(i, 32)), ("proc", t.proc_at(i, 40))])
}

fn keep(proc: Option<u64>, p: u64) -> bool {
    proc.map_or(true, |q| q == p)
}

fn who_wrote(dir: &Path, lo: u64, hi: u64, before: Option<u64>, proc: Option<u64>) -> Result<String, String> {
    let mut rows = Vec::new();
    if let Some(t) = Table::load(dir, "lastw")? {
        let mut i = t.lower_bound(0, lo & !3);
        while i < t.n && t.u64(i, 0) < hi {
            rows.push(lastw_row(&t, i));
            i += 1;
        }
    }
    let mut watched = Vec::new();
    if let Some(t) = Table::load(dir, "watch")? {
        for i in 0..t.n {
            let (a, f) = (t.u64(i, 8), t.u32(i, 4));
            let size = (f >> 8) & 0xFF;
            if f & 1 == 1 && a < hi && a + size.max(1) > lo && before.map_or(true, |b| t.u64(i, 32) <= b)
                && keep(proc, t.proc_at(i, 40)) {
                watched.push(watch_row(&t, i));
            }
        }
    }
    Ok(format!("{{\"lastw\":{},\"watch\":{}}}", arr(&rows), arr(&watched)))
}

fn callers(dir: &Path, lo: u64, hi: u64, proc: Option<u64>) -> Result<String, String> {
    let t = need(Table::load(dir, "edges"), "edges.bin")?;
    let mut rows = Vec::new();
    for i in 0..t.n {
        let tg = t.u64(i, 8);
        if tg >= lo && tg < hi && keep(proc, t.proc_at(i, 40)) {
            rows.push(obj(&[("site", t.u64(i, 0)), ("target", tg), ("kind", t.u32(i, 16)),
                            ("site_size", t.u32(i, 20)), ("count", t.u64(i, 24)), ("first_ic", t.u64(i, 32)),
                            ("proc", t.proc_at(i, 40))]));
        }
    }
    Ok(format!("{{\"edges\":{}}}", arr(&rows)))
}

fn ran(dir: &Path, ranges: &[(u64, u64)], proc: Option<u64>) -> Result<String, String> {
    let t = need(Table::load(dir, "cov"), "cov.bin")?;
    let mut out = Vec::new();
    for &(lo, hi) in ranges {
        let mut i = t.lower_bound(0, lo.saturating_sub(MAX_TB_BYTES));
        let (mut tbs, mut count, mut first, mut last) = (0u64, 0u64, u64::MAX, 0u64);
        let mut blocks: Vec<String> = Vec::new();
        while i < t.n && t.u64(i, 0) < hi {
            let (va, size) = (t.u64(i, 0), t.u32(i, 8));
            if va + size > lo && keep(proc, t.proc_at(i, 40)) {
                tbs += 1;
                if blocks.len() < RAN_BLOCKS_MAX {
                    blocks.push(obj(&[("va", va), ("size", size), ("count", t.u64(i, 16))]));
                }
                count += t.u64(i, 16);
                first = first.min(t.u64(i, 24));
                last = last.max(t.u64(i, 32));
            }
            i += 1;
        }
        let mut f = vec![("lo", lo), ("hi", hi), ("tbs", tbs), ("count", count)];
        if tbs > 0 {
            f.push(("first_ic", first));
            f.push(("last_ic", last));
        }
        let mut row = obj(&f);
        row.pop();
        row.push_str(&format!(",\"blocks\":{}}}", arr(&blocks)));
        out.push(row);
    }
    Ok(format!("{{\"ranges\":{}}}", arr(&out)))
}

fn rnw(dir: &Path, top: usize) -> Result<String, String> {
    let t = need(Table::load(dir, "rbw"), "rbw.bin")?;
    let mut idx: Vec<usize> = (0..t.n).filter(|&i| t.u32(i, 28) & 1 == 0).collect();
    let total = idx.len() as u64;
    idx.sort_by(|&a, &b| t.u32(b, 24).cmp(&t.u32(a, 24)).then(t.u64(a, 0).cmp(&t.u64(b, 0))));
    let rows: Vec<String> = idx.iter().take(if top == 0 { usize::MAX } else { top }).map(|&i| {
        obj(&[("addr", t.u64(i, 0)), ("first_pc", t.u64(i, 8)), ("first_ic", t.u64(i, 16)),
              ("count", t.u32(i, 24)), ("size", (t.u32(i, 28) >> 8) & 0xFF)])
    }).collect();
    Ok(format!("{{\"total\":{},\"words\":{}}}", total, arr(&rows)))
}

fn irqs(dir: &Path) -> Result<String, String> {
    let t = need(Table::load(dir, "irq"), "irq.bin")?;
    // intid -> [acks, eois, enables, disables, first_ack_ic, last_ack_ic]
    let mut per: BTreeMap<u64, [u64; 6]> = BTreeMap::new();
    let mut entries = 0u64;
    for i in 0..t.n {
        let (kind, intid, ic) = (t.u32(i, 0), t.u32(i, 4), t.u64(i, 8));
        if kind == 1 {
            entries += 1;
            continue;
        }
        let e = per.entry(intid).or_insert([0, 0, 0, 0, u64::MAX, 0]);
        match kind {
            2 => {
                e[0] += 1;
                e[4] = e[4].min(ic);
                e[5] = e[5].max(ic);
            }
            3 => e[1] += 1,
            4 => e[2] += 1,
            5 => e[3] += 1,
            _ => {}
        }
    }
    let rows: Vec<String> = per.iter().map(|(id, e)| {
        let mut f = vec![("intid", *id), ("acks", e[0]), ("eois", e[1]), ("enables", e[2]), ("disables", e[3])];
        if e[0] > 0 {
            f.push(("first_ack_ic", e[4]));
            f.push(("last_ack_ic", e[5]));
        }
        obj(&f)
    }).collect();
    Ok(format!("{{\"entries\":{},\"intids\":{}}}", entries, arr(&rows)))
}

fn watch(dir: &Path, range: i64, limit: usize, proc: Option<u64>) -> Result<String, String> {
    let t = need(Table::load(dir, "watch"), "watch.bin")?;
    let mut rows = Vec::new();
    let mut total = 0u64;
    for i in 0..t.n {
        if (range >= 0 && t.u32(i, 0) != range as u64) || !keep(proc, t.proc_at(i, 40)) {
            continue;
        }
        total += 1;
        if limit == 0 || rows.len() < limit {
            rows.push(watch_row(&t, i));
        }
    }
    Ok(format!("{{\"total\":{},\"records\":{}}}", total, arr(&rows)))
}

fn mmio(dir: &Path) -> Result<String, String> {
    let t = need(Table::load(dir, "mmio"), "mmio.bin")?;
    let rows: Vec<String> = (0..t.n).map(|i| {
        obj(&[("addr", t.u64(i, 0)), ("phys", t.u64(i, 8)), ("reads", t.u64(i, 16)), ("writes", t.u64(i, 24)),
              ("first_pc", t.u64(i, 32)), ("last_pc", t.u64(i, 40)), ("last_rval", t.u64(i, 48)),
              ("last_wval", t.u64(i, 56)), ("first_ic", t.u64(i, 64)), ("last_ic", t.u64(i, 72)),
              ("dev", t.u32(i, 80))])
    }).collect();
    Ok(format!("{{\"regs\":{}}}", arr(&rows)))
}

// ---- backward slice (gap 7) ----------------------------------------------------------------

const SLICE_MAX_STEPS: usize = 200;

struct Insn { pc: u64, ic: u64, opcode: u32, size: u8, flags: u16, regs: [u32; 16], mems: Vec<(u64, u64, u32)> }

#[derive(Clone, Default)]
struct Dec { w: Vec<u32>, r: Vec<u32>, ld: Vec<u32>, st: Vec<u32>, text: String }

fn esc(s: &str) -> String {
    let mut o = String::from("\"");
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

fn load_insns(dir: &Path) -> Result<Vec<Insn>, String> {
    let t = need(Table::load(dir, "insn"), "insn.bin")?;
    let mut v = Vec::with_capacity(t.n);
    for i in 0..t.n {
        let mut regs = [0u32; 16];
        for (r, reg) in regs.iter_mut().enumerate() {
            *reg = t.u32(i, 24 + 4 * r) as u32;
        }
        let nmem = (t.u8(i, 21) as usize).min(8);
        let mems = (0..nmem).map(|k| (t.u64(i, 96 + 24 * k), t.u64(i, 104 + 24 * k), t.u32(i, 112 + 24 * k) as u32)).collect();
        let flags = (t.u8(i, 22) | t.u8(i, 23) << 8) as u16;
        v.push(Insn { pc: t.u64(i, 0), ic: t.u64(i, 8), opcode: t.u32(i, 16) as u32, size: t.u8(i, 20) as u8, flags, regs, mems });
    }
    Ok(v)
}

fn load_decode(path: &Path) -> Result<BTreeMap<String, Dec>, String> {
    let text = fs::read_to_string(path).map_err(|e| format!("{}: {}", path.display(), e))?;
    let lst = |s: &str| -> Vec<u32> { if s == "-" { vec![] } else { s.split(',').filter_map(|x| x.parse().ok()).collect() } };
    let mut m = BTreeMap::new();
    for line in text.lines() {
        let p: Vec<&str> = line.splitn(6, '|').collect();
        if p.len() != 6 { continue; }
        m.insert(p[0].to_string(), Dec { w: lst(p[1]), r: lst(p[2]), ld: lst(p[3]), st: lst(p[4]), text: p[5].to_string() });
    }
    Ok(m)
}

fn key_of(r: &Insn) -> String {
    let mask: u64 = if r.size >= 4 { 0xFFFF_FFFF } else { (1u64 << (8 * r.size as u64)) - 1 };
    format!("{:08x}:{}:{}", (r.opcode as u64) & mask, r.size, r.flags & 1)
}

fn slice(dir: &Path, decode: &Path, target: &str, at: usize) -> Result<String, String> {
    let insns = load_insns(dir)?;
    let dec = load_decode(decode)?;
    let empty = Dec { text: "?".into(), ..Default::default() };
    let d_of = |r: &Insn| dec.get(&key_of(r)).cloned().unwrap_or_else(|| empty.clone());
    let (kind, val) = target.split_once(':').ok_or("target is reg:N or mem:ADDR")?;
    let mut stack: Vec<(bool, u64, usize)> = vec![(kind == "reg", val.parse::<u64>().map_err(|_| "bad target")?, at)];
    let mut seen = std::collections::BTreeSet::new();
    let (mut steps, mut origins) = (Vec::new(), Vec::new());
    let step = |k: usize, r: &Insn, what: String, value: u64, text: &str| {
        format!("{{\"idx\":{},\"pc\":{},\"ic\":{},\"what\":{},\"value\":{},\"text\":{}}}", k, r.pc, r.ic, esc(&what), value, esc(text))
    };
    while let Some((is_reg, x, i)) = stack.pop() {
        if steps.len() >= SLICE_MAX_STEPS { stack.push((is_reg, x, i)); break; }
        if !seen.insert((is_reg, x, i)) { continue; }
        if is_reg {
            let xr = x as usize;
            let v = if i < insns.len() { insns[i].regs[xr] as u64 } else { 0 };
            if xr == 15 {
                origins.push(format!("{{\"kind\":\"constant\",\"what\":\"pc\",\"idx\":{},\"value\":{}}}", i, v));
                continue;
            }
            let mut found = None;
            for k in (0..i).rev() {
                if d_of(&insns[k]).w.contains(&(x as u32)) { found = Some((true, k)); break; }
                if insns[k].regs[xr] as u64 != v { found = Some((false, k)); break; }
            }
            let Some((is_def, k)) = found else {
                origins.push(format!("{{\"kind\":\"window-start\",\"what\":\"r{}\",\"idx\":{},\"value\":{}}}", x, i, v));
                continue;
            };
            let r = &insns[k];
            if !is_def {
                origins.push(format!("{{\"kind\":\"untraced\",\"what\":\"r{}\",\"idx\":{},\"pc\":{},\"ic\":{},\"value\":{}}}", x, k, r.pc, r.ic, v));
                continue;
            }
            let d = d_of(r);
            steps.push(step(k, r, format!("r{}", x), v, &d.text));
            if let Some(j) = d.ld.iter().position(|&q| q as u64 == x) {
                let loads: Vec<&(u64, u64, u32)> = r.mems.iter().filter(|m| m.2 & 1 == 0).collect();
                if j >= loads.len() {
                    origins.push(format!("{{\"kind\":\"load-unrecorded\",\"what\":\"r{}\",\"idx\":{},\"pc\":{}}}", x, k, r.pc));
                } else if loads[j].2 & (1 << 16) != 0 {
                    origins.push(format!("{{\"kind\":\"device\",\"addr\":{},\"idx\":{},\"pc\":{},\"value\":{}}}", loads[j].0, k, r.pc, loads[j].1));
                } else {
                    stack.push((false, loads[j].0, k));
                }
                continue;
            }
            let srcs: Vec<u32> = d.r.iter().copied().filter(|&s| s != 15).collect();
            if srcs.is_empty() {
                origins.push(format!("{{\"kind\":\"constant\",\"what\":\"r{}\",\"idx\":{},\"pc\":{},\"value\":{}}}", x, k, r.pc, v));
                continue;
            }
            for s in srcs.iter().rev() { stack.push((true, *s as u64, k)); }
        } else {
            let mut found = None;
            'outer: for k in (0..i).rev() {
                for (j, m) in insns[k].mems.iter().filter(|m| m.2 & 1 == 1).enumerate() {
                    let size = ((m.2 >> 8) & 0xFF).max(1) as u64;
                    if m.0 <= x && x < m.0 + size { found = Some((k, j, *m)); break 'outer; }
                }
            }
            let Some((k, j, m)) = found else {
                origins.push(format!("{{\"kind\":\"memory-before-window\",\"addr\":{},\"idx\":{}}}", x, i));
                continue;
            };
            let r = &insns[k];
            let d = d_of(r);
            steps.push(step(k, r, format!("[0x{:x}]", x), m.1, &d.text));
            if j < d.st.len() { stack.push((true, d.st[j] as u64, k)); } else {
                origins.push(format!("{{\"kind\":\"store-unrecorded\",\"addr\":{},\"idx\":{},\"pc\":{}}}", x, k, r.pc));
            }
        }
    }
    Ok(format!("{{\"target\":{},\"at\":{},\"steps\":{},\"origins\":{},\"truncated\":{}}}", esc(target), at,
               arr(&steps), arr(&origins), !stack.is_empty()))
}

// ---- send log (F-117) ------------------------------------------------------------------------

fn sends(dir: &Path, id: i64, limit: usize, win: Option<(u64, u64)>) -> Result<String, String> {
    let t = need(Table::load(dir, "sends"), "sends.bin")?;
    // (entry, r0) -> [count, first_ic, last_ic, first_ns, last_ns, last_r1], callers lr -> count
    let mut g: BTreeMap<(u64, u64), ([u64; 6], BTreeMap<u64, u64>)> = BTreeMap::new();
    let mut total = 0u64;
    for i in 0..t.n {
        let (entry, lr, r0, r1, ic, ns) = (t.u64(i, 0), t.u64(i, 8), t.u64(i, 16), t.u64(i, 24), t.u64(i, 32), t.u64(i, 40));
        if id >= 0 && r0 != id as u64 && (r0 & 0xFFFF) != id as u64 {
            continue;
        }
        if !senders::in_window(ic, win) {
            continue;
        }
        total += 1;
        let e = g.entry((entry, r0)).or_insert(([0, u64::MAX, 0, u64::MAX, 0, 0], BTreeMap::new()));
        e.0[0] += 1;
        e.0[1] = e.0[1].min(ic);
        e.0[2] = e.0[2].max(ic);
        if ns != u64::MAX {
            e.0[3] = e.0[3].min(ns);
            e.0[4] = e.0[4].max(ns);
        }
        e.0[5] = r1;
        *e.1.entry(lr).or_insert(0) += 1;
    }
    let mut rows = Vec::new();
    for ((entry, r0), (v, callers)) in &g {
        if limit != 0 && rows.len() >= limit {
            break;
        }
        let cl: Vec<String> = callers.iter().map(|(lr, c)| obj(&[("lr", *lr), ("count", *c)])).collect();
        let head = obj(&[("entry", *entry), ("id", *r0), ("count", v[0]), ("first_ic", v[1]), ("last_ic", v[2]),
                         ("first_ns", v[3]), ("last_ns", v[4]), ("last_r1", v[5])]);
        rows.push(format!("{},\"callers\":{}}}", &head[..head.len() - 1], arr(&cl)));
    }
    Ok(format!("{{\"total\":{},\"groups\":{}}}", total, arr(&rows)))
}

// ---- diff of two runs (coverage, edges, last writer) -----------------------------------------

/// Rows of the "only in" lists: key -> (fields). Keys sort like the Python fallback (tuples).
type Rows = BTreeMap<Vec<u64>, Vec<(&'static str, u64)>>;

fn cov_rows(dir: &Path, ignore_proc: bool) -> Result<Rows, String> {
    let t = need(Table::load(dir, "cov"), "cov.bin")?;
    let mut m: Rows = BTreeMap::new();
    for i in 0..t.n {
        let proc = if ignore_proc { 0 } else { t.proc_at(i, 40) };
        let e = m.entry(vec![t.u64(i, 0), proc]).or_insert_with(|| {
            vec![("vaddr", t.u64(i, 0)), ("proc", proc), ("size", 0), ("count", 0)]
        });
        e[2].1 = e[2].1.max(t.u32(i, 8));
        e[3].1 += t.u64(i, 16);
    }
    Ok(m)
}

fn edge_rows(dir: &Path, ignore_proc: bool) -> Result<Rows, String> {
    let t = need(Table::load(dir, "edges"), "edges.bin")?;
    let mut m: Rows = BTreeMap::new();
    for i in 0..t.n {
        let proc = if ignore_proc { 0 } else { t.proc_at(i, 40) };
        let e = m.entry(vec![t.u64(i, 0), t.u64(i, 8), proc]).or_insert_with(|| {
            vec![("site", t.u64(i, 0)), ("target", t.u64(i, 8)), ("proc", proc), ("kind", t.u32(i, 16)), ("count", 0)]
        });
        e[4].1 += t.u64(i, 24);
    }
    Ok(m)
}

fn lastw_rows(dir: &Path) -> Result<Rows, String> {
    let t = need(Table::load(dir, "lastw"), "lastw.bin")?;
    let mut m: Rows = BTreeMap::new();
    for i in 0..t.n {
        m.insert(vec![t.u64(i, 0)], vec![("addr", t.u64(i, 0)), ("last_pc", t.u64(i, 8)),
                                         ("last_val", t.u64(i, 16)), ("count", t.u32(i, 48))]);
    }
    Ok(m)
}

fn only(a: &Rows, b: &Rows, limit: usize) -> (u64, Vec<String>) {
    let mut n = 0u64;
    let mut rows = Vec::new();
    for (k, v) in a {
        if !b.contains_key(k) {
            n += 1;
            if limit == 0 || rows.len() < limit {
                rows.push(obj(v));
            }
        }
    }
    (n, rows)
}

fn diff(a: &Path, b: &Path, limit: usize, ignore_proc: bool) -> Result<String, String> {
    let mut parts = Vec::new();
    for (name, ra, rb) in [("cov", cov_rows(a, ignore_proc)?, cov_rows(b, ignore_proc)?),
                           ("edges", edge_rows(a, ignore_proc)?, edge_rows(b, ignore_proc)?)] {
        let (na, la) = only(&ra, &rb, limit);
        let (nb, lb) = only(&rb, &ra, limit);
        parts.push(format!("\"{}\":{{\"only_a\":{},\"only_b\":{},\"a\":{},\"b\":{}}}", name, na, nb, arr(&la), arr(&lb)));
    }
    let (wa, wb) = (lastw_rows(a)?, lastw_rows(b)?);
    let (na, la) = only(&wa, &wb, limit);
    let (nb, lb) = only(&wb, &wa, limit);
    let mut nc = 0u64;
    let mut lc = Vec::new();
    for (k, va) in &wa {
        if let Some(vb) = wb.get(k) {
            if va[1].1 != vb[1].1 || va[2].1 != vb[2].1 {
                nc += 1;
                if limit == 0 || lc.len() < limit {
                    lc.push(obj(&[("addr", va[0].1), ("a_last_pc", va[1].1), ("a_last_val", va[2].1),
                                  ("a_count", va[3].1), ("b_last_pc", vb[1].1), ("b_last_val", vb[2].1),
                                  ("b_count", vb[3].1)]));
                }
            }
        }
    }
    parts.push(format!("\"lastw\":{{\"only_a\":{},\"only_b\":{},\"changed\":{},\"a\":{},\"b\":{},\"changed_rows\":{}}}",
                       na, nb, nc, arr(&la), arr(&lb), arr(&lc)));
    Ok(format!("{{{}}}", parts.join(",")))
}

fn cov_blocks(dir: &Path, proc: Option<u64>) -> Result<Vec<covmod::Block>, String> {
    let t = need(Table::load(dir, "cov"), "cov.bin")?;
    Ok((0..t.n).filter(|&i| keep(proc, t.proc_at(i, 40))).map(|i| (t.u64(i, 0), t.u32(i, 8) as u32, t.u64(i, 16))).collect())
}

fn load_sends(t: &Table) -> Vec<senders::Send> {
    (0..t.n).map(|i| senders::Send { entry: t.u64(i, 0), lr: t.u64(i, 8), r0: t.u64(i, 16), ic: t.u64(i, 32) }).collect()
}

fn run(args: &[String]) -> Result<String, String> {
    let mut proc = None;
    let mut args: Vec<String> = args.to_vec();
    if let Some(i) = args.iter().position(|a| a.starts_with("proc=")) {
        proc = Some(num(&args[i][5..])?);
        args.remove(i);
    }
    // `ic=LO..HI` keeps only send records inside that icount window (sends, senders, qid; F-213)
    let mut ic = None;
    if let Some(i) = args.iter().position(|a| a.starts_with("ic=")) {
        ic = Some(senders::parse_window(&args[i][3..])?);
        args.remove(i);
    }
    if args.first().map(String::as_str) == Some("qid") {
        return qid::cli(&args[1..]);
    }
    if args.len() < 2 {
        return Err("usage: a6700-trace CMD DIR ...".into());
    }
    let dir = Path::new(&args[1]);
    let rest = &args[2..];
    match args[0].as_str() {
        "who-wrote" if rest.len() == 2 || rest.len() == 3 => {
            let before = if rest.len() == 3 { Some(num(&rest[2])?) } else { None };
            who_wrote(dir, num(&rest[0])?, num(&rest[1])?, before, proc)
        }
        "callers" if rest.len() == 2 => callers(dir, num(&rest[0])?, num(&rest[1])?, proc),
        "ran" if !rest.is_empty() && rest.len() % 2 == 0 => {
            let mut r = Vec::new();
            for p in rest.chunks(2) {
                r.push((num(&p[0])?, num(&p[1])?));
            }
            ran(dir, &r, proc)
        }
        "rnw" if rest.len() == 1 => rnw(dir, num(&rest[0])? as usize),
        "irqs" if rest.is_empty() => irqs(dir),
        "watch" if rest.len() == 2 => {
            let range: i64 = rest[0].parse().map_err(|_| format!("bad range {}", rest[0]))?;
            watch(dir, range, num(&rest[1])? as usize, proc)
        }
        "sends" if rest.len() == 2 => {
            let id: i64 = rest[0].parse().or_else(|_| num(&rest[0]).map(|v| v as i64))?;
            sends(dir, id, num(&rest[1])? as usize, ic)
        }
        "senders" => {
            // a6700-trace senders DIR [--queue ID] [--ic LO..HI] [--symbols NM] [--limit N]  (text; F-218)
            let (mut id, mut syms, mut limit) = (None::<u64>, None::<String>, 20usize);
            let mut i = 0;
            while i < rest.len() {
                let v = rest.get(i + 1).ok_or_else(|| format!("{} needs a value", rest[i]))?;
                match rest[i].as_str() {
                    "--queue" => id = Some(num(v)?), "--symbols" => syms = Some(v.clone()), "--limit" => limit = num(v)? as usize,
                    "--ic" => ic = Some(senders::parse_window(v)?),
                    x => return Err(format!("unknown option {x}")),
                }
                i += 2;
            }
            let syms = chain::Syms::parse(&match syms { Some(f) => fs::read_to_string(&f).map_err(|e| format!("{f}: {e}"))?, None => String::new() });
            let t = need(Table::load(dir, "sends"), "sends.bin")?;
            Ok(senders::text(&load_sends(&t), id, ic, &syms, limit).trim_end().to_string())
        }
        "diff" if rest.len() == 3 => diff(dir, Path::new(&rest[0]), num(&rest[1])? as usize, num(&rest[2])? == 1),
        "chain" if !rest.is_empty() => {
            let mut o = chain::Opts::default();
            let (mut rung, mut store, mut ap, mut raw, mut raw_base, mut syms) = (None::<String>, None::<String>, false, None::<String>, 0u64, None::<String>);
            let (mut code_file, mut code_base) = (None::<String>, 0u64);
            let hexl = |v: &str| -> Result<Vec<u64>, String> { v.split(',').filter(|x| !x.is_empty()).map(num).collect() };
            let strl = |v: &str| v.split(',').filter(|x| !x.is_empty()).map(String::from).collect::<Vec<_>>();
            let mut i = 1;
            while i < rest.len() {
                if rest[i] == "--ap" { ap = true; i += 1; continue; }
                let v = rest.get(i + 1).ok_or_else(|| format!("{} needs a value", rest[i]))?;
                match rest[i].as_str() {
                    "--rung" => rung = Some(v.clone()), "--store" => store = Some(v.clone()), "--raw" => raw = Some(v.clone()),
                    "--raw-base" => raw_base = num(v)?, "--symbols" => syms = Some(v.clone()), "--depth" => o.depth = num(v)? as usize,
                    "--copy" => o.copy_names = strl(v), "--copy-pc" => o.copy_pcs = hexl(v)?,
                    "--stop-fn" => o.stop_names = strl(v), "--stop-pc" => o.stop_pcs = hexl(v)?,
                    "--code" => code_file = Some(v.clone()), "--code-base" => code_base = num(v)?,
                    x => return Err(format!("unknown option {x}")),
                }
                i += 2;
            }
            let syms = match syms { Some(f) => chain::Syms::parse(&fs::read_to_string(&f).map_err(|e| format!("{f}: {e}"))?), None => chain::Syms::parse("") };
            if let Some(f) = code_file { o.code = Some(chain::Code { data: fs::read(&f).map_err(|e| format!("{f}: {e}"))?, base: code_base }); }
            let mut mem: Box<dyn chain::Mem> = match (rung, raw) {
                (Some(r), None) => Box::new(chain::Helper::spawn(if cfg!(windows) { "python" } else { "python3" }, &r, store.as_deref(), ap)?),
                (None, Some(f)) => Box::new(chain::Raw { data: fs::read(&f).map_err(|e| format!("{f}: {e}"))?, base: raw_base }),
                _ => return Err("give exactly one of --rung and --raw".into()),
            };
            let mut inp = chain::Inputs { dir, syms: &syms, mem: mem.as_mut() };
            Ok(chain::walk(&mut inp, num(&rest[0])?, &o)?.trim_end().to_string())
        }
        "writers" if rest.len() == 2 || rest.len() == 3 => {
            let (lo, hi) = (num(&rest[0])?, num(&rest[1])?);
            let before = if rest.len() == 3 { Some(num(&rest[2])?) } else { None };
            let mut words = Vec::new();
            if let Some(t) = Table::load(dir, "lastw")? {
                let mut i = t.lower_bound(0, lo & !3);
                while i < t.n && t.u64(i, 0) < hi {
                    words.push(writers::Word { addr: t.u64(i, 0), last_pc: t.u64(i, 8), last_val: t.u64(i, 16), first_pc: t.u64(i, 32),
                                               count: t.u32(i, 48), last_size: t.u8(i, 52), last_off: t.u8(i, 53) });
                    i += 1;
                }
            }
            let mut stores = Vec::new();
            let wt = Table::load(dir, "watch")?;
            if let Some(t) = &wt {
                for i in 0..t.n {
                    let f = t.u32(i, 4);
                    if f & 1 == 1 && before.map_or(true, |b| t.u64(i, 32) <= b) && keep(proc, t.proc_at(i, 40)) {
                        stores.push(writers::Store { addr: t.u64(i, 8), size: (f >> 8) & 0xFF, pc: t.u64(i, 16), value: t.u64(i, 24), ic: t.u64(i, 32) });
                    }
                }
            }
            let mut ents = Vec::new();
            let wr = Table::load(dir, "writers")?;
            if let Some(t) = &wr {
                let mut i = t.lower_bound(0, lo & !3);
                while i < t.n && t.u64(i, 0) < hi {
                    ents.push(writers::Ent { word: t.u64(i, 0), pc: t.u64(i, 8), last_val: t.u64(i, 16), first_ic: t.u64(i, 24), last_ic: t.u64(i, 32),
                                             count: t.u32(i, 40), size: t.u8(i, 44), off: t.u8(i, 45) });
                    i += 1;
                }
            }
            Ok(writers::text_ext(&words, &stores, &ents, lo, hi, wt.is_some(), wr.is_some()).trim_end().to_string())
        }
        "cov-modules" if rest.len() == 1 => {
            let maps = covmod::parse_maps(&fs::read_to_string(&rest[0]).map_err(|e| format!("{}: {e}", rest[0]))?);
            Ok(covmod::modules_text(&cov_blocks(dir, proc)?, &maps).trim_end().to_string())
        }
        "cov-diff" if rest.len() == 2 || rest.len() == 3 => {
            let maps = covmod::parse_maps(&fs::read_to_string(&rest[1]).map_err(|e| format!("{}: {e}", rest[1]))?);
            let limit = if rest.len() == 3 { num(&rest[2])? as usize } else { 20 };
            Ok(covmod::diff_text(&cov_blocks(dir, proc)?, &cov_blocks(Path::new(&rest[0]), proc)?, &maps, limit).trim_end().to_string())
        }
        "mmio" if rest.is_empty() => mmio(dir),
        "slice" if rest.len() == 3 => slice(dir, Path::new(&rest[0]), &rest[1], num(&rest[2])? as usize),
        _ => Err(format!("bad command or arguments: {}", args.join(" "))),
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().skip(1).collect();
    match run(&args) {
        Ok(s) => {
            println!("{}", s);
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("a6700-trace: {}", e);
            ExitCode::from(2)
        }
    }
}
