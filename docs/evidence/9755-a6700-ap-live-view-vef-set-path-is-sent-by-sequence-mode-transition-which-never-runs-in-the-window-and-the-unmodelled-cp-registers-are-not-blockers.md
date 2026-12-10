# E9755 — The AP sender of the live-view VEF SetPath is `model::sequence_mode_transition`, which does not run at f085-e81501 (run e9754-g1); the unmodelled CP registers 0xF4810xxx, 0xF12500C0 and 0xF100F014/0xF1010014 are not blockers

- **Frontier ids:** F31 (row F31-H9 updated, new rows F31-H10 and F31-H11). Continues E9750.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/` folders `e9749`, `p9748`, `p9750`, `p9751`, `p9752`, `p9753`, `e9754`. Working ids, not material evidence; this record consolidates them. Notes `p9756` (constructor and vtable of `sequence_mode_transition`) arrived during writing and are included (C9362).
- **Date:** 2026-12-10. **Scope:** offline static decoding of `cpapp-b.bin` and `appFw.so` (2.00), one stored finding run (log-only gates, no gdbstub), and one stored rung RAM read. No camera, USB, SD or `/dev/mem`. Ghidra ports read-only.
- **Labels:** [O] observed, [O-neg] observed negative (scope stated), [I] inference, [A] assumption, [U] unknown.
- **Identities:** CP `cpapp-b.bin` (Ghidra VA = file offset + 0x108000, sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`). AP `appFw.so` 2.00 (sha256 `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3`); **Ghidra VA = ELF VA + 0x100000 = file offset + 0x100000**.
- **Run `e9754-g1`:** rung `f085-e81501`, preset `f085-head`, `--cp-opt cp-vph-pnl-frame=on`, `--epoch 84000 --budget 85`; the same command as `e9748-g1` (E9750) plus `--gates-ap artifacts/a6700-boot/gates/e9754_ap_gates.txt`. CP gate file `artifacts/a6700-boot/gates/e9748_cp_gates.txt` sha256 `00d149de10c25ffd34545974e1f60856aafca997eb01c4756c1ef759be0d13bd`; AP gate file `e9754_ap_gates.txt` sha256 `7c7b6245327b5abb0eaabd52150b5cd78e48c8ea977e10527977a477fb993b46` (both local, git-ignored). Run store: the WSL run directory `a6700-runs/e9754-g1`, summary `e9754-g1.gate.json` (read by the persister; the counts below are from that summary).

## 1. Corrections to E9749 and E9750 [O]

1. **A second `Request` call exists.** ReceiverTaskFunc `0x1BBDD8` calls `bbcon_api_businessif::Request` `0x1C2204` at **`0x1BBFA0`** with **r3 = 1** (`ldr r0,[sp,#0xc]; mov r1,sl; movs r2,#0; movs r3,#1; bl 0x1C2204` at `0x1BBF98..0x1BBFA0`, then `b 0x1BC30E`). Disassembly re-read with `a6700_disasm`. The E9750 caveat "both `0x1BBEEA` call sites pass r3 = 0" (C9349) is therefore incomplete: `0x1BBEEA` passes r3 = 0, `0x1BBFA0` passes r3 = 1, and a third caller `0x691F48` (fn `0x691E8A`) passes r3 = 1 as well (section 5). So `[msg+0xc] = req` holds on the `0x1BBFA0` path. Which compare or branch reaches `0x1BBF98` is [U] (`a6700_refs who 0x1BBF98` lists no referrer; the compare chain `0x1BBF68..0x1BBF82` on `0x100E`, `0x2002`, `0x3002` leads elsewhere). E9750 stays as pushed; this is the follow-up (claim C9354).
2. **The E9750 run result is not affected.** Gate G3 of `e9748-g1` is the entry `0x1C2204` itself and has 0 hits, so no caller (`0x1BBEEA`, `0x1BBFA0` or `0x691F48`) reached `Request` in the window [O-neg]. The E9749 remark that G2/G3 "only covered 0x1BBEEA's entry shape" is wrong for G3.
3. **E9749 address-space claim withdrawn.** E9749 wrote "file offset = VA − 0x1000000" for `appFw.so`. That is wrong: `a6700_strmap func` prints `ghidra 0x35ae6f0 | file-offset 0x34ae6f0 | elf-va 0x34ae6f0`, so file offset = Ghidra − 0x100000 (also stated in `docs/A6700_SESSION_SETUP.md`). Every AP address below is a Ghidra address unless marked ELF VA.
4. **E9749's lead "fn `0x691E8A` may be a CP-local source of 0x0149" is refuted** (section 5).

