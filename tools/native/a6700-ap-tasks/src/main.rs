//! Offline AP (Linux 4.9, arm64, 39-bit VA) process, thread and VMA walker (F-171).
//!
//! Memory comes from a `PhysMem` source: the `a6700_ram --serve` helper (a pair rung's AP RAM,
//! physical reads only) or a flat RAM image (`--raw`). Nothing is written, no machine runs.
//! Offsets: see README.md ("How each offset was derived"). Every check that fails stops the tool
//! with `a6700-ap-tasks: <check>` and exit code 2; there is no partial listing and no guess.
mod kmem;
mod mem;
mod walk;

use std::path::PathBuf;
use std::process::ExitCode;

const USAGE: &str = "usage: a6700-ap-tasks (--rung NAME [--store DIR] [--python CMD] | --raw FILE [--raw-base PA])\n\
  [--kallsyms FILE] [--text-pa PA] [--thread-size N] [--pid N] [--threads] [--show-offsets] [--json]\n\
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
