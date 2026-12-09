# E9639 - the DevPanel readiness word has only its init writer in the window, and the 54 AP sends with id 0x003E014D are not dispatched by the CP DISP table in the window

- **Superseded in part by:** E9640. Section 0 item 3 and section 3 of this record read the 0x003E014D sends as possible inputs to the CP DISP block for index 0x4D. E9640 refutes that reading for these sends (claim C9254 refuted: AP-local route, no link frame). Section 5 item 3 (the CP-side receiver) is answered there as well: none. The static DISP mapping (section 3) is unchanged and still holds (C9253).
- **Date:** 2026-12-09. **Scope:** CP static queries on `cpapp-b.bin` (read-only `a6700_refs` and `a6700_disasm`), three gate runs from rung `e9590` (one refused at pair resume, two log-only runs), and mining of the existing `e9636-dp1` log. No camera, USB, SD, `/dev/mem`, firmware write, Ghidra save, tracked-file edit or commit.
- **Labels:** [O] observed (decoded bytes, gate hits, log values); [I] inference; [U] undetermined; [O-neg] zero hits in the stated window.
- **Stop claims:** none. Every run is log-only (no `stop=`, no gdb). The "not reached" results are [O-neg] for epochs 32900 to 60000 of those runs, not a claim that execution blocks at any point, so E9211 does not apply.
- **Related:** E9635 (the walk tags), E9636 (the readiness and owner predicate, run `e9636-dp1`), E9640 (the AP route of the sends, which supersedes section 3), E9641 (the release paths).
- **Identities:** QEMU binary `bins/e9634-12005d8-on-e9607eq/qemu-system-aarch64` (WSL build root, not tracked; sha256 `1e89fd69...`), the same binary as E9636. Gate plugin `artifacts/a6700-boot/plugins/mtgst-e9607/libpc_gate_trace.so`. Rung `e9590`, preset `e9590`. Diagnostic `cp-evr-diag-pulse=15`, period 1 ms (stand-in).
- **Gate files:** `artifacts/a6700-boot/gates/e9639_cp_gates.txt` (13 gates including the control; sha256 `a0f471af...`), `artifacts/a6700-boot/gates/e9639_dsp_cp_gates.txt` (6 gates including the control; sha256 `21755674...`), and the AP gate `artifacts/a6700-boot/gates/e9636_dp_ap_gates.txt` (sha256 `8a47fdd5...`, the E9636 set).
- **Working notes (untracked):** `artifacts/a6700-boot/analysis/notes/e9639/e9639_readiness_writers_and_dispatch.md`.

## 0. Answers in short

1. [O] **Readiness writers.** Four stores write `+0x5C` through a base loaded from `[obj+8]`: `0x754E36` (stores 0; callers `0x751114`, reached through vtable `0xD32E50` slots 10 and 25), `0x6D2ADA` (`strh`), `0x75D9B6` (`strd`, from `0x75D890`), and `0x9DC83A` (`strd` at `+0x58/+0x5C`, from `0x9DC104`). In run `e9639-g2`, none of the four stores or their callers executes in the window: 11 of the 13 gates are zero, and the readiness gate and the control fire (C9251). The only confirmed writer of the DevPanel readiness word on an executed path is the setter `vt+0x3EC` at `0x1F8920`, reached once at the first execute (E9636). The real-camera triggers of the four stores are [U]: the owning vtable `0xD32E50` has no constructor found, and the `VdfRawPinManager` slot has 483 generic sites.
2. [U] **Owner word.** The producer of `E+0` (the record word 0 that the owner compare reads) and of the subsystem owner `[S+4]` is not located. [O] `E+0..11` is `00000000 36000000 00000000` in all 54,196 owner compares of `e9636-dp1`, so the owner branch never fires on the DevPanel path in that run. The sampled AP payloads also carry word 0 = 0. A nonzero owner that would zero the flag has not been observed (C9252).
3. [O] **The AP id `0x003E014D`.** The 54 sends carry the id at payload `+0x10`, an inner header `0x0201` (cmd) with length `0x28` at `+0x30/+0x38`. That is the same cmd and length as the `0x0329` forward of E9616. The low half `0x014D` is DISP index `0x4D`, and the DISP table (`0x1BC13A`, 116 cases) sends indexes `0x4D` and `0x4F` to block `0x1BC46A`, the block that also serves `0x0119` (index 0x19) and `0x0329` (index 0x29) (C9253, static).
   - [O-neg] In `e9639-g3`, the DISP dispatch fired once in the window: index `0x19` (the 0x0119 request) at epoch 32931. None of the 54 sends (epochs 33028 to 59053) reached the dispatch. So in this window the sends cannot reset readiness through DISP. The reading that they could is refuted by E9640 for these sends (C9254).
   - [U] The CP-side receiver of these sends was not identified here. E9640 finds that they never leave the AP.
