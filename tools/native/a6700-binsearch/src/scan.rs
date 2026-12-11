//! `importers`, `qid` and `consts`: the searches of tools/research/a6700_binsearch.py.
//! The pure-Python functions there are the reference; both must give the same JSON.

use crate::elf::{self, Elf};
use crate::json;
use std::fs;
use std::path::{Path, PathBuf};

pub fn elf_files(root: &Path) -> Result<Vec<PathBuf>, String> {
    if !root.is_dir() {
        return Err(format!("module tree {} missing: extract the ILCE-6700 rootfs into it \
                            (docs/A6700_SESSION_SETUP.md) or pass --root", root.display()));
    }
    let mut out = Vec::new();
    let mut stack = vec![root.to_path_buf()];
    while let Some(dir) = stack.pop() {
        let Ok(rd) = fs::read_dir(&dir) else { continue };
        for e in rd.flatten() {
            let Ok(ft) = e.file_type() else { continue };
            if ft.is_symlink() {
                continue;
            }
            if ft.is_dir() {
                stack.push(e.path());
            } else if ft.is_file() {
                let p = e.path();
                let mut magic = [0u8; 4];
                if let Ok(mut f) = fs::File::open(&p) {
                    use std::io::Read;
                    if f.read_exact(&mut magic).is_ok() && &magic == b"\x7fELF" {
                        out.push(p);
                    }
                }
            }
        }
    }
    out.sort();
    Ok(out)
}

/// Every regular file under `root` (symlinks skipped), found from the directory listing alone: no file is opened.
pub fn tree_files(root: &Path) -> Result<Vec<PathBuf>, String> {
    if !root.is_dir() {
        return Err(format!("module tree {} missing: extract the ILCE-6700 rootfs into it \
                            (docs/A6700_SESSION_SETUP.md) or pass --root", root.display()));
    }
    let mut out = Vec::new();
    let mut stack = vec![root.to_path_buf()];
    while let Some(dir) = stack.pop() {
        let Ok(rd) = fs::read_dir(&dir) else { continue };
        for e in rd.flatten() {
            let Ok(ft) = e.file_type() else { continue };
            if ft.is_dir() {
                stack.push(e.path());
            } else if ft.is_file() {
                out.push(e.path());
            }
        }
    }
    out.sort();
    Ok(out)
}

/// Read each file of `files` once (one open: the 4-byte magic, then the rest for an ELF) on `jobs` threads and
/// collect `f(path, data)` for the ELF ones. Returns (rows in path order, ELF count, non-ELF count).
/// With `progress`, a line goes to stderr about every 5 s (F-212).
pub fn par_elf<T: Send, F>(files: &[PathBuf], jobs: usize, progress: bool, f: F) -> (Vec<T>, usize, usize)
where
    F: Fn(&Path, &[u8]) -> Option<T> + Sync,
{
    use std::io::Read;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::Mutex;
    use std::time::{Duration, Instant};
    let next = AtomicUsize::new(0);
    let (n_elf, n_other, done) = (AtomicUsize::new(0), AtomicUsize::new(0), AtomicUsize::new(0));
    let rows: Mutex<Vec<(usize, T)>> = Mutex::new(Vec::new());
    let start = Instant::now();
    std::thread::scope(|sc| {
        for _ in 0..jobs.max(1) {
            sc.spawn(|| {
                let mut buf = Vec::new();
                loop {
                    let i = next.fetch_add(1, Ordering::Relaxed);
                    let Some(p) = files.get(i) else { break };
                    buf.clear();
                    let ok = fs::File::open(p).ok().and_then(|mut fh| {
                        let mut magic = [0u8; 4];
                        fh.read_exact(&mut magic).ok()?;
                        if &magic != b"\x7fELF" {
                            return Some(false);
                        }
                        buf.extend_from_slice(&magic);
                        fh.read_to_end(&mut buf).ok()?;
                        Some(true)
                    });
                    match ok {
                        Some(true) => {
                            n_elf.fetch_add(1, Ordering::Relaxed);
                            if let Some(r) = f(p, &buf) {
                                rows.lock().unwrap().push((i, r));
                            }
                        }
                        Some(false) => { n_other.fetch_add(1, Ordering::Relaxed); }
                        None => {}
                    }
                    done.fetch_add(1, Ordering::Relaxed);
                }
            });
        }
        if progress {
            sc.spawn(|| {
                let mut last = Instant::now();
                while done.load(Ordering::Relaxed) < files.len() {
                    std::thread::sleep(Duration::from_millis(100));
                    if last.elapsed() >= Duration::from_secs(5) {
                        last = Instant::now();
                        eprintln!("a6700-binsearch: {}/{} files, {} s", done.load(Ordering::Relaxed), files.len(),
                                  start.elapsed().as_secs());
                    }
                }
            });
        }
    });
    let mut v = rows.into_inner().unwrap();
    v.sort_by_key(|r| r.0);
    (v.into_iter().map(|r| r.1).collect(), n_elf.into_inner(), n_other.into_inner())
}