## 2. AP chain to `vef_set_path` (static, [O] unless marked)

- `void infra_wrapper_bb::detail::vef_set_path(const vef_set_path_in_t&, vef_set_path_out_t&)` = Ghidra **`0x35AE6F0`** (ELF `0x34AE6F0`), from its `__PRETTY_FUNCTION__` string at `0x41A7238` (`a6700_strmap func`).
- Its only caller (`a6700_strmap callers --depth 3`) is the public wrapper **`0x3594DC4`** (no strings; call site `0x3594DEC`). Callers of `0x3594DC4`:
  - `0x34FAA08` `enter_still_play_mode_proc`, `0x34FC2BC` `enter_movie_play_mode_proc`, `0x35008FC` `enter_rec_still_mode_proc` (call site `0x3500A40`), `0x3502820` `enter_face_registration_mode_proc`, `0x3504888` `enter_rec_movie_mode_proc` (two sites `0x3504A84`, `0x35065B0`), all from `sequence/sequence_mode_transition.cpp` (names from the log strings);
  - four callers without strings: `0x33569E0`, `0x3356A74`, `0x3551F64`, `0x355AB78`;
  - one level further up: `0x35096EC` `virtual void model::sequence_mode_transition::run()` and `0x335813C` `virtual void model::sequence_edit_trimming_trim::run()` (it calls `0x3594DC4` through a depth-1 caller).
- [I] The live-view SetPath is sent when the mode-transition sequence enters rec-still or rec-movie (normal boot target: rec-still); the CP turns it into the businessif request that produces event 0xB1 (E9750). The pairing of CP request type `0x0149` with an AP message id is [I]: `p9753` shows `[req+2] = 0x0422` next to the string `MSG_ID_INFRABB_SYS_SET_CLIP_MESSAGE`, so `[req+2]` is an InfraBB message id, and `0x0149` is plausibly the VEF SetPath id; the id table was not checked [U].
- **Constructor of the transition object (p9756):** `model::sequence_mode_transition::sequence_mode_transition(const ds_init_param&&)` = Ghidra **`0x33DE658`** (string `0x4188FE0`; re-read with `a6700_strmap func`). Direct callers `0x33E16CC`, `0x33E1834`, `0x33E193C`, `0x33E19F4`, `0x33E1B28` (no strings; `0x33E16CC` has no direct caller edge itself). It stores vptr `0x4F3A9E8` (slot 2 = `run`; slots 0 and 1 point into the middle of the function at `0x3500568`, thunk-like [I]). The p9756 note says "Ghidra = ELF + 0x10000"; that is a typo (its own examples use 0x100000, and the strmap agrees). Who calls the five constructor callers is [U] (indirect calls are unresolved).
- [O-neg, static] The constant `0x0149` has 83 decoded sites in `appFw.so` and none has a `strh ... #2]` store within −0x30..+0x5C bytes (E9749 `find_149_store.out`); the id is not built by an immediate next to the store, it is built in a shared builder or read from a table [I]. The function table of `infra_wrapper_bb` has an entry `{"vef_set_path", index 0x4A, 0x11}` at ELF `0x49B1DD0` (E9754 note, not re-checked here [U]).

## 3. Run e9754-g1 [O from the run summary]

