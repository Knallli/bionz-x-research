# E9643 - the F29 wide questions settle the SysV walk, the 815 count and the retry allocation, and show that the release owner comes from the unmodelled MTG channel-2 counter 0xF5411484

- **Superseded in part by:** none. Corrections are in section 4: E9641 section 0 item 7 is corrected (without the stand-in, the 0x0119 request still parks at 32931; only the DevPanel Outv walks are absent). E9641 section 6 items 2 and 3 are settled (the 815 count, and r2 is the accessor). E9640 section 4 (RXALLOC as the pre-pull allocation) is refined: 0x55F702 is the retry path. E9641 and E9640 headers carry the markers.
- **Date:** 2026-12-09. **Scope:** two gate runs `e9643-sa` (with the input-15 stand-in) and `e9643-na` (without it), window 32900 to 36000, from rung `e9590`; read-only decode of the CP image `cpapp-b.bin` (fb and message vtables, the bodies at 0x6CF104, 0x6CF10A, 0x6CF124, 0x6CF136, the sys-event unit reader 0x52CE54 and the SetPanelReverse execute 0x6C746A); the Ghidra static index as read-only. No camera, USB, SD, `/dev/mem`, firmware write, Ghidra save or tracked-file edit beyond this record, the map and the ledger. The probe runs are not used here; they are in E9645.
- **Labels:** [O] observed (decoded bytes, gate counts, register values from receipts); [O-neg] zero hits in the stated window; [I] inference; [A] assumption; [U] undetermined.
- **Stop claims:** none. Both runs are log-only (gate plugin, no `stop=`, no gdb), so they are observer-free under E9211. `e9643-sa` also has a bounded instruction trace (`cp:1F8884+0x200`, window 32900 to 33000).
- **Related:** E9634 and E9635 (the DevPanel walk tags and the stand-in), E9636 (the flag and its zero writers), E9639 (readiness writers), E9640 (AP route, RXALLOC label), E9641 (release-walk inventory, corrected here), E9642 (kernel route of key 0x014D), E9645 (fenced probes of the release).
- **Identities:** QEMU binary `bins/mb-03e91ef-1075b4b1/qemu-system-aarch64` (WSL build root, not tracked), the same as E9641. Gate plugin `artifacts/a6700-boot/plugins/mb-03e91ef/libpc_gate_trace.so`. Preset `e9590-head`, `--machine-barrier`. Gate file `artifacts/a6700-boot/gates/e9643_cp_gates.txt`. Common options: `--rung e9590 --preset e9590-head --machine-barrier --gates-cp <file> --trace cp --watch cp:1214658+0x60:rw --watch cp:1239720+0x20:rw` (and `--watch cp:12066E8+0x60:rw` in both wide runs). Stand-in in `e9643-sa` only: `--cp-opt cp-evr-diag-pulse=15 --cp-opt cp-evr-diag-period-ns=1000000`.
- **Working folder (untracked):** `artifacts/a6700-boot/analysis/notes/e9643/` (the note, receipts, mined counts, ad-hoc helpers logged in DEV_FRICTION F-128 and F-129).

## 0. Answer in short

