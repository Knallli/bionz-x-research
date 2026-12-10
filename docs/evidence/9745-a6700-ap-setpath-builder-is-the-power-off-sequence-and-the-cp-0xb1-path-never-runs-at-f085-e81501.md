# E9745 — The AP SetPath builder belongs to the power-off sequence; the CP 0xB1 ThroughEvent path never runs at f085-e81501

- **Frontier ids:** F31 (row F31-H8, context). Continues E9737 and E9668.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9738`, `e9739`, `e9740`, `e9741` (`ledger_check.md`), `e9743`, `e9744`, and section "E9742 run" of `e9730/notes.md`. Working ids, not material evidence. This record consolidates them.
- **Date:** 2026-12-10. **Scope:** offline: host disassembly and scans (`a6700_disasm`, `a6700_refs`, `a6700_binsearch consts`, raw BL scans) of `cpapp-b.bin` and AP `appFw.so`, plus stored receipts of two runs taken from the notes. No new simulator run, no camera, USB, SD or `/dev/mem`. Ghidra ports were read-only.
- **Labels:** [O] observed, [O-neg] observed negative (scope stated), [I] inference, [A] assumption, [U] unknown.
- **Identities:** CP `cpapp-b.bin` (Ghidra VA = file offset + 0x108000, sha256 as in E9737); AP `appFw.so` from `artifacts/firmware/a6700-2.00/rootfs15/lib/appFw.so` (AArch64, file offset = vaddr; identical bytes at 0x350C4A0 in `artifacts/a6700-boot/analysis/usr_full/lib/appFw.so`). Run e9742: rung `f085-e81501`, gate files `artifacts/a6700-boot/gates/e9742_cp_gates.txt` (sha256 `ec724cc570553e4d9b409459487db6de7f1ee18d99670e879d401c84aa1295ec`) and `e9742_ap_gates.txt` (sha256 `21c536e89f953df5a6676a76c66ee7de3b54723b825265543bb9605f0344b8b0`). Run receipts live in the WSL run store (`e9742-g1`, `e9744-t1`) and are not visible on the host that wrote this record; the hit counts below are taken from the notes [O from notes].

## 1. Verdict on the SetPath lead

| # | Claim | Verdict |
|---|---|---|
| a | The AP code that builds the `0x00012002` SetPath message (builder `0x350C438`) is reached from the AP live-view path | **REFUTED** [O]: its only caller chain is `0x349F004` <- `0x341955C` / `0x34196D8` inside `model::sequence_power_off::run()` (section 2) |
| b | No AP live-view SetPath sender can be found by header constant | **CONFIRMED** [O-neg]: `a6700_binsearch consts 0x00012002` over the AP rootfs finds two construction sites in `appFw.so` only, `0x350C4A0` (builder) and `0x1D3B818`, a message-type registration table (section 3) |
| c | The CP route for a SetPath index is the ExecMode/ThroughEvent event `0xB1`, which reads `[[ev+0xc]+8]` | **CONFIRMED** statically [O] (section 4); the sender of event `0xB1` is not identified [U] |
| d | That route ran in the f085-e81501 window | **NOT SEEN** [O-neg]: zero hits at every gate of run e9742 (section 5) |

## 2. AP: `model::sequence_power_off::run()` [O]

- Entry `0x34191EC` (preceded by `b 0x3419178` at `0x34191E8`; `sub sp,sp,#0x620` then `stp x29,x30,[sp,#-0x60]!`). It is virtual slot 2 of the vtable at `0x4E2B978` (`[0]=0x341902C`, `[1]=0x3419074`, `[2]=0x34191EC`; typeinfo pointer `0x4E3B938` at `0x4E2B970`; the slot pointer sits at `0x4E2B988`). Typeinfo name `N5model18sequence_power_offE` at `0x408CD28`; sibling `N5model24sequence_delegate_methodINS_18sequence_power_offEJEEE` at `0x408CD48`. Log strings: `"virtual void model::sequence_power_off::run()"` (`0x408D010`), `"sequence/sequence_power_off.cpp"` (`0x408CDEC`), tag `"[SEQ]"` (`0x3ECA22A`).
- Ghidra's function boundaries here are wrong (`get_functions 0x3419520` returns a constructor at `0x341932C`; `0x34191EC` is reported inside `0x3419180`) [O]; cite the disassembly boundaries.
- Send path: kind 9 at `0x3419524` (`mov w0,#9`, `bl 0x349EE04` at `0x3419534`) and kind 8 at `0x34196A0` (`mov w0,#8`, `bl 0x349EE04` at `0x34196B0`). `0x349EE04` logs `(0xe,4)` through `0x3618384` and calls `0x350BB58` (zeroes a 0x60-byte record, logs id `0x16D`). Both arms then check `[frame+0xe4]==0` and `[frame+0xa0]==1` and call the wrapper `0x349F004` at `0x341955C` (kind 9) or `0x34196D8` (kind 8). The wrapper logs `(0xe,0xc)` and calls the builder `0x350C438` at `0x349F02C` (the builder's only BL caller in `appFw.so`).
- Frame fields copied at entry from `this`: `[frame+0xa0]` <- `this+0x1038` (gate, must be 1), `[frame+0xa4]` <- `this+0x1040` (becomes SetPath msg+8, the index), `[frame+0xa8]` <- `this+0x1044` (unused on the send path), `[frame+0xe4]` <- `this+0x107C` (skip flag, must be 0). `[frame+0xa0]` is also zeroed at `0x34192E4` after `bl 0x34A5484`.
- Builder `0x350C438`: message `+0 = 0x00012002`, `+4 = u16 1`, `+6 = u16 0x10`, `+8 = *arg` (the index), `+0x18 = [x0+0xc]`; sent through the AP IPC call `0x3560294`, size `0x28`. No literal 5 is stored to `[frame+0xa4]` or `this+0x1040` inside `run()` [O-neg].
- [O-neg] No `ADRP+ADD` vptr reference to `0x4E2B978` and no direct `BL`/`B` to `0x34191EC` in `appFw.so`; `a6700_strmap callers` has no call graph for it. The entry is reached virtually, probably through `sequence_delegate_method<sequence_power_off>` [I].
- [I] The SetPath send is therefore a power-off sequence step, not a live-view step. An AP-side index 5 for live view is not produced by this code.

## 3. AP: the other `0x00012002` site is a registration table [O]

`a6700_binsearch consts 0x00012002` over the whole AP rootfs (about 3 min wall time, friction F-176) finds `0x350C4A0` and `0x1D3B818`. At `0x1D3B818` the constants `0x00012001`, `0x00012002`, `0x00012003`, `0x00012004` appear as consecutive entries, each followed by `bl 0x1D3AD18`: a message-type registration table, not a sender [O]. No AP sender of `0x00012002` for live view exists by header constant [O-neg, scope: AP rootfs constant search; senders that compute the header are not covered, so not a proof of absence [U]].

## 4. CP: the ThroughEvent path [O]

- `0x1C0EF0` reads `ldr r6,[r4,#0xc]`, `sub.w r0,r3,#0x1f` (r3 = event id), `cmp r0,#0xbf`, `tbh` at `0x1C0F12` (table `0x1C0F16`, 192 entries, id = index + `0x1F`). Event `0xB1` maps to block `0x1C15C2` (`scripts/tbh_find.py`).
- `0x1C15C2`: `bl 0x68FC20` (returns the byte at `0x01A1677C`), `cmp r0,#1`, `bne.w 0x1C1CE0` at `0x1C15C8` (the only branch into `0x1C1CE0`). `0x1C1CE0`: `mov r0,r6`, `bl 0x1CBD5C` (SendVEF wrapper). The wrapper reads the path index as the halfword at `[[ev+0xc]+8]`, passed through for inputs 0, 2-0xB, 0xF, 0x12, 0x13 (so 5 passes), forced to 1 for input 1, fatal for 0xC-0xE and 0x10-0x11.
- Dispatcher caller: only a `b.w` tail from `0x1BE69E` in fn `0x1BE66C`, reached by vtable `0xCF621C` slot 5 `InfraBB::Function::ExecModeHandler` (word at `0xCF6230`) [O]. No xref to `0x1BE66C` [O-neg].
- Earlier Pi note (e9738): the buffer `{0, evt_id, dst_id, 0, msg_ptr}` is posted to queue `0x92840748` and the dispatcher's event argument is the AP message itself. This is an unverified lead [U]; the AP message id that maps to event `0xB1` (case block `0x1C27BC`) was not found.
- `a6700_binsearch consts 0xB1 --cp` has 30+ hits; the constant is too common to name a sender [O].
- e9738's `find_case.py` desynchronises on inline tables; its "no direct reference to 0x1C1CE0" was **not** a negative result [O] (superseded by the branch scan above).

## 5. Run e9742 and stored receipts [O from notes]

Command (WSL): as E9737 section 3 with `--gates-cp artifacts/a6700-boot/gates/e9742_cp_gates.txt --gates-ap artifacts/a6700-boot/gates/e9742_ap_gates.txt --epoch 84000 --budget 85 --prefix e9742 --name g1`, rung `f085-e81501`, log-only, no gdbstub. Verdict reached; control `ctl_cp_sys_ev_notify` 299 hits.

- `E9742_SETPATH_EXEC` (`0x6E6BA0`) 150 hits, epochs 81503..83988, last `r1` deref `0x01254808` (the parked boot item) [O].
- Zero hits [O-neg]: dispatcher `0x1C0EF0`, the `0xB1` arm `0x1C15C2`, SendVEF site `0x1C1CE0`, wrapper `0x1CBD5C`, `SystemCmdInit` `0x6ED1C4`; AP gates at `0x341955C` (kind 9) and `0x34196D8` (kind 8). The AP gate file has no positive control, so the AP zeros are weaker than the CP zeros [U].
- Earlier stored receipts (E9740 section 4): `SystemCmdInit` 0 hits in e9676-g1, e9694-g1, e9696-g1; `0x6E6BA0` 899 hits in e9676-g1 and e9696-g1 with no register capture (executed index not recorded).
- [I] In this window nothing sends a new SetPath. The AP code that can send one is the power-off sequence, which is not running; the CP ThroughEvent route did not run. The parked item `0x01254808` (index 1, NoMem) is what `SETPATH_EXEC` keeps re-executing.

## 6. Run e9744-t1 (rung `f085-e81501`) [O from notes; the receipts are in the WSL run store]

- CP task census (`a6700_cp_waits`): 280 tasks, states `slp_tsk` 143, `rcv_mbf` 79, `dormant` 31, `wai_flg` 22, `rcv_dtq` 4, `wai_sem` 1; no task running on any CPU. Task 0x001 (entry `0x1551B4`) waits in `rcv_msg_tmo` on mbx `0x92F00954`.
- CP unmodelled MMIO (`mmio --unmodelled`), last values `0` unless noted: `0xF4810180` R 248 W 8 (last write `0xE`, pc `0xBEF618`), `0xF48A1014` R 150, `0xF48ABE14` R 150, `0xF12500C0` R 149, `0xF100F014` R 125, `0xF1010014` R 125, `0xF128C010` R 25, `0xF128C014` R 25, and write-only `0xF4810000/40/44/48/4C/98/9C/A0/A4/AC/B0/184` (pc `0xBEF614`). The AP side gave no data: `mmio.bin` missing (plugin option off).
- CP INTIDs enabled at the window start and never acknowledged: lists in `artifacts/a6700-boot/analysis/notes/e9744/irqs_never_cp.txt` and `irqs_never_ap.txt`.
- AP thread walk (`a6700-ap-tasks`, 178 tasks, `--pid` did not narrow the output): `im.elf` tid 505 `ioctl`, tid 518/519 futex; `AppFw` tid 688 parked on `futex uaddr=0x7F7BF62D2C op=0x0`; only `mwf_monitor_inp` (517) and `InfraBluetoothM` (640) sleep in `nanosleep`. [I] `run()`'s 100 ms `usleep` loop is not the state at the sample, so `sequence_power_off::run()` is either not started or parked in a futex inside `0x349EE04`/`0x349F004`/`0x349EEC4`; not distinguished [U].

## 7. CP regmap accessors [O, static]

- `0xBEF612..0xBEF634` are tiny regmap accessors (byte, half and word read and write, each `bx lr`). The unmodelled `0xF4810xxx` accesses go through them: reads at pc `0xBEF618`, writes at pc `0xBEF614`; `0xF128C01x` reads come from `0xBEF630`.
- The enclosing area is entered by `b.w` from `0xBE59E6` and `0xBE5A3A` into `0xBEF59A`, a list-insert helper (queue head `0x016B1A80`).
- [U] The block identity of `0xF4810000`; whether it should be modelled; why `0xF4810180` is polled 248 times with value 0.

## 8. Ledger and unknowns

Ledger entries added or skipped are listed in the commit message and in `docs/map/annotations/cp.toml` and `ap.toml` (tag `E9745`; the AP program is `ap:appfw`, Ghidra address = ELF VA + 0x100000). Names verified here: section 2 (AP), the ThroughEvent names (section 4), the panel-key names of E9737/E9739 checked in `e9741/ledger_check.md` (6 of 6 OK; caveats: `eyeSens` in `0x1A043C` is a property check, not a GPIO bit; the helper family at `0xBCCE8C` has no strings or RTTI, so its name rests on the structural decode).

[U] Not recorded as names: `0x350BB58` and `0x349EEC4` semantics; `0x34A5484`; the owner and writers of `this+0x1038/0x1040/0x107C`; the delegate caller of `run()`; who sends event `0xB1`; whether any owner writes index 5.

## 9. Next boundary

One observer-free finding run (E9211, log-only) with gates at `0x34191EC` (`regs=x0 deref=x0+0x1038:4`) and an AP positive control, plus a CP gate on `0x68FC20`. If `run()` is entered, read the writers of `this+0x1038/0x1040/0x107C`; if not, look for the real source of CP event `0xB1` (queue `0x92840748`, ExecModeHandler). Do not look for an AP live-view SetPath sender by header constant again.

## 10. Provenance

Map claims C9344 to C9348 (`docs/map/sources/qemu-a6700.toml`); frontier row F31-H8.
