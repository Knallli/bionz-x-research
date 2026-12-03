# E9552 - ILCE-6700 co-sim: the refused Icdt q=5 transfer is a single `kind 9 len 0x140000` AP-to-CP entry (dst `0x83a793000`) and a side effect for the AP; the AP UI main thread stalls inside `presenter_controller_manager::process_event` on a type-3 event `0x01000081` after the OSD present semaphores were released; no model contract added

Date: 2026-12-03. Host: Windows PC, QEMU built and run in WSL Debian. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown. Follows E9551 section 6. No camera, no USB, no SD. Observer rule E9211: plugin gates only, no gdbstub, no single-step.

## 0. Verdict

| Question | Answer |
| --- | --- |
| What is the Icdt q=5 transfer? | **[O]** One list entry `kind 9, len 0x140000, src 0x438fb4000, dst 0x83a793000` (the refusal line printed by the new log-only diagnostic, section 3.1), bank A, queue 5, command `0x300`. `0x140000` is the OSD AP DMM extent size of E9249 and `src` is in AP DRAM (`0x400000000` base). `dst` low 32 bits `0x3A793000` lie inside the CP `memcfg2` range `[0x1B800000, 0x40000000)` of E9249 section 0 item 5, so `dst` is **[I]** a PCIe outbound address `0x8_0000_0000 + CP physical address`; that offset is **[U]** (not decoded in this record). |
| Is the refusal the AP blocker? | **No [O + I].** The AP present path completes after the refusal: `grm::Semaphore::lock` 5 hits, `unlock` 5 hits, every lock has its unlock, the last unlock (sem `0x0288604F`, caller `0x7fa37b4d40`) at plugin icount 563.83M, after `OSD_PRESENT` (x1 = swap 1, 640x480 `0x280/0x1E0`) at 559.56M. av-cam ignores the transfer status (E9249 section 2.7, **[O static]**), and the AP-local `0x6003` ack that unlocks the semaphore follows it. The refusal is a side effect that loses the OSD data for the CP, not a wait of the AP. |
| What is the real stop? | **[O]** The appFw UI loop enters `presenter_controller_manager::process_event` (`D1`, Ghidra `0x027d1584`, ELF `0x26d1584`) a third time at plugin icount 569,238,642 with a **type-3 event, id `0x01000081`** (event bytes `03000000 7f000000 81000001 81000001`, the type-3 branch calls vtable slot `+0x88` of the controller, decompiled switch) and never reaches `L6_tail` (`0x3617858`) or `L1_loop_top` again (last hits 569.13M / 569.21M). Hits 1 and 2 (type 3 id `0x010000d7`; type 2 count 5) returned. Which function under the `+0x88` call waits, and on what, is **[U]**. |
| Does the AP do anything afterwards? | **[O]** (run r1, section 4) from rung `e9551-e37000` to epoch 41000: zero hits of every appFw frame-loop/UI gate, zero AP UART bytes, no new pciedma refusal, only ring traffic (last AP bell 406). The four further `err(-1)` lines at 35.12..35.22 s of E9551 were produced before epoch 37000; their caller is **[U]** (second-resolve pairs `#212..#225`, src `0x81cf61d0`/`0x828261d0`, no `0x2001`/`0x2002` around them). |
| `pcie_set_link current=1/target=3` | **[I]** noise. E9349 (C983): with `pcie-link-gen3` off the boot prints 104 such errors, with it on none, and the boundary does not move. It is an AP machine option, which is part of the rung identity, so it cannot be enabled on the e9551 rungs without a cold boot (not done). Not a cause of the stall. |
| The two "unmodelled request" lines | **[I]** mislabelled CP-originated messages. `dst=0x8285074f len=24 src=0x92850750` is the CP's reply to AP request #60 (`dst 0x92850750 src 0x8285074f len 0x1000`, CP log line 113); `dst=0x81cf61cf len=56 src=0x90590818` is a CP message (service `0x9059xxxx`) to the AP. The AP-side stub scanner prints them although the real CP wrote them into the AP ring; no model reply is needed. |
| Implemented | A log-only diagnostic in the existing pciedma link refusal (section 2). No contract, no reply, no option. **No evidence-backed contract exists** (section 5). |

## 1. Inputs and identities

