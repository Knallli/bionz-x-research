//! a6700-layout-src: will this source change make every pinned rung refuse? (F-206)
//!
//! Usage: a6700-layout-src check-source [--tree DIR] [--base REV]
//!
//! `DIR` is the `qemu-a6700` directory of the emulators checkout (default `$A6700_EMULATORS_TREE`,
//! else `../emulators/emulators/qemu-a6700` from the current directory). The working tree is
//! compared with `REV` (default HEAD) for the machine sources named by `build_info.py`
//! (`hw/arm/sony-a6700*.c`, `hw/arm/a6700-*.h`, `hw/misc/a6700-*.{c,h}`, `hw/usb/cxd90045_dwc3.c`).
//! Reported, with the rule from `emulators/qemu-a6700/AGENTS.md`:
//!  * a changed or removed `struct`/`union` definition (new structs are allowed): its text hash is
//!    part of the rung identity, so every pinned rung refuses ("definition changed");
//!  * an added, removed or changed `DEFINE_PROP_*` entry: the qdev field list changes;
//!  * an added, removed or changed `VMSTATE_*` entry: accepted only inside a subsection with
//!    `.needed` (the tool cannot see that; check it).
//! Exit 0: layout-neutral by these checks, 1: layout-changing, 2: usage or git error.
//! The same comment-stripping and whitespace normalisation as `build_info.py`; the option-only
//! machine structs it exempts are exempted here too.

use std::collections::BTreeMap;
use std::env;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode};

const OPTION_ONLY: [&str; 2] = ["SonyA6700MachineState", "SonyA6700CpState"];

pub fn strip_c(t: &str) -> String {
    let b = t.as_bytes();
    let mut o = String::with_capacity(t.len());
    let mut i = 0;
    while i < b.len() {
        if b[i] == b'/' && i + 1 < b.len() && b[i + 1] == b'*' {
            i += 2;
            while i + 1 < b.len() && !(b[i] == b'*' && b[i + 1] == b'/') { i += 1; }
            i += 2;
            o.push(' ');
        } else if b[i] == b'/' && i + 1 < b.len() && b[i + 1] == b'/' {
            while i < b.len() && b[i] != b'\n' { i += 1; }
            o.push(' ');
        } else {
            let ch = t[i..].chars().next().unwrap();
            o.push(ch);
            i += ch.len_utf8();
        }
    }
    o
}

pub fn norm(s: &str) -> String {
    let joined = s.split_whitespace().collect::<Vec<_>>().join(" ");
    let mut o = String::new();
    let cs: Vec<char> = joined.chars().collect();
    for (i, &c) in cs.iter().enumerate() {
        if c == ' ' {
            let prev = o.chars().last();
            let next = cs.get(i + 1).copied();
            let punct = |x: Option<char>| x.is_some_and(|x| "{}()[];,*=:".contains(x));
            if punct(prev) || punct(next) { continue; }
        }
        o.push(c);
    }
    o
}

fn is_ident(c: u8) -> bool { c.is_ascii_alphanumeric() || c == b'_' }

fn match_close(b: &[u8], open: usize, o: u8, c: u8) -> Option<usize> {
    let mut d = 0;
    for (i, &x) in b.iter().enumerate().skip(open) {
        if x == o { d += 1; } else if x == c { d -= 1; if d == 0 { return Some(i); } }
    }
    None
}

/// name -> normalised body of every top-level struct/union definition.
pub fn structs(text: &str) -> BTreeMap<String, String> {
    let t = strip_c(text);
    let b = t.as_bytes();
    let mut out = BTreeMap::new();
    let mut pos = 0;
    while pos < b.len() {
        let rest = &t[pos..];
        let (kw, at) = match (rest.find("struct"), rest.find("union")) {
            (Some(a), Some(c)) if c < a => ("union", c),
            (Some(a), _) => ("struct", a),
            (None, Some(c)) => ("union", c),
            (None, None) => break,
        };
        let start = pos + at;
        let end_kw = start + kw.len();
        pos = end_kw;
        if (start > 0 && is_ident(b[start - 1])) || (end_kw < b.len() && is_ident(b[end_kw])) { continue; }
        let mut j = end_kw;
        while j < b.len() && b[j].is_ascii_whitespace() { j += 1; }
        let ns = j;
        while j < b.len() && is_ident(b[j]) { j += 1; }
        let tag = &t[ns..j];
        while j < b.len() && b[j].is_ascii_whitespace() { j += 1; }
        if j >= b.len() || b[j] != b'{' { continue; }
        let Some(close) = match_close(b, j, b'{', b'}') else { break };
        let typedef = t[..start].trim_end().ends_with("typedef");
        let after = t[close + 1..].trim_start();
        let alias: String = after.chars().take_while(|c| c.is_ascii_alphanumeric() || *c == '_').collect();
        let name = if typedef && !alias.is_empty() { alias } else { tag.to_string() };
        pos = close + 1;
        if name.is_empty() || OPTION_ONLY.contains(&name.as_str()) { continue; }
        out.entry(name).or_insert_with(|| format!("{kw} {}", norm(&t[j..=close])));
    }
    out
}

