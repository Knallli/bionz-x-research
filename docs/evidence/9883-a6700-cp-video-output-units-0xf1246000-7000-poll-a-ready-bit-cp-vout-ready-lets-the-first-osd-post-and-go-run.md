# E9883 - the video output units `0xF1246000` / `0xF1247000` had a polled ready bit that the `cp.unmapped` catch-all read as 0; the default-on model `cp-vout-ready` lets EVF channel 2 reach state 4, the AP panel-out execute and the first OSD post and GO in the co-sim cold path (cold run `gate-e9883-cold`)

**Date:** 2026-12-12 · **Round:** E9883 (follow-up of E9882) · **Type:** static decode of `cpapp-b.bin`, one hardware model (emulators `3e53b79`), one gated cold run of 60000 epochs; no camera access, no probe.

Labels: [O] observed, [I] inferred, [A] chosen, [U] unknown.

Id note: `knowledge_map next-ids` printed E9884 (highest record E9882, highest notes folder E9883); this record uses **E9883**, the id of its working notes `notes/e9883/evf-channel2.md`, `f481-driver.md` and `run-gate-e9883-cold.md` (git-ignored), which had no record file.

## Inputs and tools

- CP image `cpapp-b.bin` (Ghidra VA = file offset + `0x108000`, Thumb); rung `e9882c-e2300` and run `gate-e9882-cold` for the static side (`a6700_trace mmio`, `a6700_trace callers`, `never-ran`); typed C of the named functions from the derived Ghidra (`notes/e9883/decomp/`).
- Run `gate-e9883-cold`: binary `e9883-vout-ready-c5911a99` (sha256 `c5911a99eb1627afafc3255a39fe351c36e7e609c242734f032ab432d924f17e`), emulators `3e53b79` (`cp-vout-ready`) on `c381ddc` (`cp-disp-latch`) and `d39046a` (`timebase-boundary`); tree not dirty; private tree `e9864-bell-line/qemu-11.1.4`. Gate plugin sha256 `22b50fd857a085246f6a69097a683f1dfa8f99ac9b364cbec532244b62b47f77` (identical to the e9874 plugin).
- Preset `e9883-head` (new, `tools/research/a6700_gate_run.py`): CP Backup `ms-lg-ring`, `bonobo.bin` preloaded at CP PA `0x09108000`, CP options `cp-vph-pnl-frame cp-camv-sync cp-mtg-ref-tick cp-sio-window cp-sio-xfer cp-sio-peer-bonobo`; default-on `cp-disp-latch` and `cp-vout-ready`.
- Command: cold launch (`--cold`), stop epoch 60000, `--save-tag e9883c --save-from 2000 --save-every 2000 --save-keep 30`, rungs into the store through `A6700_PAIR_ROOT`; no `--trace` (gates only). CP gates: 164 gates (`scripts/gate-e9883-cold.cp_gates.txt`); AP gates: 12 (the e9879 set). `--dry-run` passed.

## 1 What blocked EVF channel 2 [O]