1. [O] Without the stand-in the 0x0119 request still reaches the DevPanel dispatch (DISP_DP at 0x6C7280, DevPanel fb 0x123D8B8, caller 0x6D105B) and parks at 32931 (SINK 1). So E9641 section 0 item 7 is wrong on the parking point. What does not happen without the stand-in is any DevPanel Outv execute (0x1F8884: 0 hits in `e9643-na`).
2. [O-neg] The four readiness stores (0x754E36, 0x6D2ADA, 0x75D9B6, 0x9DC83A) and their callers never run in either run. In `e9643-na` the release flag and the readiness word stay 0 throughout. H1 (readiness reset) is not reached in the co-sim.
3. [O] The only CPU writers of the DevPanel data object (S = Z = 0x1214658) in the window are: the release counter S+0x30 by 0x6CF13E; the readiness word S+0x5C by 0x6CFA48 (set to 1 at 32901); and the header copy S+4..S+0x2F by 0x6CF116 and 0x6CF11E.
4. [O] The owner value compared at the first DevPanel execute comes from a hardware counter that the co-sim does not model. The sys-event builder (0x1E3A32 to 0x1E3BAA) maps sys-event 0 to unit 2 and calls the sync reader 0x52CE54, which returns the 24-bit value of 0xF5411484. In `e9643-sa` the CP read 0xF5411484 18,596 times and 0xF5411480 and 0xF5411488 9,298 times each, always 0, from plain storage with no device model. [I] 0xF5411484 is the channel-2 (sys-event 0) frame counter.
5. [O] The three discrepancies are settled (section 4): the SysV r2 is the accessor and the walked subsystem is VdfDisplay 0x1201540; the 815 extra walks are 813 SysV walks plus 2 tag-2 walks; 0x55F702 is the retry allocation.
6. [O] The H8 receiver of qid 0x003E014D is a kernel callback in `backup.ko` (`osal_reg_sync_msg_queue_cb`), unrelated to DevPanel.
7. **Next blocker.** The CP MTG sync channel-2 counter block 0xF5411480, 0xF5411484 and 0xF5411488 is unmodelled (plain cp-pipe storage that always reads 0). Together with the source of unit-2 router input 15 it is the missing DevPanel tick. Classification: **missing hardware model**. Next step: derive the channel-2 contract (period register, enable, edge, relation to input 15) as E9550 and E9551 did for channel 7, then a default-off model option. The diagnostic stand-in alone stays a stand-in.

## 1. Runs

| Run | Why | Options beyond the common set | Window | Wall |
|---|---|---|---|---|
| `e9643-sa` | Wide questions with the input-15 stand-in (the only case where DevPanel Outv executes run) | stand-in as above; `--trace-insn cp:1F8884+0x200 --window 32900..33000` | 32900 to 36000 | 12.5 s |
| `e9643-na` | Same questions without any stand-in (H5, H6, IRQ list) | none | 32900 to 36000 | 12.1 s |

Both runs ended at epoch 36000 (the harness reached it). No run is repeated.

## 2. Wide answers (gate counts, 32900 to 36000)

| Gate | sa | na |
|---|---:|---:|
| OUTV 0x1F8884 | 6198 (3099 DevPanel, 3099 DevEvf) | 0 |
| PRED 0x1F8A12 | 6198 | 0 |
| T2 0x1F8A16 / ZERO 0x1F8922 | 2 / 2 (both at 32901) | 0 / 0 |
| FWD 0x6CEF26 (forwarder) | 6293 = 6198 tag-0x25 + 93 SysV + 2 tag-2 | 93 |
| SYSV 0x1F5910 | 93 | 93 |
| DISP_DP 0x6C7280 / SINK 0x6D2416 | 1 / 1 (at 32931) | 1 / 1 (at 32931) |
| ALLOC0 / PULL / RXALLOC (0x55F606 / 0x55F77A / 0x55F702) | 17 / 17 / 0 | 17 / 17 / 0 |
| DISC, DISC_T2, DCTOR, K3, DPEXEC, RDY754, RDY6D2, RDY75D, RDY9DC, UPDYPIN | 0 | 0 |

