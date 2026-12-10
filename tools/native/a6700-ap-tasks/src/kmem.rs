//! Kernel virtual reads, symbols. Linux 4.9 arm64, 4 KiB pages, VA_BITS=39 (`.config`).
use crate::mem::PhysMem;

pub const TEXT_VA: u64 = 0xFFFF_FF80_0808_0000; // _text, docs/A6700_SESSION_SETUP.md 2.6
pub const PAGE_OFFSET: u64 = 0xFFFF_FFC0_0000_0000; // VA_BITS=39
pub const AP_RAM_BASE: u64 = 0x4_0000_0000;
pub const DEFAULT_TEXT_PA: u64 = AP_RAM_BASE + 0x8_0000; // TEXT_OFFSET; checked via kimage_voffset

pub struct Symbols { pub by_name: std::collections::HashMap<String, u64>, text: Vec<(u64, String)> }
impl Symbols {
    pub fn parse(t: &str) -> Self {
        let mut by_name = std::collections::HashMap::new();
        let mut text = vec![];
        for l in t.lines() {
            let p: Vec<&str> = l.split_whitespace().collect();
            if p.len() < 3 { continue; }
            let Ok(va) = u64::from_str_radix(p[0], 16) else { continue };
            by_name.entry(p[2].to_string()).or_insert(va);
            if "tTwW".contains(p[1]) { text.push((va, p[2].to_string())); }
        }
        text.sort();
        Symbols { by_name, text }
    }
    pub fn need(&self, n: &str) -> Result<u64, String> {
        self.by_name.get(n).copied().ok_or(format!("kernel symbol {n} is not in the symbol list"))
    }
    /// (name, offset) of the text symbol at or before `va` (within 64 KiB).
    pub fn near(&self, va: u64) -> Option<(String, u64)> {
        let i = self.text.partition_point(|(a, _)| *a <= va).checked_sub(1)?;
        let d = va - self.text[i].0;
        (d <= 0x10000).then(|| (self.text[i].1.clone(), d))
    }
}

pub fn is_linear(va: u64) -> bool { va >= PAGE_OFFSET }

/// `image_end` is the kernel's `_end`: addresses above it are vmalloc/vmap (VMAP_STACK stacks), not image.
pub struct KMem { src: Box<dyn PhysMem>, pub image_voffset: u64, pub pgd_pa: Option<u64>, pub image_end: u64 }
impl KMem {
    pub fn new(src: Box<dyn PhysMem>, text_pa: u64) -> Self {
        KMem { src, image_voffset: TEXT_VA.wrapping_sub(text_pa), pgd_pa: None, image_end: TEXT_VA + 0x200_0000 }
    }
    fn phys(&mut self, pa: u64, n: usize) -> Result<Vec<u8>, String> { self.src.read(pa, n) }
    /// Translate one VA. Linear and image addresses are arithmetic; others walk swapper_pg_dir.
    pub fn pa(&mut self, va: u64) -> Result<u64, String> {
        if is_linear(va) { return Ok(va - PAGE_OFFSET + AP_RAM_BASE); }
        if (TEXT_VA..self.image_end).contains(&va) { return Ok(va.wrapping_sub(self.image_voffset)); }
        let Some(mut table) = self.pgd_pa else { return Err(format!("0x{va:X} is neither linear-map nor image address (no swapper_pg_dir)")) };
        if va < 0xFFFF_FF80_0000_0000 { return Err(format!("0x{va:X} is not a kernel address")); }
        for shift in [30u32, 21, 12] {
            let b = self.phys(table + ((va >> shift) & 0x1FF) * 8, 8)?;
            let ent = u64::from_le_bytes(b.try_into().unwrap());
            if ent & 1 == 0 { return Err(format!("0x{va:X}: not mapped in swapper_pg_dir (shift {shift})")); }
            let out = ent & 0x0000_FFFF_FFFF_F000;
            if shift == 12 || ent & 2 == 0 { let m = (1u64 << shift) - 1; return Ok((out & !m) | (va & m)); }
            table = out;
        }
        unreachable!()
    }
    pub fn read(&mut self, va: u64, n: usize) -> Result<Vec<u8>, String> {
        let mut out = Vec::with_capacity(n);
        let mut cur = va;
        while out.len() < n {
            let take = (n - out.len()).min(0x1000 - (cur & 0xFFF) as usize);
            let pa = self.pa(cur)?;
            out.extend(self.phys(pa, take).map_err(|e| format!("VA 0x{cur:X}: {e}"))?);
            cur += take as u64;
        }
        Ok(out)
    }
    pub fn u64(&mut self, va: u64) -> Result<u64, String> { Ok(u64::from_le_bytes(self.read(va, 8)?.try_into().unwrap())) }
    pub fn u32(&mut self, va: u64) -> Result<u32, String> { Ok(u32::from_le_bytes(self.read(va, 4)?.try_into().unwrap())) }
    pub fn cstr(&mut self, va: u64, n: usize) -> Result<Vec<u8>, String> {
        // read page-bounded so a name near an unmapped page still works
        let mut out = vec![];
        let mut cur = va;
        while out.len() < n {
            let take = (n - out.len()).min(0x1000 - (cur & 0xFFF) as usize);
            let b = self.read(cur, take)?;
            if let Some(z) = b.iter().position(|c| *c == 0) { out.extend(&b[..z]); return Ok(out); }
            out.extend(b);
            cur += take as u64;
        }
        Ok(out)
    }
}