1. The state pair (`+0x6C` = cac, `+0x70` = cb0) of the DDS channel record `0x02268C40 + ch*0xA8` gates the vph_dds notification `0x30000001 {4}`: `0xBADF48` (poll task `0x54F828` -> `0xBA8852`) posts payload 4 only when cac == 4 and cb0 == 3, payload 3 when cac >= 3 and cb0 == 2. Channel 2 in rung `e9882c-e2300`: present 1, type byte `+0x64` = 8, target `+0x68` = 4, cac = 1, cb0 = 1.
2. cac is stepped by `0xBADB50` (called by `0xBAD9A0`, `0xBA5F06`, the VPH frame apply `0xBCC2C2`, once per frame for every present channel). For type byte 8/0x10/0x18 it calls `0x54676C`; cac 1 with present 1 calls `0x546A18`, which loops on the global state word `0x02268F80` (`0x02268F84` for type 0x10): 1 -> step 1 -> 3 -> step 2 -> 5 -> step 3 -> 7 -> `0xBAE05A(ch,.,2,1,1)` (cac := 2). The transition table is at `0xE7A370` (read by `0xBAEC86`): the global takes the even value while a step runs and the odd fallback when `0xBAAA98` returns 0.
3. The rung shows `0x02268F80` = 4: step 2 was issued and failed. `0xBAAA98(step, ch)` sends a synchronous request through `0x7231A6` -> `0x23160C`; for step 2 it calls `0x72367A(type)`, which returns 4 when `0x724028(type)` fails.
4. `0x724028` is the **video output unit enable**: `+0x000 |= 1`, 2-tick delay, `+0x000 |= 2`, then up to 10 reads of `+0x010` (unit 1 `0xF1246010`, unit 2 `0xF1247010`, 10 ticks apart) until bit 0 is set; success: 0x51 ticks, `+0x00C |= 0x2000000`, return 0; after 10 reads it logs and returns 4. Type byte 8 selects unit 1, type 0x10 unit 2, mode 3 both. Which unit feeds the viewfinder and which the panel is not named by any string [U].
5. Run data (`a6700_trace mmio --run gate-e9882-cold --range 0xF1246000-0xF1248000`): `0xF1246010` R10 W0 last read 0, `0xF1247010` R10, `0xF1246000` R3 W3; all on the `cp.unmapped` catch-all (reads 0, never stops). The pages were not in the `cp-reg-store` list and no INVENTORY row named them; `cpmap_query 0xF1246000` reports "polled no" (the detector missed the `ldr r0,[r0,#0x10]` loop).
6. Nothing in the chain touches a GPIO, I2C or SIO device, an eye sensor or a monitor-position input; only MMIO on the two pages, the SCU `0xF1388004/008/304/308` and timer waits. No "EVF versus panel" input is needed for this blocker; nothing is forced.
7. Consequence chain [I]: step 2 fails -> `0x546A18` returns 1 at the default case (global 4) -> cac stays 1 -> `0xBADF48` never sees (4, 3) -> no `{4}` -> EVF task `0x2C` stays in `wai_flg` flag `0xD` pattern `0x8` (E9882).

## 2 Model `cp-vout-ready` (emulators `3e53b79`) [firmware-derived except the ready condition]

- [A] The ready condition: `+0x010` bit 0 reads 1 once `+0x000` has bits 0 and 1 set (`(+0x000 & 3) == 3`), else 0. Both pages are plain storage otherwise. Default on; `=off` restores the catch-all; layout-neutral by `a6700-layout-src`, the two pages exist and are snapshotted only with the option on. Exit lines `a6700-cp-vout-ready: +0x010 polls ...` and `a6700-cp-disp-latch: accepted start pulses N`.
- [O] Contract from `0x724028`, `0x7241B0`, `0x723D28`, `0x231368`: enable as above; disable (`0x7241B0`) clears the `+0x004` field and bit 5, `+0x000 &= ~3`, `+0x00C &= ~0x2000000`; no other polled bit (`0x723D28`, `0x231368`, `0x72424A`, `0x72427A` read `+0x010` only for the log).
- Hand trace of the firmware sequence against the model (playbook 8.2): step 1 leaves `+0x000` = 0; step 2 writes 1 then 3; the first `+0x010` read gives 1; return 0, `0x016EF408` = 3 [O/I].
- Siblings: none (`rg` over `qemu-a6400`, `qemu-a7c`, `qemu-a7rm3a`, `src/a6400/devices` and the GPL tree found no hit for `1246000`/`1247000`) [O-neg].

## 3 The run `gate-e9883-cold` [O]

Prediction written before the run (notes `run-gate-e9883-cold.md`) against outcome:

| prediction | outcome |
|---|---|
| `0x724028` returns 0 (`VOUT_ENABLE` x1, `VOUT_READY` r4 = 1 x1, `VOUT_TIMEOUT` 0) | confirmed; rung `e4000`: channel 2 cac 4, cb0 4, `0x02268F80` = 7 |
| health gates 0 | abort `0x625C00` and monitor `0x5F4E74`: 0 hits; 30 healthy rungs `e9883c-e2000..e60000` |
| boot panel-out as in e9882 | confirmed and more: Execute `0x1F2838` x10, sequencer `0x1F98C8` x14, `SetOutSel` x10 (values 5, 0, 4, 0x100, 0x200, 1) |
| `SetOsdLayout` accepted only if the out-select word is no longer 5 | accepted: `0x6BF5EE` x1 (r1 `0x100`) at about epoch 30379 |
| OSD builder, post, GO: 0 unless accepted | builder `0x1F71FC` x2; **OSD post `0xBA525A` x1 (about epoch 35320) and GO `0xB44A36` x1 (about 35353), both 0 in e9874: first time in the co-sim cold path** |
| saturation persists (no B2 model) | confirmed: CP budget 18 % to epoch 30001, 96 % at 35001, 100 % from 40001 to 55001 |

