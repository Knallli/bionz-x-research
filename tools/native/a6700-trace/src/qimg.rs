//! Automatic code-image set of the AP and CP for `a6700-trace qid` (F-201), and where in an image a
//! construction site lies.
//!
//! The set is every code image the machines run: the AArch64 ELF files of the extracted rootfs (user
//! space, libraries, kernel modules), `vmlinux.bin`, `av-cam.bin` (flat, runs at `0xffffffc001000000`,
//! docs/A6700_ADDRESS_MAP.md) and the CP image `cpapp-b.bin` (flat Thumb-2 at `0x108000`). A missing
//! input stops the tool with the path and the way to create it: a silently smaller set is the failure
//! this removes (E9771: the owner of 0x80C2019F was in an image no hand-given set contained).
use crate::elfx::{self, Elf};
use std::path::{Path, PathBuf};

pub const AVCAM_BASE: u64 = 0xffff_ffc0_0100_0000;
pub const CP_BASE: u64 = 0x108000;

#[derive(Debug)]
pub struct Image { pub path: String, pub base: u64, pub a64: bool, pub file: PathBuf }

impl Image {
    pub fn load(&self) -> Result<Vec<u8>, String> { std::fs::read(&self.file).map_err(|e| format!("{}: {e}", self.file.display())) }
}

/// Repository root: `--repo`, else the nearest parent of the working directory with `tools/native`.
pub fn repo_root(given: Option<&str>) -> PathBuf {
    if let Some(g) = given { return PathBuf::from(g); }
    let mut d = std::env::current_dir().unwrap_or_default();
    loop {
        if d.join("tools/native").is_dir() { return d; }
        if !d.pop() { return PathBuf::from("."); }
    }
}

fn elf_files(root: &Path) -> Vec<PathBuf> {
    let mut out = vec![];
    let mut stack = vec![root.to_path_buf()];
    while let Some(dir) = stack.pop() {
        let Ok(rd) = std::fs::read_dir(&dir) else { continue };
        for e in rd.flatten() {
            let Ok(ft) = e.file_type() else { continue };
            if ft.is_dir() { stack.push(e.path()); }
            else if ft.is_file() {
                let p = e.path();
                let mut m = [0u8; 20];
                if let Ok(mut f) = std::fs::File::open(&p) {
                    use std::io::Read;
                    if f.read_exact(&mut m).is_ok() && &m[..4] == b"\x7fELF" { out.push(p); }
                }
            }
        }
    }
    out.sort();
    out
}

/// The automatic set plus one summary line.
pub fn auto_set(repo: &Path, root: Option<&str>) -> Result<(Vec<Image>, String), String> {
    let boot = repo.join("artifacts/a6700-boot");
    let root = root.map(PathBuf::from).unwrap_or_else(|| boot.join("analysis/usr_full"));
    if !root.is_dir() {
        return Err(format!("rootfs tree {} missing: extract the ILCE-6700 rootfs into it (docs/A6700_SESSION_SETUP.md) or pass --root DIR; --no-auto to give every image by hand", root.display()));
    }
    let cp = std::env::var("A6700_CP_IMAGE").map(PathBuf::from).unwrap_or_else(|_| boot.join("cp-fw/cpapp-b.bin"));
    let mut out = vec![];
    for (name, file, base, a64) in [("vmlinux.bin", boot.join("vmlinux.bin"), 0, true),
                                    ("av-cam.bin", boot.join("av-cam.bin"), AVCAM_BASE, true),
                                    ("cpapp-b.bin", cp, CP_BASE, false)] {
        if !file.is_file() {
            return Err(format!("code image {} missing: place the {name} input there (docs/A6700_SESSION_SETUP.md section 2) or --no-auto", file.display()));
        }
        out.push(Image { path: name.into(), base, a64, file });
    }
    let (mut n64, mut n32, mut skipped, mut nko) = (0, 0, 0, 0);
    for f in elf_files(&root) {
        let mut h = [0u8; 20];
        {
            use std::io::Read;
            if std::fs::File::open(&f).and_then(|mut x| x.read_exact(&mut h)).is_err() { continue; }
        }
        let machine = u16::from_le_bytes([h[18], h[19]]);
        let rel = f.strip_prefix(&root).unwrap_or(&f).components().map(|c| c.as_os_str().to_string_lossy().into_owned()).collect::<Vec<_>>().join("/");
        let a64 = match machine { elfx::EM_AARCH64 => true, elfx::EM_ARM => false, _ => { skipped += 1; continue } };
        if a64 { n64 += 1 } else { n32 += 1 }
        if rel.ends_with(".ko") { nko += 1 }
        out.push(Image { path: rel, base: 0, a64, file: f });
    }
    let line = format!("image set (automatic): {n64} AArch64 + {n32} ARM ELF files of {} ({nko} kernel modules; {skipped} other-machine ELF skipped), vmlinux.bin, av-cam.bin, cpapp-b.bin", root.display());
    Ok((out, line))
}

/// Where a file offset of an image lies, for the report: `ELF VA 0x..` (EXEC/DYN), `section+off in
/// function+off` (kernel module, ET_REL), or the flat address (`base` + offset).
pub fn locate(im: &Image, data: &[u8], off: usize) -> String {
    if let Some(e) = Elf::parse(data) {
        if e.etype == elfx::ET_REL {
            let sec = e.secs.iter().position(|s| s.ty != 8 && s.off != 0 && (off as u64) >= s.off && (off as u64) < s.off + s.size);
            return match sec {
                Some(i) => {
                    let s = &e.secs[i];
                    let rel = off as u64 - s.off;
                    let f = e.funcs_by_section().get(&i).and_then(|v| elfx::func_at(v, rel).cloned());
                    match f {
                        Some(f) => format!("{}+0x{:x} in {}+0x{:x}", s.name, rel, f.2, rel - f.0),
                        None => format!("{}+0x{:x}", s.name, rel),
                    }
                }
                None => format!("file offset 0x{off:x}"),
            };
        }
        return match e.va_of(off as u64) { Some(va) => format!("ELF VA 0x{va:x}"), None => format!("file offset 0x{off:x}") };
    }
    format!("0x{:x}", im.base + off as u64)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn flat_image_address_is_base_plus_offset() {
        let im = Image { path: "av-cam.bin".into(), base: AVCAM_BASE, a64: true, file: PathBuf::new() };
        assert_eq!(locate(&im, &[0u8; 8], 0x10), "0xffffffc001000010");
    }

    #[test]
    fn missing_rootfs_is_an_exact_error() {
        let e = auto_set(Path::new("."), Some("definitely-missing-dir")).unwrap_err();
        assert!(e.contains("definitely-missing-dir") && e.contains("--no-auto"));
    }
}