| Item | Value |
| --- | --- |
| Source state | `emulators/qemu-a6700/hw/arm/sony-a6700.c` sha256 `f85c89acec329eb70200b28d0ee56260b6a22524dd4580a097db4a062c0f4da2` (E9551 tree plus the 9-line diagnostic of section 2; `sony-a6700-cp.c` unchanged `32e04991...`) |
| Build | `sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/mtg-e9551/qemu-11.1.4 ~/qemu-a6700-build/mtg-e9552` (log `~/qemu-a6700-build/build-mtg-e9552.log`) |
| New binary | `~/qemu-a6700-build/bins/mtg-e9552-25e5b486/qemu-system-aarch64` sha256 `25e5b486ff17aa3d126ec3d533ffbd24507133c190f0aff2b6d9adc3295020a1`; `bins/current`, `bins/mtg-e9551-1853a081` and every other bin untouched |
| Plugin | `libpc_gate_trace.so` sha256 `dd8258a1...` (byte-identical to E9551); the runs used `artifacts/a6700-boot/plugins/mtg-e9551-1853a081/` |
| Gates | AP `artifacts/a6700-boot/gates/e9552_ap_gates.txt` sha256 `801c6a5ec5d41b4be64e32cbf7236d4c13df128c06b4e37a9f9e72292b4c6e38` (= `e9517_ap_gates.txt` with `D1` getting `tkey regs=x0,x1,x30 deref=x1+0x0:32` and added `OSD_PRESENT_110e90`, `GRM_SEM_LOCK_11beb4`, `GRM_SEM_UNLOCK_11bef4`, `OSAL_SND_SYNC_6458`, `OSAL_RCV_TMO_6468`, `OSAL_WAI_SEM_4858`, `OSAL_SND_DIRECT_7e30`, signatures from `e9448_nav5/nav6_gates.txt`); CP `e9551_cp_gates.txt` unchanged |
| Launchers | `artifacts/a6700-boot/analysis/notes/e9552/cosim.sh` (sha256 prefix `dd823b5f`; rebind `A6700_REBIND_QEMU=1853a081...`, no CP-args rebind) and `cosim_from_e9518.sh` (prefix `16008b9d`; rebind `07a4879c...` plus the declared CP tokens, as in E9551) |
| Rungs used | `e9551-e37000` (first load: **identity accepted with the recorded rebind NOTICE, both machines resumed at epoch 37000, ran to epoch 41000**; this is the first check of the e9551 rungs); `e9518-e28500` (r2) |
| Logs | `artifacts/a6700-boot/analysis/notes/e9552/{r1,r2}/` (harness, AP/CP run output, AP/CP gate logs, UART) |

## 2. Implementation (log only)

`a6700_pciedma_link_issue` (AP machine, cp-link backend): for `q != 0` with command `0x300` the command list is now parsed before the refusal so that the existing `link REFUSE` line prints its entries (`[kind K len L src S dst D]`). Nothing is written, queued, acknowledged or completed; the verdict, error bit 16+q, the refusal count and the `why` string are unchanged. It is not an option because it changes a log line only; guest-visible behaviour of every existing run is identical **[I]** (no control run; owner rule). The `cp-dmatx` route of E9256 exists only for the stub peer (`cp-peer`, requires `cp-icdt-reply`) and is not part of the co-sim option set (the real CP answers the DMM resolve).

## 3. Observations

### 3.1 The refused list [O] (run r2, `ap/run.out`)

```text
a6700-pciedma: link REFUSE bank A q=5 cmd=0x300: q != 0: not pcie-if (A5/B3) (refused #3) [kind 9 len 0x140000 src 0x438fb4000 dst 0x83a793000]
```

AP UART: `[29.622669] [Icdt](946)pcidma_transfer_async_cb err(-1)`, then `pcie_set_link` errors at 29.636 and 30.651 s. The list has one entry and no kind-6 link in the parsed window (`n = 1` terminated or not is not printed; the engine in E9249 builds kind 1 data / last kind 9 / kind-6 link, so this is a one-extent transfer **[I]**). The AP `0x2001`/resolve/`0x2002` exchange of this transfer is in the CP log (`#66..#70`): resolves `0x9061003C` `#66,#67,#69`, osdTrans `0x2001` `#68`, `0x2002` `#70`. The size check of icdt passed (no `interchip_dmm_size_check` line), so the real CP's resolve reply described an extent of at least `0x140000` bytes **[O]**.

### 3.2 AP gates, run r2 (from `e9518-e28500`, plugin icounts; about 0.5 G per guest second **[A]**, so 569M is about 29.6 s, coinciding with the err line)

| Gate | Hits | First / last icount |
| --- | --- | --- |
| `G8d_drawFramebuffer` | 1 | 543.75M |
| `GRM_SEM_LOCK` | 5 | 544.12M / 559.24M (sems `0x02886052`, `0x0288604F`, `0x02886051`, `0x02886050`, `0x02886053`) |
| `OSD_PRESENT` | 1 | 559.56M (message: swap 1, 640x480) |
| `GRM_SEM_UNLOCK` | 5 | 559.18M / 563.83M (every locked sem unlocked; the last is `0x0288604F`) |
| `L6_tail` / `L1_loop_top` / `G2_msg_poll` / `L3_poll_post` | 3 / 4 / 4 / 4 | last 569.13M / 569.21M / 569.21M / 569.23M |
| `D1_process_event` | 3 | 533.09M (type 3, id `0x010000d7`), 558.51M (type 2, count 5), 569.24M (type 3, id `0x01000081`, last) |

The order err, ack, unlock is **[I]** from the times. The `TPIDR_EL0` printed by `tkey` is **not** a reliable thread key: the same value `0x7f685878d0` appears for hundreds of `osal_*` calls from different processes at different times, so no per-thread osal call sequence is claimed here **[U]**.