4. **Verdict for the frontier.** The firmware path (readiness-reset writers and their callers, and the DISP route for the 0x003E014D sends) is not reached in these runs. The AP does send the 54 messages, so the AP is not missing an input here. A real-camera trigger for the readiness stores remains unknown (E9641 section 5, item 1; F29-H1).

## 1. Writers of `+0x5C` through `[obj+8]` (`a6700_refs writes --offset 0x5C --base-from`)

The 904 write sites to offset `0x5C` were filtered by base provenance `[rX+0x8]`. The full output is in the scratchpad, not in the repository.

| site | function | instruction | base | value | callers (tree, depth 5) |
| --- | --- | --- | --- | --- | --- |
| `0x754E36` | `0x754CAA` | `str r1,[r0,#0x5c]` | `[r9+8]` | 0 | `0x751114` <- vtable `0xD32E50` slot 10 (fn `0x760092`) and slot 25 (fn `0x76040E`) |
| `0x6D2ADA` | `0x6D29A0` | `strh.w r1,[r0,#0x5c]` | `[r8+8]` | `[r4+0x32]` | `0x1FC458` <- `VdfRawPinManager` vt+0x14 (vtable `0xD065C4` slot 5) |
| `0x75D9B6` | `0x75D9AA` | `strd r0,r0,[r1,#0x5c]` | `[r1+8]` | `r0` | `0x75D890` <- vtable `0xD32E50` slots 17, 18, 19, 26, 27 |
| `0x9DC83A` | `0x9DC790` | `strd r2,r2,[r1,#0x58]` | `[r7+8]` | `0xFFFFFFFF` | `0x9DC104` <- `0x3BD5B0` <- `0x9DAF46` <- ... <- tail call from `0x9B8FB0` |

- The readiness getter `vt+0x3E8` (`0x6CFA40`) is a 32-bit load and the setter `vt+0x3EC` (`0x6CFA46`) a 32-bit store. The two halfword stores (`0x6D2ADA` and the `0x135F06`-class sites) are narrower than the readiness word, so `0x6D2ADA` is not the readiness field unless the object layout differs [I].
- Vtable `0xD32E50`: 55 slots, no RTTI, no constructor found by the materialisation scan. The owning class is [U].
- `VdfRawPinManager` (vtable `0xD065C4`, materialised by constructor word `0x10C4854`): its slot `+0x14` has 483 generic vcall sites, not narrowed to an object [U].
- The accessor vtable `0xD06C04` is materialised in `0x1FEA28` (`movw/movt` at `0x1FEA32`), as E9636 recorded.

### Gate evidence: run `e9639-g2`

| gate | address | hits | epochs |
| --- | --- | ---: | --- |
| `E9639_RDY` (readiness, positive identity check) | `0x1F88BE` | 54,198 | 32901 to 59999 |
| `E9639_S754`, `S6D2`, `S75D9`, `S9DC` (the four stores) | as above | 0 each | |
| `E9639_F751`, `F754` (`0x751114`, `0x754CAA` entries) | | 0 each | |
| `E9639_F760`, `F76B` (vtable slots 10 and 25) | | 0 each | |
| `E9639_F75D` (`0x75D890`), `E9639_F1FC` (pin-manager slot), `E9639_F9DC` (`0x9DC104`) | | 0 each | |
| `ctl_cp_sys_ev_notify` (positive control) | `0x1E396C` | 27,912 | 32901 to 59999 |

Every gate address was checked with `a6700_refs check` (all are instruction starts or function entries, F-005). The readiness gate fires 54,198 times, so the DevPanel execute is active in the same run. The readiness zero (`[Z+0x5C] == 0` at `0x1F88BE`) occurs only at the first execute (2 hits at epoch 32901, E9636).

Flag `+0x30`: the writers observed in the window (E9636) are `0x1F8922` (zero, 2 hits at init) and `0x1F893E` (increment, every execute). `writes --offset 0x30 --base-from` lists about 320 sites with a base loaded from `[X+4]` or similar; they were not gated and are not identified as DevPanel accessor writers [U]. The one setter reached through `vt+0xB0` in the window is the DevPanel execute.

## 2. Owner word `E+0`

- [O] `E = [[r6+4]+0x20]`, the `MsgAccessor` `vt+8` result, is the pooled DevPanel record. In all 54,196 compares at `0x1F88E4` (E9636 `e9636-dp1`), `E+0..11 = 00000000 36000000 00000000`, so `[E+0] & 0xFFFFFF` is 0 and the owner branch never zeroes the flag.
- [O] The CP builder `0x1C9C48` (the 0x0101 job, E9622) builds its header on the stack (`movw/movt 0x2001/0x101` into `[sp+8]`), not in the pooled record. `a6700_refs writes --offset 0 --in 0x1C9C48` returns 0 sites, so the builder does not store word 0 with an immediate offset.
- [U] The producer of `E+0`, and of `[S+4]` (the subsystem owner word, also 0 in the run), is not located. No gate was placed on a record-creation site.
- [I] One possibility is that `E+0` is copied from the sender's word 0. The sampled AP payloads have word 0 = 0, which is consistent with a zero owner. This is not decoded.