pub fn rel(root: &Path, p: &Path) -> String {
    p.strip_prefix(root).unwrap_or(p).components()
        .map(|c| c.as_os_str().to_string_lossy().into_owned()).collect::<Vec<_>>().join("/")
}

fn find_all(hay: &[u8], needle: &[u8]) -> Vec<usize> {
    let mut out = Vec::new();
    if needle.is_empty() || hay.len() < needle.len() {
        return out;
    }
    let first = needle[0];
    let last = hay.len() - needle.len();
    let mut i = 0;
    while i <= last {
        match hay[i..=last].iter().position(|&b| b == first) {
            None => break,
            Some(k) => {
                i += k;
                if &hay[i..i + needle.len()] == needle {
                    out.push(i);
                }
                i += 1;
            }
        }
    }
    out
}

fn contains(hay: &[u8], needle: &[u8]) -> bool {
    !needle.is_empty() && hay.windows(needle.len()).any(|w| w == needle)
}

pub fn importers(symbol: &str, root: &Path) -> Result<String, String> {
    let needle = symbol.as_bytes();
    let mut rows: Vec<(bool, String, &str)> = Vec::new();
    for p in elf_files(root)? {
        let Ok(data) = fs::read(&p) else { continue };
        if !contains(&data, needle) {
            continue;
        }
        let role = Elf::parse(&data).and_then(|e| e.find_symbol(needle))
            .map(|def| if def { "export" } else { "import" }).unwrap_or("string only");
        rows.push((role != "import", rel(root, &p), role));
    }
    rows.sort();
    Ok(json::arr(&rows.iter().map(|(_, f, r)| json::obj(&[("file", json::s(f)), ("role", json::s(r))]))
        .collect::<Vec<_>>()))
}

/// (kind is movz, hw, imm16, rd) of an AArch64 MOVZ/MOVK, 32- or 64-bit.
fn movw(w: u32) -> Option<(bool, u32, u32, u32)> {
    let op = w & 0x7F80_0000;
    let movz = match op {
        0x5280_0000 => true,
        0x7280_0000 => false,
        _ => return None,
    };
    Some((movz, (w >> 21) & 3, (w >> 5) & 0xFFFF, w & 31))
}

#[derive(Clone)]
pub struct Range {
    pub off: usize,
    pub size: usize,
    pub addr: u64,
    pub arch: &'static str,
    pub section: String,
}

/// Executable PROGBITS sections; `a64_only` keeps the qid rule (AArch64 ELF only).
pub fn exec_ranges(data: &[u8], a64_only: bool) -> Vec<Range> {
    let Some(e) = Elf::parse(data) else { return Vec::new() };
    let arches: &[&'static str] = match e.machine {
        elf::EM_AARCH64 => &["a64"],
        elf::EM_ARM if !a64_only => &["thumb", "arm"],
        _ => return Vec::new(),
    };
    let Some(secs) = e.sections() else { return Vec::new() };
    let mut out = Vec::new();
    for s in secs.iter().filter(|s| s.flags & elf::SHF_EXECINSTR != 0 && s.typ == elf::SHT_PROGBITS) {
        for a in arches {
            out.push(Range { off: s.offset as usize, size: s.size as usize, addr: s.addr, arch: a,
                             section: String::from_utf8_lossy(&s.name).into_owned() });
        }
    }
    out
}

