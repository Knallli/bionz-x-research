# E9667 — Gated cold co-sim boot e9718-g1: the kind-7 handler 0x56727C ran 7 times, six of them in the CP-internal OSD-pin connect handshake at epochs 348-373; the ring push needs a nonzero [sp+0x88] and halfword [sp+0x90]

- **Frontier ids:** F31 (row F31-H8). Continues E9666 (no stored rung precedes epoch 32500) and E9663 section 8.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9718/notes.md` (working id e9718; a smaller local model, not material evidence) and the second-model check `notes/e9720-verify/notes.md` (claims V1-V5). Scripts: `notes/e9718/scripts/`.
- **Date:** 2026-12-10. **Scope:** one log-only gated cold co-sim boot (`e9718-g1`), owner-approved cold start on 2026-12-10, no gdb, no probes, no camera, USB, SD or `/dev/mem`. The checks of the second model were offline (run logs and rungs).
- **Labels:** [O] observed, [O-neg] observed negative, [I] inference, [A] assumption, [U] unknown.
- **Identities:** `cpapp-b.bin` sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; QEMU binary directory `bins/f085-head-a87ceb01` (the sha prefix `a87ceb01` comes from the directory name; the full sha was not recomputed); CP option `cp-vph-pnl-frame=on`. Gate files `e9718_cp_gates.txt` (10 gates) sha256 `02e1669032cf92741352ed00b5f665695ea5605af718a5b12e4115bba7cd5e64`, `e9718_ap_gates.txt` (3 gates) sha256 `ed2a0a02a6bcfdc216f16b7ffb1513ea9ad0b68ae5757f809c3033c0d709002b`.

## 1. Verdict

| # | Claim | Verdict |
|---|---|---|
| V1 | The kind-7 handler `0x56727C` ran 7 times: 6 at epochs 348-373, 1 at ~29995; two callers | **CONFIRMED** [O] |
| V2a | The `{0x2001,0xF01D}` key writer `0x6C7A56` ran exactly once, at epoch 336 | **CONFIRMED**, bounded: only this one PC was gated [O] |
| V2b | The AP sent nothing relevant before epoch 4955 | **UNSURE** (section 3) |
| V3 | Ring write cursor `0x100` at the rungs `e9718-e5000..e30000`, against `0x180` in the older stored rungs | **CONFIRMED** for `e5000` and `e30000` (read at the cursor word) and `e9575-e32500` (`0x180`); the middle rungs and the plural "older rungs" rest on the notes [O/U] |
| V4 | Cold boot, binary `f085-head-a87ceb01`, `cp-vph-pnl-frame=on` | **CONFIRMED** [O] |
| V5 | The push at `0x5672F6` needs a nonzero `[sp+0x88]` and halfword `[sp+0x90]` | **CONFIRMED** [O] |

## 2. Run identity [O]

- Launch: `python -m tools.research.a6700_runspec launch <e9718-g1.runspec.json> g1 60 --cold "<reason>" --stop-at-epoch 33000 --pair-save e9718 --snapshot-at-epoch 5000 --pair-save-every 5000 --pair-keep 8`. `a6700_gate_run` has no cold-start flag (`--rung` is required and the plan always passes `--load-pair`), so the cold choice lives in `a6700_link_harness --cold`; the deviation is recorded in the notes. `harness.json`: `start = cold`, `pair_snapshot.config.load = null`; `harness.log` has no `loadvm` and six `pair snapshot ... saved` lines. Verdict `pass`, finished at epoch 33000, wall 240 s. Rungs saved: `e9718-e5000`, `-e10000`, `-e15000`, `-e20000`, `-e25000`, `-e30000`.

## 3. Hit table (epochs are icount-derived `~epoch`, accurate to a few epochs)

| gate | site | hits | epochs |
|---|---|---|---|
| `E9718_KIND7` | `0x56727C` | **7** | 348-373 x6; ~29995 x1 |
| `E9718_KEYWRITE` | `0x6C7A56` key writer | 1 | 336 (`r0=0x16e8300`, `r1=0x2b7bf7e`, `lr=0x6b57a9`) |
| `E9718_GRM_ENQ_A` | `0x67887E` | 1976 | 347-32998 |
| `E9718_GRM_ENQ_B` | `0x678A12` (E9665 second site) | 0 | - |
| `E9718_EXEC` | `0x6C7A78` | 3 | 361, 386, 29995 |
| `E9718_UPDATEFB` | `0x16A3B8` | 3 | 362, 386, 29995 |
| `E9718_FBCHANGE` | `0x16BB36` | 3 | 382, 716, 30010 |
| `E9718_LATCH` | `0x16AEB0` | 0 | - |
| `E9718_INBOUND` | `0x55F84A` link inbound | 309 | 4955-32916 (`r0=0`, payload unreadable) |
| AP `E9718_SENDASYNC` | `dataflowInfraFramework` rel `0x34060` | 23 | 11476-11771 x9; 30059-30354 x14 |
| AP `E9718_SENDSYNC` | rel `0x3458C` | 0 | - |

- [O] KIND7 lr split: `r14 = 0x566f1d` x4 (return of `bl 0x56727C` at `0x566f18` inside `OsdPinIF::HandleReceivePinMsgInitialize`, the pre-connect path; `r1 = 0x8410..0x8413`, `r2 = 0x1007dd00, 0x1007de00, 0x1007df00, 0x1007e000`) and `r14 = 0x566b6f` x3 (return of `bl 0x56727c` at `0x566b6a` inside `OsdPinIF::HandleReceivePinMsg`, post-connect; `r2 = 0`, forced by `0x566b68 movs r2,#0`; two at epochs 348-373, one at ~29995). The function names come from the ledger and were not re-checked by the second model.
- [O] Ring: write cursor `[0x026362E4+0x2010]` = `0x100` (read `0x100`, count 0) at `e9718-e5000` and `e9718-e30000`; the notes state the same for all six rungs. The cursor word `0x026382F4` was read directly only for those two rungs and for `e9575-e32500` (`0x180`).
- [O] The late entry at ~29995 (`r2 = 0`) pushed nothing: the cursor stays `0x100` through `e30000`.
- **V2b [U].** The AP gates cover only two send sites. The first CP `INBOUND` hit (~4955) precedes the harness's `link-first-ap-publish` (epoch 5051), so either `~epoch` is off by about 100 or `0x55F84A` also fires for frames the AP did not originate; the inbound payload is not seen (`r0 = 0`). "Nothing relevant from the AP before 4955" is not proven. What holds: no gated AP send before epoch 11476, and no AP publish at link level before 5051.

