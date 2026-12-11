//! Join of a queue id to the CP task that waits on it (F-201), from the report of
//! `python -m tools.research.a6700_cp_waits --rung R --all --no-signals --json` (reads the saved rung
//! RAM, no QEMU; the OSAL queue directory and the waiter lists are decoded there). This file only runs
//! that tool (or reads a saved report with `--waits-json FILE`) and joins by queue index.
//! A tiny JSON reader is included so the crate needs no dependencies.
use std::collections::BTreeMap;

#[derive(Debug, Clone, PartialEq)]
pub enum J { Null, Bool(bool), Num(f64), Str(String), Arr(Vec<J>), Obj(BTreeMap<String, J>) }

impl J {
    pub fn get(&self, k: &str) -> Option<&J> { if let J::Obj(m) = self { m.get(k) } else { None } }
    pub fn arr(&self) -> &[J] { if let J::Arr(v) = self { v } else { &[] } }
    pub fn num(&self) -> Option<u64> { if let J::Num(n) = self { Some(*n as u64) } else { None } }
    pub fn str(&self) -> Option<&str> { if let J::Str(s) = self { Some(s) } else { None } }
}

struct P<'a> { b: &'a [u8], i: usize }

impl P<'_> {
    fn ws(&mut self) { while self.i < self.b.len() && self.b[self.i].is_ascii_whitespace() { self.i += 1; } }
    fn lit(&mut self, s: &str, v: J) -> Result<J, String> {
        if self.b[self.i..].starts_with(s.as_bytes()) { self.i += s.len(); Ok(v) } else { Err(format!("bad JSON at byte {}", self.i)) }
    }
    fn string(&mut self) -> Result<String, String> {
        self.i += 1;
        let mut out = vec![];
        while let Some(&c) = self.b.get(self.i) {
            self.i += 1;
            match c {
                b'"' => return String::from_utf8(out).map_err(|e| e.to_string()),
                b'\\' => {
                    let e = *self.b.get(self.i).ok_or("truncated escape")?;
                    self.i += 1;
                    match e {
                        b'n' => out.push(b'\n'), b't' => out.push(b'\t'), b'r' => out.push(b'\r'),
                        b'u' => {
                            let h = std::str::from_utf8(self.b.get(self.i..self.i + 4).ok_or("truncated \\u")?).map_err(|e| e.to_string())?;
                            let c = char::from_u32(u32::from_str_radix(h, 16).map_err(|e| e.to_string())?).unwrap_or('?');
                            self.i += 4;
                            let mut buf = [0u8; 4];
                            out.extend(c.encode_utf8(&mut buf).as_bytes());
                        }
                        x => out.push(x),
                    }
                }
                x => out.push(x),
            }
        }
        Err("unterminated string".into())
    }
    fn value(&mut self) -> Result<J, String> {
        self.ws();
        match self.b.get(self.i).copied().ok_or("unexpected end of JSON")? {
            b'{' => {
                self.i += 1;
                let mut m = BTreeMap::new();
                loop {
                    self.ws();
                    if self.b.get(self.i) == Some(&b'}') { self.i += 1; return Ok(J::Obj(m)); }
                    if self.b.get(self.i) == Some(&b',') { self.i += 1; self.ws(); }
                    let k = self.string()?;
                    self.ws();
                    if self.b.get(self.i) != Some(&b':') { return Err(format!("expected ':' at byte {}", self.i)); }
                    self.i += 1;
                    m.insert(k, self.value()?);
                }
            }
            b'[' => {
                self.i += 1;
                let mut v = vec![];
                loop {
                    self.ws();
                    if self.b.get(self.i) == Some(&b']') { self.i += 1; return Ok(J::Arr(v)); }
                    if self.b.get(self.i) == Some(&b',') { self.i += 1; }
                    v.push(self.value()?);
                }
            }
            b'"' => Ok(J::Str(self.string()?)),
            b't' => self.lit("true", J::Bool(true)),
            b'f' => self.lit("false", J::Bool(false)),
            b'n' => self.lit("null", J::Null),
            _ => {
                let s = self.i;
                while self.i < self.b.len() && matches!(self.b[self.i], b'0'..=b'9' | b'-' | b'+' | b'.' | b'e' | b'E') { self.i += 1; }
                std::str::from_utf8(&self.b[s..self.i]).ok().and_then(|t| t.parse().ok()).map(J::Num).ok_or(format!("bad JSON number at byte {s}"))
            }
        }
    }
}

pub fn parse(text: &str) -> Result<J, String> { P { b: text.as_bytes(), i: 0 }.value() }

/// Text lines for the queue index `qidx` from a `a6700_cp_waits --json` report.
pub fn join(rep: &J, qidx: u32) -> Vec<String> {
    let mut out = vec![];
    let Some(q) = rep.get("osal_queues").map(J::arr).unwrap_or(&[]).iter().find(|q| q.get("qid").and_then(J::num) == Some(qidx as u64)) else {
        out.push(format!("CP queue index 0x{qidx:X}: not in the rung's OSAL queue directory (no queue registered at that index at the rung) [O]"));
        return out;
    };
    let waiters: Vec<u64> = q.get("waiters").map(J::arr).unwrap_or(&[]).iter().filter_map(J::num).collect();
    out.push(format!("CP queue index 0x{qidx:X}: queue object 0x{:X}, pending messages {}, {} waiting task(s) [O, rung RAM]",
                     q.get("q").and_then(J::num).unwrap_or(0), q.get("pending").and_then(J::num).unwrap_or(0), waiters.len()));
    let tasks = rep.get("tasks").map(J::arr).unwrap_or(&[]);
    for w in waiters {
        match tasks.iter().find(|t| t.get("id").and_then(J::num) == Some(w)) {
            Some(t) => out.push(format!("  waiter task {w}: entry 0x{:X} {} state {} prio {} saved_pc 0x{:X} returns [{}]",
                t.get("entry").and_then(J::num).unwrap_or(0), t.get("name").and_then(J::str).unwrap_or(""),
                t.get("state_name").and_then(J::str).unwrap_or("?"), t.get("prio").and_then(J::num).unwrap_or(0),
                t.get("saved_pc").and_then(J::num).unwrap_or(0),
                t.get("returns").map(J::arr).unwrap_or(&[]).iter().filter_map(J::str).collect::<Vec<_>>().join(", "))),
            None => out.push(format!("  waiter task {w}: not in the task rows")),
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_and_joins_a_report() {
        let t = r#"{"osal_queues":[{"qid":1670,"q":4096,"waiters":[12],"pending":2,"sync":false}],
                    "tasks":[{"id":12,"entry":2097152,"name":"UipcRx","state_name":"WAIT","prio":5,"saved_pc":99,"returns":["fnA","fnB"]}],"x":null,"e":-1.5e2,"s":"a\"bA"}"#;
        let j = parse(t).unwrap();
        assert_eq!(j.get("s").unwrap().str(), Some("a\"bA"));
        let l = join(&j, 1670);
        assert!(l[0].contains("pending messages 2") && l[0].contains("1 waiting"));
        assert!(l[1].contains("task 12") && l[1].contains("UipcRx") && l[1].contains("fnA, fnB"));
        assert!(join(&j, 5)[0].contains("not in the rung"));
    }

    #[test]
    fn rejects_garbage() {
        assert!(parse("{\"a\" 1}").is_err());
    }
}
