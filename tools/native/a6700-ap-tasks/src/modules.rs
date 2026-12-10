//! Loaded kernel modules of an AP rung (F-203): name, core base and size, from the `modules`
//! list of Linux 4.9 (`struct module`: `state` at 0, `list` at 8, `name[56]` at 24).
//!
//! `core_layout` (base, size) sits at a config-dependent offset, so it is **located** like the
//! task offsets: the first 8-aligned offset where, for every module, `base` is page aligned,
//! `size` is a plausible u32 and the `struct module` itself lies inside `[base, base+size)`
//! (the module struct lives in its own core image). No such offset, or two candidates that
//! disagree, stops the tool; nothing is guessed.
use crate::kmem::{KMem, Symbols};

/// av-cam.bin as the AP kernel maps it: linear map 0xffffffc001000000 + file offset (F-203, from E9771).
pub const AVCAM_BASE: u64 = 0xFFFF_FFC0_0100_0000;
pub const LIST_OFF: u64 = 8;
pub const NAME_OFF: u64 = 24;
const NAME_LEN: usize = 56;
const MAX_MODULES: usize = 512;
const SCAN_END: u64 = 0x400;

#[derive(Debug, Clone, PartialEq)]
pub struct Module { pub name: String, pub struct_va: u64, pub base: u64, pub size: u32 }

/// Paging setup that `walk::derive_offsets` also does (modules live in vmalloc space).
pub fn prepare(km: &mut KMem, syms: &Symbols) -> Result<(), String> {
    km.image_end = syms.need("_end")?;
    if let Ok(pgd) = syms.need("swapper_pg_dir") { km.pgd_pa = Some(km.pa(pgd)?); }
    Ok(())
}

pub fn list(km: &mut KMem, syms: &Symbols) -> Result<(Vec<Module>, u64), String> {
    let head = syms.need("modules")?;
    let mut node = km.u64(head)?;
    let mut raw = vec![];
    while node != head {
        if raw.len() >= MAX_MODULES { return Err("modules list does not close within 512 entries".into()); }
        let va = node.wrapping_sub(LIST_OFF);
        let name = km.cstr(va + NAME_OFF, NAME_LEN)?;
        if name.is_empty() || !name.iter().all(|c| c.is_ascii_graphic()) {
            return Err(format!("module struct at 0x{va:X}: name at +0x{NAME_OFF:X} is not printable (list offset wrong?)"));
        }
        raw.push((String::from_utf8_lossy(&name).into_owned(), va));
        node = km.u64(node)?;
    }
    if raw.is_empty() { return Err("the modules list is empty".into()); }
    let mut dumps = vec![];
    for (_, va) in &raw { dumps.push(km.read(*va, SCAN_END as usize)?); }
    let mut found: Option<u64> = None;
    let mut off = NAME_OFF + NAME_LEN as u64;
    off = off.next_multiple_of(8);
    while off + 12 <= SCAN_END {
        let ok = raw.iter().zip(&dumps).all(|((_, va), d)| {
            let o = off as usize;
            let base = u64::from_le_bytes(d[o..o + 8].try_into().unwrap());
            let size = u32::from_le_bytes(d[o + 8..o + 12].try_into().unwrap()) as u64;
            base & 0xFFF == 0 && size >= 0x100 && size < 0x1000_0000 && base <= *va && *va < base + size
        });
        if ok {
            if found.is_some() { return Err(format!("core_layout offset is ambiguous (0x{:X} and 0x{off:X})", found.unwrap())); }
            found = Some(off);
        }
        off += 8;
    }
    let off = found.ok_or("core_layout not located: no offset holds a page-aligned base and size containing the module struct")?;
    let mods = raw.iter().zip(&dumps).map(|((name, va), d)| {
        let o = off as usize;
        Module { name: name.clone(), struct_va: *va,
                 base: u64::from_le_bytes(d[o..o + 8].try_into().unwrap()),
                 size: u32::from_le_bytes(d[o + 8..o + 12].try_into().unwrap()) }
    }).collect();
    Ok((sorted(mods), off))
}

fn sorted(mut m: Vec<Module>) -> Vec<Module> { m.sort_by_key(|x| x.base); m }

pub fn to_text(m: &[Module], off: u64) -> String {
    let mut s = vec![format!("{:<24} {:>18} {:>10}   (core_layout at struct module +0x{off:X}, located)", "MODULE", "BASE", "SIZE")];
    for x in m { s.push(format!("{:<24} 0x{:016X} 0x{:08X}", x.name, x.base, x.size)); }
    s.join("\n")
}