- AP control `E9754_AP_CTL_MSG_POLL` (appFw message poll, ELF `0x190C904`): **36 hits**, first epoch 81504, last epoch 81684. [U] The gate has `max=20`; whether the poll really stops at about epoch 81684 needs a gate without a log cap or an `a6700_trace` on a `--trace` run.
- **0 hits [O-neg, window epochs 81501..84000, log-only, rung f085-e81501, cp-vph-pnl-frame=on]:** `E9754_AP_MODETRANS_RUN` (ELF `0x34096EC`), `E9754_AP_ENTER_REC_STILL` (`0x34008FC`), `E9754_AP_ENTER_REC_STILL_SETPATH` (`0x3400A40`), `E9754_AP_ENTER_REC_MOVIE` (`0x3404888`), `E9754_AP_ENTER_STILL_PLAY` (`0x33FAA08`), `E9754_AP_VEF_SET_PATH_DETAIL` (`0x34AE6F0`). The AP summary reports 7 gates, 1 reached.
- CP side identical to `e9748-g1`: 16 gates, 2 reached (control 299 and `SETPATH_EXEC` 150); the 14 chain gates have 0 hits.
- [I] The AP does not start `sequence_mode_transition` into rec-still (or any mode) in the window, so nothing sends the live-view SetPath and no request reaches the CP receive queue. What starts the transition, and what appFw waits on after about epoch 81684, is [U]. Limit: one window of 2500 epochs from one rung.

## 4. Unmodelled CP registers: not blockers

All three results are static ([O] for the code, [I] for the meaning); no run was made.

- **CP block `0xF4810000` (p9748).** Constructed once, in fn **`0xBE3F44`** (`movw r0,#0x4d44; movt r0,#0x19d`; `movt r1,#0xf481`; `mov.w r3,#0x190`; `strd` stores `{0xF4810000, 0, 0xF4810000, 0x190}` into the device record at RAM `0x19D4D44`, a base-plus-size window of `0x190` bytes; re-read here). A 20-byte record table at `0xE7F6B4` registers three sibling device objects; accesses go through accessor stubs `0xBEF612..0xBEF634` and the copy engine `0xBEF4D8`. [O-neg] The driver family has no log strings; no other `movw/movt #0xf481` in the image; no instruction computes an address at `+0x180`. The block is **not nameable from the firmware**; the map label "HS block / stream-link" comes from adjacency to `cp-hs` (`0xF4800000..0xF480FFFF`) and is not supported [I]. The poller of `0xF4810180` is [U].
- **`0xF12500C0` (p9750).** Read at `0x725086` in fn **`0x72507C`**, a read-to-acknowledge status helper: it ORs the register into the RAM shadow `0x16EF4B8`, tests bit 7 and bit 1, bumps saturating counters at `0x16EF4C8`/`0x16EF4CC`, packs `0x16EF4BC` and calls `0x7253C4` only when a bit was seen. Caller `0x725948` (via wrapper `0x725916`, which dispatches on `[arg0] == 0x20`) stores 0 (success) at `[out+4]` on a clean read and `-6` otherwise. The cpmap note says "bit 10"; the code tests bits 7 and 1. A read of 0 means "no event": no wait, no retry, no control-flow change [I]. **Fail-silent.**
- **`0xF100F014` and `0xF1010014` (p9750).** Read at `0xBDE9FC` in the 4-instruction getter **`0xBDE9F2`** (`ldrh r0,[0xF100B014 + idx*0x1000]`; idx 4 and 5 give the two addresses). Callers `0xBDEDB0` (guards `idx <= 5` and enable byte `[0x1A68E2D+idx]`, then scales the value) and `0xBDEE5A` (raw return); both lead to `pbl_tpu_get_data` `0x57EB48` (calls at `0x57EB76`, `0x57EBBE`). Nothing tests the value for error. **Fail-silent;** the loss is a zero measurement, not control flow [I].
- [I] None of the three blocks progress at f085-e81501; the open blockers stay the AP mode transition (F31-H10) and the 0x0149 producer (F31-H9).

## 5. The `0x691F48` caller is a debug command (p9753)