- [O] The DevPanel record of the 0x0119 request is written by the sys-event path; its word 0 (E+0) is written by memcpy 0x612274, copied from the sys-event slot 0x16E70DC (+0x2C per sys-event). The slot's word 0 is stored by 0x1E3BAA (3,099 stores, all 0 in the window).
- [O] Pool entry 0x1239720 (parked at 32931 by 0x6D2486 to 0x6D249C): +0 0x9059000E, +4 0x928407B9, +8 2, +0x10 1, +0x18 0xF02E2001, +0x1C 0x10014. It is read on every walker tick and its match is never set in `e9643-sa`.
- [O] Interrupts: 152 INTIDs are enabled at the rung. Eight are raised in both runs (0xF, 0x1E, 0x29, 0x2A, 0xFB, 0x122, 0x193, 0x19D). INTID 0x193 is raised (48 acks), so it is not missing. INTIDs 0x128, 0x133 and 0x18C are enabled but never raised and have no INTNO row. [I] They are not on the DevPanel chain, which enters through INTID 0x29 (raised). The other 144 never-raised INTIDs are RES 42, AIF 29, ISP 16, isp 12, PERI 10, JPG 5, gpe 4, TMR 3 and others.
- [O] Tasks (`a6700_cp_waits`, GIC and queue join): the DevPanel task 0x03D (entry 0x6C7746, priority 30) sleeps on queue 0x819 (row 0, 0x90590819); tasks 0x3B, 0x3C and 0x3E wait on 0x81A, 0x81B and 0x818; the SYS_EVENT task 0x033 (entry 0x1E3258) waits on 0x786. [U] The task that runs the executor loop at caller 0x1FF415 is not identified.
- [O-neg] Never ran in either run: 0x754CAA, 0x751114, 0x760092, 0x76040E, 0x6D29A0, 0x1FC458, 0x75D9AA, 0x75D890, 0x9DC790, 0x9DC104, 0x5A542C, 0xC1244E, 0xC12436, 0x6C7324, 0x6C3D98, 0x6C746A (SetPanelReverse, see section 3), 0x6C70F0 (DevPanel vtable slot 8) and 0x55F702. Slots 9 to 12 (0x6BD794, 0x6BD7B6, 0x6BD92E, 0x6BDBD6) ran only twice in `e9643-sa`, after the tag-2 release at 32901. In the window the forwarder is called only from 0x1F8A09, 0x1F5983 and 0x1F8A21, so none of the about 60 computed-tag `vt+0x78` sites forwarded a walk.

## 3. Static results and decodes