/// `/proc/<pid>/maps` style text: the format `a6700_gate_hits --maps` and `<run>/ap/maps.txt` read,
/// so kernel `x30` / `pc` values name as `<module>+0xOFF` without changing that tool.
/// `extra` rows are `(name, start, end)`, e.g. av-cam.bin in the linear map.
pub fn to_maps(m: &[Module], extra: &[(String, u64, u64)]) -> String {
    let mut s = String::new();
    for x in m { s.push_str(&format!("{:x}-{:x} r-xp 00000000 00:00 0 {}\n", x.base, x.base + x.size as u64, x.name)); }
    for (n, a, b) in extra { s.push_str(&format!("{a:x}-{b:x} r-xp 00000000 00:00 0 {n}\n")); }
    s
}

#[allow(dead_code)] // used by the tests and by library callers of the list
/// `module+0xOFF` of a kernel address, or None when no module contains it.
pub fn name_addr(m: &[Module], va: u64) -> Option<String> {
    m.iter().find(|x| x.base <= va && va < x.base + x.size as u64).map(|x| format!("{}+0x{:X}", x.name, va - x.base))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::kmem::{AP_RAM_BASE, PAGE_OFFSET};
    use crate::mem::PageMap;

    fn pa(va: u64) -> u64 { va - PAGE_OFFSET + AP_RAM_BASE }

    fn build(layout_off: u64) -> (KMem, Symbols) {
        let mut m = PageMap::default();
        let head = PAGE_OFFSET + 0x1000;
        let mods = [("alpha", PAGE_OFFSET + 0x10_0000u64, 0x6000u32), ("beta", PAGE_OFFSET + 0x20_0000, 0x3000)];
        let structs: Vec<u64> = mods.iter().map(|(_, b, _)| b + 0x100).collect(); // struct inside its own core
        let nodes: Vec<u64> = structs.iter().map(|s| s + LIST_OFF).collect();
        m.write(pa(head), &nodes[0].to_le_bytes());
        m.write(pa(nodes[0]), &nodes[1].to_le_bytes());
        m.write(pa(nodes[1]), &head.to_le_bytes());
        for (i, (name, base, size)) in mods.iter().enumerate() {
            let s = structs[i];
            m.write(pa(s + NAME_OFF), name.as_bytes());
            m.write(pa(s + layout_off), &base.to_le_bytes());
            m.write(pa(s + layout_off + 8), &size.to_le_bytes());
            m.write(pa(s + 0x3F8), &[0]); // keep the scan window mapped
        }
        let syms = Symbols::parse(&format!("{head:x} D modules\n"));
        (KMem::new(Box::new(m), crate::kmem::DEFAULT_TEXT_PA), syms)
    }

    #[test]
    fn locates_core_layout_and_names_addresses() {
        let (mut km, syms) = build(0x120);
        let (mods, off) = list(&mut km, &syms).unwrap();
        assert_eq!(off, 0x120);
        assert_eq!(mods.iter().map(|m| m.name.as_str()).collect::<Vec<_>>(), ["alpha", "beta"]);
        assert_eq!(name_addr(&mods, PAGE_OFFSET + 0x10_0040).as_deref(), Some("alpha+0x40"));
        assert_eq!(name_addr(&mods, PAGE_OFFSET + 0x30_0000), None);
        let maps = to_maps(&mods, &[("av-cam.bin".into(), 0xFFFF_FFC0_0100_0000, 0xFFFF_FFC0_0200_0000)]);
        assert!(maps.starts_with(&format!("{:x}-", PAGE_OFFSET + 0x10_0000)) && maps.contains("av-cam.bin"), "{maps}");
    }

    #[test]
    fn fails_closed_without_a_layout_or_list() {
        let (mut km, _) = build(0x120);
        assert!(list(&mut km, &Symbols::parse("0 D other\n")).is_err()); // no `modules` symbol
        let (mut km2, syms2) = build(0x120);
        let head = syms2.need("modules").unwrap();
        // point the first module's name at garbage: the list is refused, not guessed
        let first = km2.u64(head).unwrap() - LIST_OFF;
        let mut m = PageMap::default();
        m.write(pa(head), &(first + LIST_OFF).to_le_bytes());
        m.write(pa(first + LIST_OFF), &head.to_le_bytes());
        m.write(pa(first + NAME_OFF), &[1, 2, 3, 0]);
        let mut km3 = KMem::new(Box::new(m), crate::kmem::DEFAULT_TEXT_PA);
        assert!(list(&mut km3, &syms2).unwrap_err().contains("not printable"));
    }
}
