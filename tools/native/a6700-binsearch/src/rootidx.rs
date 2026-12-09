//! Cached code index of the AP rootfs executables and the module resolution of executed blocks
//! (tools/research/a6700_rootfs_index.py; the reference algorithm is a6700_trace.resolve_modules).
//!
//! Index directory (git-ignored, under artifacts/.host-state/):
//! * `code.bin`: the executable PT_LOAD file bytes of every ELF, joined;
//! * `index.bin`: `A6RFX001`, the file table (path, PT_LOADs), the segment table and every blob position
//!   whose ELF VA is 4-aligned, sorted by the 8 bytes at that position.
//!
//! A block is looked up by its first 8 bytes (VA 4-aligned) or by a linear scan (any other VA), then
//! verified on all its bytes. Only occurrences whose ELF VA has the block's VA modulo 4 count toward the
//! 64-hit cap (a page-aligned bias needs that), in the Python fallback as well.

use crate::elf::{Elf, Load};
use crate::json;
use crate::scan::{elf_files, rel};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::Write;
use std::path::Path;

pub const MAGIC: &[u8; 8] = b"A6RFX001";
pub const BLOCKS_MAGIC: &[u8; 8] = b"A6RFB001";
const PF_X: u32 = 1;
const CAP: usize = 64;

pub struct FileRec {
    pub path: String,
    pub loads: Vec<Load>,
}

pub struct Seg {
    pub start: u64,
    pub len: u64,
    pub file: u32,
    pub va: u64,
}

pub struct Index {
    pub files: Vec<FileRec>,
    pub segs: Vec<Seg>,
    pub blob: Vec<u8>,
    pub pos: Vec<u32>,
}

fn key(blob: &[u8], p: usize) -> u64 {
    u64::from_be_bytes(blob[p..p + 8].try_into().unwrap())
}

pub fn build(root: &Path, out: &Path) -> Result<String, String> {
    let mut files = Vec::new();
    let mut segs = Vec::new();
    let mut blob: Vec<u8> = Vec::new();
    for p in elf_files(root)? {
        let Ok(data) = fs::read(&p) else { continue };
        let Some(loads) = Elf::parse(&data).and_then(|e| e.loads()) else { continue };
        if loads.is_empty() {
            continue;
        }
        let fi = files.len() as u32;
        for l in &loads {
            if l.flags & PF_X != 0 && l.filesz != 0 {
                let a = (l.offset as usize).min(data.len());
                let b = (l.offset.saturating_add(l.filesz) as usize).min(data.len());
                segs.push(Seg { start: blob.len() as u64, len: (b - a) as u64, file: fi, va: l.vaddr });
                blob.extend_from_slice(&data[a..b]);
            }
        }
        files.push(FileRec { path: rel(root, &p), loads });
    }
    if blob.len() > u32::MAX as usize {
        return Err("executable bytes exceed 4 GiB; the index format holds u32 positions".into());
    }
    let mut keyed: Vec<(u64, u32)> = Vec::new();
    for s in &segs {
        let (st, ln) = (s.start as usize, s.len as usize);
        let mut p = st + ((4 - (s.va % 4) as usize) % 4);
        while p + 8 <= st + ln {
            keyed.push((key(&blob, p), p as u32));
            p += 4;
        }
    }
    keyed.sort_unstable();
    fs::create_dir_all(out).map_err(|e| format!("{}: {e}", out.display()))?;
    let mut w: Vec<u8> = Vec::with_capacity(64 + keyed.len() * 4);
    w.extend_from_slice(MAGIC);
    w.extend_from_slice(&(files.len() as u32).to_le_bytes());
    for f in &files {
        w.extend_from_slice(&(f.path.len() as u16).to_le_bytes());
        w.extend_from_slice(f.path.as_bytes());
        w.extend_from_slice(&(f.loads.len() as u32).to_le_bytes());
        for l in &f.loads {
            for v in [l.vaddr, l.offset, l.filesz, l.memsz] {
                w.extend_from_slice(&v.to_le_bytes());
            }
            w.extend_from_slice(&l.flags.to_le_bytes());
        }
    }
    w.extend_from_slice(&(segs.len() as u32).to_le_bytes());
    for s in &segs {
        w.extend_from_slice(&s.start.to_le_bytes());
        w.extend_from_slice(&s.len.to_le_bytes());
        w.extend_from_slice(&s.file.to_le_bytes());
        w.extend_from_slice(&s.va.to_le_bytes());
    }
    w.extend_from_slice(&(blob.len() as u64).to_le_bytes());
    w.extend_from_slice(&(keyed.len() as u64).to_le_bytes());
    for (_, p) in &keyed {
        w.extend_from_slice(&p.to_le_bytes());
    }
    write_atomic(&out.join("code.bin"), &blob)?;
    write_atomic(&out.join("index.bin"), &w)?;
    Ok(json::obj(&[("files", files.len().to_string()), ("segments", segs.len().to_string()),
                   ("code_bytes", blob.len().to_string()), ("positions", keyed.len().to_string())]))
}

