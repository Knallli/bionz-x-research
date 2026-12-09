# E9636 - the DevPanel release flag is zeroed only by the readiness-init and owner-mismatch branches, which fire only at the first two executes, so the flag climbs for the rest of the window

- **Superseded in part by:** none. It decodes the zero writer that E9635 section 3 left open: claim C9244 is retracted by C9248. E9635's verdict is unchanged.
- **Date:** 2026-12-09. **Scope:** CP static decode of `cpapp-b.bin` (Capstone through `tools.research.a6700_disasm` and `a6700_refs`, read-only; the Ghidra program was not changed) and AP static identity of the OSAL send; one gate-only co-sim run from rung `e9590` (`e9636-dp1`, epochs 32900 to 60000). No camera, USB, SD, `/dev/mem`, firmware write, Ghidra save, tracked-file edit or commit. No stop claim, so E9211 does not apply.
- **Labels:** [O] observed (decoded bytes, vtable slots, gate REGS and DEREF lines); [I] inference; [A] assumption; [U] undetermined; [O-neg] zero hits in the stated window.
- **Related:** E9635 (the tag and release walk; section 3 left the zero writer open), E9630 (the park), E9622 (the AWAIT<1> wait). Followed by E9639 (readiness writers, owner word, the AP id), E9640 (the AP route of the 54 sends) and E9641 (the release paths).
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (as E9635). QEMU binary `bins/e9634-12005d8-on-e9607eq/qemu-system-aarch64` (the QEMU build root in WSL, not tracked; sha256 `1e89fd69...`, as E9634). Gate plugin `artifacts/a6700-boot/plugins/mtgst-e9607/libpc_gate_trace.so`. Rung `e9590`, preset `e9590`. Diagnostic stand-in `cp-evr-diag-pulse=15` with `cp-evr-diag-period-ns=1000000` (E9634; not a hardware model).
- **Gate files:** `artifacts/a6700-boot/gates/e9636_dp_cp_gates.txt` (7 gates plus the automatic control `ctl_cp_sys_ev_notify`; sha256 `c968185a...`) and `artifacts/a6700-boot/gates/e9636_dp_ap_gates.txt` (1 gate; sha256 `8a47fdd5...`). Name clash: `e9636_cp_gates.txt`, `e9636_ap_gates.txt` and the `_g2_` set were already in that folder for an UpdYuv or 0x014F question. They are not used here, and the WSL run names `e9636-g1` and `e9636-g2` belong to that set.
- **Working notes (untracked):** `artifacts/a6700-boot/analysis/notes/e9636/e9636_devpanel_flag.md`; scripts `artifacts/a6700-boot/analysis/notes/e9636/scripts/vt_slots.py` (vtable decode) and `osal_hits.py` (per-label hit tabulation).

## 0. Answer in short

1. [O] **Predicate.** The tag-2 release walk (site `0x1F8A16`, call `blx 0x1F8A1E`) runs only when `fb->vt+0xAC()` returns zero (`cbnz r0,#0x1F8A6E` at `0x1F8A12`). `vt+0xAC` (impl `0x6CF136`) returns `[[fb+4]+0x30]`. The tag-0x25 walk at `0x1F8A06` is unconditional. The vtable is `VDF::SubsystemAccessor` (`0xD06C04`); that the runtime accessor uses it is [A].
2. [O] **Two branches reach the zero write** at `0x1F8922` (`vt+0xB0(fb,0)`):
   - (a) readiness zero: `0x1F88BE cbz` on `vt+0x3E8()` (readiness `[[fb+8]+0x5C]`). That branch first calls `vt+0x3EC(fb,1)` at `0x1F8916`, which sets readiness to 1, then falls into the zero write.
   - (b) owner mismatch: `0x1F88E4 bne 0x1F8922`, comparing `vt+0xA0()` (`[[fb+4]+4]`) with the record word `[E+0]`, both masked to 24 bits.