- Fn **`0x691E8A`** builds a request buffer locally: header bytes `0D 20 22 04 ...` give **`[req+2] = 0x0422`**, hardcoded; no external data is copied in. At `0x691F40..0x691F48` it calls `0x1C2204` with r0 = `[0x16E6BF4]` (buffer acquired by `0x559190(0x92840747, &global)`), r1 = `0x92840748`, r2 = 0, **r3 = 1** (re-read). [O]
- It has no direct caller. The only reference is the pointer word `0xCF6AB8 = 0x691E8B`, entry 2 of the 12-byte-stride table at **`0xCF6A98`** (`{selector, message name, handler}`; selector `"1"`, name `MSG_ID_INFRABB_SYS_SET_CLIP_MESSAGE(ClipNAME)`). The table is loaded by fn **`0x1D7CB8`** (`movw/movt 0xCF6A98` at `0x1D7CDC`; string path `.../Avbb-InfraBB_191H/Utility/Debug/commands/DebugCommandApiTest_Sys.cp...`), vtable slot 3 of vtable `0x10BF39C` (no RTTI; slot 0 is the ctor `0x1D7AF8` of the sibling `DebugCommandApiTest_Audio...`). [O]
- So `0x691E8A` is the CP debug-console command `DebugCommandApiTest_Sys` selector "1"; it cannot produce type `0x0149`. The E9749 lead is **refuted**. The producer of `0x0149` stays [U] (F31-H9).

## 6. CP interrupt handlers and the camera callbacks (p9751, p9752)

Static ([O]) with one stored rung read; no run.

| INTID | Name | Handler | Signals |
|---|---|---|---|
| `0xA2` | `ZPDPRE` | `0x772690` (ack `0xF5800904`) -> body `0x7724C4` | no OSAL object; calls the registered `ZpdPreInterruption::ExecCallback` records of the CamCore table `0x17058F0` under lock id 21 |
| `0xBC` | `XSYNC_CAM0_BLANK` | `0x772716` = `b.w 0x774B48` | no OSAL object; tagged-virtual callbacks of the pending records `0x17058F0` and `0x1705904` |
| `0x105` | `INT_NO_ZPD_TRIG` | `0xAEE232` | no OSAL object; tail-calls the single callback `[0x1986098]` (set by `SetZafCpuCallback` fn `0x464738`, which also enables the interrupt) |
| `0x93` | `DCVP` | `0x7945C0` (acks `0xF54C0004`, `0xF54C0010`) | no OSAL object; calls the callback `[0x17059B8](status)` for status 0 and 5, sets `[0x17059B0] = 4`; the callback is registered by `api_DCVP_Start` (fn `0x2708C0`) |
| `0xA0` | `VPH` | `0xBC7524` | **only one that posts**: event flag `0x48` bits 16..19 (status bits 4..7) through `0xBCC5D8`, then write-back to `+0xA4` |

- [O-neg] No `set_flg`/`snd_dtq`-style post in the other four handlers. [I] If a model expects a flag post for them it waits forever; the firmware contract is callback invocation plus register ack. Handlers `0xA2`, `0xBC`, `0x105` and `0x93` are ISP/VPH producer-driven.
- **Rung `f085-e81501` RAM (p9752, `a6700_ram` receipt `ram.txt`):** `[0x1986098] = 0x00B4103F` (the `0x105` callback is registered; ref byte `0x1A6769C` = 1 per p9751); `[0x17059B8..0x17059C4] = 0` (the DCVP callback slot is empty); the two CamCore records `0x17058F0` and `0x1705904` hold only the tag word `0x007303B5` and empty slots. [I] `api_DCVP_Start` has not run and no `ZPDPRE`/`XSYNC_CAM0_BLANK` callback is registered: there is no live sensor stream at this rung. Consistent with F31-H8: the live-view path has not been started, and the trigger is upstream of the CP.

## 7. Next boundary

What starts `model::sequence_mode_transition::run` (`0x35096EC`) at boot, and what appFw waits on after about epoch 81684: static first (`run` `0x35096EC` is slot 2 of the vtable at `0x4F3A9E8`, RTTI `N5model24sequence_mode_transitionE`, and has no direct caller [O, `a6700_strmap callers`]; the constructor `0x33DE658` and its five callers are in section 2; find who calls those and then slot 2), then one gate run without a log cap and with the sequence manager gates. Do not repeat `e9754-g1` unchanged.

## 8. Tool friction

Logged in `docs/a6700-cp/DEV_FRICTION.md` (F-184 to F-189; occurrences merged into F-176, F-179 and F-182).

## 9. Provenance

Map claims C9354 to C9362 (`docs/map/sources/qemu-a6700.toml`); frontier rows F31-H9, F31-H10, F31-H11; ledger entries listed in the commit message.
