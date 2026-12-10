# E9668 — The VEF SetPath leg is idle by construction: the 60 Hz pump hardcodes wrapper kind 2 (execute only), item 0x01254808 sits in flag 3 (stamped through the NoMem out word), and the kind-1 re-arm and the F004 chain (SystemCmdInit, ProcessSeqMsg, ObjAvAdjCtrl) never ran in the 15 s window

- **Frontier ids:** F31 (row F31-H8, context). Continues E9663 and E9667.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9677`, `e9681`, `e9683`, `e9684`, `e9689`, `e9690`, `e9692` (R1) and `e9693`, `e9695`, `e9697`, `e9698` with run `e9696-g1` (R2). Working ids of a smaller local model; not material evidence. This record is the re-check by a second model.
- **Date:** 2026-12-10. **Scope:** offline: host disassembly of `cpapp-b.bin` (`a6700_disasm`, `a6700_refs`), the stored gate logs of `e9683-g1`, `e9689-g1`, `e9696-g1` and the `a6700_binsearch importers` census. No simulator run, no camera, USB, SD or `/dev/mem`.
- **Labels:** [O] observed, [O-neg] observed negative, [I] inference, [A] assumption, [U] unknown.
- **Identities:** `cpapp-b.bin` sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; AP tree `usr_full/`; runs on rung `f085-e81501`, window 81501..96501 (`e9683-g1`: 81501..83501), binary `f085-head-a87ceb01`.

## 1. Verdict

| # | Claim of the notes | Verdict |
|---|---|---|
| R1a | The per-frame pump `0x2137A4` hardcodes wrapper kind 2, so it can only select `execute` | **CONFIRMED** [O]; the immediate is `movs r2,#2` at `0x2137E6` (the notes quote `0x2137EA`, which is an `orr`) |
| R1b | The kind-1 wrapper is built only at `0x210C04` | **WEAKENED**: constructor `0x6E8906` has three call sites: `0x210C2C` (kind 1: `movs r2,#1` at `0x210C14`), `0x2137F2` (kind 2) and `0x6EAB6A` in fn `0x6EAB58` (kind register not set locally, no direct caller). The third site's kind is [U] |
| R1c | SetPath item `0x01254808` carries flag byte `+0x11` = 3 and is dropped by the state-1 readiness scan only by that byte | **CONFIRMED** [O]: `e9683-g1` G2 `r0 = 3` in all 120 frames, set-1 site `0x6E6BD2` 0 hits, skip target `0x6E6BD4` 120 hits; the compare is `cmp r0,#1` at `0x6E6D74` |
| R1d | The flag is "stamped unconditionally by PathProcessNoMem" | **WEAKENED**: the NoMem handler (`0x6D7A02`) writes `*out = 1` unconditionally (`movs r0,#1` `0x6D7ABC`, `str.w r0,[r8]` `0x6D7ABE`), but the byte is written by helper1 (`0x6E6EAA`) as 3 when `[sp+8] == 1` (`0x6E6F04` `cmp r0,#1`, `0x6E6F1E` `movs r1,#3`), else 2. "Since boot" is only bracketed: stamped before epoch 35000 (e9679), not shown at boot |
| R1e | The worker (kind 1) is armed only by SystemCmdInit `{0x2002,0xF004}` (`0x6ED1C4`) | **WEAKENED** to [I]: `0x6ED1C4` is the only site that builds the record `{0x2002, sub 1}` (`movs r0,#1` `0x6ED20C`, `strh.w` `0x6ED210..0x6ED21C`, factory call `0x6ED22C`), but the factory has 13 `bl 0x6EC726` accessor sites and several build records the notes leave [U] (`0x6E9F52`, `0x6EA020`, `0x6DA8BC`, the global record at `0x010B2600`), plus the unresolved kind at `0x6EAB6A` |
| R2a | In the 15 s window of `e9696-g1` nothing fired: SystemCmdInit execute, WaitQueue enqueue, `ProcessSeqMsg`, pin connect/send | **CONFIRMED** [O-neg] with live controls (below) |
| R2b | The AP libObj pin bridge `ObjAvAdjCtrl` is constructed by no AP boot path; the only creator is libMWF `ObjIf::CreateObject` via a monitor command | **PARTLY CONFIRMED**: `ObjAvAdjCtrl_Create` has 0 importers and 1 exporter (`lib/libObj.so`) in `usr_full` [O-neg]; the rest (dlsym path, the monitor command, no `libObj.so` in any DT_NEEDED, no object in the rung RAM at epoch 81501) is the notes' census, not re-run here [O from notes] |