/// Every `PREFIX...(args)` call, normalised, in source order.
pub fn calls(text: &str, prefix: &str) -> Vec<String> {
    let t = strip_c(text);
    let b = t.as_bytes();
    let mut out = vec![];
    let mut pos = 0;
    while let Some(at) = t[pos..].find(prefix) {
        let s = pos + at;
        pos = s + prefix.len();
        if s > 0 && is_ident(b[s - 1]) { continue; }
        let mut j = pos;
        while j < b.len() && is_ident(b[j]) { j += 1; }
        let name_end = j;
        while j < b.len() && b[j].is_ascii_whitespace() { j += 1; }
        if j >= b.len() || b[j] != b'(' { continue; }
        if let Some(c) = match_close(b, j, b'(', b')') {
            out.push(format!("{}{}", &t[s..name_end], norm(&t[j..=c])));
            pos = c + 1;
        }
    }
    out
}

#[derive(Default, Debug, PartialEq)]
pub struct Report { pub struct_changes: Vec<String>, pub prop_changes: Vec<String>, pub vmstate_changes: Vec<String> }

fn list_diff(old: &[String], new: &[String]) -> Vec<String> {
    let mut o = vec![];
    for x in old { if !new.contains(x) { o.push(format!("- {x}")); } }
    for x in new { if !old.contains(x) { o.push(format!("+ {x}")); } }
    if o.is_empty() && old != new { o.push("order of the entries changed".into()); }
    o
}

pub fn compare(file: &str, old: &str, new: &str, r: &mut Report) {
    let (so, sn) = (structs(old), structs(new));
    for (k, v) in &so {
        match sn.get(k) {
            None => r.struct_changes.push(format!("{file}: struct {k} removed")),
            Some(n) if n != v => r.struct_changes.push(format!("{file}: struct {k} definition changed")),
            _ => {}
        }
    }
    for (prefix, dst) in [("DEFINE_PROP_", &mut r.prop_changes), ("VMSTATE_", &mut r.vmstate_changes)] {
        for d in list_diff(&calls(old, prefix), &calls(new, prefix)) { dst.push(format!("{file}: {d}")); }
    }
}

impl Report {
    pub fn layout_changing(&self) -> bool { !self.struct_changes.is_empty() || !self.prop_changes.is_empty() || !self.vmstate_changes.is_empty() }
    pub fn text(&self) -> String {
        let mut o = String::new();
        for (title, v) in [("struct definitions (rung identity: every pinned rung refuses)", &self.struct_changes),
                           ("qdev DEFINE_PROP_* entries (qdev field list changes: pinned rungs refuse)", &self.prop_changes),
                           ("VMSTATE_* entries (accepted only in a subsection with .needed; check that)", &self.vmstate_changes)] {
            if !v.is_empty() {
                o.push_str(&format!("{title}:\n"));
                for l in v { o.push_str(&format!("  {l}\n")); }
            }
        }
        o.push_str(if self.layout_changing() { "verdict: LAYOUT-CHANGING by the checks above; use a file-scope variable or a subsection with .needed\n" }
                   else { "verdict: layout-neutral by these checks (no struct, qdev property or VMSTATE entry changed)\n" });
        o
    }
}

fn is_machine_file(rel: &str) -> bool {
    let name = rel.rsplit('/').next().unwrap_or(rel);
    let dir = &rel[..rel.len() - name.len()];
    (dir == "hw/arm/" && ((name.starts_with("sony-a6700") && name.ends_with(".c")) || (name.starts_with("a6700-") && name.ends_with(".h"))))
        || (dir == "hw/misc/" && name.starts_with("a6700-") && (name.ends_with(".c") || name.ends_with(".h")))
        || rel == "hw/usb/cxd90045_dwc3.c"
}

fn git(tree: &Path, args: &[&str]) -> Result<String, String> {
    let o = Command::new("git").arg("-C").arg(tree).args(args).output().map_err(|e| format!("cannot run git: {e}"))?;
    if !o.status.success() { return Err(format!("git {}: {}", args.join(" "), String::from_utf8_lossy(&o.stderr).trim())); }
    Ok(String::from_utf8_lossy(&o.stdout).into_owned())
}

