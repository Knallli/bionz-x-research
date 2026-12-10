//! Symbol address inside a loaded AArch64 `.ko` (ET_REL), F-203.
//!
//! A module's sections are laid out by `layout_sections` (Linux 4.9 `kernel/module.c`): four
//! passes over the section headers in file order, each taking the `SHF_ALLOC` sections of one
//! class (exec, read-only, writable; `ARCH_SHF_SMALL` is 0 on arm64), skipping `.init*`, each
//! placed at `ALIGN(size, sh_addralign)`. The core image starts at the module base. That layout
//! is **recomputed** here and checked: its size rounded up to a page must equal the loaded
//! `core_layout.size`, otherwise the symbol is not resolved (fail closed).
const SHF_WRITE: u64 = 1;
const SHF_ALLOC: u64 = 2;
const SHF_EXEC: u64 = 4;

struct Sec { name: String, flags: u64, off: u64, size: u64, align: u64, link: u32, ty: u32 }

fn u16le(d: &[u8], o: usize) -> u64 { u16::from_le_bytes(d[o..o + 2].try_into().unwrap()) as u64 }
fn u32le(d: &[u8], o: usize) -> u64 { u32::from_le_bytes(d[o..o + 4].try_into().unwrap()) as u64 }
fn u64le(d: &[u8], o: usize) -> u64 { u64::from_le_bytes(d[o..o + 8].try_into().unwrap()) }

fn cstr(d: &[u8], o: usize) -> String {
    let e = d[o..].iter().position(|&c| c == 0).map_or(d.len(), |p| o + p);
    String::from_utf8_lossy(&d[o..e]).into_owned()
}

fn sections(d: &[u8]) -> Result<Vec<Sec>, String> {
    if d.len() < 64 || &d[..4] != b"\x7fELF" || d[4] != 2 || d[5] != 1 { return Err("not a 64-bit little-endian ELF".into()); }
    if u16le(d, 16) != 1 || u16le(d, 18) != 183 { return Err("not an AArch64 ET_REL module".into()); }
    let (shoff, shentsize, shnum, shstrndx) = (u64le(d, 0x28) as usize, u16le(d, 0x3A) as usize, u16le(d, 0x3C) as usize, u16le(d, 0x3E) as usize);
    if shoff == 0 || shoff + shnum * shentsize > d.len() { return Err("section headers are outside the file".into()); }
    let hdr = |i: usize| shoff + i * shentsize;
    let stroff = u64le(d, hdr(shstrndx) + 0x18) as usize;
    Ok((0..shnum).map(|i| {
        let h = hdr(i);
        Sec { name: cstr(d, stroff + u32le(d, h) as usize), ty: u32le(d, h + 4) as u32, flags: u64le(d, h + 8),
              off: u64le(d, h + 0x18), size: u64le(d, h + 0x20), link: u32le(d, h + 0x28) as u32, align: u64le(d, h + 0x30).max(1) }
    }).collect())
}

/// (core offset per section index, total core size before page rounding)
fn layout(secs: &[Sec]) -> (Vec<Option<u64>>, u64) {
    let mut at = vec![None; secs.len()];
    let mut size = 0u64;
    // (required flags, forbidden flags) per pass, as in 4.9 layout_sections()
    for (want, deny) in [(SHF_EXEC | SHF_ALLOC, 0), (SHF_ALLOC, SHF_WRITE), (SHF_WRITE | SHF_ALLOC, 0), (SHF_ALLOC, 0)] {
        for (i, s) in secs.iter().enumerate().skip(1) {
            if s.flags & want != want || s.flags & deny != 0 || at[i].is_some() || s.name.starts_with(".init") { continue; }
            // `.data..percpu` and `__versions` lose SHF_ALLOC in setup_load_info
            if s.name == ".data..percpu" || s.name == "__versions" { continue; }
            let o = size.div_ceil(s.align) * s.align;
            at[i] = Some(o);
            size = o + s.size;
        }
    }
    (at, size)
}

