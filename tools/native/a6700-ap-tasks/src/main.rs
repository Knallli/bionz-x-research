//! Offline AP (Linux 4.9, arm64, 39-bit VA) process, thread and VMA walker (F-171).
//!
//! Memory comes from a `PhysMem` source: the `a6700_ram --serve` helper (a pair rung's AP RAM,
//! physical reads only) or a flat RAM image (`--raw`). Nothing is written, no machine runs.
//! Offsets: see README.md ("How each offset was derived"). Every check that fails stops the tool
//! with `a6700-ap-tasks: <check>` and exit code 2; there is no partial listing and no guess.
mod kmem;
mod mem;
mod ko;
mod modules;
mod walk;

use std::path::PathBuf;
use std::process::ExitCode;

const USAGE: &str = "usage: a6700-ap-tasks (--rung NAME [--store DIR] [--python CMD] | --raw FILE [--raw-base PA])\n\
  [--kallsyms FILE] [--text-pa PA] [--thread-size N] [--pid N] [--threads] [--show-offsets] [--json]\n\
  [--modules [--write-maps FILE] [--avcam FILE] [--gate FILE.ko SYMBOL[+OFF]]...]   (kernel module list, F-203)\n\
  [--offsets FILE]   (JSON-free override file: lines `name = number`, used when a check fails)";

fn num(s: &str) -> Result<u64, String> {
    let r = if let Some(h) = s.strip_prefix("0x") { u64::from_str_radix(h, 16) } else { s.parse() };
    r.map_err(|_| format!("bad number {s}"))
}

fn run() -> Result<(), String> {
    let mut a = std::env::args().skip(1);
    let (mut rung, mut store, mut python) = (None, None, if cfg!(windows) { "python" } else { "python3" }.to_string());
    let (mut raw, mut raw_base) = (None::<PathBuf>, 0x4_0000_0000u64);
    let mut kall = PathBuf::from("artifacts/a6700-boot/analysis/vmlinux-kallsyms.txt");
    let (mut text_pa, mut thread_size) = (kmem::DEFAULT_TEXT_PA, 0x4000u64);
    let (mut pid, mut threads, mut show, mut json) = (None, false, false, false);
    let (mut want_modules, mut maps_out, mut avcam) = (false, None::<PathBuf>, None::<PathBuf>);
    let mut gates: Vec<(PathBuf, String)> = vec![];
    let mut ovr = None::<PathBuf>;
    while let Some(k) = a.next() {
        let mut val = || a.next().ok_or(format!("{k} needs a value\n{USAGE}"));
        match k.as_str() {
            "--rung" => rung = Some(val()?),
            "--store" => store = Some(val()?),
            "--python" => python = val()?,
            "--raw" => raw = Some(PathBuf::from(val()?)),
            "--raw-base" => raw_base = num(&val()?)?,
            "--kallsyms" => kall = PathBuf::from(val()?),
            "--text-pa" => text_pa = num(&val()?)?,
            "--thread-size" => thread_size = num(&val()?)?,
            "--pid" => pid = Some(num(&val()?)? as u32),
            "--offsets" => ovr = Some(PathBuf::from(val()?)),
            "--modules" => want_modules = true,
            "--write-maps" => maps_out = Some(PathBuf::from(val()?)),
            "--gate" => { let f = PathBuf::from(val()?); gates.push((f, val()?)); }
            "--avcam" => avcam = Some(PathBuf::from(val()?)),
            "--threads" => threads = true,
            "--show-offsets" => show = true,
            "--json" => json = true,
            "-h" | "--help" => { println!("{USAGE}"); return Ok(()); }
            _ => return Err(format!("unknown argument {k}\n{USAGE}")),
        }
    }
    let src: Box<dyn mem::PhysMem> = match (rung, raw) {
        (Some(r), None) => Box::new(mem::Helper::spawn(&python, &r, store.as_deref())?),
        (None, Some(f)) => Box::new(mem::RawFile::open(&f, raw_base)?),
        _ => return Err(format!("give exactly one of --rung and --raw\n{USAGE}")),
    };
    let text = std::fs::read_to_string(&kall).map_err(|e| format!(
        "kernel symbol list {} is unreadable ({e}); create it from vmlinux-kallsyms.elf \
         (docs/A6700_SESSION_SETUP.md section 2.6) or pass --kallsyms FILE", kall.display()))?;
    let syms = kmem::Symbols::parse(&text);
    let overrides = match ovr { Some(p) => walk::parse_overrides(&std::fs::read_to_string(&p).map_err(|e| e.to_string())?)?, None => vec![] };
    let mut km = kmem::KMem::new(src, text_pa);
    if want_modules {
        modules::prepare(&mut km, &syms)?;
        let (mods, off) = modules::list(&mut km, &syms)?;
        println!("{}", modules::to_text(&mods, off));
        for (f, spec) in &gates {
            let (sym, plus) = match spec.split_once('+') { Some((a, b)) => (a, num(b)?), None => (spec.as_str(), 0) };
            let stem = f.file_stem().map(|s| s.to_string_lossy().replace('-', "_")).unwrap_or_default();
            let m = mods.iter().find(|m| m.name.replace('-', "_") == stem)
                .ok_or(format!("module {stem} is not loaded on this rung (see the list above)"))?;
            let data = std::fs::read(f).map_err(|e| format!("{}: {e}", f.display()))?;
            let off = ko::core_offset(&data, sym, plus, m.size)?;
            println!("K_{}_{} abs 0x{:x}   # [I] {}+0x{off:X}, layout recomputed and size-checked", stem.to_uppercase(), sym.to_uppercase(), m.base + off, m.name);
        }
        if let Some(p) = maps_out {
            let mut extra = vec![];
            if let Some(f) = avcam {
                let n = std::fs::metadata(&f).map_err(|e| format!("{}: {e}", f.display()))?.len();
                extra.push(("av-cam.bin".to_string(), modules::AVCAM_BASE, modules::AVCAM_BASE + n));
            }
            std::fs::write(&p, modules::to_maps(&mods, &extra)).map_err(|e| format!("{}: {e}", p.display()))?;
            eprintln!("wrote {}", p.display());
        }
        return Ok(());
    }
    let (of, init) = walk::derive_offsets(&mut km, &syms, &overrides)?;
    let w = walk::Walker { init, of, thread_size };
    let res = walk::listing(&mut km, &syms, &w, pid, threads || pid.is_some())?;
    println!("{}", if json { walk::to_json(&res, &w.of) } else { walk::to_text(&res, &w.of, show) });
    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => { eprintln!("a6700-ap-tasks: {e}"); ExitCode::from(2) }
    }
}