3. [O] **The status branch never zeroes.** `cmp r0,#4` at `0x1F88F0` tests the status `[[fb+4]+0x3C]`. A status other than 4 goes to `0x1F8930` (flag plus 1). A status of 4 adds 1 or 2 (`0x1F8912` or `0x1F893A`). Both paths write the flag back nonzero.
4. [O] **Run `e9636-dp1`.** The only zero writes are the two readiness initialisations at epoch 32901, one per accessor (`E9636_ZERO` 2, `E9636_RDYSET` 2). The owner branch was taken 0 times in 54,196 compares, because both masked words were 0. The status was 0 in all 54,196 reads, so the flag climbed by one per execute. The tag-2 release walk (`E9636_T2`) ran only at epoch 32901. This explains the climbing counter of E9635.
5. [I] **Consequence.** After the park at epoch 32931 the release walk stays closed in the co-sim. It can open only through a direct store to readiness `[[fb+8]+0x5C]` or flag `[[fb+4]+0x30]` outside the vtable setters, or through a DevPanel record whose word 0 has nonzero low 24 bits under a zero owner. Neither was seen. The direct-store check was not done (C9250).
6. [O] **AP sends.** `OSAL_SND_SYNC_6458` (the OSAL send in `libosal_uipc.so` at `+0x6458`) fired 56 times from epoch 33028 to 59054: 54 with `x0 = 0x003E014D` and 2 with `x0 = 0x80924127`. The 64-byte payload carries the id at `+0x10`. The return address of the 54 is `0x7FAAD22AE4`, in a module whose base is not identified. The sender is not decoded beyond the message id. The 54 are not the 0x0119 DevPanel message. Their routing is in E9639 and E9640.

## 1. CP decode (`cpapp-b.bin`; Ghidra address = file offset + 0x108000)

[O] Ghidra has no function record at `0x1F8884`; the bytes are a valid Thumb prologue (`push {r4-r7,lr}`). Creating one is a program change and was not done. The listing is Capstone output, so the labels are the decoder's. The execute entry, abridged:

```
0x1F8884 push {r4-r7,lr}; r6 = r1 (message); r8 = r0 (this); r5 = r2 (fb)
0x1F88B4 r0 = fb->vt+0x3E8()          ; readiness [[fb+8]+0x5C]
0x1F88BE cbz r0,0x1F8916               ; readiness zero: set 1, then zero flag
0x1F88C0 r0 = fb->vt+0xA0() & 0xFFFFFF ; [[fb+4]+4], masked
0x1F88D6 r2 = [E+0] & 0xFFFFFF
0x1F88E4 bne 0x1F8922                  ; owner mismatch: zero flag
0x1F88E6 r0 = fb->vt+0xC4()            ; status [[fb+4]+0x3C]
0x1F88F0 cmp r0,#4; bne 0x1F8930      ; status != 4: flag += 1
0x1F8916 fb->vt+0x3EC(fb,1)            ; readiness := 1 (reached from 0x1F88BE only)
0x1F8922 fb->vt+0xB0(fb,0)            ; ZERO flag
0x1F8930 r0 = fb->vt+0xAC(); fb->vt+0xB0(fb, r0+1)   ; INCREMENT (status path)
0x1F89FE blx 0x1F8A06 with r1 = 0x25  ; tag-0x25 walk, unconditional
0x1F8A12 cbnz r0,0x1F8A6E             ; flag != 0: skip the release walk
0x1F8A16 blx 0x1F8A1E with r1 = 2     ; release walk (tag 2)
```

Accessors, all [O] from the vtable slots (`vt_slots.py`, `a6700_refs vtable`):

