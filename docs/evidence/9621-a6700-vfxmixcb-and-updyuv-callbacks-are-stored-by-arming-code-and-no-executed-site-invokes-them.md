# E9621 - the VfxmixCb, UpdYuv and second-family callbacks are stored by their arming code, and no executed site invokes the stored slots

- **Date:** 2026-12-09. **Scope:** CP side only. Static decode (Capstone, and Ghidra read-only with no save, rename or retype) and gate-only runs from rungs `e9590`, `e9594` and `e9605`, plus one observer-free control. No camera, USB, SD, `/dev/mem`, firmware or capture write; no emulator source edit; no commit.
- **Labels:** [O] observed (CP bytes, Ghidra xref, gate log line or control counter); [I] inference; [A] assumption; [U] undetermined; [O-neg] gate with 0 hits in a stated window.
- **Related:** E9620 (the stop this record examines; its section 5 names these callbacks), E9611 and E9612 (arming and the `0x0101` path), E9610 (local queue consumer), E9596 (callback senders), E9211 (observer-free control rule).
- **Note:** `artifacts/a6700-boot/analysis/notes/e9621/e9621_callback_invokers.md`; launchers `artifacts/a6700-boot/analysis/notes/e9621/launch*.sh`; gate files `artifacts/a6700-boot/gates/e9621_cp_gates.txt`, `e9621_sweep_gates.txt`, `e9621s_cp_gates.txt`.

## 1. Question, inputs, tools and policy

**Question.** E9620 left the `0x0119` record parked in DevPanel pool entry `0x1239720` (subsystem `0x1239438`), released only by a second message on queue `0x90590819`. The candidate senders are the VfxmixCb (`FUN_001FB948`, VFXMIX object `+0x2C`) and the UpdYuv callbacks (`FUN_001F7144`, record `+0x88`; second family `FUN_001F7394`). Find (1) the code that invokes them and the root of that chain, and (2) the first link that is not reached in the window.

**Inputs.** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; CP VA = file offset + `0x108000`. Binary `mtgst-e9607eq-fed95516` (SHA-256 `fed95516...`) for the gated runs. The rung `e9590` is epoch 32900; `e9594` is epoch 34000.

**Tools.** `python -m tools.research.a6700_disasm disasm` and `xrefs` (Capstone, read-only); Ghidra MCP on `cpapp-b.bin` (`get_xrefs_to`, `get_functions`; read only); a read-only pattern scan for `ldr.w Rt,[Rn,#0x2C|#0x88]` followed by `blx Rt` within 12 instructions. The scan script is not kept in the record.

**Policy.** The gated runs used log-only plugin gates. The control had no gates and no plugin (E9211). Absence claims in this record are gate observations; a control with no gates cannot show absence.

## 2. Result and stop point [O]

1. **Stored, not called.** The three callbacks are written by the code that arms them, and nothing in the window calls the stored slots:
   - VfxmixCb `0x1FB949` is written once, at `0x6C70CA` (`str r1,[r0,#0x2c]`) in `FUN_006C70A6`, into the VFXMIX object `0x016E8274` (vptr `0xD0604C`). `FUN_006C70A6` is an init-table entry (E9596).
   - UpdYuv `0x1F7145` is written once, at `0x6BBC3C` (`str.w r0,[r5,#0x88]`) in `FUN_006BBBDE`; `r5` is the stack record S built by `FUN_001F6CBC` (E9611, E9612).
   - The second family `0x1F7395` is written at `0x1F72E0` and `0x1F72F4` in `FUN_001F71FC` (frame `sp+0x48`, handed to `0x6CCD44`). It stores the caller's callback `r3` if non-zero, else `0x1F7395`.