## 3. The AP id `0x003E014D`

- [O] `OSAL_SND_SYNC_6458` (`libosal_uipc` `+0x6458`) fired 56 times in `e9636-dp1`: 54 with `x0 = 0x003E014D` (epochs 33028 to 59053) and 2 with `x0 = 0x80924127`. The same 56 appear in `e9639-g2` and `e9639-g3`. The 64-byte payload (deref of one of the 53 distinct buffers) is:
  - `+0x00` 0; `+0x08` 1; `+0x0C` `0xFFFFFFFF`; `+0x10` `0x003E014D` (the id); `+0x20` `0x02CF0014`; `+0x28` and `+0x2C` `0xFFFFFFFF`; `+0x30` `0x00000201` (cmd); `+0x38` `0x28` (length); `+0x3C` `0x55555555` (fill).
- [O] `a6700_refs switch 0x1BC13A --case 0x4D` and `--case 0x4F` both give `0x1BC46A` (see section 0, item 3).
- [O-neg] Run `e9639-g3` (gates `e9639_dsp_cp_gates.txt`):

| gate | address | hits | epochs | by `r0` |
| --- | --- | ---: | --- | --- |
| `E9639_TBH` (DISP dispatch) | `0x1BC13A` | 1 | 32931 | `0x19` (the 0x0119 request) |
| `E9639_DBLK` (block `0x1BC46A`) | | 6 | 32900 to 32931 | `0x29` x2, `0x2C` x2, others |
| `E9639_FWD` (forwarder `0x1C2204`) | | 6 | 32900 to 32931 | 6 distinct |
| `E9639_SEQ` (sequence case `0x1C154E`) | | 0 | | |
| `E9639_UPDY` (`SendVDF_UpdateYuv` `0x1CB7AC`) | | 0 | | |
| `ctl_cp_sys_ev_notify` (control) | `0x1E396C` | 27,912 | 32901 to 59999 | |

The 54 sends (epochs 33028 to 59053) are never dispatched by the DISP table in this window, and the `0x014F` route is not taken. The link delivery of these sends was not shown here; E9640 shows that they never reach the link.

## 4. Runs

| run | command (as recorded in the console) | gates | verdict | note |
| --- | --- | --- | --- | --- |
| `e9639-g1` | `--rung e9590 --like e9636-dp1 --machine-barrier --gates-cp artifacts/a6700-boot/gates/e9639_cp_gates.txt --gates-ap artifacts/a6700-boot/gates/e9636_dp_ap_gates.txt --epoch 60000 --name g1 --prefix e9639` | CP `e9639_cp_gates.txt`, AP E9636 set | **refused at pair resume**, harness verdict `error (exit 2)`, epoch 32900 | The `--like` binary (`e9634-12005d8`) predates emulators commit `60d1eab`, so `--machine-barrier` is refused: "the QEMU binary has no timebase-barrier properties". The dry run did not catch it. The receipt is the run's `harness.json` (WSL run root, not tracked). No gate data. The run's `gate.json` reads `launcher_rc: 0`, `refusal: []` and "13 of 13 never hit"; that summary is misleading (friction F-112). |
| `e9639-g2` | `--rung e9590 --like e9636-dp1 --gates-cp artifacts/a6700-boot/gates/e9639_cp_gates.txt --gates-ap artifacts/a6700-boot/gates/e9636_dp_ap_gates.txt --epoch 60000 --name g2 --prefix e9639` | 13 CP, 1 AP | reached 60000, wall 157 s | section 1 |
| `e9639-g3` | `--rung e9590 --like e9636-dp1 --gates-cp artifacts/a6700-boot/gates/e9639_dsp_cp_gates.txt --gates-ap artifacts/a6700-boot/gates/e9636_dp_ap_gates.txt --epoch 60000 --name g3 --prefix e9639` | 6 CP, 1 AP | reached 60000, wall 155 s | section 3 |

`--like e9636-dp1` inherits the binary, the preset and the diagnostic options of E9636. The two runs used the WSL run root; the `gate.json` summaries carry the epoch rates and the gate file hashes. Each run is log-only and observer-free (E9211).

## 5. Open questions and next boundary

1. [U] The trigger of the four `+0x5C` stores on a real camera. Next static step: narrow vtable `0xD32E50` by the allocation site of its object, and the pin-manager slot by its caller's object type.
2. [U] The producer of `E+0` and of `[S+4]`. Next: gate a record-creation site on the DevPanel path (the `MsgAccessor` `vt+8` user) and log word 0 of the record it builds. This needs one gate run, not made here.
3. [U] The CP-side receiver of the 54 sends. Answered in E9640 for the link (none): they stay on the AP.
4. [U] Whether readiness `Z+0x5C` can return to 0 on the DevPanel path in any run. Only the `0x754E36` store writes a constant 0 among the four, and it is not reached.
