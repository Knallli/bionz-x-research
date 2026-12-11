//! Minimal ELF64 little-endian reader for the qid tools (F-201, F-205): program headers (file offset to
//! VA), section headers (names, relocations) and function symbols. No other crate needed; nothing
//! here executes or writes anything.
use std::collections::HashMap;

pub const ET_REL: u16 = 1;
pub const EM_ARM: u16 = 40;
pub const EM_AARCH64: u16 = 183;

fn u16at(d: &[u8], o: usize) -> Option<u64> { Some(u16::from_le_bytes(d.get(o..o + 2)?.try_into().ok()?) as u64) }
fn u32at(d: &[u8], o: usize) -> Option<u64> { Some(u32::from_le_bytes(d.get(o..o + 4)?.try_into().ok()?) as u64) }
fn u64at(d: &[u8], o: usize) -> Option<u64> { Some(u64::from_le_bytes(d.get(o..o + 8)?.try_into().ok()?)) }

pub struct Sec { pub name: String, pub ty: u32, pub off: u64, pub size: u64, pub link: u32, pub info: u32 }
pub struct Sym { pub name: String, pub shndx: usize, pub value: u64, pub size: u64, pub func: bool }
pub struct Rela { pub off: u64, pub sym: usize, pub ty: u32 }

pub struct Elf<'a> {
    pub d: &'a [u8],
    pub etype: u16,
    pub machine: u16,
    /// (file offset, vaddr, filesz) of every PT_LOAD
    pub loads: Vec<(u64, u64, u64)>,
    pub secs: Vec<Sec>,
}

fn cstr(d: &[u8], o: usize) -> String {
    let Some(t) = d.get(o..) else { return String::new() };
    let e = t.iter().position(|&c| c == 0).unwrap_or(t.len());
    String::from_utf8_lossy(&t[..e]).into_owned()
}

impl<'a> Elf<'a> {
    /// None when `d` is not an ELF64 little-endian file.
    pub fn parse(d: &'a [u8]) -> Option<Elf<'a>> {
        if d.len() < 64 || &d[..4] != b"\x7fELF" || d[4] != 2 || d[5] != 1 { return None; }
        let (etype, machine) = (u16at(d, 16)? as u16, u16at(d, 18)? as u16);
        let (phoff, phent, phnum) = (u64at(d, 0x20)? as usize, u16at(d, 0x36)? as usize, u16at(d, 0x38)? as usize);
        let mut loads = vec![];
        for i in 0..phnum {
            let o = phoff + i * phent;
            if u32at(d, o)? == 1 { loads.push((u64at(d, o + 8)?, u64at(d, o + 16)?, u64at(d, o + 32)?)); }
        }
        let (shoff, shent, shnum, shstr) = (u64at(d, 0x28)? as usize, u16at(d, 0x3A)? as usize, u16at(d, 0x3C)? as usize, u16at(d, 0x3E)? as usize);
        let mut secs = vec![];
        if shoff != 0 && shnum != 0 {
            let hdr = |i: usize| shoff + i * shent;
            let stroff = u64at(d, hdr(shstr) + 0x18).unwrap_or(0) as usize;
            for i in 0..shnum {
                let h = hdr(i);
                secs.push(Sec {
                    name: cstr(d, stroff + u32at(d, h)? as usize), ty: u32at(d, h + 4)? as u32,
                    off: u64at(d, h + 0x18)?, size: u64at(d, h + 0x20)?, link: u32at(d, h + 0x28)? as u32, info: u32at(d, h + 0x2C)? as u32,
                });
            }
        }
        Some(Elf { d, etype, machine, loads, secs })
    }

    /// ELF VA of a file offset (ET_EXEC / ET_DYN).
    pub fn va_of(&self, off: u64) -> Option<u64> {
        self.loads.iter().find(|l| off >= l.0 && off < l.0 + l.2).map(|l| l.1 + (off - l.0))
    }

    pub fn symbols(&self) -> Vec<Sym> {
        let Some(st) = self.secs.iter().find(|s| s.ty == 2) else { return vec![] };
        let Some(strs) = self.secs.get(st.link as usize) else { return vec![] };
        (0..(st.size / 24) as usize).filter_map(|k| {
            let e = st.off as usize + k * 24;
            Some(Sym { name: cstr(self.d, strs.off as usize + u32at(self.d, e)? as usize), func: self.d.get(e + 4)? & 0xF == 2,
                       shndx: u16at(self.d, e + 6)? as usize, value: u64at(self.d, e + 8)?, size: u64at(self.d, e + 16)? })
        }).collect()
    }

    /// RELA entries (section index of the relocated section, entries).
    pub fn relas(&self) -> Vec<(usize, Vec<Rela>)> {
        self.secs.iter().filter(|s| s.ty == 4).map(|s| {
            let v = (0..(s.size / 24) as usize).filter_map(|k| {
                let e = s.off as usize + k * 24;
                let inf = u64at(self.d, e + 8)?;
                Some(Rela { off: u64at(self.d, e)?, sym: (inf >> 32) as usize, ty: (inf & 0xFFFF_FFFF) as u32 })
            }).collect();
            (s.info as usize, v)
        }).collect()
    }

    /// Function symbols by section index, sorted by value.
    pub fn funcs_by_section(&self) -> HashMap<usize, Vec<(u64, u64, String)>> {
        let mut m: HashMap<usize, Vec<(u64, u64, String)>> = HashMap::new();
        for s in self.symbols().into_iter().filter(|s| s.func && s.shndx != 0) {
            m.entry(s.shndx).or_default().push((s.value, s.size, s.name));
        }
        for v in m.values_mut() { v.sort(); }
        m
    }
}

/// (start, size, name) of the function containing `off` in a sorted list.
pub fn func_at(v: &[(u64, u64, String)], off: u64) -> Option<&(u64, u64, String)> {
    let i = v.partition_point(|f| f.0 <= off);
    let f = v.get(i.checked_sub(1)?)?;
    if f.1 == 0 || off < f.0 + f.1 { Some(f) } else { None }
}