fn write_atomic(path: &Path, data: &[u8]) -> Result<(), String> {
    let tmp = path.with_extension("tmp");
    let mut f = fs::File::create(&tmp).map_err(|e| format!("{}: {e}", tmp.display()))?;
    f.write_all(data).map_err(|e| format!("{}: {e}", tmp.display()))?;
    drop(f);
    fs::rename(&tmp, path).map_err(|e| format!("{}: {e}", path.display()))
}

struct Rd<'a> {
    d: &'a [u8],
    o: usize,
}

impl<'a> Rd<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8], String> {
        let s = self.d.get(self.o..self.o + n).ok_or("truncated index or block file")?;
        self.o += n;
        Ok(s)
    }
    fn u8(&mut self) -> Result<u8, String> { Ok(self.take(1)?[0]) }
    fn u16(&mut self) -> Result<u16, String> { Ok(u16::from_le_bytes(self.take(2)?.try_into().unwrap())) }
    fn u32(&mut self) -> Result<u32, String> { Ok(u32::from_le_bytes(self.take(4)?.try_into().unwrap())) }
    fn u64(&mut self) -> Result<u64, String> { Ok(u64::from_le_bytes(self.take(8)?.try_into().unwrap())) }
}

pub fn load(dir: &Path) -> Result<Index, String> {
    let raw = fs::read(dir.join("index.bin")).map_err(|e| format!("{}: {e}", dir.join("index.bin").display()))?;
    let mut r = Rd { d: &raw, o: 0 };
    let magic = r.take(8)?;
    if magic != MAGIC {
        return Err(format!("{}: format {:?} is not {}; rebuild the index", dir.display(),
                           String::from_utf8_lossy(magic), String::from_utf8_lossy(MAGIC)));
    }
    let mut files = Vec::new();
    for _ in 0..r.u32()? {
        let n = r.u16()? as usize;
        let path = String::from_utf8_lossy(r.take(n)?).into_owned();
        let mut loads = Vec::new();
        for _ in 0..r.u32()? {
            loads.push(Load { vaddr: r.u64()?, offset: r.u64()?, filesz: r.u64()?, memsz: r.u64()?, flags: r.u32()? });
        }
        files.push(FileRec { path, loads });
    }
    let mut segs = Vec::new();
    for _ in 0..r.u32()? {
        segs.push(Seg { start: r.u64()?, len: r.u64()?, file: r.u32()?, va: r.u64()? });
    }
    let blob_len = r.u64()? as usize;
    let npos = r.u64()? as usize;
    let pos: Vec<u32> = r.take(npos * 4)?.chunks_exact(4).map(|c| u32::from_le_bytes(c.try_into().unwrap())).collect();
    let blob = fs::read(dir.join("code.bin")).map_err(|e| format!("{}: {e}", dir.join("code.bin").display()))?;
    if blob.len() != blob_len {
        return Err(format!("{}: code.bin has {} bytes, the index says {blob_len}; rebuild", dir.display(), blob.len()));
    }
    Ok(Index { files, segs, blob, pos })
}

impl Index {
    fn seg_of(&self, p: usize) -> &Seg {
        let k = self.segs.partition_point(|s| s.start as usize <= p) - 1;
        &self.segs[k]
    }

    /// (file, ELF VA) of every in-segment occurrence of `code` whose VA is `cls` modulo 4.
    fn find(&self, code: &[u8], cls: u64) -> Vec<(u32, u64)> {
        let mut out = Vec::new();
        let mut take = |p: usize| -> bool {
            let s = self.seg_of(p);
            let eva = s.va + (p as u64 - s.start);
            if p + code.len() <= (s.start + s.len) as usize && eva % 4 == cls {
                out.push((s.file, eva));
                return out.len() > CAP;
            }
            false
        };
        if cls == 0 && code.len() >= 8 {
            let k = u64::from_be_bytes(code[..8].try_into().unwrap());
            let lo = self.pos.partition_point(|&p| key(&self.blob, p as usize) < k);
            let hi = self.pos.partition_point(|&p| key(&self.blob, p as usize) <= k);
            let mut cands: Vec<u32> = self.pos[lo..hi].to_vec();
            cands.sort_unstable();
            for p in cands {
                let p = p as usize;
                if self.blob.get(p..p + code.len()) == Some(code) && take(p) {
                    return Vec::new();
                }
            }
        } else if !code.is_empty() && self.blob.len() >= code.len() {
            for p in 0..=self.blob.len() - code.len() {
                if self.blob[p] == code[0] && &self.blob[p..p + code.len()] == code && take(p) {
                    return Vec::new();
                }
            }
        }
        out
    }