| slot | impl | body |
| --- | --- | --- |
| `vt+0xA0` | `0x6CF124` | `[[fb+4]+4]` |
| `vt+0xAC` / `vt+0xB0` | `0x6CF136` / `0x6CF13C` | getter / setter of `[[fb+4]+0x30]` |
| `vt+0xC4` / `vt+0xC8` | `0x6CF15A` / `0x6CF160` | getter / setter of `[[fb+4]+0x3C]` |
| `vt+0x3E8` / `vt+0x3EC` | `0x6CFA40` / `0x6CFA46` | getter / setter of `[[fb+8]+0x5C]` |
| `vt+0x790` | `0x6D08FA` | `[[fb+0xC]+0x6F84]` |

Readiness has one setter call site in the whole index (`vcalls --offset 0x3EC`, only `0x1F8920`). Its getter has two callers: the execute at `0x1F88BC`, and `0x6C3142` (returns `vt+0x3E8() == 1`). The flag setter `vt+0xB0` has 65 call sites across the image, mostly other families; the DevPanel-specific callers were not narrowed. The constructor `0x1FEA28` builds `fb+4` and `fb+8` from firmware fields, not device reads. No hardware read appears on the zeroing path in `0x1F8884`, `0x1F8916` or `0x1F8922`.

## 2. Run `e9636-dp1` (gate-only, log-only)

| gate | address | hits | epochs | values [O] |
| --- | --- | ---: | --- | --- |
| `E9636_READY` (`cbz` readiness) | `0x1F88BE` | 54,198 | 32901 to 59999 | `r0 = 1` in 54,196; `0` in 2 |
| `E9636_RDYSET` | `0x1F8916` | 2 | 32901 | the two accessor inits |
| `E9636_CMP` (owner `bne`) | `0x1F88E4` | 54,196 | 32902 to 59999 | `r0 = r2 = 0` (masked) in all; `E+0..11 = 00000000 36000000 00000000` |
| `E9636_STAT` (`cmp #4`) | `0x1F88F0` | 54,196 | 32902 to 59999 | status `0` in all: the `!= 4` path |
| `E9636_ZERO` | `0x1F8922` | 2 | 32901 | same two accessors as RDYSET |
| `E9636_PRED` (`cbnz`) | `0x1F8A12` | 54,198 | 32901 to 59999 | 0 at the two inits, then a climbing count |
| `E9636_T2` (tag-2 walk) | `0x1F8A16` | 2 | 32901 | the two init executes only |
| `ctl_cp_sys_ev_notify` (control) | `0x1E396C` | 27,912 | 32901 to 59999 | the stand-in is live |

AP: `OSAL_SND_SYNC_6458` 56 hits (33028 to 59054), see section 0 item 6.

Reading [I]: the zeros are the readiness initialisation of each accessor. The owner check cannot zero for these records, because both masked words are 0. With status 0 the flag climbs by one per execute, so after the park the release walk is never reached.

## 3. Corrections to earlier records

1. E9635 section 3, "the writer of the zero is the path 0x1F8922, branch condition not decoded" (C9244): answered. The zero writer is the readiness-init branch and the owner-mismatch branch (C9248). C9244 is retracted.
2. E9635 section 3, "the status branch `[[fb+4]+0x3C]` was not gated" (C9243): the status was gated here and does not zero (item 3). C9243 stands as an inference about the counter; its gap is closed.
3. E9641 (section 0, item 2) says the status branch "only increments". It also adds 2 on the status-0x12 path. That refinement is recorded here.

## 4. Open questions and next boundary

1. [U] Which owner words `E+0` the DevPanel executes see after the park: only the first two executes were observed with word 0 defined, and the producer is in E9639.
2. [U] Direct stores to readiness `+0x5C` and flag `+0x30` outside the vtable setters: not checked. Next: a static `writes --offset` filter by base provenance (E9639 did the readiness case).
3. [U] The caller module of the OSAL export `osal_snd_sync_msg` (0x6458, the symbol the gate names `OSAL_SND_SYNC_6458`) for the 54 sends (return `0x7FAAD22AE4`). E9640 gives the AP route; the module base is not identified.
4. [U] The payload of the 54 sends beyond the id. The sampled buffers carry the inner header `0x0201` with length `0x28` (E9639).
