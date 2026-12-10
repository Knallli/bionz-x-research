//! Module attribution of the translated-block table `cov.bin` (F-204), text output.
//!
//! The module ranges come from a `/proc/<pid>/maps` style file, for the AP kernel and
//! `av-cam.bin` the file written by `a6700-ap-tasks --modules --write-maps`. A block outside
//! every range is counted as `(unmapped)`; nothing is attributed by guess. The table can only
//! name what the plugin recorded: if the AP window trace did not translate kernel code, the
//! module rows are empty and the `(unmapped)` count says so.
use std::collections::BTreeMap;

#[derive(Debug, Clone)]
pub struct Range { pub start: u64, pub end: u64, pub name: String }

pub fn parse_maps(text: &str) -> Vec<Range> {
    text.lines().filter_map(|l| {
        let p: Vec<&str> = l.split_whitespace().collect();
        if p.len() < 6 { return None; }
        let (a, b) = p[0].split_once('-')?;
        Some(Range { start: u64::from_str_radix(a, 16).ok()?, end: u64::from_str_radix(b, 16).ok()?,
                     name: p[5].rsplit(['/', '\\']).next().unwrap_or(p[5]).to_string() })
    }).collect()
}

/// (module name, offset from the module's lowest range start)
pub fn attribute(maps: &[Range], addr: u64) -> Option<(String, u64)> {
    let r = maps.iter().find(|r| r.start <= addr && addr < r.end)?;
    let first = maps.iter().filter(|x| x.name == r.name).map(|x| x.start).min().unwrap_or(r.start);
    Some((r.name.clone(), addr - first))
}

/// One block: (vaddr, size, executions)
pub type Block = (u64, u32, u64);

pub fn modules_text(blocks: &[Block], maps: &[Range]) -> String {
    let mut per: BTreeMap<String, (u64, u64, u64)> = BTreeMap::new(); // blocks, bytes, executions
    let mut unmapped = (0u64, 0u64, 0u64);
    for &(a, sz, n) in blocks {
        let e = match attribute(maps, a) { Some((m, _)) => per.entry(m).or_default(), None => &mut unmapped };
        e.0 += 1; e.1 += sz as u64; e.2 += n;
    }
    let mut o = format!("{:<28} {:>8} {:>10} {:>14}\n", "MODULE", "BLOCKS", "BYTES", "EXECUTIONS");
    for (m, (b, y, n)) in &per { o.push_str(&format!("{m:<28} {b:>8} {y:>10} {n:>14}\n")); }
    o.push_str(&format!("{:<28} {:>8} {:>10} {:>14}\n", "(unmapped)", unmapped.0, unmapped.1, unmapped.2));
    o
}

/// Blocks only in A and only in B, grouped by module, at most `limit` rows per group (0 = all).
pub fn diff_text(a: &[Block], b: &[Block], maps: &[Range], limit: usize) -> String {
    let set = |x: &[Block]| x.iter().map(|&(v, _, _)| v).collect::<std::collections::BTreeSet<u64>>();
    let (sa, sb) = (set(a), set(b));
    let mut o = String::new();
    for (tag, mine, other, blocks) in [("only in A", &sa, &sb, a), ("only in B", &sb, &sa, b)] {
        let mut groups: BTreeMap<String, Vec<(u64, u32, u64)>> = BTreeMap::new();
        for &(v, sz, n) in blocks.iter().filter(|(v, _, _)| mine.contains(v) && !other.contains(v)) {
            let (m, off) = attribute(maps, v).unwrap_or(("(unmapped)".into(), v));
            groups.entry(m).or_default().push((off, sz, n));
        }
        let total: usize = groups.values().map(Vec::len).sum();
        o.push_str(&format!("{tag}: {total} block(s)\n"));
        for (m, mut rows) in groups {
            rows.sort();
            o.push_str(&format!("  {m}: {}\n", rows.len()));
            for (off, sz, n) in rows.iter().take(if limit == 0 { usize::MAX } else { limit }) {
                o.push_str(&format!("    +0x{off:X} size {sz} count {n}\n"));
            }
        }
    }
    o
}

#[cfg(test)]
mod tests {
    use super::*;

    const MAPS: &str = "ffffff8000100000-ffffff8000104000 r-xp 00000000 00:00 0 osal_uipc.ko\n\
ffffffc001000000-ffffffc001200000 r-xp 00000000 00:00 0 av-cam.bin\n";

    #[test]
    fn attributes_and_groups_blocks_by_module() {
        let maps = parse_maps(MAPS);
        assert_eq!(attribute(&maps, 0xffffffc001000040), Some(("av-cam.bin".into(), 0x40)));
        assert_eq!(attribute(&maps, 0x1000), None);
        let a: Vec<Block> = vec![(0xffffffc001000040, 8, 3), (0xffffff8000100010, 4, 1), (0x5000, 4, 1)];
        let b: Vec<Block> = vec![(0xffffffc001000040, 8, 9), (0xffffffc001000080, 16, 2)];
        let t = modules_text(&a, &maps);
        assert!(t.contains("av-cam.bin") && t.contains("(unmapped)"), "{t}");
        let d = diff_text(&a, &b, &maps, 0);
        assert!(d.contains("only in A: 2 block(s)") && d.contains("osal_uipc.ko: 1") && d.contains("+0x10 size 4"), "{d}");
        assert!(d.contains("only in B: 1 block(s)") && d.contains("+0x80 size 16 count 2"), "{d}");
    }
}
