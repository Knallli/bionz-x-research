//! `a6700-trace qid --kernel-callers` (F-205, E9771 kcalls.py): every OSAL send / receive / register call
//! of each AArch64 kernel module (`.ko`, ET_REL) with its constant queue id.
//!
//! Method (static, [I]): the calls are the `R_AARCH64_CALL26` relocations of `.rela.text*` against the
//! undefined OSAL symbols below. For each call site the queue id is the value of `w0` at the `bl`
//! (argument 0 of every function in the table: the E9771 gates `E9771_K_OSAL_*` log x0 and
//! `a6700_gate_hits --group-by x0` lists the queue ids), recovered by scanning backwards inside the
//! enclosing function (symbol table) for the `movz`/`movk` that build it, following `mov w0, wN`
//! copies. The scan ignores conditional branches (a join point can hide a second value), stops at an
//! unconditional branch, `ret` or function start, and gives up at a call that clobbers the register,
//! at a load or at any other writer: those sites print `not constant` with the reason, never a guess.
use crate::elfx::{self, Elf};

/// (callee, role). The queue id is argument x0 of each.
pub const CALLEES: &[(&str, &str)] = &[
    ("osal_snd_msg", "send"),
    ("osal_snd_sync_msg", "send"),
    ("osal_snd_sync_direct", "send"),
    ("osal_rcv_msg_tmo", "receive"),
    ("osal_reg_msg_queue_cb", "register"),
    ("osal_reg_sync_msg_queue_cb", "register"),
];

const R_AARCH64_CALL26: u32 = 283;

#[derive(Debug, PartialEq)]
pub enum Qid { Const(u32), NotConst(String) }

fn insn(t: &[u8], o: usize) -> u32 { u32::from_le_bytes(t[o..o + 4].try_into().unwrap()) }

/// Value of register `reg` just before the instruction at `site`, scanning back to `fstart` (both byte
/// offsets into `t`, 4-aligned).
pub fn arg_const(t: &[u8], site: usize, fstart: usize, mut reg: u32) -> Qid {
    let (mut val, mut have, mut any) = (0u32, 0u32, false);       // halfwords gathered from movk (bit per halfword)
    let mut i = site;
    loop {
        if i <= fstart { return Qid::NotConst("function start reached before a constant".into()); }
        i -= 4;
        let w = insn(t, i);
        let (rd, op0) = (w & 31, (w >> 25) & 0xF);
        // moves of immediates
        if w & 0x1F80_0000 == 0x1280_0000 {
            let (opc, sf, hw, imm) = ((w >> 29) & 3, w >> 31, (w >> 21) & 3, (w >> 5) & 0xFFFF);
            if rd == reg {
                if opc == 0 { return Qid::NotConst(format!("movn at +0x{i:x}")); }
                if hw >= 2 { return Qid::NotConst(format!("upper half-word {hw} at +0x{i:x} (not a 32-bit id)")); }
                let _ = sf;
                if opc == 3 { // movk: later in program order than the movz we still look for
                    if have & (1 << hw) == 0 { val |= imm << (16 * hw); have |= 1 << hw; }
                    any = true;
                    continue;
                }
                if have & (1 << hw) == 0 { val |= imm << (16 * hw); }  // movz zero-fills the other half
                return Qid::Const(val);
            }
            continue;
        }
        // mov wd, wm  (orr wd, wzr, wm, lsl #0)
        if w & 0x7FE0_FFE0 == 0x2A00_03E0 && rd == reg {
            if any { return Qid::NotConst(format!("register copy at +0x{i:x} after a movk")); }
            reg = (w >> 16) & 31;
            continue;
        }
        // calls clobber the caller-saved registers
        if (w >> 26 == 0b100101 || w & 0xFFFF_FC1F == 0xD63F_0000) && reg <= 18 {
            return Qid::NotConst(format!("call at +0x{i:x} between the argument and the call"));
        }
        if w >> 26 == 0b000101 || w & 0xFFFF_FC1F == 0xD65F_0000 {
            return Qid::NotConst(format!("unconditional branch or ret at +0x{i:x}"));
        }
        // other writers of the register
        let writes = if op0 & 0xE == 0x8 || op0 & 7 == 5 { rd == reg }
            else if op0 & 5 == 4 && w & (1 << 26) == 0 {            // integer load/store
                let load = w & (1 << 22) != 0 || w & 0x3B00_0000 == 0x1800_0000;
                let pair = (w >> 27) & 7 == 5;
                load && (rd == reg || (pair && (w >> 10) & 31 == reg))
            } else { false };
        if writes { return Qid::NotConst(format!("register written by 0x{w:08x} at +0x{i:x} (load or computation)")); }
    }
}