/// Core-image offset of `symbol` (+ `plus`) and the recomputed layout size.
pub fn core_offset(d: &[u8], symbol: &str, plus: u64, loaded_size: u32) -> Result<u64, String> {
    let secs = sections(d)?;
    let (at, size) = layout(&secs);
    let want = (size).div_ceil(0x1000) * 0x1000;
    if want != loaded_size as u64 {
        return Err(format!("recomputed core layout is 0x{want:X} bytes (before page rounding 0x{size:X}), the loaded module has 0x{loaded_size:X}: \
                            the section placement does not match, not resolving"));
    }
    let symtab = secs.iter().position(|s| s.ty == 2).ok_or("no .symtab (module is stripped)")?;
    let strsec = &secs[secs[symtab].link as usize];
    let st = &secs[symtab];
    let n = (st.size / 24) as usize;
    for k in 0..n {
        let e = st.off as usize + k * 24;
        if cstr(d, strsec.off as usize + u32le(d, e) as usize) != symbol { continue; }
        let shndx = u16le(d, e + 6) as usize;
        let val = u64le(d, e + 8);
        let base = at.get(shndx).copied().flatten().ok_or(format!("symbol {symbol}: its section {shndx} is not in the core image"))?;
        return Ok(base + val + plus);
    }
    Err(format!("symbol {symbol} not found in .symtab"))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Minimal ET_REL: .text (exec, 0x40 bytes, align 4), .data (write, 8 bytes, align 8), .symtab, .strtab, .shstrtab.
    fn elf() -> Vec<u8> {
        let shstr = b"\0.text\0.data\0.symtab\0.strtab\0.shstrtab\0".to_vec();
        let strtab = b"\0func\0".to_vec();
        let mut sym = vec![0u8; 24];
        let mut e = vec![0u8; 24];
        e[0..4].copy_from_slice(&1u32.to_le_bytes());
        e[4] = 0x12;
        e[6..8].copy_from_slice(&1u16.to_le_bytes());
        e[8..16].copy_from_slice(&0x10u64.to_le_bytes());
        sym.extend(e);
        let mut d = vec![0u8; 64];
        d[..4].copy_from_slice(b"\x7fELF"); d[4] = 2; d[5] = 1;
        d[16..18].copy_from_slice(&1u16.to_le_bytes());
        d[18..20].copy_from_slice(&183u16.to_le_bytes());
        let (o_str, o_sym, o_shstr) = (64usize, 64 + strtab.len(), 64 + strtab.len() + sym.len());
        d.extend(&strtab); d.extend(&sym); d.extend(&shstr);
        let shoff = d.len();
        d[0x28..0x30].copy_from_slice(&(shoff as u64).to_le_bytes());
        d[0x3A..0x3C].copy_from_slice(&64u16.to_le_bytes());
        d[0x3C..0x3E].copy_from_slice(&6u16.to_le_bytes());
        d[0x3E..0x40].copy_from_slice(&5u16.to_le_bytes());
        let sh = |name: u32, ty: u32, flags: u64, off: usize, size: usize, link: u32, align: u64| {
            let mut h = vec![0u8; 64];
            h[0..4].copy_from_slice(&name.to_le_bytes()); h[4..8].copy_from_slice(&ty.to_le_bytes());
            h[8..16].copy_from_slice(&flags.to_le_bytes()); h[0x18..0x20].copy_from_slice(&(off as u64).to_le_bytes());
            h[0x20..0x28].copy_from_slice(&(size as u64).to_le_bytes()); h[0x28..0x2C].copy_from_slice(&link.to_le_bytes());
            h[0x30..0x38].copy_from_slice(&align.to_le_bytes()); h
        };
        d.extend(vec![0u8; 64]);
        d.extend(sh(1, 1, SHF_ALLOC | SHF_EXEC, 0, 0x40, 0, 4));
        d.extend(sh(7, 1, SHF_ALLOC | SHF_WRITE, 0, 8, 0, 8));
        d.extend(sh(13, 2, 0, o_sym, sym.len(), 4, 8));
        d.extend(sh(21, 3, 0, o_str, strtab.len(), 0, 1));
        d.extend(sh(29, 3, 0, o_shstr, shstr.len(), 0, 1));
        d
    }

    #[test]
    fn resolves_text_symbol_when_layout_matches_the_loaded_size() {
        assert_eq!(core_offset(&elf(), "func", 4, 0x1000).unwrap(), 0x14);
    }

    #[test]
    fn refuses_a_layout_that_does_not_match() {
        assert!(core_offset(&elf(), "func", 0, 0x3000).unwrap_err().contains("not resolving"));
        assert!(core_offset(&elf(), "nope", 0, 0x1000).unwrap_err().contains("not found"));
    }
}