    /// File bytes at ELF VA `va` of file `fi` (first PT_LOAD that holds it; executable loads only).
    fn bytes_at(&self, fi: u32, va: u64, n: usize) -> Option<&[u8]> {
        let f = &self.files[fi as usize];
        let l = f.loads.iter().find(|l| l.vaddr <= va && va < l.vaddr + l.filesz)?;
        let s = self.segs.iter().find(|s| s.file == fi && s.va == l.vaddr && l.flags & PF_X != 0)?;
        let o = (s.start + (va - l.vaddr)) as usize;
        let end = (o + n.min((l.vaddr + l.filesz - va) as usize)).min((s.start + s.len) as usize);
        self.blob.get(o..end.max(o))
    }
}

pub struct Block {
    pub va: u64,
    pub size: u32,
    pub proc_: u64,
    pub code: Vec<u8>,
}

pub fn read_blocks(path: &Path) -> Result<Vec<Block>, String> {
    let raw = fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut r = Rd { d: &raw, o: 0 };
    if r.take(8)? != BLOCKS_MAGIC {
        return Err(format!("{}: not an {} block file", path.display(), String::from_utf8_lossy(BLOCKS_MAGIC)));
    }
    let n = r.u64()?;
    let mut out = Vec::with_capacity(n as usize);
    for _ in 0..n {
        let va = r.u64()?;
        let size = r.u32()?;
        let proc_ = r.u64()?;
        let cl = r.u8()? as usize;
        out.push(Block { va, size, proc_, code: r.take(cl)?.to_vec() });
    }
    Ok(out)
}

pub fn resolve(ix: &Index, blocks: &[Block]) -> String {
    // (va, size, code) sorted as the Python tuples are
    let mut by_proc: BTreeMap<u64, Vec<(u64, u32, Vec<u8>)>> = BTreeMap::new();
    for b in blocks {
        by_proc.entry(b.proc_).or_default().push((b.va, b.size, b.code.clone()));
    }
    let mut procs = Vec::new();
    for (proc_, mut tbs) in by_proc {
        tbs.sort();
        let vas: Vec<u64> = tbs.iter().map(|t| t.0).collect();
        let mut done = vec![false; tbs.len()];
        let mut mods: Vec<(i128, String)> = Vec::new();
        let matches = |fi: u32, bias: i128, idx: usize| -> bool {
            let (va, _, code) = &tbs[idx];
            let v = *va as i128 - bias;
            !code.is_empty() && v >= 0 && ix.bytes_at(fi, v as u64, code.len()) == Some(code.as_slice())
        };
        let members = |fi: u32, bias: i128, done: &[bool]| -> Vec<usize> {
            let mut got = Vec::new();
            for l in &ix.files[fi as usize].loads {
                if l.flags & PF_X == 0 {
                    continue;
                }
                let lo = bias + l.vaddr as i128;
                let hi = lo + l.filesz.max(l.memsz) as i128;
                let a = vas.partition_point(|&v| (v as i128) < lo);
                let b = vas.partition_point(|&v| (v as i128) < hi);
                for idx in a..b {
                    if !done[idx] && matches(fi, bias, idx) {
                        got.push(idx);
                    }
                }
            }
            got
        };
        for i in 0..tbs.len() {
            let (va, _, code) = &tbs[i];
            if done[i] || code.len() < 8 {
                continue;
            }
            let cands: BTreeSet<(String, i128, u32)> = ix.find(code, va % 4).into_iter()
                .map(|(fi, eva)| (fi, *va as i128 - eva as i128))
                .filter(|(_, bias)| bias.rem_euclid(0x1000) == 0)
                .map(|(fi, bias)| (ix.files[fi as usize].path.clone(), bias, fi)).collect();
            if cands.is_empty() {
                continue;
            }
            let mut best: Option<(usize, &(String, i128, u32))> = None;
            for c in &cands {
                let n = members(c.2, c.1, &done).len();
                if best.map_or(true, |(bn, _)| n > bn) {
                    best = Some((n, c));
                }
            }
            let (_, (path, bias, fi)) = best.unwrap();
            let got = members(*fi, *bias, &done);
            for &idx in &got {
                done[idx] = true;
            }
            let segs: Vec<String> = ix.files[*fi as usize].loads.iter().map(|l| {
                format!("[{},{},{},{}]", bias + l.vaddr as i128, bias + l.vaddr as i128 + l.memsz as i128, l.offset, l.flags)
            }).collect();
            let first = bias + ix.files[*fi as usize].loads.first().map_or(0, |l| l.vaddr as i128);
            mods.push((first, json::obj(&[("path", json::s(path)), ("bias", bias.to_string()),
                                          ("tbs", got.len().to_string()), ("segments", json::arr(&segs))])));
        }
        mods.sort_by_key(|m| m.0);
        let unmatched = done.iter().filter(|d| !**d).count();
        procs.push(format!("{}:{}", json::s(&format!("0x{:x}", proc_)), json::obj(&[
            ("tbs", tbs.len().to_string()), ("unmatched", unmatched.to_string()),
            ("modules", json::arr(&mods.into_iter().map(|m| m.1).collect::<Vec<_>>()))])));
    }
    format!("{{{}}}", procs.join(","))
}