/// Start of the function around `site` when the module has no symbol for it (local symbols are stripped):
/// the nearest preceding `stp x29, x30, [sp, #-N]!` within 4 KiB, else 256 bytes back (a bounded guess [I]).
fn prologue_before(t: &[u8], site: usize) -> usize {
    let lo = site.saturating_sub(4096) & !3;
    let mut i = site & !3;
    while i > lo {
        i -= 4;
        if insn(t, i) & 0xFFC0_7FFF == 0xA980_7BFD { return i; }
    }
    site.saturating_sub(256) & !3
}

pub struct Call { pub key: (String, usize), pub place: String, pub callee: &'static str, pub role: &'static str, pub qid: Qid }

/// Calls of one module image; empty when it is not an AArch64 ET_REL file.
pub fn module_calls(d: &[u8]) -> Vec<Call> {
    let Some(e) = Elf::parse(d) else { return vec![] };
    if e.etype != elfx::ET_REL || e.machine != elfx::EM_AARCH64 { return vec![]; }
    let syms = e.symbols();
    let funcs = e.funcs_by_section();
    let mut out = vec![];
    for (target, relas) in e.relas() {
        let Some(sec) = e.secs.get(target) else { continue };
        let Some(text) = d.get(sec.off as usize..(sec.off + sec.size) as usize) else { continue };
        for r in relas.iter().filter(|r| r.ty == R_AARCH64_CALL26) {
            let Some(s) = syms.get(r.sym) else { continue };
            let Some(&(callee, role)) = CALLEES.iter().find(|c| c.0 == s.name) else { continue };
            let site = r.off as usize;
            if site % 4 != 0 || site + 4 > text.len() { continue; }
            let f = funcs.get(&target).and_then(|v| elfx::func_at(v, r.off));
            let (fstart, fname) = match f {
                Some(f) => (f.0 as usize, f.2.clone()),
                None => (prologue_before(text, site), "(no symbol)".to_string()),
            };
            let place = format!("{}+0x{:x} in {}+0x{:x}", sec.name, site, fname, site - fstart);
            out.push(Call { key: (sec.name.clone(), site), place, callee, role, qid: arg_const(text, site, fstart, 0) });
        }
    }
    out.sort_by(|a, b| a.key.cmp(&b.key));
    out
}

#[cfg(test)]
pub mod tests {
    use super::*;

    pub fn movz(rd: u32, imm: u32, hw: u32) -> u32 { 0x5280_0000 | (hw << 21) | (imm << 5) | rd }
    pub fn movk(rd: u32, imm: u32, hw: u32) -> u32 { 0x7280_0000 | (hw << 21) | (imm << 5) | rd }
    pub fn bytes(v: &[u32]) -> Vec<u8> { v.iter().flat_map(|x| x.to_le_bytes()).collect() }
    const NOP: u32 = 0xD503_201F;
    const BL: u32 = 0x9400_0000;
    const MOV_W0_W19: u32 = 0x2A13_03E0;   // orr w0, wzr, w19
    const LDR_W0: u32 = 0xB940_0020;       // ldr w0, [x1]
    const STR_W0: u32 = 0xB900_0020;       // str w0, [x1]
    const STP: u32 = 0xA9BD_7BFD;          // stp x29, x30, [sp, #-48]!

    #[test]
    fn movz_movk_in_either_order() {
        let t = bytes(&[STP, movz(0, 0x019F, 0), NOP, movk(0, 0x80C2, 1), BL]);
        assert_eq!(arg_const(&t, 16, 0, 0), Qid::Const(0x80C2019F));
        let t = bytes(&[STP, movk(1, 0x1234, 0), movz(0, 0x80C2, 1), movk(0, 0x019F, 0), BL]);
        assert_eq!(arg_const(&t, 16, 0, 0), Qid::Const(0x80C2019F));
    }

    #[test]
    fn plain_movz_and_register_copy() {
        let t = bytes(&[STP, movz(19, 0x0786, 0), movk(19, 0x1000, 1), NOP, MOV_W0_W19, BL]);
        assert_eq!(arg_const(&t, 20, 0, 0), Qid::Const(0x1000_0786));
        let t = bytes(&[STP, movz(0, 7, 0), BL]);
        assert_eq!(arg_const(&t, 8, 0, 0), Qid::Const(7));
    }

    #[test]
    fn refuses_loads_calls_and_function_start() {
        assert!(matches!(arg_const(&bytes(&[STP, LDR_W0, BL]), 8, 0, 0), Qid::NotConst(r) if r.contains("load")));
        assert!(matches!(arg_const(&bytes(&[STP, movz(0, 5, 0), BL, NOP, BL]), 16, 0, 0), Qid::NotConst(r) if r.contains("call")));
        assert!(matches!(arg_const(&bytes(&[STP, NOP, BL]), 8, 0, 0), Qid::NotConst(r) if r.contains("function start")));
        // a store of w0 is not a writer of w0
        assert_eq!(arg_const(&bytes(&[STP, movz(0, 9, 0), STR_W0, BL]), 12, 0, 0), Qid::Const(9));
    }
}