## 4. Push precondition (V5) [O, host disassembly of `0x56727C`]

- `0x5672c4 ldr r0,[sp,#0x88]; cmp r0,#0; beq.w #0x567450` (zero: error path `movs r0,#0x70; movs r1,#1; bl #0xbd36b8; movs r5,#0xd`), then `0x5672cc ldrh.w r0,[sp,#0x90]; cmp r0,#0; beq.w #0x56745e` (zero: skip). Only when both are nonzero does flow reach `0x5672d6 ldr.w r0,[r4,#0x88]` ... `0x5672ec movw r0,#0x2014; 0x5672f0 movw r1,#0x2010; 0x5672f4 ldr r0,[r6,r0]; 0x5672f6 str r0,[r6,r1]` (the push). The slot scan at `0x56729c..0x5672ae` must also match `[entry+4] == r1`, else the code branches to `0x56732a` (no push).
- [I] Whether those words are "output state" is an interpretation of what `0x6766F6` fills. [I] The `r2 = 0` entries and the unchanged cursor fit "no fresh output state, no push"; which of the four `Initialize` entries pushed slots 0 and 1 is not observed [U].

## 5. Verdict on the producer question

- [O] The boot notifies are CP-internal: six kind-7 entries inside the OSD-pin connect handshake (four pre-connect with distinct output buffers, two post-connect without), preceded once by the key writer at epoch 336. No gated AP send exists before epoch 11476.
- [O] This cold configuration pushed two slots (cursor `0x100`); the stored rungs show three (`0x180`). The push count is config-sensitive; the stored `e9575` rungs were saved under QEMU `25e5b486`, the cause is [U] (suspects: boot interleaving under the gate plugin, the QEMU binary difference).
- [O] After the handshake the handler is re-entered once in about 29,600 epochs and the latch store `0x16AEB0` never runs; fbChange is set three times (transient, cleared between rungs). The GRM message path itself keeps running (`0x67887E` 1976 hits) [I]: what stops is a fresh nonzero output state, not the transport.

## 6. Assumptions, failures, repeatability

- [A] The gate plugin does not change the control flow (log-only; observer-free per E9211). [A] Epochs are `~epoch` (icount-interpolated).
- Failures: none for the run. The run was launched through `a6700_runspec launch` instead of `a6700_gate_run` (deviation recorded). `ctl_cp_sys_ev_notify` (1000 hits) and the AP control `E9718_CTL_MEMCPY` (1327 hits) fired, so the gate mechanism worked. One run, no retry. Run directory `e9718-g1` stays local (not tracked).
- Repeat: relaunch the recorded runspec with the same gate files and `--cold`; re-read with `a6700_gate_hits <run> <LABEL> --comp cp|ap` and `a6700_ram --rung e9718-eNNNNN --cp 0x026382F4`.

## 7. Next boundary

Offline, no new run: where `[sp+0x88]` and the halfword `[sp+0x90]` come from after boot (what `0x6766F6` fills and from which pin object); read the ring slot contents at `e9718-e5000` against pin ids `0x8410..0x8413` and buffers `0x1007dd00..0x1007e000`. This is in progress; nothing is recorded as a result here.

## 8. Provenance

Map claims C9326 and C9327 (`docs/map/sources/qemu-a6700.toml`); frontier row F31-H8; ledger comment at `0x5672C4` (`docs/map/annotations/cp.toml`). Notes folders `e9718`, `e9720-verify`.