- **Owner word and counter** [O, decode and trace]. 0x52CE54 is the MTG sync reader, called with a unit and an output block. For unit 2 (table 0xD02AFC maps sys-event 0 to unit 2; `tbb` case 0x52CEBC) it reads 0xF5411480, 0xF5411484 and 0xF5411488, re-reads 0xF5411484, and returns `{0, [0xF5411484] & 0xFFFFFF, [0xF5411480] & 0xFFFF}`. The builder compares the previous value plus one (24 bits) with the new value at 0x1E3B20 to 0x1E3B50 and counts gaps at 0x16E74D4. Unit 7 (0x52CF48) reads 0xF54115B8, 0xF54115BC and 0xF54115C0, which is the MTG RECV channel-7 counter advanced by the E9551 model.
- **Flag and owner branch** [O]. SetPanelReverse (0x6C746A): the execute loads `ref->vt+0x30` for `[inner+0xE]`, then compares the request `[inner+0x10] & 0xFFFFFF` with the owner `S+4 & 0xFFFFFF`. If the request is greater and the difference is at most 0x800000, it takes the defer branch 0x6C7624 (`ref->vt+0x7C` sets `[inner+0xD] = 1` unless the class is 1 or 3) and returns with no panel work and no reply. Otherwise it runs the main path to the reply call 0x6C73F6 (0x6C7686).
- **Accessor vtable** [O, read of the image]. The fb accessor vtable 0xD06C04 has `vt+0x98` = 0x6CF104 and `vt+0xA0` = 0x6CF124. The body at 0x6CF104 is `ldr r0,[r0,#4]; adds r0,#4; bx lr`: it returns the **address** S+4, not the owner value. The body at 0x6CF124 is `ldr r0,[r0,#4]; ldr r0,[r0,#4]; bx lr`: it returns the owner value `[[fb+4]+4]`. So the getOwner value getter is `vt+0xA0` (as in the ledger and E9641); the draft of section 8 of this record's working note named 0x6CF104 as getOwner, which is wrong. The body at 0x6CF10A (`vt+0x9C`) copies 0x2C bytes of the record into S+4 (5 + 6 words), which is the header latch.
- **Discrepancy 1, SysV accessor and subsystem** [O]. The SysV execute 0x1F5910 takes r2 = 0x12059C0, the fb accessor (vtable 0xD06C04, `+4` 0x12059F8, `+8` 0x1214658). The walked subsystem is `[ref+0x10]` = 0x1201540 (VdfDisplay). E9634 and E9635 are right about the subsystem; E9641 section 3 read r2 as the subsystem and is corrected.
- **Discrepancy 2, the 815 extra walks** [O]. E9641 section 6 item 2 found a difference of 815 between the raw count of walks in E9635 (55,013) and the 54,198 DevPanel executes, and left it open. The forwarder gate (0x6CEF26) counts every walk: its total is the executes plus the SysV and tag-2 walks (section 2: 6,293 = 6,198 + 93 + 2 in the window). At full length, 54,198 + 813 + 2 = 55,013. [I] The 55,013 that E9641 reports for the E9635 walk label is that forwarder total, so the 815 extra walks are the 813 SysV and 2 tag-2 walks. The 27,099 DevPanel-only figure (E9635) is a separate subset by subsystem.
- **Discrepancy 3, RXALLOC** [O]. CP 0x55F702 is the retry allocation (r3 = 1), taken only when the first allocation at 0x55F606 (r3 = 0) returns 0xFFFFFC01 (`bne 0x55F616`, then 0x55F708). In both runs the first allocation runs 17 times, equal to the pull at 0x55F77A; the retry runs 0 times. E9640 section 4 read the zero count of 0x55F702 as "the allocation is not on the path". That is wrong: the allocation on the path is 0x55F606, and the retry was never needed.
- **Receiver of key 0x003E014D** [O, kernel decode]. In `backup.ko`, `backup_osal_init` (.text 0x7920) calls `osal_reg_sync_msg_queue_cb(0x003E014D, .., .text+0x74E8)` and `osal_reg_msg_queue_cb(0x003E0150, .., .text+0x73B0)`; `backup_osal_exit` unregisters both. The senders are the `Backup_*` functions of `libbackup.so` through `backup_sync_msg` (about 38 sites). It is not an ioctl 0x80000008 receiver. The osal_uipc ioctl table is at .rodata+0x3A0; index 7 is at .text 0xFD0 (access_ok) and 0x1000 (copy_from_user of 16 bytes, `osal_rcv_msg_tmo`, user-window pointer, copy_to_user of 8 bytes, `osal_free_msg` on error). Handler names are nearest-symbol [I].
- **P3, PinRequestDisconnect** [O, decode]. 0xC1244E is a C++ **static initializer**, not a constructor. Its init list is factory slot 0xFD15C4 entry 1043 (0xFD2610). It writes the vptr+8 of the PinRequestDisconnect singleton 0x19DA1B8 (vptr 0xE85B48) to globals from 0x19DA18C. The singleton is referenced only by the pointer table 0x11C6E30 (entry 0x11C6E80, index 10), which is returned by 0xC12436 (`NS_SCALAR_INFRA::SystemFactory`, vtable 0xE85CD4, slot 3). [I] The sender is a SystemFactory lookup; it did not occur in the window.
- **Sync counter reads** [O]. In `e9643-sa` the CP read 0xF5411484 18,596 times, all 0. 0xF5411480 and 0xF5411488 were each read 9,298 times, all 0, from the plain-storage cp-pipe region (no model).
- **Symreach lead** [I]. A symbolic lead (flag value 0xFFFFFFFF wrapping to 0) would need about 4.3e9 increments. The flag increments once per execute, about once per millisecond, so the wrap is about 50 days away. The park is at about 30 (flag value at park, [I]), with the single increment site 0x6CF13E.

## 4. Corrections and settled discrepancies

