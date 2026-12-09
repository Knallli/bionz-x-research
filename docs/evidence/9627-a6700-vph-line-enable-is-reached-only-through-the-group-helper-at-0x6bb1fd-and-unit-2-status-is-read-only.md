# E9627 - the VPH_LINE enable is reached only through the group helper FUN_006bb1fc, its three callers are vtable methods that never run in the window, and no firmware store sets the unit-2 status bit

- **Date:** 2026-12-09. **Scope:** CP side only. Offline Capstone (`tools.research.a6700_disasm`, read-only), read-only Ghidra on the CP image (instance `ghidra-cp`, no save, no rename, no retype), and one log-only gate run from rung `e9590` (epoch 32900) to epoch 60000. No camera, USB, SD, `/dev/mem`, firmware write, tracked-file edit, or commit.
- **Labels:** [O] observed (CP bytes, Ghidra xref or a gate line); [I] inference; [A] assumption; [U] undetermined; [O-neg] zero hits in a stated window.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (SHA-256 `61b7fe5c...3559`); CP VA = file offset + `0x108000`. Gate binary `mtgst-e9607eq-fed95516`, rebind recipe of E9616.
- **Related:** E9626 (input 15 and the channel table; its section 5.1 and section 9 item 2 are corrected here), E9625 (sys-event 3 and row 3), E9598 (VPH sync INTIDs and the emulator's VPH pulse source), E9606 (mode-set status bit `0xF5410800` bit 28), E9587 and E9610 (VDF command executor family), E9211.
- **Notes (git-ignored, not tracked):** `artifacts/a6700-boot/analysis/notes/e9627/e9627_static.md`; gates `artifacts/a6700-boot/gates/e9630_cp_gates.txt`. The gate run was prepared under the E9627 notes and its run prefix is `e9630` (section 5); the prefix difference is a naming note only.

## 0. Corrections

1. [O] **`0x6BB230` is not a function entry.** It lies inside the `movt r1,#0x10c` at `0x6BB22E`. E9626 section 5.1 and section 9 item 2 used it as the name of the configuration routine. The real routine is the group helper `FUN_006bb1fc` (`push {r4,r5,r7,lr}` at `0x6BB1FC`, Thumb entry `0x6BB1FD`). Superseded in part by this record: E9626 (section 5.1 and section 9 item 2) and, for the table-dispatch reading, E9626 section 9 item 3.
2. [O] **E9626's "no direct caller" for the helper was wrong.** The offline xref scan ran on the wrong address. Ghidra `get_xrefs_to` on `0x6BB1FC` gives three direct calls, plus a tail branch inside the helper itself (section 1).
3. [O] **Dispatch is by vtable, not by a table at `0x6BB230`.** No pointer word to `0x6BB1FC` or `0x6BB1FD` exists in `cpapp-b.bin`, `cpImg.dat`, `mini_ldr.bin` or `loader_spi.bin` (byte scan). The three callers are reached through vtable slots (Ghidra DATA refs; section 3).

## 1. The helper chain [O]

`FUN_006bb1fc(n)`, with `n` = r0 = group index:

- calls `0x6D159A(n)`, `0x6CC50C(1)` and `0x6D15BC`; if the test passes, calls `0x6BB0F2(n, 0x12C)`;
- stores a flag at `0x10C4428 + 12*n + 4` (`movw r1,#0x4428; movt #0x10c`);
- calls `0x6CC5C8(n, table)` (group wrapper, which calls `0xB7D50C`), stores into `0x10C44A0`, then calls `0x6CC5E0(n, 0x10C44A0)` (wrapper, which calls `0xB81912`);
- tail-branches `b.w 0x6CC5F8`, which `bl`s `0xB818B2` (the VPH_LINE enable setter, E9626 section 5a), then `movne r0,#5` on failure.

So the VPH_LINE enable is reached from the three vtable methods through this helper. The reading "table-dispatched 0x6BB230" in E9626 was this same routine, mislabelled.

## 2. Unit-2 register map: which offsets the firmware touches [O]

Base table `0xD4E3EC` = `{0xF4830000, 0xF4840000, 0xF4850000}` (units 0, 1 and 2). The only literal reference to `0xF4850000` is the table entry `0xD4E3F4`; the image has no `movt #0xF485`. So every unit-2 MMIO access goes through the table. 76 code sites load `0xD4E3EC` (the `movw #0xE3EC` pattern). Decoded:

| offset from the unit base | access | where (VA) | meaning |
| --- | --- | --- | --- |
| `+0x04` | **read only** | `0x795642` (ISR status) | status word, set by the input pulse |
| `+0x08` | write (clear) | `0x795610` | clears status bits |
| `+0x0C`, `+0x10` | read-modify-write (enable) | `0x7955F0`, `0x795626` | channel enable |
| `+0x20..+0x3C` | address accessor family | `0x2710F0..0x271164` | latch words (ISR callback argument) |
| `+0x40..+0xDC` | address accessor family | `0x270E10..0x2710CE` | channel select (`+0x40+4k`) and input flag (`+0x60+4i`) |
| `+0xF4` | read (RTG status) | `0x79566E` | RTG |
| `+0xF8` | write `0x3FF` | `0x795652` | RTG init |
| `+0xFC` | write | `0x795680`, `0x79566E` | RTG clear |
| `+0x100` | write 0 | `0x795652` | RTG stop |
| `+0x110..+0x158` | address accessor family | `0x27118C..0x27130E` | RTG per-channel mode and delay |

- [O] Stores into the accessor families go through the returned pointer (`str [r0]`). The only caller of the select and flag family is the registration routine `0x795698` (E9626 section 5.1).
- [O] No store to `+0x04` (status) exists among the 76 sites. No software-set or trigger register was found among the decoded offsets.
- [O-neg] Offsets `+0x00`, `+0x14..+0x1C` and `+0x24..+0x3C` (apart from the latch accessors) have no decoded store among the table-using sites. A linear sweep of `0x795500..0x795A80` shows stores at `+0x0C`, `+0x10`, `+0x1C` and `+0x20`; that range also holds RAM entry records at `0x17059EC`, so those stores are ambiguous and are not counted as MMIO [U].

**Answer to the status question.** [I] Firmware has no register path that sets the unit-2 status bit for input 15. The status is set by hardware when the input pulses; firmware only reads and clears it. So input 15 is driven by SoC wiring, not by a firmware write, on the evidence available. The caveat is that a trigger at `+0x00` or `+0x14..+0x1C` would need a store that no decoded site makes [O-neg].

**Emulator comparison [O].** The emulator's `cp_vphs_event` sets status bits only from the model's own pulse source, and its status writes are the same set (`sony-a6700-cp.c` around line 2187). Nothing in the model drives input 15 (E9626).

## 3. Upstream of the helper [O, partial]

- The three callers are vtable methods: `FUN_006bef0a` (call at `0x6BEF1A`), `FUN_006c6872` (call at `0x6C688A`) and `FUN_006d0d2a` (call at `0x6D0E6C`). Each is a class method on a runtime instance.
- Slot holders [O, DATA refs]: `0x6BEF0B` at `0xD05110` and `0xD05E3C`; `0x6C6873` at `0xD05D68` and `0xD05DB0`; `0x6D0D2B` at `0xD07560`.
- The vtable base addresses have no direct data refs in Ghidra (the constructors use `movw/movt`, not data refs) [U]. The owner objects, the dispatchers and the message ids are not recoverable statically: the dispatch is a runtime virtual call (`ldr r2,[obj,#0x67C]`, `#0x684`, `#0x688`) [O].
- [I] The helper is an MTG/VPH group-enable executor, and the dispatcher that calls the vtable methods belongs to the VDF/MTG command executor family (E9587 and E9610). Not verified.

## 4. First unreached link (updated)

Chain: VPH_LINE enable `0xB818B2` <- tail `0x6CC5F8` <- helper `0x6BB1FD` <- one of three vtable methods (`0x6BEF0B`, `0x6C6873`, `0x6D0D2B`) <- runtime dispatch [O].

- `0xB818B2` has 0 hits in 32900 to 60000 (E9626 `g3`, and section 6 here).
- The gate run in section 5 records the helper entry (with its caller) and each caller's entry. The first of these with 0 hits is the first unreached link.
- Result: every link has 0 hits, so the first unreached link is the **runtime dispatch that would call any of the three vtable methods**. Whether those methods are invoked at all is not established by this run [U]. The run distinguishes only "none of the three callers is entered" from "a caller is entered and the branch stops before `0xB818B2`"; the first outcome holds.

## 5. Run (log only)

- Gates `artifacts/a6700-boot/gates/e9630_cp_gates.txt` (eight lines, at most four registers each). The launcher is the E9626 launcher with the gate file changed (E9211 applies to stop claims only).
- Rung `e9590` (epoch 32900), binary `mtgst-e9607eq-fed95516`, window to epoch 60000. No cold boot; no RAM or CPU setting changed.
- Run `e9630-g6` (WSL run root, not tracked): harness verdict `reached (exit 0)`, event epoch 60000, 0 of 10 checks failed, receipt `harness.json` in the run root. Gate-log file and effective gates file are in the same run root.

| gate | VA | hits (32900..60000) |
| --- | --- | --- |
| E9630_HELP (group helper entry) | `0x6BB1FC` | 0 [O-neg] |
| E9630_CALLA (caller `FUN_006bef0a`) | `0x6BEF0A` | 0 [O-neg] |
| E9630_CALLB (caller `FUN_006c6872`) | `0x6C6872` | 0 [O-neg] |
| E9630_CALLC (caller `FUN_006d0d2a`) | `0x6D0D2A` | 0 [O-neg] |
| E9630_TAIL (wrapper) | `0x6CC5F8` | 0 [O-neg] |
| E9630_SET (VPH_LINE enable) | `0xB818B2` | 0 [O-neg] |
| E9630_MTG (MTG group handler) | `0xB73530` | 0 [O-neg] |
| E9630_NOTIFY (stub notify) | `0x1E396C` | 813 [O] (same count as g1, E9626; the stub's notify path runs) |

- [O] The notify count matches E9626 `g1` exactly, so the extra gates did not disturb the run.
- [O] Result: none of the three direct callers of the helper runs in the window, so the VPH_LINE path is not entered.
- [O-neg] Negative results hold only for this window; they are gate observations and not a control result.

## 6. Not claimed

- No stop claim (E9211 not applicable), no success or failure of the mode set, and no root for input 15.
- The helper's caller chain above the vtable methods is not identified [U].

## 7. Next boundary

1. Static: name the functions that contain the vtable-call sites which read slots `+0x67C`, `+0x684` and `+0x688`, so that their entries can be gated with the return address.
2. Static: find the owner objects of the vtables at `0xD050E0` and `0xD05E0C` by a constructor search for `movw/movt` to those addresses [U].
3. One log-only gate run on those entries from rung `e9590` (needs its own go-ahead), then an observer-free control if a stop claim is made (E9211).