2. **Invokers not found.** The sweep of 82 unique-signature load-and-call sites fires only `0x6E6BB8` (a vtable call to `0x6EB6A2`, 93 hits). That is not a callback. The VfxmixCb `r2` parameter is a u16 `p` that is forwarded to `0x6BCB36` (queue `0x90590819`, type `0x39`).
3. **The VFXMIX pointer is held in a subsystem context.** `FUN_006C6FC2` (vt[2] of object `0x01239428`, vptr `0xD06024`) calls `FUN_006D05BC` with `ctx = this+0x4490`, which stores the VFXMIX pointer at `*(ctx+8)+0x6F08`. Its reader is the accessor `0x6D05B2` (`ldr r0,[r0,#8]; movw r1,#0x6F08; ldr r0,[r0,r1]; bx lr`). The accessor is reached only through a data table at `0xD07330..0xD07370` that no code references (no `movw`/`movt`, literal or vptr). Owner [U].
4. **First unreached link (executed windows, e9590 and e9594):**
   - VfxmixCb branch: the accessor `0x6D05B2` has 0 hits in three runs. The arming sites `0x6C6FC2` and `0x6D05BC` also have 0 hits; they are presumed to run at boot, before the rung [I]. The invoker has 0 hits.
   - UpdYuv branch: the DevCmd dispatch `0x6C18FE` / `0x6C4B92` into `0x1F6CBC` has 0 hits (E9612 shows that the `0x0101` request does not reach them).
   - Second family: the DevPanel execute handler `0x6C746A` (vt[5] of `0xD06140`) has 0 hits (E9620), and its installer `0x1F71FC` with all four call sites has 0 hits.
5. **Not driven by the VPH sync path that the model runs.** The INTID `0xC6` ISR `0xBC72AA` fires (92 hits in e9590, 59 in e9594), the local queue send `0x6B0AEE` fires (186 and 116), and `0xBAD900` reads the state word (93 hits). None of them leads to `0x1FB948`, `0x1F7144`, `0x1F7394`, `0x6BBBDE`, `0x6CC978` or `0x6CCD44`. The only link from the local queue is a trace-ring writer (E9610).
6. **[I] The hardware contract is not identified.** No executed site reads a VPH register that would feed the invoker, and the invoker itself is not found. No model is proposed, and `sony-a6700-cp.c` is unchanged.

**Stop claim:** none. This record makes no stop claim.

## 3. Static chain (invokers [U])

### 3.1 VfxmixCb (`+0x2C`)

| step | address | evidence |
| --- | --- | --- |
| VFXMIX object `0x016E8274`, vptr `0xD0604C` | `FUN_006C70A6` (`0x6C70AA..0x6C70C0`) | [O] `movw/movt r0,#0x8274/0x16E`; `str r1,[r0]` with `r1 = 0xD06044+8` |
| VfxmixCb value `0x1FB949` stored at `+0x2C` | `0x6C70C2` materialises, `0x6C70CA` stores | [O] only xref of `0x1FB949` (image index and Ghidra DATA xref) |
| VFXMIX object getter, returns `0x016E8274` | `FUN_006C7072` (`0x6C7072`) | [O] `movw/movt r0`; `bx lr`; only caller `FUN_006C6FC2` at `0x6C7006` |
| registration into the subsystem context | `FUN_006C6FC2` (vt[2] of vptr `0xD06024`) calls the getter (`0x6C7006`) and `FUN_006D05BC` (`0x6C700E`) with `r0 = this+0x4490` | [O] Ghidra DATA xref `0xD0602C -> 0x6C6FC3`; `0x6C6FF8` `add r4,#0x4490` |
| store of the VFXMIX pointer | `FUN_006D05BC`: `ldr r0,[r0,#8]; movw r2,#0x6F08; str r1,[r0,r2]` | [O] |
| reader | `0x6D05B2`: `ldr r0,[r0,#8]; movw r1,#0x6F08; ldr r0,[r0,r1]; bx lr` | [O] |
| reader table | `0xD07330..0xD0736C`: `0xD07340` = `0x6D05A9` (setter `0x6F04`), `0xD07344` = `0x6D05B3` (getter `0x6F08`), `0xD07348` = `0x6D05BD` (setter `0x6F08`), `0xD0734C` = `0x6D05C7` (getter `0x6F0C`) | [O] words; the table has no code reference [O] |
| other registrants | `FUN_006C6520` and `FUN_006C51E8` call `FUN_006D05BC` / `FUN_006D0620` (`0x6F74`) | [O] Ghidra callee lists |
| VfxmixCb body | `0x1FB948`: `mov r4,r2`; `movw/movt r0,#0x819/0x9059`; `mov r1,r4`; `b.w 0x6BCB36` | [O] |