1. **E9641 section 0 item 7 (corrected).** E9641 says that without the stand-in "the 0x0119 request is not a DevPanel record there". It is a DevPanel record and it parks at 32931 without the stand-in (DISP_DP 1, SINK 1). What is absent without the stand-in is the DevPanel Outv execute and its walks. E9634's control `bctl` already showed DISP_DP 1 and SINK 1.
2. **E9641 section 6 item 2 (settled).** The 815 count is 813 SysV walks plus 2 tag-2 walks (section 3).
3. **E9641 section 6 item 3 (settled).** r2 = 0x12059C0 is the accessor; the walked subsystem is 0x1201540 (VdfDisplay), as E9634 and E9635 state.
4. **E9640 section 4 (refined).** The zero count of 0x55F702 does not show that the allocation is off the path: the first allocation 0x55F606 is on the path, and 0x55F702 is the retry (section 3).
5. **Working-note draft (corrected).** The draft of section 8 named 0x6CF104 as the owner getter. The decode shows 0x6CF104 returns the address S+4; the getter of the owner value is 0x6CF124 at vt+0xA0. The ledger carries that reading.
6. **Working-note receiver (corrected).** The working note of E9642 proposed an ioctl 0x80000008 receiver for key 0x014D. The receiver is the backup.ko kernel registration (section 3).

## 5. Verdicts on the hypothesis table

| Row | Verdict | Basis |
|---|---|---|
| H1 readiness reset | not reached (stays open in the table) | none of the four stores ran in either run; the forced reset in E9645 is a probe and does not give firmware evidence |
| H2 owner mismatch | supported as the release mechanism [I] | the owner value comes from the 24-bit counter 0xF5411484, which is read as constant 0 (sections 0 item 4, 3); the owner-versus-request defer of SetPanelReverse (section 3) gates the reply as well |
| H3 SysV route | refuted for DevPanel | 93 SysV walks run on VdfDisplay 0x1201540 and never on the DevPanel subsystem (section 2, discrepancy 1) |
| H4 P3 PinRequestDisconnect | not reached (stays open) | 0x5A542C, 0x5A5512 and 0xC1244E never ran; the sender is a SystemFactory lookup that did not occur [I] |
| H5 missing hardware model | restated: the request parks without the stand-in | the missing model is the sys-event 0 source: router input 15 and the channel-2 counter 0xF5411484 advancing with it |
| H6 ordering | refuted as the cause [I] | the rung RAM at e9590 shows no DevPanel Outv execute since object init, so 32901 is the first execute and no earlier walk window was missed |
| H7 K = 3 | not reached (stays open) | 0x6C7324 never runs [O-neg] |
| H8 qid 0x014D | refuted (unchanged) | receiver is the backup.ko kernel callback, unrelated to DevPanel (E9642 and section 3) |
| H9 symreach wrap | refuted as the cause [I] | the wrap needs about 4.3e9 executes (section 3) |

The checker in F29 has the vocabulary open, supported, refuted and superseded only. "not reached" rows stay open with the verdict in the row's owner note.

## 6. Next blockage

Missing hardware model: the CP MTG sync channel-2 counter block at 0xF5411480, 0xF5411484 and 0xF5411488 (cp-pipe, plain storage today), with [I] 0xF5411484[23:0] advancing once per sys-event-0 tick (unit-2 router input 15). This is the DevPanel tick. Next step: derive the channel-2 contract (period register, enable, edge, relation to input 15) as E9550 and E9551 did for channel 7, then add a default-off model option. The diagnostic stand-in alone is not a model.

## 7. Files

Gate file `artifacts/a6700-boot/gates/e9643_cp_gates.txt`. Working folder `artifacts/a6700-boot/analysis/notes/e9643/`: `dis_1F8884.txt`, `never_ran_targets.txt`, `cp_waits_{sa,na}.txt`, `cov_*.json`, `mmio_*.txt`, the launch scripts and probe pokes (probe material is in E9645).
