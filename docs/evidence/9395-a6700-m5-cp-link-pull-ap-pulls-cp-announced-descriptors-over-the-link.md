# E9395 - ILCE-6700 co-sim M5: opt-in `cp-link-pull` lets the AP pull CP-announced descriptors from real CP DRAM over the link; 5 pulls complete, the AP receive head moves 0 -> 9, the paired second pull is refused as "already outstanding" (4 DMA fails)

Date: 2026-12-02. Scope: milestone M5 step (AP reads data the CP announced, over the link, from CP RAM), host-only (two QEMU processes, no camera, no USB). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Builds on E9394 (M3 recipe `m3-c`, refused pull of `0x01E1FEC0`), E9376 (bell), E9393 (lockstep), E9226/E9254 (READ_REQ/READ_RESP endpoints). Claims C1079-C1081.

## 1. Contract change (AP machine `sony-a6700.c`, default off)

New machine property **`cp-link-pull`** (bool, default off; effective only with `cp-link`, because it is applied where the link backend is bound to pciedma).

- **Descriptor record [A layout].** For each inbound CP `WRITE` (space AP) that the AP already applies under the existing AP-page allow-list, every part of length `0x20` (one ring slot) is read as `u64 CP address @+0, u32 length @+8`. It is recorded in a 64-entry ring only if `1 <= len <= 0xFF8` and `[addr, addr+len)` lies inside the CP DRAM map `[0, 0x10000000)` (`cp.dram`, `CP_DMAC_LOCAL_SIZE` in `sony-a6700-cp.c`). Otherwise the slot is logged as "not a pullable descriptor" and not recorded. The field layout is an assumption from one decoded entry (E9394 4.2: `c0 fe e1 01 00 00 00 00 28 00 00 00 ...` and the refused pull src `0x1E1FEC0` len `0x28`). Every pull of this record matched the field values exactly (section 3), so it is consistent but not statically decoded.
- **Validation rule.** In the bank-B `{9,6}` branch, the existing CP-pool and CP-ring-page routes come first and are unchanged. Only a source that matches neither (today's refusal "B2: bank B src is neither the CP pool nor a CP ring page") is tested, and only when the flag is on: `1 <= len <= 0xFF8`, the range lies inside CP DRAM, and **containment** in a recorded descriptor (`desc.addr <= src && src+len <= desc.addr+desc.len`). Containment is chosen because the format of the descriptor's consumers is not decoded. The log line says `exact` or `contained`, and every pull in this record was `exact`. Failure refuses with a new specific reason, and the dst check (AP DRAM) and the single-outstanding-pull rule are unchanged. With the flag off, the code path and refusal string are byte-identical to before.
- **Transfer.** No new frame type and no protocol version change. The AP sends the existing `READ_REQ` with **space `CP_POOL` (2), PA = the CP address**. The CP endpoint already answers `CP_POOL` from CP DRAM `[0, 0x10000000)` (`cp_link_serve_read`), and the harness bridge already forwards AP `READ_REQ` `CP_RING/CP_POOL` to the CP and the `READ_RESP` back for an outstanding id. The AP completes the DMA through the existing `a6700_pciedma_link_read_resp` (bytes into AP DRAM first, then done bit). No byte is produced by the AP.
- **Log (model log).** `a6700-pull: descriptor #n recorded from CP WRITE #k slot AP PA ...: CP addr ... len ...`, `a6700-pull: REQUEST id ... validated against descriptor #n {addr, len, CP WRITE #k, slot AP PA} (exact|contained)`, `a6700-pull: DONE #m id ... CP addr ... len ... -> AP DRAM ... sha256 <hex> (descriptor #n)`, and `a6700-pull: FAILED ...` on a refused `READ_RESP`.
- Python side: unchanged (bridge, `a6700_link.py`, CP C endpoint). Focused tests `tests.test_a6700_link_harness`, `tests.test_a6700_cp_link_transport`, `tests.test_a6700_link_backend`: OK. No new unit test: the rule is C-only, and a Python twin is excluded by `emulators/qemu-a6700/AGENTS.md` section 6. The receipts below are the test.

## 2. Inputs and tool identities [O]

| Item | Identity |
| --- | --- |
| QEMU | `~/qemu-a6700-build/m5/qemu-10.0.0/build/qemu-system-aarch64`, SHA-256 `8bce50a92914db4dd9a04fe54ff3670c9a42a3718786c4a544f3324bc5adb2d5`, built from the working tree of 2026-12-02 (includes the M1 B3 timebase header, runctl, UART tap, `a6700-logrl.h`). `strings` shows `cp-link-pull`, `timebase-quantum-ns`, `runctl-uart-stop`, and the `a6700-pull: DONE` format. The first build attempt failed on a missing `a6700-logrl.h`, which another agent added during the build. The incremental rebuild succeeded (`m5-build.log`, `m5-build2.log`). |
| CP image / config E inputs | as E9394 section 1 (`cpapp-b.bin` `61b7fe5c...`, caminit overlay backup, `idt_cam.bin` preload, NOR image) |
| AP options | the E9394 `m3-c` set: `gpe-execute,gpe-draw,hwtimer-irq,sfifo-complete,sysv-clock,adc-complete,gpio-model,cp-stub,pcie-ep,pciedma,crypt-window-wait,cp-link-bell=on` plus `cp-link-pull=on` (flag arm) or nothing (control) |
| Receipts (git-ignored) | `artifacts/a6700-boot/m5-p1`, `m5-p2` (flag on), `m5-c1` (flag off) |

## 3. Runs (lockstep 1000 us, runctl mode, guest budget 16 s, idle detector off) [O]

| Run | `cp-link-pull` | Verdict | Epochs | `trace_sha256` | Harness checks |
| --- | --- | --- | --- | --- | --- |
| `m5-p1` | on | budget (both machines at guest 16.000 s, AP icount 7,951,339,432, CP 258,765,917) | 15,999 | `41211d878dfc0aa7...` | fail: `no-dma-fail` (4 `PCIeDMAC transfer fail` lines) |
| `m5-p2` | on | budget, same icounts | 15,999 | `41211d878dfc0aa7...` | same single failure |
| `m5-c1` | off | budget (AP 7,951,339,432, CP 258,637,162) | 15,999 | `acca445d1e100e7d...` | pass |

Skew 0 at every boundary in all three runs, timebase `errors []`. The user reported killing QEMU after the runs. All three had already ended at their budget (`summary.json` verdict `budget` on both machines), so the receipts are complete.

### 3.1 Pulls (`m5-p1`, identical in `m5-p2`) [O]

| Pull | CP addr | Len | AP dst | Descriptor (CP WRITE, slot) | SHA-256 of the CP bytes |
| --- | --- | --- | --- | --- | --- |
| 1 | `0x01E1FEC0` | `0x28` | `0x4081FCF00` | #0 (WRITE #1, `0x403F82020`) exact | `87af7dc90d520ab91d7f582873e5e027d348986360dafef92e7b29cfc3870c57` |
| 2 | `0x01C72800` | `0x14` | `0x408052780` | #2 (WRITE #3, `0x403F82060`) exact | `85ef44bdad2dae63c7a126831e8a31c7877125c7f5d0a91ddc192295a0fdb69f` |
| 3 | `0x01E1FDC0` | `0x14` | `0x4081FCE80` | #4 (WRITE #5, `0x403F820A0`) exact | `4c4a299460a758de9c910060e4b462e10e888263b9c04ca29164df87532bc1b8` |
| 4 | `0x01E1FCC0` | `0x14` | `0x4081FCD80` | #6 (WRITE #7, `0x403F820E0`) exact | `440effaab21ccd615b94ce82c90c1eb532363693e3c951abee5d7b4fe667bbfb` |
| 5 | `0x01C72700` | `0x14` | `0x408052680` | #8 (WRITE #9, `0x403F82420`) exact | `4b6c1125b8881ffe3b90711191e41f6eeaaf6871e26de104b0fc6cb9ef142e4a` |

- The CP log shows the five matching `READ_REQ id N space 2 PA ... -> READ_RESP #N` lines. These are the **first CP READ_REQ frames in the co-sim** (E9394: 0). The cross events `link-first-cp-read-req` and `link-first-cp-reply-in-ap-bank` both fire at **epoch 5053** (guest 5.053 s, upper bound by one quantum). The first reply lands at AP DRAM `0x4081FCF00`, 40 bytes, first 16 `00 00 00 00 03 00 00 00 0e 00 00 00 00 00 00 00`.
- 21 descriptors were recorded by 16 s (WRITE #1-#9 and #24-#34; lengths `0x28`, `0x14`, `0x24`, `0xD0`). The CP WRITEs into the LOW window (`0x403F80020..`, WRITE #10-#12, slot words `0x4081FFxxx`, i.e. AP addresses) are **not recorded** (outside CP DRAM).

### 3.2 Downstream effects [O, I]

- **AP receive head moves.** The AP-stub ring tracker on page 0 reports `head` 0 -> 1 -> 3 -> 5 -> 7 -> 9 at guest about 5.05 s (tail 9). In the control, `head=0` to the end (tail 21) [O]. So the AP consumes the first nine CP ring entries only when it can pull their descriptors [I, flag-only difference].
- **The next refusal: the paired pull.** The guest issues bank-B pulls in pairs: the second pull (descriptors #1, #3, #5, #7: `0x01E1FE40`, `0x01C72780`, `0x01E1FD40`, `0x01E1FC40`, all `0x14`) arrives while the first is still awaiting its `READ_RESP`. The model's single-outstanding rule refuses it: "B2: a bank-B pull is already outstanding" (4 refusals). The guest prints `(pcieif_dma_cb:65)PCIeDMAC transfer fail` four times (5.053-5.056 s) [O]. The guest still advances the head over those entries [O]. Whether the content of the failed entries is lost to the AP application is [U].
- **The head stops at 9.** Entries 9-20 (WRITE #24 onward, from about tail 10) are never pulled: no further bank-B issue by 16 s, `head=9 tail=21` at the end [O]. The CP sends **0 BELL frames to the AP** in both arms (AP `a6700-cp-link: BELL ch` count 0) [O-neg]. That the AP receive path waits for a CP->AP doorbell (P17.4 / INTID 92) for the second batch is [I], not shown.
- AP->CP doorbells: 24 CP `BELL ch 0 -> INTID 290` with the flag on, 15 in the control. CP WRITEs to the AP: 58 vs 49 [O]. The pulls therefore also change AP->CP traffic [I].
- Scanout: the recipe has no `display-scanout`, and neither model log has a draw line, so the **AP draw count is not measured** in this recipe [U]. It is not claimed to change.

### 3.3 Determinism [O]
`m5-p1` and `m5-p2` are byte-identical in `timebase-samples.jsonl` (15,999 rows, `cmp` equal) and in AP `uart0.log`. They have the same `trace_sha256`, the same five pull hashes and the same refusal sequence. The control differs, as expected.

## 4. Limits, assumptions
- [A] Slot layout `u64 addr @+0, u32 len @+8` (one observed entry family; 5/5 exact matches, no static decode of the CP sender).
- [A] CP DRAM map `[0, 0x10000000)` as the CP machine's `cp.dram`. The CP endpoint applies the same bound independently.
- The single-outstanding-pull rule predates this change (E9226). The 4 DMA failures are the existing fail-closed behaviour, now reached. Queueing a second pull is a contract decision and not part of this change.
- The CP Adam state word was not read in these runs [U].

## 5. Repeatability and next boundary
- Repeatable: two flag-on runs are identical, and the control keeps the E9394 refusal ("neither the CP pool nor a CP ring page", 1 refusal, head 0).
- **Next boundary (M5):** (1) the guest issues a second bank-B pull on q=0 before the first `READ_RESP` lands under lockstep (one-quantum latency). Decide from the AP `pcieif` driver (the `pcieif_dma_cb` path) whether the hardware queues a second issue. If so, add an opt-in FIFO of outstanding pulls, completed in issue order, rather than refusing. (2) The AP stops at head 9 with 12 unconsumed CP entries and no CP->AP BELL. Check whether the CP's sender rings the AP after the second batch, and whether the CP's INTID-side doorbell register is modelled on the CP machine.

## 6. Commands
```text
S=<session scratchpad>/run_m5.sh   # wrapper: the E9394 m3-c recipe with QBIN=m5 and --max-wall/--qemu-timeout 900
# R=repo root, B=$R/artifacts/a6700-boot
QBIN=$HOME/qemu-a6700-build/m5/qemu-10.0.0/build/qemu-system-aarch64 \
venv/bin/python -m tools.research.a6700_link_harness $B/<m5-p1|m5-p2|m5-c1> --side both --peer protocol \
  --timebase lockstep --quantum-us 1000 \
  --machine-opts "gpe-execute=on,gpe-draw=on,hwtimer-irq=on,sfifo-complete=on,sysv-clock=on,adc-complete=on,gpio-model=on,cp-stub=on,pcie-ep=on,pciedma=on,crypt-window-wait=on,cp-link-bell=on[,cp-link-pull=on]" \
  --qemu-timeout 900 \
  --cp-extra "--backup $B/analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin --mmio-stop off --cp-camtdl-ports 5 --cp-tdlaif-ports 3 --cp-ospi-model --cp-ospi-flash $R/artifacts/tests/a6700-nor-image/nor_flash.bin --cp-dram-window --preload 0x9139000=$B/analysis/idt-cam-preload-9315/idt_cam.bin --cp-pc-sample --cp-pc-sample-window 4300000000:6500000000 --max-wall 900" \
  --ap-extra "--max-wall 900" --budget 16 --idle 0
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/m5
venv/bin/python -m unittest tests.test_a6700_link_harness tests.test_a6700_cp_link_transport tests.test_a6700_link_backend -q
```
Processes: all runs ended at their guest budget through the harness (no SIGTERM or SIGKILL by me). The runs were sequential, one co-sim at a time (slot 1). Afterwards `ps` showed no QEMU, runner or harness process of mine.