### 3.3 Run r1 from `e9551-e37000` to epoch 41000 [O]

Harness verdict `reached (--stop-at-epoch 41000)`, runner exits 0, QMP closed, no QEMU process left. AP: total plugin icount 2.01G, **0 hits** on every appFw gate (G*, L*, D*, `GRM_SEM_*`, `OSD_PRESENT`), osal gates 4 (SND_SYNC 8, RCV_TMO 128, WAI_SEM 1075, SND_DIRECT 890 hits, counted only), UART 0 bytes, no `REFUSE` line, last AP bell 406. CP: 120 MTG ticks (`sys_ev_*`, `adf_*`, `glee_pw_proc` 120 each), CP DMAC and bells continue until the end. So after 37.0 s the AP is quiescent and does not issue further Icdt transfers.

## 4. Failures, runs and limits

- Harness launches that never started QEMU (no guest): the first omitted `--snapshot-at-epoch` (required by `--pair-save`), the second reused a run directory I had created.
- **r1 gate-design mistake [tooling]:** the four `osal_*` gates carried `after=D1_process_event`, but D1 had already been hit before the rung, and the plugin arms only on a hit in the same run. They counted but dumped nothing; their data cannot answer the main-thread question. In addition the blocking call was entered before epoch 37000, so no forward run from that rung can observe it.
- **r2 (the one allowed retry for that mistake)** therefore started from the older rung `e9518-e28500`, with the `after=` removed, and stopped at epoch 31000 (no pair rungs written: the question was forward from 28.5 s only). It reproduced E9551 exactly at gate level (same D1/L6/G8 icounts), which is also a repeatability check of the stall (**[O]**, same plugin icounts to the instruction).
- Not answered **[U]**: the callee under the `+0x88` call of the `0x01000081` handler that does not return, and what it waits on; the sources of the four 35.1 s transfers; the PCIe outbound window offset; what the real CP does with the OSD data.
- Option off is baseline **[I]** by construction (section 2); no control run.

## 5. Contract assessment (step 2) and next boundary

No contract was implemented, because the AP is not waiting on the transfer and the target is a real peer whose behaviour is unknown:

1. The data would have to be written into **CP memory** at the CP address behind `dst 0x83a793000` (`0x1.4 MiB`). The link protocol writes only to the CP ring pages and the CP pool (`A6700_LINK_SPACE_*`, payload at most `0x1000`); a CP-DRAM write space, its chunking (320 frames) and the CP-side apply do not exist. The old `cp-dmatx` shadow copy is not usable: the real CP, not the model, owns the extent.
2. **Precise contract questions:** (a) the translation from the AP's PCIe address `0x8_xxxx_xxxx` to the CP physical address (identity with the low 32 bits for this extent is **[I]** only); (b) whether and when the real CP's OSD path (`osdTrans 0x2002` handler, VPH/VFXMIX, E9480) reads that extent, and whether it waits on a DMA-done signal from the AP (done bit 5, INTID 198) that the refusal never gave; (c) whether the CP's `osdTrans` reply sequence depends on it. Static CP analysis of the `0x9281074E` handler and the extent consumer (cpmap area `osdTrans`) answers (b) and (c); (a) needs the CP inbound window.
3. **Next boundary for the AP stall (higher value):** decode and gate the `+0x88` callee chain of `presenter_controller_manager::process_event` for event `0x01000081` (type 3). Gate the controller object (`x0` of `D1`, `0x7f685865f0` in this run) vtable slot `+0x88` target and its callees, with the process-local thread key (stack pointer range, not `TPIDR_EL0`), on a run from `e9518-e28500` to epoch 30000 (about 1.5 min wall, no rung writes). Rung state: frontier `e9551-e37000` (13 GB) and `e9518-e28500` (5.4 GB) are kept; `e9551-e36500` and my rolling rungs `e9552-e40000/40500/41000` are deleted (the boundary was not passed).

## 6. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/mtg-e9551/qemu-11.1.4 ~/qemu-a6700-build/mtg-e9552
GATES=1 artifacts/a6700-boot/analysis/notes/e9552/cosim.sh r1 120 --load-pair e9551-e37000 --stop-at-epoch 41000 --pair-save e9552 --snapshot-at-epoch 37500 --pair-save-every 500 --pair-keep 3
GATES=1 artifacts/a6700-boot/analysis/notes/e9552/cosim_from_e9518.sh r2 120 --load-pair e9518-e28500 --stop-at-epoch 31000
```

## 7. Files

`emulators/qemu-a6700/hw/arm/sony-a6700.c` (log-only diagnostic), `docs/map/sources/qemu-a6700.toml` (E9552, C8853..C8857), this record; git-ignored: `artifacts/a6700-boot/gates/e9552_ap_gates.txt`, `artifacts/a6700-boot/analysis/notes/e9552/`, `artifacts/a6700-boot/plugins/mtg-e9552/`, `~/qemu-a6700-build/bins/mtg-e9552-25e5b486`.
