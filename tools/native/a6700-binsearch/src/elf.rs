//! Minimal little-endian ELF32/ELF64 reader: section headers, program headers, symbols.
//! Every read is bounds-checked; a malformed file gives None, never a panic.

pub const EM_ARM: u16 = 40;
pub const EM_AARCH64: u16 = 183;
pub const SHF_EXECINSTR: u64 = 4;
pub const SHT_PROGBITS: u32 = 1;
pub const PT_LOAD: u32 = 1;

pub fn u16_at(d: &[u8], o: usize) -> Option<u16> {
    d.get(o..o.checked_add(2)?).map(|b| u16::from_le_bytes([b[0], b[1]]))
}
pub fn u32_at(d: &[u8], o: usize) -> Option<u32> {
    d.get(o..o.checked_add(4)?).map(|b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
}
pub fn u64_at(d: &[u8], o: usize) -> Option<u64> {
    d.get(o..o.checked_add(8)?).map(|b| u64::from_le_bytes(b.try_into().unwrap()))
}

pub struct Section {
    pub name: Vec<u8>,
    pub typ: u32,
    pub flags: u64,
    pub addr: u64,
    pub offset: u64,
    pub size: u64,
    pub link: u32,
}

pub struct Load {
    pub vaddr: u64,
    pub offset: u64,
    pub filesz: u64,
    pub memsz: u64,
    pub flags: u32,
}

pub struct Elf<'a> {
    pub data: &'a [u8],
    pub is64: bool,
    pub machine: u16,
}

impl<'a> Elf<'a> {
    pub fn parse(data: &'a [u8]) -> Option<Elf<'a>> {
        if data.len() < 52 || &data[..4] != b"\x7fELF" || data[5] != 1 {
            return None;
        }
        let is64 = match data[4] {
            1 => false,
            2 => true,
            _ => return None,
        };
        Some(Elf { data, is64, machine: u16_at(data, 18)? })
    }

    pub fn sections(&self) -> Option<Vec<Section>> {
        let d = self.data;
        let (shoff, shentsize, shnum, shstrndx) = if self.is64 {
            (u64_at(d, 40)? as usize, u16_at(d, 58)? as usize, u16_at(d, 60)? as usize, u16_at(d, 62)? as usize)
        } else {
            (u32_at(d, 32)? as usize, u16_at(d, 46)? as usize, u16_at(d, 48)? as usize, u16_at(d, 50)? as usize)
        };
        if shoff == 0 || shnum == 0 {
            return Some(Vec::new());
        }
        let mut raw = Vec::with_capacity(shnum);
        for k in 0..shnum {
            let o = shoff.checked_add(k.checked_mul(shentsize)?)?;
            let s = if self.is64 {
                (u32_at(d, o)?, u32_at(d, o + 4)?, u64_at(d, o + 8)?, u64_at(d, o + 16)?, u64_at(d, o + 24)?,
                 u64_at(d, o + 32)?, u32_at(d, o + 40)?)
            } else {
                (u32_at(d, o)?, u32_at(d, o + 4)?, u32_at(d, o + 8)? as u64, u32_at(d, o + 12)? as u64,
                 u32_at(d, o + 16)? as u64, u32_at(d, o + 20)? as u64, u32_at(d, o + 24)?)
            };
            raw.push(s);
        }
        let strtab = raw.get(shstrndx).map(|s| (s.4 as usize, s.5 as usize));
        Some(raw.into_iter().map(|(nm, typ, flags, addr, offset, size, link)| Section {
            name: strtab.and_then(|(o, n)| cstr(d, o, n, nm as usize)).unwrap_or_default(),
            typ, flags, addr, offset, size, link,
        }).collect())
    }

    pub fn loads(&self) -> Option<Vec<Load>> {
        let d = self.data;
        let (phoff, phentsize, phnum) = if self.is64 {
            (u64_at(d, 32)? as usize, u16_at(d, 54)? as usize, u16_at(d, 56)? as usize)
        } else {
            (u32_at(d, 28)? as usize, u16_at(d, 42)? as usize, u16_at(d, 44)? as usize)
        };
        let mut out = Vec::new();
        for k in 0..phnum {
            let o = phoff.checked_add(k.checked_mul(phentsize)?)?;
            let (typ, l) = if self.is64 {
                (u32_at(d, o)?, Load { flags: u32_at(d, o + 4)?, offset: u64_at(d, o + 8)?, vaddr: u64_at(d, o + 16)?,
                                       filesz: u64_at(d, o + 32)?, memsz: u64_at(d, o + 40)? })
            } else {
                (u32_at(d, o)?, Load { offset: u32_at(d, o + 4)? as u64, vaddr: u32_at(d, o + 8)? as u64,
                                       filesz: u32_at(d, o + 16)? as u64, memsz: u32_at(d, o + 20)? as u64,
                                       flags: u32_at(d, o + 24)? })
            };
            if typ == PT_LOAD {
                out.push(l);
            }
        }
        Some(out)
    }

    /// (name, defined) of every symbol of `.dynsym`, else `.symtab` (pyelftools order).
    pub fn find_symbol(&self, want: &[u8]) -> Option<bool> {
        let secs = self.sections()?;
        let sym = secs.iter().find(|s| s.name == b".dynsym").or_else(|| secs.iter().find(|s| s.name == b".symtab"))?;
        let strtab = secs.get(sym.link as usize)?;
        let ent = if self.is64 { 24 } else { 16 };
        let n = sym.size as usize / ent;
        for k in 0..n {
            let o = (sym.offset as usize).checked_add(k * ent)?;
            let (nm, shndx) = if self.is64 {
                (u32_at(self.data, o)?, u16_at(self.data, o + 6)?)
            } else {
                (u32_at(self.data, o)?, u16_at(self.data, o + 14)?)
            };
            let name = cstr(self.data, strtab.offset as usize, strtab.size as usize, nm as usize)?;
            if name == want {
                return Some(shndx != 0);
            }
        }
        None
    }
}

fn cstr(d: &[u8], off: usize, size: usize, idx: usize) -> Option<Vec<u8>> {
    let tab = d.get(off..off.checked_add(size)?)?;
    let s = tab.get(idx..)?;
    let end = s.iter().position(|&b| b == 0).unwrap_or(s.len());
    Some(s[..end].to_vec())
}