fn words(data: &[u8], r: &Range) -> Vec<u32> {
    let end = r.off.saturating_add(r.size).min(data.len());
    let start = r.off.min(end);
    data[start..end].chunks_exact(4).map(|c| u32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect()
}

pub fn scan_qid(data: &[u8], qid: u32, window: usize) -> (Vec<usize>, Vec<String>, Vec<String>) {
    let (lo, hi) = (qid & 0xFFFF, qid >> 16);
    let literals = find_all(data, &qid.to_le_bytes());
    let (mut pairs, mut lone) = (Vec::new(), Vec::new());
    for r in exec_ranges(data, true) {
        let dec: Vec<_> = words(data, &r).into_iter().map(movw).collect();
        for (i, d) in dec.iter().enumerate() {
            let Some((_, hw, imm, rd)) = *d else { continue };
            if hw != 0 || imm != lo {
                continue;
            }
            let hit = (i.saturating_sub(window)..(i + window + 1).min(dec.len())).find(|&j| {
                j != i && matches!(dec[j], Some((false, 1, im, r2)) if im == hi && r2 == rd)
            });
            let site = r.addr + 4 * i as u64;
            if let Some(j) = hit {
                pairs.push(json::obj(&[("va", json::hex(site)), ("high_va", json::hex(r.addr + 4 * j as u64)),
                                       ("reg", rd.to_string())]));
            } else if lo != 0 {
                lone.push(json::obj(&[("va", json::hex(site)), ("reg", rd.to_string())]));
            }
        }
    }
    (literals, pairs, lone)
}

fn low_half_hit(data: &[u8], lo: u32) -> bool {
    data.len() >= 4 && data.windows(4).any(|w| {
        let v = u32::from_le_bytes([w[0], w[1], w[2], w[3]]);
        matches!(movw(v), Some((_, 0, imm, _)) if imm == lo)
    })
}

pub fn qid_search(qid: u32, root: &Path, window: usize) -> Result<String, String> {
    let lit = qid.to_le_bytes();
    let mut rows = Vec::new();
    for p in elf_files(root)? {
        let Ok(data) = fs::read(&p) else { continue };
        if !contains(&data, &lit) && !low_half_hit(&data, qid & 0xFFFF) {
            continue;
        }
        let (l, pairs, lone) = scan_qid(&data, qid, window);
        if l.is_empty() && pairs.is_empty() && lone.is_empty() {
            continue;
        }
        rows.push(json::obj(&[
            ("file", json::s(&rel(root, &p))),
            ("literal_offsets", json::arr(&l.iter().map(|&o| json::hex(o as u64)).collect::<Vec<_>>())),
            ("movz_movk_pairs", json::arr(&pairs)),
            ("low_half_only", json::arr(&lone)),
        ]));
    }
    Ok(json::arr(&rows))
}

// ---- consts: movz/movk (AArch64) and movw/movt (Thumb-2, A32) ----------------------------------

/// ThumbExpandImm of a 12-bit modified immediate (i:imm3:imm8).
fn thumb_expand(imm12: u32) -> u32 {
    let imm8 = imm12 & 0xFF;
    if imm12 >> 10 == 0 {
        return match (imm12 >> 8) & 3 {
            0 => imm8,
            1 => (imm8 << 16) | imm8,
            2 => (imm8 << 24) | (imm8 << 8),
            _ => imm8 * 0x0101_0101,
        };
    }
    (0x80 | (imm8 & 0x7F)).rotate_right((imm12 >> 7) & 0x1F)
}

/// What a Thumb halfword at an aligned offset can start, as (is_movt, value, rd): a MOVT (value is its
/// imm16), or a low-half builder (value is the whole register it sets): MOVW T3, `movs rd,#imm8` T1 and
/// `mov.w rd,#modified-immediate` T2 (F-163). `h2` is the next halfword when there is one.
fn thumb_dec(h1: u16, h2: Option<u16>) -> Option<(bool, u32, u32)> {
    if h1 & 0xF800 == 0x2000 {
        return Some((false, (h1 & 0xFF) as u32, ((h1 >> 8) & 7) as u32));
    }
    let h2 = h2?;
    if h2 & 0x8000 != 0 {
        return None;
    }
    let (a, b) = (h1 as u32, h2 as u32);
    let rd = (b >> 8) & 0xF;
    if h1 & 0xFBEF == 0xF04F {
        return Some((false, thumb_expand((((a >> 10) & 1) << 11) | (((b >> 12) & 7) << 8) | (b & 0xFF)), rd));
    }
    let movt = match h1 & 0xFBF0 {
        0xF240 => false,
        0xF2C0 => true,
        _ => return None,
    };
    let imm = ((a & 0xF) << 12) | (((a >> 10) & 1) << 11) | (((b >> 12) & 7) << 8) | (b & 0xFF);
    Some((movt, imm, rd))
}

/// A32 MOVT, MOVW and `mov rd,#rotated-imm8` (F-163): (is_movt, value, rd).
fn arm_dec(w: u32) -> Option<(bool, u32, u32)> {
    if w >> 28 == 0xF {
        return None;
    }
    let rd = (w >> 12) & 0xF;
    if w & 0x0FEF_0000 == 0x03A0_0000 {
        return Some((false, (w & 0xFF).rotate_right(2 * ((w >> 8) & 0xF)), rd));
    }
    let movt = match w & 0x0FF0_0000 {
        0x0300_0000 => false,
        0x0340_0000 => true,
        _ => return None,
    };
    Some((movt, (((w >> 16) & 0xF) << 12) | (w & 0xFFF), rd))
}

/// One construction site: (va, [other part vas], reg) or a partial (va, reg).
pub struct ConstHits {
    pub full: Vec<String>,
    pub partial: Vec<String>,
}

fn site(va: u64, parts: &[u64], rd: u32, r: &Range) -> String {
    json::obj(&[("va", json::hex(va)), ("parts", json::arr(&parts.iter().map(|&p| json::hex(p)).collect::<Vec<_>>())),
                ("reg", rd.to_string()), ("arch", json::s(r.arch)), ("section", json::s(&r.section))])
}

fn short(va: u64, rd: u32, r: &Range) -> String {
    json::obj(&[("va", json::hex(va)), ("reg", rd.to_string()), ("arch", json::s(r.arch)), ("section", json::s(&r.section))])
}

/// A partial with the companion half (va, full constant it implies) when one is in the window.
fn partial_site(va: u64, rd: u32, r: &Range, companion: Option<(u64, u32)>) -> String {
    let (cva, implied) = match companion {
        Some((c, v)) => (json::hex(c), json::hex(v as u64)),
        None => ("null".to_string(), "null".to_string()),
    };
    json::obj(&[("va", json::hex(va)), ("reg", rd.to_string()), ("arch", json::s(r.arch)),
                ("section", json::s(&r.section)), ("companion", cva), ("implied", implied)])
}

/// A partial anchored on a MOVT of the high half whose low half is not built in the window (F-163).
fn partial_high(va: u64, rd: u32, r: &Range, companion: Option<(u64, u32)>) -> String {
    let (cva, implied) = match companion {
        Some((c, v)) => (json::hex(c), json::hex(v as u64)),
        None => ("null".to_string(), "null".to_string()),
    };
    json::obj(&[("va", json::hex(va)), ("reg", rd.to_string()), ("arch", json::s(r.arch)),
                ("section", json::s(&r.section)), ("companion", cva), ("implied", implied),
                ("anchor", json::s("high"))])
}

pub fn scan_consts(data: &[u8], value: u64, window: usize, ranges: &[Range], out: &mut ConstHits) {
    for r in ranges {
        let end = r.off.saturating_add(r.size).min(data.len());
        let start = r.off.min(end);
        let code = &data[start..end];
        match r.arch {
            "a64" => {
                let need: Vec<u32> = (0..4).filter(|k| (value >> (16 * k)) & 0xFFFF != 0).collect();
                let half = |k: u32| ((value >> (16 * k)) & 0xFFFF) as u32;
                let dec: Vec<_> = words(data, r).into_iter().map(movw).collect();
                for (i, d) in dec.iter().enumerate() {
                    let Some((z, hw, imm, rd)) = *d else { continue };
                    if hw != need[0] || imm != half(hw) {
                        continue;
                    }
                    let mut parts = Vec::new();
                    for &k in &need[1..] {
                        if let Some(j) = (i.saturating_sub(window)..(i + window + 1).min(dec.len())).find(|&j| {
                            j != i && matches!(dec[j], Some((_, h, im, r2)) if h == k && im == half(k) && r2 == rd)
                        }) {
                            parts.push(r.addr + 4 * j as u64);
                        }
                    }
                    let va = r.addr + 4 * i as u64;
                    if parts.len() == need.len() - 1 && (need.len() > 1 || z) {
                        out.full.push(site(va, &parts, rd, r));
                    } else {
                        out.partial.push(short(va, rd, r));
                    }
                }
            }
            "thumb" | "arm" => {
                let (lo, hi) = ((value & 0xFFFF) as u32, ((value >> 16) & 0xFFFF) as u32);
                let (step, n) = if r.arch == "thumb" { (2usize, code.len() / 2) } else { (4usize, code.len() / 4) };
                let dec = |k: usize| -> Option<(bool, u32, u32)> {
                    if r.arch == "thumb" {
                        let o = k * 2;
                        let h1 = elf::u16_at(code, o)?;
                        thumb_dec(h1, elf::u16_at(code, o + 2))
                    } else {
                        arm_dec(elf::u32_at(code, k * 4)?)
                    }
                };
                // a 4-byte instruction is `per` slots wide; the window counts instructions
                let per = 4 / step;
                let span = window * per;
                let near = |i: usize| i.saturating_sub(span)..(i + span + 1).min(n);
                // a low-half builder: its low 16 bits are `lo`; with no high half it must be the whole value
                let low_ok = |v: u32| v & 0xFFFF == lo && (hi != 0 || v == lo);
                for i in 0..n {
                    match dec(i) {
                        Some((false, v, rd)) if low_ok(v) => {
                            let va = r.addr + (i * step) as u64;
                            if hi == 0 {
                                out.full.push(site(va, &[], rd, r));
                                continue;
                            }
                            let hit = near(i)
                                .find(|&j| j != i && matches!(dec(j), Some((true, im, r2)) if im == hi && r2 == rd));
                            match hit {
                                Some(j) => out.full.push(site(va, &[r.addr + (j * step) as u64], rd, r)),
                                None => {
                                    // F-159: the nearest MOVT on the same register names the address this
                                    // half really builds; absent means no companion in the window.
                                    let other = near(i).filter(|&j| j != i).find_map(|j| {
                                        match dec(j) { Some((true, im, r2)) if r2 == rd => Some((j, im)), _ => None }
                                    });
                                    out.partial.push(match other {
                                        Some((j, im)) => partial_site(va, rd, r, Some((r.addr + (j * step) as u64, (im << 16) | lo))),
                                        None => partial_site(va, rd, r, None),
                                    });
                                }
                            }
                        }
                        Some((true, v, rd)) if hi != 0 && v == hi => {
                            // F-163: a MOVT of the high half whose low half is not built by a
                            // movw/movs/mov in the window (loaded, computed or a different constant).
                            let paired = near(i).any(|j| j != i
                                && matches!(dec(j), Some((false, v2, r2)) if r2 == rd && v2 & 0xFFFF == lo));
                            if paired {
                                continue;
                            }
                            let other = near(i).filter(|&j| j != i).find_map(|j| {
                                match dec(j) { Some((false, v2, r2)) if r2 == rd => Some((j, v2 & 0xFFFF)), _ => None }
                            });
                            let va = r.addr + (i * step) as u64;
                            out.partial.push(match other {
                                Some((j, l2)) => partial_high(va, rd, r, Some((r.addr + (j * step) as u64, (hi << 16) | l2))),
                                None => partial_high(va, rd, r, None),
                            });
                        }
                        _ => {}
                    }
                }
            }
            _ => {}
        }
    }
}

pub fn consts_row(name: &str, data: &[u8], value: u64, window: usize, ranges: &[Range]) -> Option<String> {
    let lit: Vec<u8> = if value >> 32 == 0 { (value as u32).to_le_bytes().to_vec() } else { value.to_le_bytes().to_vec() };
    let literals = find_all(data, &lit);
    let mut hits = ConstHits { full: Vec::new(), partial: Vec::new() };
    scan_consts(data, value, window, ranges, &mut hits);
    if literals.is_empty() && hits.full.is_empty() && hits.partial.is_empty() {
        return None;
    }
    Some(json::obj(&[
        ("file", json::s(name)),
        ("literal_offsets", json::arr(&literals.iter().map(|&o| json::hex(o as u64)).collect::<Vec<_>>())),
        ("matches", json::arr(&hits.full)),
        ("partial", json::arr(&hits.partial)),
    ]))
}