**Invoker of `[VFXMIX+0x2C]`: [U].** It would need the VFXMIX pointer (through the accessor table or another path), load `+0x2C`, set `r2 = p` and call. No such site runs in any gated window (section 4).

### 3.2 UpdYuv (`+0x88`, stack record S)

| step | address | evidence |
| --- | --- | --- |
| record S built | `FUN_001F6CBC` (`0x1F6CBC`), `add r5,sp,#0x10` (`0x1F6D0A`) | [O] E9611 |
| store of `0x1F7145` at `S+0x88` | `FUN_006BBBDE` (`0x6BBC34` materialises, `0x6BBC3C` stores), async branch only | [O] Ghidra DATA xref `0x6BBC3C` |
| submit | `FUN_006CC978` (`0x6CC978`): if `S+0x88 != 0`, `BA500E(S)`; otherwise copies S and stores the stub `0x6CC95B` at the copy's `+0x88` (`0x6CC9CC`), then `BA500E(copy)` | [O] disassembly |
| `BA500E` | predicates `BB744A`, `BB7456`, `BAD900` (state word `0x02268C2C`); returns 1 (`BAD900 == 0`) or logs and returns 0; **does not queue or call `+0x88`** | [O] `0xBA500E..0xBA504A` |
| stub `0x6CC95B` | the value written into the copy's `+0x88` when S had no callback | [O] stored at `0x6CC9CC`; body not decoded [U] |

**Invoker of record `+0x88`: [U].** Submission does not call it. A later consumer must, and none was reached.

### 3.3 Second family (`0x1F7395`, frame `sp+0x48`)

| step | address | evidence |
| --- | --- | --- |
| installer | `FUN_001F71FC` (`0x1F71FC`, 350 bytes) | [O] disassembly |
| value | `0x1F72E0` materialises `0x1F7395`; `cmp r3,#0; moveq r0,r3`; `str r0,[sp,#0x48]` (`0x1F72F4`) | [O] |
| submit | `bl 0x6CCD44` (`0x1F72FC`) with `r0 = sp+0x10` | [O] |
| callers (Ghidra) | `FUN_006BF5A0` (call `0x6BF662`), `FUN_006C35AA` (call `0x6C35F2`), `FUN_006C746A` (call `0x6C7660`, the DevPanel execute handler vt[5]); a fourth call site `0x6C0500` | [O] Ghidra callers and E9612 call-site gates |
| `0x6CCD44` | builds a 0x40-byte record and calls vt[0] of its object argument (`ldr r1,[r0]; ldr r2,[r1]; blx r2`) on one branch; the `BA525A` predicate on the other | [O] disassembly |

The DevPanel handler `0x6C746A` is the root of this family. E9620 shows that the `0x0119` record never takes its execute arm (kind 2, reply path), so this root is not reached.

### 3.4 Sync side [O] (from E9596, E9610, E9611 and this run)

- `0xBC72AA` (INTID `0xC6`, VPH sync) and `0xBC7370` (INTID `0xC5`) post VDF events through `0x6B0A96` and send to local queue `0x008F013A` (`0x6B0AEE`).
- The consumer of `0x008F013A` is the task loop `0x55BBA4` -> dispatcher `0x55B044` -> id-2 handler `0x55C2FC`. That handler writes a 16-byte trace record and calls no callback (E9610).

## 4. Runs and gates

Run directories are in the WSL run root (not tracked). The harness writes names with the run prefix doubled, so `e9621-a1` is the directory `e9621-e9621-a1`.