## 2. R1 mechanism [O unless marked]

- Pump `0x2137A4` (WaitQueue vtable `0xD289CC` slot 4): `movs r2,#2` at `0x2137E6`, `bl 0x6E8906` at `0x2137F2` (wrapper ctor), then manager vcall. All 120 in-window execute hits of `e9689-g1` (`E9689_SETPATH_LR`) and `e9683-g1` are identical.
- State-1 readiness scan (`0x6E6D1C..0x6E6DD0`): three constant compares per queue item: category halfword `+0x20 == 0x2002` (`movw sl,#0x2002`), sub halfword `+0x22 == 1` and flag byte `+0x11 == 1` (`0x6E6D70 bl 0x6E8B0A`, `0x6E6D74 cmp r0,#1`). It is a whole-queue scan: the incoming message does not enter any operand. Item `0x01254808` passes the first two and fails the third.
- Sender record: SystemCmdInit execute `0x6ED1C4` builds three records, `{0x2002,0xF006}`, `{0x2002,0xF007}` and (`0x6ED20C..0x6ED22C`) `{0x2002, sub 1}` with len `0x14`, version/dispatch id `1`. Its own key getter (`0x6ED184`) is `{0x2002, 0xF004}`; the F004 request is built in a different function (`0x6ECACC`: `movw r0,#0x2002`, `movt r0,#0xf004`, factory call `0x6ECAE8`).
- [I] The item leaves only through a queue-side erase (`0x6EE848`, none inside `execute`); the SetPath family's own erase is in sibling `0x6E6A4A` (`0x6E6B00`).

## 3. R2 run facts [O]

`e9696-g1` (stop epoch 96501, verdict `reached`): CP `E9696_SYSCMDINIT_EXEC` (`0x6ED1C4`) 0, `E9696_ENQUEUE_KEYS` (`0x6EE93A`) 0, controls `E9696_CTL_SETPATH` 899 and `ctl_cp_sys_ev_notify` 1798; AP `E9696_MSG_HANDLER` (libObj `ProcessSeqMsg`) 0, `E9696_F004_SEND_SITE` 0, `E9696_CTL_PINCONNECT` 0, `E9696_PIN_SEND` 0, `E9696_PIN_DISCONNECT` 0, control `E9696_CTL_MEMCPY` (libObj `.text` runs) 704. So libObj executes in the window, but its pin bridge never woke and no item was enqueued.

## 4. Assumptions, failures, repeatability

- [A] The 15 s window from rung `f085-e81501` is representative of the idle state; any arm at epoch < 35000 is invisible to it.
- [U] Who drives the 60 Hz pump, the kind at `0x6EAB6A`, the id-filter that selects a SystemCmdInit item, the owner of descriptor table word `0xE8EAAC`.
- Repeat: `a6700_disasm disasm cp --addr 0x2137E0 --len 0x30`; `a6700_disasm xrefs cp 0x6E8906`; `a6700_disasm xrefs cp 0x6EC726`; `a6700_binsearch importers ObjAvAdjCtrl_Create`; gate logs in `~/a6700-runs/e9696-g1.gate.json`.

## 5. Next boundary

Whatever creates a SystemCmdInit command item after boot is unknown; a gated cold boot that covers epoch < 35000 (as in E9667) is the only way to see the original arm. For F31-H8 the kind-7 leg (E9671) is the nearer lever.

## 6. Provenance

Map claims C9328 to C9330 (`docs/map/sources/qemu-a6700.toml`); frontier row F31-H8 context.