Also [O]: 573 s wall (6.8 to 12.1 ms per epoch, no trace plugin); AP uart 413 lines (e9874: 411), reaches `rep_shooting`; AP `vdf_update_yuv` (`E9874_AP_UPDATE_YUV`) and brightness setup (`E9874_AP_DSETUP_BRIGHT`) 0 hits; channel 2 is shut down again later (steps 2 to 4, `VOUT_STOP` about epoch 36722), rung `e60000` shows present 0. Pinned rung: `e9883c-e32000`.

The lineage includes the opt-in options `cp-sio-xfer` and `cp-sio-peer-bonobo` (and the other preset options): **the default path does not reach this**.

## 4 The B2 driver (CP saturation, F31-H37): decoded, not solved [O/I/U]

- [O] `0xBE6714` is the worker loop of a layered transfer engine (request list at +0x14, current item index +0x4, mutex +0x30). Per item `0xBE6848` dispatches on the request type word through the 15-entry handler table `0xE7F80C`; `0x583B08` maps the handler result to a state (0/2 done, 1 pending, 3 retry up to 0x14 times with a 20000-tick timer, negative error, 4 failed); `0xBE72B8` writes a 6-byte trace record. Counts in `gate-e9874-cold`: handler `0xBE6902` (type 0) x129383 from epoch ~422, handler `0xBE7144` (type 12) x8378 from ~329.
- [O] The page `0xF4810000` is reached only through the bulk register service `0xBEF4D8` (read list) / `0xBEF59A` (write list), called from the class methods `0xBE59E6` / `0xBE5A3A` (vtable `0xE7F7E0` slots 7, 8) and the register worker `0xBEF226`; items are `{width kind, word index, count}` with copy helpers chosen by the table `0xE81B50`. This is why no static instruction names `0xF4810094`.
- [O] Traffic over 60000 epochs: `+0x180` R21557 W21557, `+0x094` R21557 W0 (always 0), `+0x098` W21557 (1), `+0x09C` W28743, `+0x0A0` W28743, `+0x0B0` W14372, `+0x044` W14371, `+0x184` W14371, `+0x048`/`+0x04C`/`+0x0A4`/`+0x0AC` W7186 each; counts are 4:3:2:1 in units of 7186; all reads are byte loads through `0xBEF618`.
- [I] `+0x094` is read once per `+0x098` write; its rate (0.72 per ms) is far below the worker loop (about 10 per ms), so the page is not what keeps the CP busy; the worker loop is.
- [U] Which `+0x094` bit means done and what `+0x098 = 1` starts: not decoded; no sibling or vendor source (`rg` over the same trees and GPL `drivers/udif`, `include`). Nothing is modelled for it (no firmware-derived contract; a returning-ready stand-in would be a default-on success reply without a contract). `UIPCSender::send_sync` (`0x222ED0`) fails at `0xBCFBBC` and logs `'UIPCSender::osal_snd_sync_msg fail.'`; which queue and whether it is a consequence of the worker is [U].
- The late-dispatch and `E9883_F481_*` gates were in the gate file, but this record reports only the counts above; the late request type words are not decoded here [U].

## Assumptions, failures, limits

- [A] The ready condition of `cp-vout-ready`; if another bit of `+0x010` is tested later it shows as a new poll. One run, no repeat. A scanout counter was not in the run, so no draw count exists. Channel 2's type byte 8 came from a rung of the previous lineage; the new boot's value was not read separately [U]; the model covers both units.
- `E9882_PEI_COMP` and the AP gates were not compared line by line against e9874 beyond the counts above.

## Supersedes

- Contract `docs/a6700-cp/cp-map/contracts/f1247000-disp-pair.md` section (e), "There is no wait on this page" (dated correction added there): `0x724028` polls `+0x010` bit 0. The E9602 sentences "`+0x010` dump-only" and "No polls, no interrupts" for this pair carry the same correction.
- E9882 "next boundary" item 1 (EVF notification `{4}`): resolved by the model.

## Next boundary

1. After one OSD post and one GO the AP never calls `vdf_update_yuv` or brightness setup and no scanout draw is shown (F31-H38): add a scanout tap or counter to the next run, gate the AP sequence that follows `sequence_display_setup`, and find what the AP waits for after the GO.
2. F31-H37: decode the descriptors of the callers of `0xBE59E6` / `0xBE5A3A` to name the `+0x094` bit and the writer of `+0x098`; the late dispatch records classify retry storm versus periodic work.
