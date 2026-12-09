# E9622 - K (DevPanel record `+0x24`) is the AP enum byte `msg+0x0C`, which every AP mode zeroes, so every mode parks the reply; AWAIT<1> has no timeout

- **Superseded in part by:** E9635 section 6 item 4: the statement that no DevPanel arm writes kind 1 holds only for the 0x0119 SetPanelReverse dispatch. The DevPanelCmdOutv class-1 arm writes kind 1 on each notify-generated record (claim C9240). The K-table reading of section 0 is not changed by this.

- **Date:** 2026-12-09. **Scope:** static only. No QEMU run, no gate run, no Ghidra save, no tracked-file edit, no commit. No camera, USB, SD or `/dev/mem`.
- **Labels:** [O] observed (CP and AP bytes decoded with Capstone, Ghidra read-only, gate log line); [I] inference; [A] assumption; [U] undetermined; [O-neg] negative observation.
- **Related:** E9620 (section 3.1 kind arm; sections 2.2 and 5 release reading), E9621 (callback invokers), E9615 (the reads of `r1` and `r2` that observe K), E9592 (AP mode table), E9582 (AWAIT<1> reading, confirmed here), E9618 (panel-reverse mode origin, F30), E9211.
- **Note:** `artifacts/a6700-boot/analysis/notes/e9622/e9622_k_source_and_await1.md`.
- **Images:** CP `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (CP VA = file offset + `0x108000`; decode `--space ghidra --base 0x108000 --arch thumb`). AP `artifacts/a6700-boot/analysis/usr_full/lib/appFw.so` (ELF VA = file offset; Ghidra = ELF VA + `0x100000`; decode `--space vaddr --arch arm64`). Tool: `python -m tools.research.a6700_disasm disasm|xrefs` (Capstone, read-only). PLT names from `.rela.plt` (pyelftools, read-only).

## 0. Answer in short

1. **K is not decided by the CP's own state, and it is not a payload field the AP varies.** K = `rec+0x24` is the CP builder's `enum` value (the AP message byte `msg+0x0C`), carried unchanged through the VdfDisplay `0x0101` record and the `0xF02E` forward. [O]
2. **The AP never sets `msg+0x0C`.** Every path of the AP wrapper that reaches the send zeroes it (`strb wzr,[x29,#0x5c]`, message base `x29+0x50`). So **K = 0 for all six AP modes**, and for the out-of-range default. [O]
3. **Arm table (DevPanel kind dispatch `0x6C7280`).** K = 0 or 1 park through the reply sink; K = 2 and K = 3 also end in the reply sink (kinds `0x3E` and `0x1A` are not 1, so the executor takes the reply branch); K >= 4 is a silent no-op. **No K value reaches the DevPanel execute path or the kind-1 sweep.** [O]
4. **Parking is the only outcome for every AP mode.** The AP mode cannot change whether the DevPanel record parks. [O] (static; sections 2 to 4)
5. **AWAIT<1> has no timeout.** It is a `std::condition_variable::wait` loop on the child's completion. It returns only when the child returns (the expected slot id) or when the value `0x2000` is posted. While the DevPanel reply is parked, the child does not return, so the AP does not proceed without the reply. [O]
6. **Open:** what releases a parked DevPanel entry on a real camera. The decoded release (the sweep, subsystem vtable `+0x38`) runs only at the tail of a kind-1 execute, which the DevPanel handler never produces. A second `vt+0x38` caller was listed (section 6); its owner is not identified. [O] and [U]
7. **Runs:** none in this record. The K value and the payload bytes were already observed in E9615 (`r1`, `r2`) and E9620 (`a1` to `a4`, `ctl`), so a new gate run would repeat them. See section 8.

## 1. Value chain (AP message to `rec+0x24`)

| # | step | address (space) | what it does | label |
|---|---|---|---|---|
| 1 | AP wrapper `vdf_set_panel_reverse`, `FUN_034b198c` (ELF) = `FUN_035b198c` (Ghidra) | ELF `0x34b198c` | Builds the 28-byte message at `x29+0x50`: header `0d 20 19 01 1c 00 01 80` (command `0x0119`, length `0x1c`). Body bytes b0, b1, b2 at msg+8..+0xA (`strb` to `x29+0x58..0x5a`). **msg+0xC is zeroed by `strb wzr,[x29,#0x5c]` at ELF `0x34b1a28`, before the send call `bl 0x34ad058` at `0x34b1a4c`.** No case writes `x29+0x5c`. | [O] |
| 2 | Sequence handler, DISP fid `0x24` | DISP `0x1BC46A` (CP), handler `0x1C1112` | Calls the builder with the received message in r0. | [O] E9584 table; call site `bl 0x1c9c48` at `0x1C1116` (xref) |
| 3 | Builder `0x1C9C48` | CP `0x1c9c48` | Writes `0x01012001` (sp+8) and `0x00010014` (sp+0xC); copies b0, b1, b2 from `[r4+8..0xA]` to sp+0x10..0x12; `enum = [r4+0xc]` (msg+0xC) selects the switch at `tbb` `0x1C9E02`; sends the 20-byte message `M = sp+8` (length `0x14`) to queue `0x9059000E`, completion `0x928407B9`. | [O] |
| 4 | Enum switch (the K writer) | `0x1C9E0A` (enum 0), `0x1C9E3A` (1), `0x1C9E4C` (2), `0x1C9E52` (3), `0x1C9E34` (other) | enum 0: `strb 0,[sp+0x14]`. enum 1: `strb 1,[sp+0x14]` and `sp+0x18 = [r4+0x10]`. enum 2 and 3: `strb 2/3,[sp+0x14]`. other: `strb [r4+0xc],[sp+0x14]` after an assert. **sp+0x14 = M+0x0C = K = enum.** | [O] |
| 5 | VdfDisplay `0x0101` record (queue `0x9059000E`, subsystem `0x1201540`) | executor `0x6D1154` / `0x6D100C` | Container copy of M into the record. The payload is `rec+0x20 = M+8` (b0 at `rec+0x20` = `01`, observed), and `rec+0x24 = M+0xC = 0` (observed). | [O] E9615 gates; [I] the container copy itself (not gated) |
| 6 | VdfDisplay kind-1 setter | `0x6B53D4` (command vt+0x10) | Calls `ref vt+0x74(1)`: `rec+8 := 1`. Returns 0. | [O] |
| 7 | VdfDisplay execute, forward builder | `0x6B53E6` -> `0x6B53F2` | `r5 = ref vt+8()` = `rec+0x20` (payload). Writes forward header word `0xF02E2001` (sp+8), length `0x00010014` (sp+0xC), then **copies 12 payload bytes `ldm r5,{r0,r1,r2}` to the forward body (sp+0x10..0x1B)**. So forward body byte 4 = payload byte 4 = `rec+0x24` of the `0x0101` record = K. Sends through `bl 0x1fe7b4` (`0x6B5452`). | [O] code; [O] observed forward `+0x24 = 00` (E9615 `FWD_PAYLOAD`); E9620 `D2FE4` gate (r1 = `0xF02E`) |
| 8 | DevPanel record `0x123D788` (subsystem `0x1239438`, queue `0x90590819`) | executor `0x6D100C` | `0x6D101E` zeroes `rec+8` (`strd r0,r0,[r4,#8]`). Validate = command `vt+8` = kind dispatcher `FUN_001F8680` (E9615). The dispatcher reads the payload through `ref vt+8` (`0x6CEE0A`, returns `rec+0x20`) and then `ldrb [result+4]`. | [O] E9615 |
| 9 | **K** | DevPanel `rec+0x24` (= forward body byte 4 = M+0x0C = builder enum) | `ldrb r0,[r0,#4]` at `0x6C7298` on the payload pointer. Observed K = 0 (E9615 `DPCMD_KIND_READ`, E9620 `KIND_VAL`). | [O] |

**Consequence:** K is the AP's `msg+0x0C` enum byte, passed unchanged. The AP writes that byte as zero for every mode, so the K value the CP sees is 0. [O]

## 2. Arm table: DevPanel kind dispatch `0x6C7280` (K = `rec+0x24`)

The dispatch reads K at `0x6C7298` and compares it with `cmp #2` (`0x6C729A`) and `cmp #3` (`0x6C72A0`).

| K | branch | `rec+8` written (via `ref vt+0x74`, ref+0xC = 1) | other calls | return and outcome | label |
|---|---|---|---|---|---|
| 0 or 1 | `blo 0x6C72C2` | 2 (`ref vt+0x74(2)` at `0x6C72C6`) | `fb vt+0xA0()` (`0x6C72D2`), then `ref vt+0x40(rec, status+1)` (`0x6C72EA`; E9620 reads this as the `rec+0x10` store); `ref vt+0x3C(0)` (`0x6C72F4`) | returns 0; the executor reads kind 2 and takes the reply sink (section 3) | [O] code; [O] E9620 `KIND01_ARM` (K = 0) |
| 2 | `beq 0x6C72F8` | `0x3E` (`ref vt+0x74(0x3E)` at `0x6C72FC`) | `ref vt+0x3C(2)` (`0x6C7306`) | returns 0; the executor sees kind `0x3E` (not 1) and takes the reply sink | [O] code |
| 3 | `0x6C72A2` | `0x1A` (`ref vt+0x74(0x1A)` at `0x6C72B6`) | matcher `0x6C7324(this, rec, r2, r3=0x1A, stack=1)` first; then `ref vt+0x3C(1)` (`0x6C72C0..0x6C7306`) | returns 0; the executor sees kind `0x1A` and takes the reply sink. The matcher completes a parked entry only if that entry has kind `0x1A` and class/command `0x2001/0xF02E` (`0x6C735A..0x6C7374`); otherwise `0x6C73E0` (not decoded [U]) | [O] code; matcher detail [U] |
| >= 4 | `0x6C7310` | none (`rec+8` stays 0 from `0x6D101E`) | `0x6C73F6(rec, 1)` error exit | returns 1; the executor sees kind 0 and returns with no reply and no park | [O] code |

**Executor branch after validate** (`0x6D109E..0x6D10E8`; the kind is read by `0x6CEF06` from the low byte of `rec+8`):

| kind (`rec+8`) | branch | outcome | label |
|---|---|---|---|
| 0 | `beq 0x6D105C` | return 0. No reply, no park, no sweep. | [O] |
| 1 | `0x6D10B2` -> subsystem `vt+8` = `0x6D1155` (execute `0x6D1154`) | execute, then the sweep `subsystem vt+0x38` at `0x6D1182..0x6D1186` (unconditional tail). | [O] |
| other (2, `0x3E`, `0x1A`, ...) | `0x6D10E8` -> subsystem `vt+0xC` = `0x6D1197` | reply: `this+0x1A0` and `0x6CEE02`, then `b.w 0x6D2416` (reply sink). The sink parks the record in pool entry (E9620: `POOL_SINK_OK`). No send, no sweep. | [O] |

**Result:** K = 0, 1, 2 and 3 all end in the reply sink (park). K >= 4 is a silent no-op. **No value of K takes the DevPanel execute (`0x6C746A`, vt[5]) or reaches the kind-1 execute on `0x1239438`**, because the DevPanel handler never writes kind 1 (its writes are 2, `0x3E` and `0x1A`, and the executor zeroes `rec+8` first). [O]

## 3. AP mode to K map

| AP mode (E9592 table) | body b0 b1 b2 at msg+8..+0xA | msg+0x0C (enum) | CP K | DevPanel arm | outcome |
|---|---|---|---|---|---|
| 0 | 0 0 0 | 0 (zeroed, section 1 step 1) | 0 | K < 2 | park (reply sink) |
| 1 | 0 1 1 | 0 | 0 | K < 2 | park |
| 2 | 1 1 0 | 0 | 0 | K < 2 | park (observed: E9615 `FWD_PAYLOAD` `+0x24 = 00`; E9620 `KIND_VAL` = 0 in a3 and a4) |
| 3 | 0 1 0 | 0 | 0 | K < 2 | park |
| 4 | 1 0 1 | 0 | 0 | K < 2 | park |
| 5 | 0 0 1 | 0 | 0 | K < 2 | park |
| > 5 | assert, zero body (E9592) | 0 | 0 | K < 2 | park |

- The modes change only b0, b1 and b2, which the builder copies to M+8..+0x0A and the forward copies to body bytes 0..2. None of them reaches K. [O]
- The only AP input that reaches K is `msg+0x0C`. The wrapper's mode table never writes it: its stores are to `x29+0x58..0x5a` only, verified by listing all `str` and `strb` instructions in `0x34b198c..0x34b1b14`. [O]
- The CP side agrees with the AP side: the E9584 and E9586 bytes of M are `01 20 01 01 | 14 00 01 00 | 01 01 00 00 | 00 ...`, so `M+0x0C = 0` on the wire for mode 2. [O] (E9584 and E9586 logs)
- **Answer to "does any AP mode take the execute path?":** no. All six modes, and the default, give K = 0 and park. [O]

## 4. Corrections to earlier notes (as carried in this record)

1. **E9620 sections 2.2 and 5** ("another message on `0x90590819`, any kind, releases E"): incomplete. The sweep `0x6D1504` (subsystem `vt+0x38`) runs only at the tail of a kind-1 execute (section 2). A second DevPanel message releases E through that tail only if it produces kind 1 on `0x1239438`, and no DevPanel arm does. The walker and sweep chain as written in E9620 therefore cannot release a DevPanel record through the DevPanel's own execute. A release needs another `vt+0x38` caller (section 6) or a path not decoded. [O] for this record; [I] for the walker-side reasoning.
2. **E9592 Q2b** ("the mode changes only the body bits"): still true for the routing key. Add: the enum byte `msg+0x0C` is the K source (builder `0x1C9E02`). It is zero for every mode, so this does not change the E9592 verdict. [O]
3. **E9615 section 3** ("the executor is unreachable for kind 1 under any `rec+0x24`"): confirmed. Add the consequence: kinds `0x3E` and `0x1A` (K = 2 and K = 3) also take the reply sink, not an error. [O]
4. **E9582 section 6** ("AWAIT<1> waits without timeout"): confirmed (section 5 here), with the mismatch retry path added. [O]

## 5. AP AWAIT<1> (`FUN_0332de04`, ELF `0x322de04`): timeout or alternative wake?

**Answer: no timeout. The only wakes are the expected slot id and the value `0x2000`.**

- Wait: `while (queue head == tail) condition_variable::wait(cv = this+0x128, lock)`. The call is `bl 0x176b450` (ELF `0x322de84`), a PLT stub resolved to `std::condition_variable::wait(std::unique_lock<std::mutex>&)` (`.rela.plt`, GOT `0x4f1fb20`). It takes no timeout argument and has no predicate beyond the head and tail test. [O]
- Pop path: value `v = [head]`. `v == 0x2000` -> return 1 (`0x322debc`). [O]
- `v == expected slot` (`w26`, the child's slot id) -> move `v` to queue `this+0x28` (`bl 0x322db94`), return 0 (`0x322df14`). [O]
- Otherwise: log an assert (`0x322df1c..`), set `w20 = 1`, `usleep(100000)` (`bl 0x176b610` = `usleep`, `w0 = 0x186a0` = 100000 us, `0x322df94`), a hook (`0x356ecd4`), forward `v` to `this+0x28`, and loop back to the head and tail test. [O]
- The child's completion poster `0x322dbc8` pushes its slot id into queue `this+0xa8` (write pointer `+0x30`) and notifies cv `this+0x128` (`bl 0x176c930`). It has no direct `bl` caller in appFw (no xrefs); it is reached through a pointer, so its caller is [U].
- Who posts `0x2000` is not identified [U]. The child's own completion is the expected slot, posted only when the child returns.
- Child receive: `send_and_wait` (`0x34ad058`) calls `osal_rcv_msg_tmo(scoped, &msg, w2 = 0xFFFFFFFF)` (`0x34ad2ac..0x34ad2b0`; `.rela.plt` name `osal_rcv_msg_tmo`, GOT `0x4f1fb78`). [O]
- The timeout value `0xFFFFFFFF` means "block until a message" in the repository's guest-UIPC model of the same OSAL ioctl (`src/a6400/execution/guest_uipc.py`, `handle_rcv_msg_tmo`: timeout `0xFFFFFFFF` blocks). That is a model of a different project's kernel ioctl, not a contract for this image. [I]

**Consequence:** the child cannot return without the 12-byte reply. The reply is parked in the CP's DevPanel pool (section 2), and nothing in the decoded path releases it, so AWAIT<1> does not proceed. The AP sequence (`run_i`) is blocked until a release or a `0x2000` post. [O] and [I]

## 6. What releases a parked DevPanel entry on a real camera (open)

- The decoded release is the sweep `0x6D1504` (subsystem `vt+0x38`), which releases an entry when its walker flag (`+0xa` or `+0xb`) is set and `+0xd == 0` (E9620 section 2.2). The sweep is called only at the tail of a kind-1 execute (`0x6D1182`), and no DevPanel arm writes kind 1 (section 2). So through the DevPanel's own execute, the release never fires. [O]
- A scan of the CP image for `ldr r1,[rN,#0x38]; ... blx r1` (read-only script, Thumb 16-bit, window of 3 halfwords) gives 35 sites. Most are other objects. Two sites needed follow-up:
  - `0x6C3862` (`ldr r1,[r0,#0x38]; blx r1` on r4) follows `0x6C3848` (`ldr r1,[r0,#0x34]; blx r1` on r4), which looked like the same walker and sweep pair as the subsystem. It is in the function that starts at `0x6C3814` (`push {r4-r7,lr}`), called from `0x6C37AC` inside the function at `0x6C3788`. That function has no direct `bl` caller (no xrefs), so it is reached through a vtable. Whether r4 is the DevPanel subsystem or another object was [U]. [O] sites; [U] owner.
  - `0x6C4400` (r8) and `0x6C462A` (r8) are further `vt+0x38` sites in the same region; owner [U].
  - The other scan hits (for example `0x6E6BB8`, the E9621 vtable site) are not subsystem sweeps by the E9621 analysis.
- **Implication for the real camera (argument [I]):** with K = 0 for every AP mode, the DevPanel record parks for every mode. A booting camera does not wedge at AWAIT<1>, so on hardware either (a) a release path exists that the decode does not reach (for example the `0x6C3862` function, or a `0x2000` post), or (b) the real AP does not reach this child with this route (the writer of `this+0x2EC`, value 2 before `run_i` per E9618, is not found). The AP mode cannot be the switch, because no mode changes K. [I]

## 7. Failures and limits

- Static decode only. The stop claims are [I] (E9211). The DevPanel parking and the non-release are observed in gate logs (E9620), not proven by an observer-free stop run in this record.
- The VdfDisplay container copy from M to the record (`rec+0x20 = M+8`, `rec+0x24 = M+0x0C`) is observed at two points (E9615 values), but the copy code is not gated [U].
- The matcher `0x6C7324` completion and its `0x6C73E0` else path are not decoded [U].
- The owner of `0x6C3814` / `0x6C3788` and of `0x6C4400` / `0x6C462A` is not identified [U].
- Who posts the value `0x2000` to queue `this+0xa8` is not identified [U].
- The `vt+0x38` scan was a heuristic pattern search, not a complete call graph.

## 8. Runs

None made. Reasons:
- K (`rec+0x24 = 0`) and the forward payload bytes are already observed in gate runs: E9615 (`FWD_PAYLOAD`, `REC_PAYLOAD`, `DPCMD_KIND_READ`) and E9620 `a1` to `a4` (`KIND_VAL` and `KIND01_ARM` in `a3` and `a4`; `ctl` is ungated). The enum source is confirmed statically (sections 1 and 3). A gate run would repeat those observations.
- A test that changes `msg+0x0C` (for example enum 3) would be a model or input change, which this record does not authorize.
- A useful next run is gate-only, from rung `e9590` with binary `mtgst-e9607eq-fed95516`, to identify the owner of `0x6C3814` and whether it runs for the DevPanel record (gates on `0x6C3814`, `0x6C3862` and `0x6C3788` with the record pointer). It needs a new gate file, which was not made here.

**Static reproduction commands (read-only, repository root):**

```
venv/Scripts/python.exe -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space ghidra --arch thumb --addr 0x1C9C48 --len 0x1f0
venv/Scripts/python.exe -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space ghidra --arch thumb --addr 0x1C9E34 --len 0x120
venv/Scripts/python.exe -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space ghidra --arch thumb --addr 0x6B53D4 --len 0x2a0
venv/Scripts/python.exe -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space ghidra --arch thumb --addr 0x6C7280 --len 0x140
venv/Scripts/python.exe -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space ghidra --arch thumb --addr 0x6D1000 --len 0x100
venv/Scripts/python.exe -m tools.research.a6700_disasm disasm artifacts/a6700-boot/analysis/usr_full/lib/appFw.so --space vaddr --arch arm64 --addr 0x34b198c --len 0x190
venv/Scripts/python.exe -m tools.research.a6700_disasm disasm artifacts/a6700-boot/analysis/usr_full/lib/appFw.so --space vaddr --arch arm64 --addr 0x322de04 --len 0x1a0
venv/Scripts/python.exe -m tools.research.a6700_disasm xrefs artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space ghidra --arch thumb 0x1C9C48
venv/Scripts/python.exe -m tools.research.a6700_disasm xrefs artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space ghidra --arch thumb 0x6C3814
```

## 9. Open questions and next boundary

1. Owner of `0x6C3814` / `0x6C3862` (and `0x6C4400`, `0x6C462A`): decode the vtable that holds `0x6C3789` / `0x6C3815` (vtable word scan), then check whether that object is the DevPanel subsystem (`0x1239438`). Then a gate-only run to see whether it runs for the `0x0119` record. [U]
2. Who posts `0x2000` to the AP await queue (`this+0xa8`), and who calls `0x322dbc8` (indirect). [U]
3. Writer of the AP `this+0x2EC` (open in E9618). If the real camera holds a value other than 2, the AP would not send this child. [U]
4. Whether a DevPanel record can reach `rec+8 = 1` under any input (no DevPanel arm writes it [superseded in part by E9635 section 6 item 4: the DevPanelCmdOutv class-1 arm writes it], and `0x6D101E` zeroes it). This affects whether the sweep tail can run for DevPanel at all. [O] for the arms; [U] for any other writer.
5. This record is not a map update: `docs/map` was not changed for it.