| run | rung | gates | result | notes |
| --- | --- | --- | --- | --- |
| `e9621-e9621-a1` | e9590 | `e9621_cp_gates.txt` (E9620 set plus 11 E9621 gates) | reached 36000; harness 0 of 10 failed | [O] chain gates in section 4.2 |
| `e9621-e9621-ctl` | e9590 | none (observer-free control, E9211) | reached 36000; 0 of 10 failed | [O] bridge counters identical to a1 (bells 458, frames 1373, peer pulls 259, reads 199, writes 457, decisions 176); the decision order differs (plugin-dependent ordering, not a count change) |
| `e9621-e9621-b2` | e9594 (LEGACY `f81609a0...`) | `e9621_cp_gates.txt` | reached 36000; 0 of 10 failed | [O] state differs from e9590: ISR `0xBC72AA` 59 hits, `0x6B0AEE` 116 |
| `e9621s-sw2` | e9590 | `e9621s_cp_gates.txt` (E9621 set plus 82 indirect-call gates) | reached 36000; 0 of 10 failed | [O] only `0x6E6BB8` fires (93 hits, `r1 = 0x6EB6A3`) |
| `e9621-sw1` | e9590 | 13-register `regs=` list | **refused** by the plugin (`bad regs=`) | not evidence; fixed by `regs<=5` and rerun as `sw2` |
| `e9621-b1` | e9594 | rebind lists copied from the e9590 recipe; LEGACY hash was a placeholder | **refused** (rebind tokens, `cp-link-icdt-dma`) | not evidence; `launch_e9594.sh` fixed (lists dropped, hash substituted), then `b2` |
| `e9621-c1` | e9605 | rebind hash copied from the e9590 recipe (wrong for e9605) | **refused** (QEMU and AP identity mismatch) | not evidence |
| `e9621-c2` | e9605 (LEGACY `b33b399a...`) | E9621 set | **harness error** about 2 s after the pair load | not evidence; the e9605 rung is unusable from this launcher |

### 4.1 Launchers

`launch.sh`, `launch_ctl.sh`, `launch_e9594.sh`, `launch_e9605.sh` and `launch_sweep.sh` in `artifacts/a6700-boot/analysis/notes/e9621/`. Every run used the same binary, the rebind recipe of E9616, and no RAM or CPU setting change.

### 4.2 Gate results (e9590 `a1`, e9594 `b2`, sweep `sw2`)

| gate | address | a1 | b2 | sw2 | reading |
| --- | --- | ---: | ---: | ---: | --- |
| VfxmixCb entry | `0x1FB950` | 0 | 0 | 0 | [O] callback not run |
| UpdYuv entry | `0x1F7144` | 0 | 0 | 0 | [O] not run |
| 0x39 sender | `0x6BCB36` | 0 | - | - | [O] no send from VfxmixCb |
| VPH ISR INTID `0xC6` | `0xBC72AA` | 92 | 59 | 92 | [O] sync path live |
| local queue send | `0x6B0AEE` | 186 | 116 | 186 | [O] queue live; consumer trace-only (E9610) |
| state-word read | `0xBAD900` | 93 | - | - | [O] state word read from elsewhere |
| UpdYuv arming (`1f6cbc`, `6cc978`, `6bbbde`, `1f71fc`, `1f7394`, call sites) | various | 0 | - | - | [O] arming not in the window |
| DevPanel execute `0x6C746A` | `0x6C746A` | 0 | - | - | [O] the 0x0119 execute does not run |
| VFXMIX getter `0x6D05B2` | `0x6D05B2` | 0 | 0 | 0 | [O] VFXMIX pointer not read in the window |
| VFXMIX setters `0x6D05BC`, `0x6D0620`, `0x6D05A8` | - | 0 | 0 | 0 | [O] registration not in the window |
| `0x6C6FC2` (vt[2] arming), `0x6C7072`, `0x6C6520`, `0x6C51E8` | - | 0 | 0 | 0 | [O] not in the window; presumed boot [I] |
| `0x6CCD44` (second submit) | `0x6CCD44` | 0 | 0 | 0 | [O] not run |
| `0x6BF5A0` (caller of `0x1F71FC`) | `0x6BF5A0` | 0 | - | - | [O] |
| sweep (82 sites) | section 4.3 | - | - | 1 of 82 fires (`0x6E6BB8`) | [O] |

Gate correction: the gate `E9621_CP_6C34E2` was placed on a function that is not a caller of `0x1F71FC`. The real caller is `FUN_006C35AA`, covered by the E9612 call-site gate `0x6C35F2` (0 hits). The `6C34E2` line is uninformative and is not cited.

### 4.3 Sweep detail

