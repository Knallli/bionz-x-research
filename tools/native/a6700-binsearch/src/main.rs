//! a6700-binsearch: whole-tree ELF searches and the cached rootfs code index.
//!
//! Usage (JSON on stdout; the Python CLIs format it):
//!   a6700-binsearch importers SYMBOL ROOT
//!   a6700-binsearch qid QID ROOT WINDOW
//!   a6700-binsearch consts VALUE WINDOW (--root ROOT [--jobs N] [--progress] [--stats FILE] | --file PATH [--base B --arch a64|thumb|arm])
//!   a6700-binsearch ptr FILE VALUE... [--base B] [--json]          (Rust only, F-205; text by default)
//!   a6700-binsearch table FILE --off O --size S --count N [--base B] [--json]
//!   a6700-binsearch rootfs-index ROOT OUTDIR
//!   a6700-binsearch rootfs-modules INDEXDIR BLOCKS
//!
//! The pure-Python fallbacks (tools/research/a6700_binsearch.py, a6700_rootfs_index.py) must give the
//! same JSON on the same input.

mod elf;
mod json;
mod rawimg;
mod rootidx;
mod scan;

use std::env;
use std::fs;
use std::io::Write;
use std::path::Path;
use std::process::ExitCode;

fn int(s: &str) -> Result<u64, String> {
    let t = s.trim();
    let r = if let Some(h) = t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) {
        u64::from_str_radix(h, 16)
    } else {
        t.parse()
    };
    r.map_err(|_| format!("not an integer: {s:?}"))
}

fn run(a: &[String]) -> Result<String, String> {
    let need = |n: usize| if a.len() < n { Err("missing arguments (see the crate docs)".to_string()) } else { Ok(()) };
    need(1)?;
    match a[0].as_str() {
        "importers" => { need(3)?; scan::importers(&a[1], Path::new(&a[2])) }
        "qid" => {
            need(4)?;
            let q = int(&a[1])?;
            if q > u32::MAX as u64 { return Err("qid is a 32-bit value".into()); }
            scan::qid_search(q as u32, Path::new(&a[2]), int(&a[3])? as usize)
        }
        "consts" => {
            need(4)?;
            let value = int(&a[1])?;
            let window = int(&a[2])? as usize;
            let (mut root, mut file, mut base, mut arch) = (None, None, 0u64, None);
            let (mut jobs, mut progress, mut stats) = (0usize, false, None::<String>);
            let mut i = 3;
            while i < a.len() {
                if a[i] == "--progress" {
                    progress = true;
                    i += 1;
                    continue;
                }
                let v = a.get(i + 1).ok_or("option without a value")?;
                match a[i].as_str() {
                    "--jobs" => jobs = int(v)? as usize,
                    "--stats" => stats = Some(v.clone()),
                    "--root" => root = Some(v.clone()),
                    "--file" => file = Some(v.clone()),
                    "--base" => base = int(v)?,
                    "--arch" => arch = Some(v.clone()),
                    o => return Err(format!("unknown option {o}")),
                }
                i += 2;
            }
            if value == 0 { return Err("value 0 is not searchable".into()); }
            let mut rows = Vec::new();
            if let Some(f) = file {
                let data = fs::read(&f).map_err(|e| format!("{f}: {e}"))?;
                let ranges = if data.starts_with(b"\x7fELF") {
                    scan::exec_ranges(&data, false)
                } else {
                    let arches: &[&'static str] = match arch.as_deref() {
                        Some("a64") => &["a64"], Some("thumb") => &["thumb"], Some("arm") => &["arm"],
                        Some("arm+thumb") => &["thumb", "arm"],
                        _ => return Err("a raw image needs --arch a64|thumb|arm|arm+thumb: consts VALUE --file PATH --arch ARCH [--base ADDR]".into()),
                    };
                    arches.iter().map(|&arch| scan::Range { off: 0, size: data.len(), addr: base, arch,
                                                            section: String::new() }).collect()
                };
                if value >> 32 != 0 && ranges.iter().any(|r| r.arch != "a64") {
                    return Err("movw/movt build 32-bit values only".into());
                }
                let name = Path::new(&f).file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or(f.clone());
                rows.extend(scan::consts_row(&name, &data, value, window, &ranges));
            } else {
                let root = Path::new(root.as_deref().ok_or("consts needs --root or --file")?).to_path_buf();
                let files = scan::tree_files(&root)?;
                let jobs = if jobs == 0 {
                    std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4)
                } else { jobs };
                let (mut found, n_elf, n_other) = scan::par_elf(&files, jobs, progress, |p, data| {
                    let ranges: Vec<_> = scan::exec_ranges(data, false).into_iter()
                        .filter(|r| value >> 32 == 0 || r.arch == "a64").collect();
                    let name = scan::rel(&root, p);
                    scan::consts_row(&name, data, value, window, &ranges).map(|row| (name, row))
                });
                found.sort();
                rows.extend(found.into_iter().map(|r| r.1));
                if let Some(sp) = stats {
                    fs::write(&sp, format!("{n_elf} {n_other}")).map_err(|e| format!("{sp}: {e}"))?;
                }
            }
            Ok(json::arr(&rows))
        }
        "ptr" => {
            need(3)?;
            let data = fs::read(&a[1]).map_err(|e| format!("{}: {e}", a[1]))?;
            let (mut base, mut json, mut vals) = (0u64, false, Vec::new());
            let mut i = 2;
            while i < a.len() {
                match a[i].as_str() {
                    "--json" => json = true,
                    "--base" => { i += 1; base = int(a.get(i).ok_or("--base needs a value")?)?; }
                    v => vals.push(int(v)?),
                }
                i += 1;
            }
            if vals.is_empty() { return Err("ptr needs at least one VALUE".into()); }
            Ok(if json { rawimg::ptr(&data, base, &vals) } else { rawimg::ptr_text(&data, base, &vals) })
        }
        "table" => {
            need(2)?;
            let data = fs::read(&a[1]).map_err(|e| format!("{}: {e}", a[1]))?;
            let (mut base, mut json) = (0u64, false);
            let (mut off, mut size, mut count) = (None, None, None);
            let mut i = 2;
            while i < a.len() {
                let key = a[i].as_str();
                if key == "--json" {
                    json = true;
                    i += 1;
                    continue;
                }
                let v = int(a.get(i + 1).ok_or_else(|| format!("{key} needs a value"))?)?;
                match key {
                    "--base" => base = v,
                    "--off" => off = Some(v as usize),
                    "--size" => size = Some(v as usize),
                    "--count" => count = Some(v as usize),
                    o => return Err(format!("unknown option {o}")),
                }
                i += 2;
            }
            let (off, size, count) = (off.ok_or("table needs --off")?, size.ok_or("table needs --size")?, count.ok_or("table needs --count")?);
            if json { rawimg::table(&data, base, off, size, count) } else { rawimg::table_text(&data, off, size, count) }
        }
        "rootfs-index" => { need(3)?; rootidx::build(Path::new(&a[1]), Path::new(&a[2])) }
        "rootfs-modules" => {
            need(3)?;
            let ix = rootidx::load(Path::new(&a[1]))?;
            let blocks = rootidx::read_blocks(Path::new(&a[2]))?;
            Ok(rootidx::resolve(&ix, &blocks))
        }
        c => Err(format!("unknown command {c}")),
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().skip(1).collect();
    match run(&args) {
        Ok(out) => {
            let mut so = std::io::stdout().lock();
            let _ = so.write_all(out.as_bytes());
            let _ = so.write_all(b"\n");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("a6700-binsearch: {e}");
            ExitCode::from(2)
        }
    }
}
