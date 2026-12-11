//! Distinct writers of a byte range (F-208), text output.
//!
//! `lastw.bin` keeps per 4-byte word only the first and the last writing pc (plus the last size
//! and byte offset), so two halves of one word cannot be told apart from it. The `watch.bin`
//! records of a watched range hold every store with pc, address, size and value. This module
//! groups those stores by (pc, size, byte address) with counts and first/last value, and prints
//! the `lastw` summary of each word next to them. Without a watch record the answer is limited
//! to first/last pc, and the output says so.
use std::collections::BTreeMap;

#[derive(Debug, Clone, Copy)]
pub struct Store { pub addr: u64, pub size: u64, pub pc: u64, pub value: u64, pub ic: u64 }

#[derive(Debug, Clone, Copy)]
pub struct Word { pub addr: u64, pub first_pc: u64, pub last_pc: u64, pub last_val: u64, pub count: u64, pub last_size: u64, pub last_off: u64 }

/// One distinct writer of a word from `writers.bin` (plugin `writers=on`, F-208): the word address,
/// the store size and the byte offset inside the word.
#[derive(Debug, Clone, Copy)]
pub struct Ent { pub word: u64, pub pc: u64, pub size: u64, pub off: u64, pub count: u64, pub first_ic: u64, pub last_ic: u64, pub last_val: u64 }

impl Ent {
    /// Byte range [start, end) the store covered.
    pub fn bytes(&self) -> (u64, u64) { (self.word + self.off, self.word + self.off + self.size.max(1)) }
}

pub fn text(words: &[Word], stores: &[Store], lo: u64, hi: u64, have_watch: bool) -> String {
    text_ext(words, stores, &[], lo, hi, have_watch, false)
}

/// `ents` are the `writers.bin` rows of the words in the range; only the ones whose bytes overlap
/// [lo, hi) are listed (byte granularity, F-198). `have_writers` says whether the table exists.
pub fn text_ext(words: &[Word], stores: &[Store], ents: &[Ent], lo: u64, hi: u64, have_watch: bool, have_writers: bool) -> String {
    let mut o = String::new();
    if have_writers {
        let hit: Vec<&Ent> = ents.iter().filter(|e| { let (a, b) = e.bytes(); a < hi && b > lo }).collect();
        o.push_str(&format!("{} distinct writer(s) from writers.bin overlapping 0x{lo:x}..0x{hi:x} (byte exact, at most 8 per word):\n", hit.len()));
        for e in hit {
            let (a, b) = e.bytes();
            o.push_str(&format!("  pc 0x{:x} size {} bytes 0x{a:x}..0x{b:x} x{}  first ic {}  last ic {} value 0x{:x}\n", e.pc, e.size, e.count, e.first_ic, e.last_ic, e.last_val));
        }
    }
    for w in words {
        o.push_str(&format!("word 0x{:x}: {} store(s), first pc 0x{:x}, last pc 0x{:x} (size {} at byte +{}, value 0x{:x})\n",
                            w.addr, w.count, w.first_pc, w.last_pc, w.last_size, w.last_off, w.last_val));
    }
    if words.is_empty() { o.push_str("no lastw row in the range (no CPU store seen, or outside the lastw window)\n"); }
    let mut g: BTreeMap<(u64, u64, u64), (u64, u64, u64, u64, u64)> = BTreeMap::new(); // count, first_ic, last_ic, first_val, last_val
    for s in stores.iter().filter(|s| s.addr < hi && s.addr + s.size.max(1) > lo) {
        let e = g.entry((s.pc, s.size, s.addr)).or_insert((0, s.ic, s.ic, s.value, s.value));
        e.0 += 1;
        if s.ic < e.1 { e.1 = s.ic; e.3 = s.value; }
        if s.ic >= e.2 { e.2 = s.ic; e.4 = s.value; }
    }
    if g.is_empty() {
        o.push_str(if have_watch { "watch.bin has no store in the range\n" } else {
            if have_writers { "watch.bin missing (writers.bin above is the byte-exact answer)\n" } else {
            "watch.bin and writers.bin missing: only first/last pc per word is known; record with writers=on (A6700_TRACE_WRITERS=1) or a watched range (--watch) to see every distinct writer\n" } });
    } else {
        o.push_str(&format!("{} distinct writer(s) from watch.bin:\n", g.len()));
        for ((pc, size, addr), (n, f, l, fv, lv)) in &g {
            o.push_str(&format!("  pc 0x{pc:x} size {size} addr 0x{addr:x} x{n}  first ic {f} value 0x{fv:x}  last ic {l} value 0x{lv:x}\n"));
        }
    }
    o
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn separates_halves_of_one_word_and_counts_writers() {
        let words = [Word { addr: 0x1000, first_pc: 0x10, last_pc: 0x30, last_val: 7, count: 3, last_size: 2, last_off: 2 }];
        let st = [
            Store { addr: 0x1000, size: 2, pc: 0x10, value: 1, ic: 5 },
            Store { addr: 0x1002, size: 2, pc: 0x20, value: 2, ic: 6 },
            Store { addr: 0x1002, size: 2, pc: 0x20, value: 9, ic: 8 },
            Store { addr: 0x1002, size: 2, pc: 0x30, value: 7, ic: 9 },
            Store { addr: 0x2000, size: 4, pc: 0x99, value: 0, ic: 1 },
        ];
        let t = text(&words, &st, 0x1000, 0x1004, true);
        assert!(t.contains("3 distinct writer(s)"), "{t}");
        assert!(t.contains("pc 0x20 size 2 addr 0x1002 x2  first ic 6 value 0x2  last ic 8 value 0x9"), "{t}");
        assert!(!t.contains("0x99"), "{t}");
        assert!(text(&words, &[], 0x1000, 0x1004, false).contains("watch.bin and writers.bin missing"));
    }

    #[test]
    fn writers_bin_rows_are_filtered_to_the_queried_bytes() {
        let e = |pc, size, off| Ent { word: 0x1000, pc, size, off, count: 2, first_ic: 1, last_ic: 9, last_val: 7 };
        let ents = [e(0x10, 1, 3), e(0x20, 2, 0), e(0x30, 4, 0)];
        // byte 0x1003: the byte store at +3 and the word store, not the halfword at +0
        let t = text_ext(&[], &[], &ents, 0x1003, 0x1004, false, true);
        assert!(t.contains("2 distinct writer(s) from writers.bin"), "{t}");
        assert!(t.contains("pc 0x10 size 1 bytes 0x1003..0x1004") && t.contains("pc 0x30") && !t.contains("pc 0x20"), "{t}");
    }
}
