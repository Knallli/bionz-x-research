//! Who sends on queue X (F-218): the `sends.bin` records grouped by CALLER FUNCTION.
//!
//! `sends.bin` holds one record per execution of a `send=` entry (osal_snd_msg, set_flg, wup_tsk ...)
//! with r0 (the queue, flag or task id), r1, the return address and the icount. The return address is
//! mapped to the function that contains it with an nm-style symbol file (`ADDR T NAME`); without a
//! symbol the row is keyed by the return address itself. Optional filters: one id (`r0 == ID` or
//! `r0 & 0xFFFF == ID`, as `sends`) and an icount window `LO..HI` (inclusive).
use crate::chain::Syms;
use std::collections::BTreeMap;

#[derive(Debug, Clone, Copy)]
pub struct Send { pub entry: u64, pub lr: u64, pub r0: u64, pub ic: u64 }

#[derive(Debug, Default)]
struct Row { count: u64, first_ic: u64, last_ic: u64, lrs: BTreeMap<u64, u64>, ids: BTreeMap<u64, u64>, entries: BTreeMap<u64, u64> }

pub fn id_matches(r0: u64, id: Option<u64>) -> bool {
    id.map_or(true, |i| r0 == i || (r0 & 0xFFFF) == i)
}

pub fn in_window(ic: u64, w: Option<(u64, u64)>) -> bool {
    w.map_or(true, |(lo, hi)| ic >= lo && ic <= hi)
}

/// Parse `LO..HI` (decimal or 0x-hex); either side may be empty for an open end.
pub fn parse_window(s: &str) -> Result<(u64, u64), String> {
    let (a, b) = s.split_once("..").ok_or_else(|| format!("window {s:?}: expected LO..HI"))?;
    let n = |t: &str, d: u64| if t.is_empty() { Ok(d) } else { crate::num(t) };
    let (lo, hi) = (n(a, 0)?, n(b, u64::MAX)?);
    if hi < lo { return Err(format!("window {s:?}: HI below LO")); }
    Ok((lo, hi))
}

pub fn text(sends: &[Send], id: Option<u64>, win: Option<(u64, u64)>, syms: &Syms, limit: usize) -> String {
    let mut g: BTreeMap<(u64, String), Row> = BTreeMap::new();
    let mut total = 0u64;
    for s in sends.iter().filter(|s| id_matches(s.r0, id) && in_window(s.ic, win)) {
        total += 1;
        let site = s.lr & !1;
        let key = match syms.near(site) {
            Some((n, start, _)) => (start, n.to_string()),
            None => (site, "?".to_string()),
        };
        let r = g.entry(key).or_insert_with(|| Row { first_ic: u64::MAX, ..Default::default() });
        r.count += 1;
        r.first_ic = r.first_ic.min(s.ic);
        r.last_ic = r.last_ic.max(s.ic);
        *r.lrs.entry(site).or_insert(0) += 1;
        *r.ids.entry(s.r0).or_insert(0) += 1;
        *r.entries.entry(s.entry).or_insert(0) += 1;
    }
    let mut rows: Vec<(&(u64, String), &Row)> = g.iter().collect();
    rows.sort_by(|a, b| b.1.count.cmp(&a.1.count).then(a.0.cmp(b.0)));
    let mut o = String::new();
    for (k, r) in rows.iter().take(if limit == 0 { usize::MAX } else { limit }) {
        let who = if k.1 == "?" { format!("0x{:x} (no symbol)", k.0) } else { format!("{} (0x{:x})", k.1, k.0) };
        let lrs: Vec<String> = r.lrs.iter().take(4).map(|(a, c)| format!("0x{a:x} x{c}")).collect();
        let ids: Vec<String> = r.ids.iter().take(6).map(|(a, c)| format!("0x{a:x} x{c}")).collect();
        let ent: Vec<String> = r.entries.iter().map(|(a, c)| format!("0x{a:x} x{c}")).collect();
        o.push_str(&format!("{who}: {} send(s), ic {}..{}; return sites {}{}; ids {}{}; entries {}\n", r.count, r.first_ic, r.last_ic,
                            lrs.join(", "), if r.lrs.len() > 4 { format!(" (+{} more)", r.lrs.len() - 4) } else { String::new() },
                            ids.join(", "), if r.ids.len() > 6 { format!(" (+{} more)", r.ids.len() - 6) } else { String::new() }, ent.join(", ")));
    }
    o.push_str(&format!("{total} logged send(s) in {} caller function(s)\n", g.len()));
    o
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn groups_by_function_and_filters_by_id_and_window() {
        let syms = Syms::parse("1000 T alpha\n2000 T beta\n");
        let s = [
            Send { entry: 0x558AC4, lr: 0x1011, r0: 0x19F, ic: 10 },
            Send { entry: 0x558AC4, lr: 0x1040, r0: 0x19F, ic: 20 },
            Send { entry: 0x558AC4, lr: 0x2005, r0: 0x928C019F, ic: 30 },
            Send { entry: 0x558AC4, lr: 0x2005, r0: 0x786, ic: 40 },
            Send { entry: 0x558AC4, lr: 0x9000_0000, r0: 0x19F, ic: 50 },
        ];
        let t = text(&s, Some(0x19F), None, &syms, 0);
        assert!(t.contains("alpha (0x1000): 2 send(s), ic 10..20; return sites 0x1010 x1, 0x1040 x1"), "{t}");
        assert!(t.contains("beta (0x2000): 1 send(s)"), "{t}");
        assert!(t.contains("0x90000000 (no symbol)"), "{t}");
        assert!(t.contains("4 logged send(s) in 3 caller function(s)"), "{t}");
        let t = text(&s, Some(0x19F), Some((15, 35)), &syms, 0);
        assert!(t.contains("2 logged send(s) in 2 caller function(s)"), "{t}");
        assert_eq!(parse_window("5..").unwrap(), (5, u64::MAX));
        assert_eq!(parse_window("0x10..0x20").unwrap(), (16, 32));
        assert!(parse_window("9..3").is_err());
    }
}
