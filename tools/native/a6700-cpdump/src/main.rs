//! a6700-cpdump: read-only helpers for raw images (default `cpapp-b.bin`, base 0x108000) and ELF files.
//!
//! Build: `cargo build --release` in this folder; test: `cargo test`. Rust-only tool (no Python wrapper).
//!
//! Subcommands (address arguments are Ghidra/display addresses; hex with or without 0x):
//!   words   LO HI [--cols N]                  word dump of [LO,HI), pointers into the image get a string peek (F-221)
//!   rows    ADDR --stride B --count N         table rows of B bytes: words, pointer string peeks (F-199)
//!   find    VALUE [--range LO:HI]             aligned words equal to VALUE (rows holding a pointer) (F-199)
//!   ptrs    LO HI [--range LO:HI]             aligned words whose value is in [LO,HI) (F-199)
//!   strings SUBSTR [--refs]                   NUL-terminated strings containing SUBSTR; --refs: words pointing at them (F-199)
//!   sig     ADDR... [--name N] [--mod M]      shortest unique byte window at or after each function entry; prints a rel gate line (F-187)
//!                                             on an ELF the Ghidra address is mapped by e_type (DYN +0x100000, EXEC +0); --elf-va: ADDR is an ELF VA
//! Common: `--file PATH|cp` (default cp; env A6700_CP_IMAGE overrides the cp path), `--base ADDR` (raw image
//! address of offset 0, default 0x108000 for cp), `--delta ADDR` (sig on ELF: override of the automatic ghidra address minus ELF VA).
use std::{env, fs, path::PathBuf, process::exit};

const CP_BASE: u64 = 0x108000;

struct Image {
    data: Vec<u8>,
    /// (va, file_off, size)
    segs: Vec<(u64, usize, usize)>,
    /// ELF `e_type` (1 REL, 2 EXEC, 3 DYN); None for a raw image.
    etype: Option<u16>,
}