- Pattern: `ldr.w Rt,[Rn,#0x2C|#0x88]` followed by `blx Rt` within 12 instructions, with no redefinition of `Rt` in between. There were 113 candidate loads, 82 `blx` sites with unique 16-byte signatures (gated), and 31 candidate instances with non-unique signatures (skipped; 11 signatures, from the E9610 list).
- Result: only `0x6E6BB8` fires (93 hits). Its target `r1 = 0x6EB6A3` (Thumb of `0x6EB6A2`) is loaded from a vtable slot (`ldr r0,[r5]; ldr.w r1,[r0,#0x88]`, E9610), not from a data slot. It is not a callback, as E9610 also concluded.
- Gaps: non-adjacent pairs (more than 12 instructions apart) and the 31 non-unique sites are not sampled.

### 4.4 Observer-free check

The control `e9621-e9621-ctl` (no gates) reaches 36000 and matches the gated `a1` counter for counter (section 4). So the reached-epoch and write-stream claims are observer-free. The absence claims (a callback is not reached) are gate-log results only, because the control has no gate to observe absence.

## 5. Verdicts and corrections

- **Chain (root to callback): not closed.** Each callback has one arming store and no executed invoker.
  - VfxmixCb: init arming (`0x6C70A6`) -> subsystem registration (`0x6C6FC2` -> `0x6D05BC`) -> pointer slot `ctx+8+0x6F08` -> accessor `0x6D05B2` (table owner [U]) -> invoker [U] -> `0x1FB948` -> `0x6BCB36` (queue `0x90590819`).
  - UpdYuv `+0x88`: DevCmd UpdYuv objects (vtables `0xD055F8` and `0xD05818`, E9612) -> `0x1F6CBC` -> `0x6BBBDE` -> `0x6CC978` -> `BA500E` -> consumer [U] -> `0x1F7144`.
  - Second family: DevPanel execute `0x6C746A` (vt[5], E9620) -> `0x1F71FC` -> `0x6CCD44` -> consumer [U] -> `0x1F7394`.
- **First unreached link:** the accessor read `0x6D05B2` for VfxmixCb; the DevCmd dispatch `0x6C18FE` / `0x6C4B92` for UpdYuv; the DevPanel execute `0x6C746A` for the second family. All three have 0 hits in every executed window.
- **Hardware event that drives the chain:** not identified. The only executed hardware-side input is the VPH sync ISR (INTID `0xC6`, `0xBC72AA`), and it does not reach a callback (E9610).
- **Corrections to E9620 in this record:** none to the E9620 stop point. E9620 section 5 asked for the invokers of the callbacks; this record found none executed. The walker-site reading of E9620 sections 2.2 and 3.2 is examined in E9623.

## 6. Limits and hardware model status

- [U] The owner of the accessor table `0xD07330..0xD0736C` (no code reference, no `movw/movt` or literal).
- [U] The invoker of record `+0x88` (`0x6CC978` / `BA500E` consumer) and of the `0x6CCD44` record. `BA500E` only gates; no consumer of the 0x98-byte record was found.
- [U] Whether the VFXMIX registration (`0x6C6FC2`, `0x6D05BC`) happens before the rung. A gated run from rung `e9575-e32500` was not made.
- [U] The 31 non-unique sweep sites (11 signatures) and the non-adjacent pairs.
- The gate-only absence claims are [I] until an observer-free probe of the sweep and walker entry points is run (E9211). The write-stream claims are observer-free through the control.
- **Hardware model: none proposed.** The event and the register are not identified, so a model would be invented. `sony-a6700-cp.c` is unchanged. The VPH sub-pages `0xF42A1000..0xF42AE000` are a candidate input only [A]: no executed site reads them.

## 7. Next boundary (as of this record)

1. Decode the owner of the accessor table `0xD07330..0xD0736C`, then gate the accessor's caller once the owner is known.
2. Decode the consumer of the 0x98-byte record that `BA500E` would feed, and the invoker of `0x6CCD44`'s record.
3. Gated run from rung `e9575-e32500` with the E9621 set, to 33000, to test whether the VFXMIX registration precedes the rung (about 60 s; outside this brief's rung list).
4. The 31 non-unique sweep sites, with a longer window and register tracking.

Items 1 and 2 were followed in E9623 (the release walker and the DevPanel release path) and E9624 and E9625 (the tick fan-out and the sys-event sources).

**Prior notes:** E9596, E9610, E9611, E9612, E9620; the E9211 control rule.
