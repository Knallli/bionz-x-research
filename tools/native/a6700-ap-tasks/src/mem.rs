//! Physical memory sources. Absent pages are an error, never zeros (fail closed).
#[cfg(test)]
use std::collections::HashMap;
use std::fs::File;
use std::io::{BufRead, BufReader, Read, Seek, SeekFrom, Write};
use std::path::Path;
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};

pub trait PhysMem {
    fn read(&mut self, pa: u64, n: usize) -> Result<Vec<u8>, String>;
}

/// Flat RAM image whose byte 0 is guest physical address `base`.
pub struct RawFile { f: File, base: u64, len: u64 }
impl RawFile {
    pub fn open(p: &Path, base: u64) -> Result<Self, String> {
        let f = File::open(p).map_err(|e| format!("{}: {e}", p.display()))?;
        let len = f.metadata().map_err(|e| e.to_string())?.len();
        Ok(RawFile { f, base, len })
    }
}
impl PhysMem for RawFile {
    fn read(&mut self, pa: u64, n: usize) -> Result<Vec<u8>, String> {
        let off = pa.checked_sub(self.base).filter(|o| o + n as u64 <= self.len)
            .ok_or(format!("PA 0x{pa:X}+0x{n:X} is outside the raw image"))?;
        self.f.seek(SeekFrom::Start(off)).map_err(|e| e.to_string())?;
        let mut b = vec![0; n];
        self.f.read_exact(&mut b).map_err(|e| e.to_string())?;
        Ok(b)
    }
}

/// `python -m tools.research.a6700_ram --ap --serve`: one line `PA LEN` (hex) in, one line
/// `OK <hex>` / `ABSENT` / `ERR <msg>` out. Run from the repository root.
pub struct Helper { child: Child, tx: ChildStdin, rx: BufReader<ChildStdout> }
impl Helper {
    pub fn spawn(python: &str, rung: &str, store: Option<&str>) -> Result<Self, String> {
        let mut c = Command::new(python);
        c.args(["-m", "tools.research.a6700_ram", "--rung", rung, "--ap", "--serve"]);
        if let Some(s) = store { c.args(["--store", s]); }
        let mut child = c.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::inherit())
            .spawn().map_err(|e| format!("cannot start {python} -m tools.research.a6700_ram ({e}); run from the repository root"))?;
        let tx = child.stdin.take().ok_or("no helper stdin")?;
        let mut rx = BufReader::new(child.stdout.take().ok_or("no helper stdout")?);
        let mut hello = String::new();
        rx.read_line(&mut hello).map_err(|e| e.to_string())?;
        if hello.trim() != "READY" { return Err(format!("a6700_ram --serve did not start (got {:?}); see its message above", hello.trim())); }
        Ok(Helper { child, tx, rx })
    }
}
impl Drop for Helper { fn drop(&mut self) { let _ = self.child.kill(); let _ = self.child.wait(); } }
impl PhysMem for Helper {
    fn read(&mut self, pa: u64, n: usize) -> Result<Vec<u8>, String> {
        writeln!(self.tx, "{pa:x} {n:x}").and_then(|_| self.tx.flush()).map_err(|e| e.to_string())?;
        let mut l = String::new();
        self.rx.read_line(&mut l).map_err(|e| e.to_string())?;
        let l = l.trim();
        if let Some(h) = l.strip_prefix("OK ") { return unhex(h); }
        if l.starts_with("ABSENT") { return Err(format!("PA 0x{pa:X}+0x{n:X}: page not present in the snapshot")); }
        Err(format!("helper: {l}"))
    }
}

pub fn unhex(h: &str) -> Result<Vec<u8>, String> {
    if h.len() % 2 != 0 { return Err("odd hex length".into()); }
    (0..h.len() / 2).map(|i| u8::from_str_radix(&h[2 * i..2 * i + 2], 16).map_err(|e| e.to_string())).collect()
}

/// Constructed memory for tests: 4 KiB pages keyed by page number; missing pages are absent.
#[cfg(test)]
#[derive(Default)]
pub struct PageMap { pub pages: HashMap<u64, Vec<u8>> }
#[cfg(test)]
impl PageMap {
    pub fn write(&mut self, pa: u64, data: &[u8]) {
        for (i, b) in data.iter().enumerate() {
            let a = pa + i as u64;
            self.pages.entry(a >> 12).or_insert_with(|| vec![0; 4096])[(a & 0xFFF) as usize] = *b;
        }
    }
}
#[cfg(test)]
impl PhysMem for PageMap {
    fn read(&mut self, pa: u64, n: usize) -> Result<Vec<u8>, String> {
        (0..n as u64).map(|i| {
            let a = pa + i;
            self.pages.get(&(a >> 12)).map(|p| p[(a & 0xFFF) as usize])
                .ok_or(format!("PA 0x{a:X}: page not present in the snapshot"))
        }).collect()
    }
}