fn check(tree: &Path, base: &str) -> Result<Report, String> {
    let names = git(tree, &["diff", "--name-only", "--relative", base, "--", "."])?;
    let mut r = Report::default();
    for rel in names.lines().filter(|l| is_machine_file(l)) {
        let old = git(tree, &["show", &format!("{base}:./{rel}")]).unwrap_or_default(); // absent in base: all new
        let new = std::fs::read_to_string(tree.join(rel)).unwrap_or_default();
        compare(rel, &old, &new, &mut r);
    }
    Ok(r)
}

fn main() -> ExitCode {
    let a: Vec<String> = env::args().skip(1).collect();
    if a.first().map(String::as_str) != Some("check-source") {
        eprintln!("usage: a6700-layout-src check-source [--tree DIR] [--base REV]");
        return ExitCode::from(2);
    }
    let mut tree = env::var("A6700_EMULATORS_TREE").map(PathBuf::from).ok();
    let mut base = "HEAD".to_string();
    let mut i = 1;
    while i < a.len() {
        match (a[i].as_str(), a.get(i + 1)) {
            ("--tree", Some(v)) => tree = Some(PathBuf::from(v)),
            ("--base", Some(v)) => base = v.clone(),
            (o, _) => { eprintln!("a6700-layout-src: bad option {o}"); return ExitCode::from(2); }
        }
        i += 2;
    }
    let tree = tree.unwrap_or_else(|| PathBuf::from("../emulators/emulators/qemu-a6700"));
    if !tree.join("hw").is_dir() {
        eprintln!("a6700-layout-src: {} has no hw/ (pass --tree <emulators checkout>/qemu-a6700 or set A6700_EMULATORS_TREE)", tree.display());
        return ExitCode::from(2);
    }
    match check(&tree, &base) {
        Ok(r) => { print!("{}", r.text()); ExitCode::from(r.layout_changing() as u8) }
        Err(e) => { eprintln!("a6700-layout-src: {e}"); ExitCode::from(2) }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const OLD: &str = "typedef struct A6700SysvState { uint32_t a; /* c */ uint32_t b; } A6700SysvState;\n\
struct Other { int x; };\nstatic Property p[] = { DEFINE_PROP_UINT32(\"clk\", A6700SysvState, clk, 0), };\n\
static const VMStateDescription v = { .fields = (VMStateField[]){ VMSTATE_UINT32(a, A6700SysvState), VMSTATE_END_OF_LIST() } };";

    #[test]
    fn comment_and_whitespace_changes_are_neutral() {
        let new = OLD.replace("/* c */", "/* other note */").replace("uint32_t a;", "uint32_t   a;");
        let mut r = Report::default();
        compare("f.c", OLD, &new, &mut r);
        assert!(!r.layout_changing(), "{}", r.text());
    }

    #[test]
    fn new_field_property_and_vmstate_entry_are_reported_new_struct_is_not() {
        let new = OLD.replace("uint32_t b;", "uint32_t b; qemu_irq irq;")
            .replace("DEFINE_PROP_UINT32(\"clk\", A6700SysvState, clk, 0),", "DEFINE_PROP_UINT32(\"clk\", A6700SysvState, clk, 0), DEFINE_PROP_LINK(\"irq\", A6700SysvState, irq, TYPE_IRQ, qemu_irq),")
            .replace("VMSTATE_END_OF_LIST()", "VMSTATE_UINT32(b, A6700SysvState), VMSTATE_END_OF_LIST()")
            + "\nstruct Brand { int y; };";
        let mut r = Report::default();
        compare("f.c", OLD, &new, &mut r);
        assert_eq!(r.struct_changes, vec!["f.c: struct A6700SysvState definition changed"]);
        assert_eq!(r.prop_changes.len(), 1);
        assert!(r.vmstate_changes[0].contains("VMSTATE_UINT32(b"), "{:?}", r.vmstate_changes);
        assert!(r.text().contains("LAYOUT-CHANGING"));
    }

    #[test]
    fn option_only_structs_and_machine_file_filter() {
        let mut r = Report::default();
        compare("f.c", "struct SonyA6700MachineState { int a; };", "struct SonyA6700MachineState { int a; int b; };", &mut r);
        assert!(!r.layout_changing());
        assert!(is_machine_file("hw/arm/sony-a6700.c") && is_machine_file("hw/misc/a6700-x.h") && !is_machine_file("hw/arm/virt.c"));
    }
}