impl Image {
    fn raw(data: Vec<u8>, base: u64) -> Image {
        let n = data.len();
        Image { data, segs: vec![(base, 0, n)], etype: None }
    }
    fn from_file(data: Vec<u8>, base: Option<u64>) -> Result<Image, String> {
        if data.len() > 64 && &data[..4] == b"\x7fELF" {
            if data[4] != 2 {
                return Err("only ELF64 is supported".into());
            }
            let u = |o: usize, n: usize| -> u64 {
                let mut v = 0u64;
                for i in 0..n { v |= (data[o + i] as u64) << (8 * i); }
                v
            };
            let (phoff, phentsize, phnum) = (u(0x20, 8) as usize, u(0x36, 2) as usize, u(0x38, 2) as usize);
            let mut segs = vec![];
            for i in 0..phnum {
                let o = phoff + i * phentsize;
                if o + 56 > data.len() { return Err("truncated program headers".into()); }
                if u(o, 4) == 1 {
                    let (off, va, filesz) = (u(o + 8, 8) as usize, u(o + 16, 8), u(o + 32, 8) as usize);
                    if off + filesz > data.len() { return Err("PT_LOAD beyond end of file".into()); }
                    segs.push((va, off, filesz));
                }
            }
            let etype = Some(u(0x10, 2) as u16);
            return Ok(Image { data, segs, etype });
        }
        match base {
            Some(b) => Ok(Image::raw(data, b)),
            None => Err("raw image needs --base".into()),
        }
    }
    fn off(&self, va: u64) -> Option<usize> {
        self.segs.iter().find(|s| va >= s.0 && va < s.0 + s.2 as u64).map(|s| s.1 + (va - s.0) as usize)
    }
    fn va(&self, off: usize) -> Option<u64> {
        self.segs.iter().find(|s| off >= s.1 && off < s.1 + s.2).map(|s| s.0 + (off - s.1) as u64)
    }
    fn word(&self, off: usize) -> Option<u32> {
        let b = self.data.get(off..off + 4)?;
        Some(u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }
    /// Printable NUL-terminated ASCII string at `va` (min 3 chars), at most `max` chars.
    fn cstr(&self, va: u64, max: usize) -> Option<String> {
        let o = self.off(va)?;
        let mut s = String::new();
        for &b in self.data.get(o..)?.iter().take(max + 1) {
            if b == 0 { return if s.len() >= 3 { Some(s) } else { None }; }
            if !(0x20..0x7f).contains(&b) && b != b'\n' && b != b'\t' { return None; }
            s.push(b as char);
        }
        if s.len() >= 3 { Some(s + "...") } else { None }
    }
}

fn num(s: &str) -> Result<u64, String> {
    let t = s.trim_start_matches("0x").trim_start_matches("0X");
    u64::from_str_radix(t, 16).map_err(|_| format!("{s:?}: not a hex number"))
}

fn range(s: &str) -> Result<(u64, u64), String> {
    let (a, b) = s.split_once(':').ok_or_else(|| format!("{s:?}: expected LO:HI"))?;
    Ok((num(a)?, num(b)?))
}

fn peek(img: &Image, w: u32) -> String {
    match img.cstr(w as u64, 48) {
        Some(s) => format!(" -> \"{s}\""),
        None if img.off(w as u64).is_some() => " -> img".to_string(),
        None => String::new(),
    }
}

fn words(img: &Image, lo: u64, hi: u64, cols: usize) -> Result<Vec<String>, String> {
    if lo >= hi || lo % 4 != 0 { return Err("words: LO < HI and LO word-aligned".into()); }
    let mut out = vec![];
    let mut a = lo;
    while a < hi {
        let mut line = format!("{a:08X}:");
        let mut notes = String::new();
        for c in 0..cols {
            let x = a + 4 * c as u64;
            if x >= hi { break; }
            let w = img.off(x).and_then(|o| img.word(o)).ok_or_else(|| format!("{x:#X}: outside the image"))?;
            line += &format!(" {w:08X}");
            let p = peek(img, w);
            if p.starts_with(" -> \"") { notes += &format!("  [{x:#X}]{p}"); }
        }
        out.push(line + &notes);
        a += 4 * cols as u64;
    }
    Ok(out)
}

fn rows(img: &Image, addr: u64, stride: usize, count: usize) -> Result<Vec<String>, String> {
    if stride == 0 || stride % 4 != 0 { return Err("rows: --stride must be a positive multiple of 4".into()); }
    let mut out = vec![];
    for r in 0..count {
        let base = addr + (r * stride) as u64;
        let mut line = format!("[{r}] {base:08X}:");
        let mut notes = String::new();
        for c in 0..stride / 4 {
            let x = base + 4 * c as u64;
            let w = img.off(x).and_then(|o| img.word(o)).ok_or_else(|| format!("{x:#X}: outside the image"))?;
            line += &format!(" {w:08X}");
            let p = peek(img, w);
            if !p.is_empty() { notes += &format!("  +{:X}{p}", 4 * c); }
        }
        out.push(line + &notes);
    }
    Ok(out)
}

/// Aligned words in `range` (default whole image) whose value satisfies `pred`.
fn scan_words(img: &Image, range: Option<(u64, u64)>, pred: impl Fn(u32) -> bool) -> Vec<(u64, u32)> {
    let mut out = vec![];
    for &(va, off, size) in &img.segs {
        let mut i = 0;
        while i + 4 <= size {
            let a = va + i as u64;
            if range.map_or(true, |(l, h)| a >= l && a < h) {
                if let Some(w) = img.word(off + i) { if pred(w) { out.push((a, w)); } }
            }
            i += 4;
        }
    }
    out
}

fn strings(img: &Image, needle: &str, refs: bool) -> Vec<String> {
    let nb = needle.as_bytes();
    let mut out = vec![];
    let d = &img.data;
    let mut i = 0;
    while i < d.len() {
        if !(0x20..0x7f).contains(&d[i]) { i += 1; continue; }
        let s = i;
        while i < d.len() && ((0x20..0x7f).contains(&d[i]) || d[i] == b'\n' || d[i] == b'\t') { i += 1; }
        if i < d.len() && d[i] == 0 && i - s >= 4 && d[s..i].windows(nb.len()).any(|w| w == nb) {
            if let Some(va) = img.va(s) {
                let mut line = format!("{va:08X}: \"{}\"", String::from_utf8_lossy(&d[s..i]));
                if refs {
                    let hits = scan_words(img, None, |w| w as u64 == va);
                    for (a, _) in hits { line += &format!("\n    ref word at {a:08X}"); }
                }
                out.push(line);
            }
        }
        i += 1;
    }
    out
}

/// Shortest unique window at or after `start_off`, walking forward by `step` bytes (F-187).
/// Returns (offset, window bytes, count == 1 always) or None.
fn unique_window(data: &[u8], start_off: usize, step: usize, max_fwd: usize, minl: usize, maxl: usize)
    -> Option<(usize, Vec<u8>)> {
    let mut fwd = 0;
    while fwd <= max_fwd {
        let o = start_off + fwd;
        if o + maxl > data.len() { return None; }
        let prefix = &data[o..o + minl];
        let cands: Vec<usize> = data.windows(minl).enumerate().filter(|(_, w)| *w == prefix).map(|(i, _)| i).collect();
        for l in minl..=maxl {
            let n = cands.iter().filter(|&&c| c + l <= data.len() && data[c..c + l] == data[o..o + l]).count();
            if n == 1 { return Some((o, data[o..o + l].to_vec())); }
            if n == 0 { break; }
        }
        fwd += step;
    }
    None
}

/// Ghidra address minus ELF VA by the canonical address map (docs/A6700_ADDRESS_MAP.md, F-187):
/// ET_DYN (`appFw.so`, `libObj.so`, other `.so`) is imported at 0x100000, ET_EXEC (`im.elf`, kernel and
/// `av-cam` ELF files) at its linked base. ET_REL (`.ko`) has no VAs: refused. Raw images: no delta.
fn map_delta(etype: Option<u16>) -> Result<u64, String> {
    match etype {
        None | Some(2) => Ok(0),
        Some(3) => Ok(0x10_0000),
        Some(1) => Err("ET_REL (.ko) has no ELF VAs; for a kernel-module symbol use `a6700-ap-tasks --rung R --modules --gate FILE.ko SYMBOL`".into()),
        Some(t) => Err(format!("ELF e_type {t} has no entry in the address map; pass --delta")),
    }
}

fn hex(b: &[u8]) -> String { b.iter().map(|x| format!("{x:02x}")).collect() }

fn run(args: Vec<String>) -> Result<(), String> {
    let cmd = args.first().ok_or("usage: a6700-cpdump words|rows|find|ptrs|strings|sig ... (see the source header)")?.clone();
    let (mut pos, mut file, mut base, mut delta) = (vec![], "cp".to_string(), None, None::<u64>);
    let (mut cols, mut stride, mut count, mut rng) = (4usize, 0usize, 1usize, None);
    let (mut refs, mut name, mut module) = (false, "GATE".to_string(), None::<String>);
    let mut it = args[1..].iter();
    while let Some(a) = it.next() {
        let mut val = |what: &str| it.next().cloned().ok_or(format!("{what} needs a value"));
        match a.as_str() {
            "--file" => file = val("--file")?,
            "--base" => base = Some(num(&val("--base")?)?),
            "--delta" => delta = Some(num(&val("--delta")?)?),
            "--elf-va" => delta = Some(0),
            "--cols" => cols = val("--cols")?.parse().map_err(|_| "--cols: number")?,
            "--stride" => stride = num(&val("--stride")?)? as usize,
            "--count" => count = val("--count")?.parse().map_err(|_| "--count: number")?,
            "--range" => rng = Some(range(&val("--range")?)?),
            "--refs" => refs = true,
            "--name" => name = val("--name")?,
            "--mod" => module = Some(val("--mod")?),
            _ => pos.push(a.clone()),
        }
    }
    let (path, default_base) = if file == "cp" {
        let p = env::var("A6700_CP_IMAGE").map(PathBuf::from).unwrap_or_else(|_| {
            let mut d = env::current_dir().unwrap_or_default();
            loop {
                if d.join("tools/native").is_dir() { break d.join("artifacts/a6700-boot/cp-fw/cpapp-b.bin"); }
                if !d.pop() { break PathBuf::from("artifacts/a6700-boot/cp-fw/cpapp-b.bin"); }
            }
        });
        (p, Some(CP_BASE))
    } else { (PathBuf::from(&file), None) };
    let data = fs::read(&path).map_err(|e| format!("{}: {e}. For cp, set A6700_CP_IMAGE or extract the CP image (docs/A6700_SESSION_SETUP.md section 2.7)", path.display()))?;
    let img = Image::from_file(data, base.or(default_base))?;
    let p = |i: usize| pos.get(i).ok_or(format!("{cmd}: missing argument {}", i + 1)).and_then(|s| num(s));
    match cmd.as_str() {
        "words" => words(&img, p(0)?, p(1)?, cols)?.iter().for_each(|l| println!("{l}")),
        "rows" => rows(&img, p(0)?, stride, count)?.iter().for_each(|l| println!("{l}")),
        "find" => {
            let v = p(0)? as u32;
            for (a, _) in scan_words(&img, rng, |w| w == v) {
                println!("{a:08X}: {v:08X}{}", peek(&img, v));
            }
        }
        "ptrs" => {
            let (lo, hi) = (p(0)?, p(1)?);
            for (a, w) in scan_words(&img, rng, |w| (w as u64) >= lo && (w as u64) < hi) {
                println!("{a:08X}: {w:08X}{}", peek(&img, w));
            }
        }
        "strings" => {
            let n = pos.first().ok_or("strings: missing SUBSTR")?;
            strings(&img, n, refs).iter().for_each(|l| println!("{l}"));
        }
        "sig" => {
            if pos.is_empty() { return Err("sig: missing ADDR".into()); }
            let delta = match delta { Some(d) => d, None => map_delta(img.etype)? };
            for (i, a) in pos.iter().enumerate() {
                let va = num(a)? - delta;
                let off = img.off(va).ok_or(format!("{a}: not inside a loaded segment (after the address map / --delta)"))?;
                match unique_window(&img.data, off, 2, 256, 4, 32) {
                    Some((o, w)) => {
                        let sva = img.va(o).unwrap_or(0);
                        let m = module.as_ref().map(|m| format!(" mod={m}")).unwrap_or_default();
                        println!("{name}{} rel 0x{sva:X} {}{m}   # {} bytes, unique, +0x{:X} after entry",
                            if pos.len() > 1 { format!("_{i}") } else { String::new() }, hex(&w), w.len(), sva - va);
                    }
                    None => println!("# {a}: no unique 4..32 byte window within 256 bytes after the entry"),
                }
            }
        }
        _ => return Err(format!("unknown subcommand {cmd:?}")),
    }
    Ok(())
}

fn main() {
    if let Err(e) = run(env::args().skip(1).collect()) {
        eprintln!("a6700-cpdump: {e}");
        exit(2);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn img() -> Image {
        let mut d = vec![0u8; 0x40];
        d[0x20..0x26].copy_from_slice(b"hello\0");
        d[0x00..0x04].copy_from_slice(&0x1020u32.to_le_bytes()); // points at "hello" (base 0x1000)
        d[0x08..0x0c].copy_from_slice(&0x1020u32.to_le_bytes());
        Image::raw(d, 0x1000)
    }

    #[test]
    fn words_peek_strings() {
        let l = words(&img(), 0x1000, 0x1010, 4).unwrap();
        assert!(l[0].starts_with("00001000: 00001020"));
        assert!(l[0].contains("\"hello\""));
    }

    #[test]
    fn rows_stride() {
        let r = rows(&img(), 0x1000, 8, 2).unwrap();
        assert_eq!(r.len(), 2);
        assert!(r[0].contains("+0 -> \"hello\""));
    }

    #[test]
    fn find_and_strings_refs() {
        let i = img();
        assert_eq!(scan_words(&i, None, |w| w == 0x1020).len(), 2);
        let s = strings(&i, "ell", true);
        assert_eq!(s.len(), 1);
        assert_eq!(s[0].matches("ref word").count(), 2);
        assert!(strings(&i, "zzz", false).is_empty());
    }

    #[test]
    fn unique_window_walks_forward() {
        // the first 8 bytes repeat at 0x10; the window grows then moves forward until unique
        let mut d: Vec<u8> = (0..64u8).map(|x| x.wrapping_mul(7).wrapping_add(3)).collect();
        let head: Vec<u8> = d[0..8].to_vec();
        d[0x20..0x28].copy_from_slice(&head);
        let (o, w) = unique_window(&d, 0, 2, 64, 4, 16).unwrap();
        assert_eq!(d.windows(w.len()).filter(|x| **x == w[..]).count(), 1);
        assert!(o <= 8 || w.len() > 8);
    }

    #[test]
    fn address_map_by_elf_type() {
        assert_eq!(map_delta(Some(3)).unwrap(), 0x100000);
        assert_eq!(map_delta(Some(2)).unwrap(), 0);
        assert_eq!(map_delta(None).unwrap(), 0);
        assert!(map_delta(Some(1)).unwrap_err().contains("--gate"));
    }

    #[test]
    fn elf_segments_map_va() {
        let i = Image { data: vec![0; 0x100], segs: vec![(0x400000, 0x10, 0x80)], etype: Some(2) };
        assert_eq!(i.off(0x400004), Some(0x14));
        assert_eq!(i.va(0x14), Some(0x400004));
        assert_eq!(i.off(0x500000), None);
    }
}
