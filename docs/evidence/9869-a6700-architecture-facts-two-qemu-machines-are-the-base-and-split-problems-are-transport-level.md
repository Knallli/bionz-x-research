# E9869 — Architecture facts: the real camera has separate DRAM, GIC and timers for the AP and the CP, a PCIe root-complex/endpoint link and overlapping peripheral addresses, so two QEMU machines are the right base; the problems the split causes are transport-level (link capacity, doorbell translation, epoch cost, host-timing nondeterminism), not missing hardware knowledge

**Date:** 2026-12-12 · **Round:** E9869 · **Type:** read-only collection of facts from docs, code and run data (no run, build or tracked edit) · **Repo:** research

## Question

The AP and the CP run as two QEMU processes joined by a Python/frame bridge in lockstep. Does the real hardware topology support that split, which problems come from the split rather than from missing hardware knowledge, what does a single process or a hybrid cost and gain, and what does QEMU allow?

## Inputs

Round note `notes/e9869/arch-facts.md` (git-ignored; paths and line numbers are in it), built from `docs/a6700-cp/INVENTORY.md`, `R1-soc-and-cp-identity.md`, the GPL kernel DTs, `tools/research/a6700_link*.py`, `a6700_timebase.py`, the emulators headers (`a6700-timebase.h`, `a6700-tbbarrier.h`, `a6700-snap.h`, `a6700-runctl.h`), `sony-a6700.c`, `sony-a6700-cp.c`, the sibling machines and the evidence records named below. Labels: [O] observed in a doc/code/run, [I] inference, [U] unknown.

## Observations: real hardware topology

- [O] Three compute domains: AP (CXD90057, 4x Cortex-A35, AArch64 Linux 4.9), CP (AArch32 RTOS "cpapp", imaging front end), and Adam (an AI unit that the CP boots over Octal-SPI + GPIO). The CP is a PCIe endpoint (loader strings `PCIe_EP_GetPhyStatus`); the AP is the root-complex side (GPL `cxd90057.dtsi` has `pcie_i` RC and `pcie_i_ep` nodes; the CP is reached through closed `pci_ep_cp.ko`, `pcieatu.ko`, `pcie-if.ko`).
- [O] Separate memories: AP DRAM (4 GiB LPDDR4X at PA `0x4_0000_0000`) and a CP DRAM with its own map from 0 (memcfg windows sum 1.7..2 GiB; which package is which is [I]). Separate interrupt controllers (AP GIC-400 GICD `0xF13A1000`; CP GIC-400 CBAR `0xF13A0000`) and timers (AP generic timer + PBL hwtimer `0xF1042000`; CP PBL timer INTID 413 + PPI 30).
- [O] Overlapping peripheral addresses with separate instances on each side: UART `0xF1000000`, GPIO `0xF101D000`, WDT `0xF1052000`, PL330 `0xF1056000/0xF1057000`, SIO `0xF1005000`, PCIe PHY `0xF11C0000`; DMAC `0xF6780000` is CP only. [I] Same IP family on both sides, no shared MMIO.
- [O] The CP address-window table at `0xCD0960..0xCD09DF`: {bus `0x5_0000_0000` -> CP `0x80000000`, len `0x7E000000`}, {bus `0x8_0000_0000` -> CP 0, len `0x80000000`}, two identity windows `0xFE000000` and `0xFE800000` (0x500000 each) (E9230, E9218). [I] The first two are CP views of PCIe bus space; not confirmed as "AP DRAM window". E9230: the AP-published value `0x4_110C4000` has no covering window and is rejected by the CP; the map-B value `0x8_09A08E00` passes.
- [O] The AP reaches CP DRAM only by PCIe outbound DMA (Icdt q=5 entry `kind 9 len 0x140000 src 0x438fb4000 dst 0x83a793000`, E9552); the CP reaches AP DRAM by DMAC bank-B pulls of AP request bodies (E9422/E9424; 55 pulls). The OSD buffers are AP-DRAM ranges (E9253); the display scan-out, VPH, VFXMIX and mixer are on the CP (INVENTORY A36). [I] The AP-side OSD PA is not shared memory on the real camera.
- [O] Doorbells: AP GPIO P17.3/P17.4 (GIC INTID 91/92) and P18.8/P18.9 (AP to CP); CP GPIO P18.3/P18.2 out, P17.2 in, CP INTID 290/289. The physical stage between CP P18.3 and the AP GIC input is [U] (E9864).
- [O] The CP boot set (`cpImg.dat`, `mini_ldr.bin`, `cpapp-b.bin`) lives in AP eMMC `nflasha8`; the CP loader is `loader_spi.bin` (identity very low confidence). [U] Whether AP and CP are separate dies or two subsystems of one package (R1 says public sources disagree/are silent); [I] separate chips are the better reading (PCIe EP/RC roles, separate DRAM, GIC, loader, flash, no CP node in the AP DT).

## Observations: the link as built

- [O] Frame types HELLO, ACK, NACK, ERROR, RING_PUBLISH/CONSUME, BELL, IRQ, WRITE (atomic multi-part), READ_REQ/READ_RESP, over spaces CP_RING, AP, CP_POOL, AP_DRAM, CP_DRAM (`a6700_link.py`). [I] WRITE = AP eDMA outbound write into CP memory; READ_REQ/RESP = bus-master pull; BELL = GPIO doorbell edge.
- [O] The Python harness `a6700_link_harness.py` owns two UNIX sockets and a routing table; `--timebase lockstep --quantum-us 1000`, both machines `-icount shift=1,sleep=off`, a virtual-clock timer per quantum stops each machine, frames are released at the boundary. Skew is 0 at every boundary (E9864: 130000 epochs). The direct epoch barrier P-003b (`a6700-tbbarrier.h`) bypasses QMP/Python on epochs without frames: harness wall 68.5 s -> 40.4 s, 3/3 byte-identical to M1; about 2.3 of 5.3 ms per epoch were QMP/Python wake-up. E9864: 130000 epochs in 826.9 s = 6.4 ms/epoch.
- [O] Determinism: M1 lockstep 13 of 15 runs identical (2 diverged, host-time input of one machine, source [U], E9393); barrier runs "2 of 4 unmodified-binary runs diverged on the CP under host load"; single-machine nondeterminism was fixed for the AP by `patch_icount_det.py` (E9463) and `patch_rr_rcu_det.py` (E9498); pair snapshots at a boundary reload identical to cold (E9413).

## Problems caused by the split or the transport

- [O] Link capacity and txq backlog: a 3840 B bulk AP -> CP DRAM copy burst could not drain while both machines were paused (E9646, E9833-E9835, F-142; fixed by a POLLOUT watch); the same stuck frame explains the cold-boot stop at boundary 29024 (E9828, E9832, E9833). [I] A shared memory region would not have the socket buffer.
- [O] Doorbell translation: the AP stub models P17.4 with hold, latch and drop timer because the CP BELL arrives as a frame; replaced by the stateless `cp-link-bell-line` (E9864); H7 stays open because the physical stage is [U]. The boot handshake is still the stub's (`cp-link` requires `cp-stub=on` and `gpio-model=on`).
- [O] Cost per epoch (QMP/Python), boundary overshoot and lost wakeup (E9393), rung/pair snapshot handling (pair rungs only at a quiescent boundary, identity per binary per machine, `layout-rebind.json`; E9579 lost about 9 minutes to a refused rung load), mutually exclusive link opt-ins (`cp-link` excludes `cp-peer`; E9806), the scanout tap sees AP draw destinations only (E9253, E9838).
- [O] Host-timing nondeterminism of the draw census (11676 against 10135 in E9859/E9856; E9838 attributes about 1 % to the scanout tap): the cause with skew 0 at every boundary is [U]; E9493 shows nondeterminism also arose inside a single process.
- [O] Other: stderr 64 MiB cap (E9860, raised to 256 MiB in E9861), host RAM 6.02 GiB for both guests (AGENTS now says not a blocker), process teardown (F-239, F-235, F-141).
- [I] Which of these a single process would remove: the socket and queue items, the QMP round trip and overshoot, and one savevm/identity; it would not remove the unknown physical doorbell stage, the unknown handshake, intra-process nondeterminism or logging volume.

## Recorded rationale

- [O-neg] No record states a decision "two processes" with alternatives weighed (searched E9225, E9229, E9241-E9243, E9254, E9255, FINDINGS, MILESTONES, SESSION_SETUP). Reasons stated in code and records: the CP standalone machine came first (E9218-E9224) and the AP stand-ins existed earlier; "two memories, one translation, no shared buffer" (E9254 sec.3); "a single shared page is the loopback artefact the CP peer model exists to prevent" (`a6700_link.py`); `a6700-timebase.h`: "two QEMU processes". [U] Whether the choice was weighed against a single machine.

## QEMU feasibility facts

- [O] One `qemu-system-aarch64` (QEMU 11.1.4 default; 10.0.0 frozen) contains both machines (`CONFIG_SONY_A6700`); runners select `-M sony-a6700` or `-M sony-a6700-cp`. A machine has one `machine->cpu_type`, but both create their CPUs by hand with `object_new`. AP cortex-a35, CP cortex-a15 (default) or cortex-a53 (loader exec). Both build their own GIC, use `get_system_memory()` and `address_space_memory`, and keep file-scope statics (at least 39 in the CP, 19 in the AP); no `cpu-cluster` or per-CPU address-space use [O-neg, limited grep]. [I] A one-process design needs a root MemoryRegion and per-CPU address space per cluster and instance-wrapped statics.
- [O] `-icount` forces single-threaded round-robin TCG ([I] general QEMU behaviour): four AP plus four CP vCPUs in one process would share one host thread. The plugin set (gate/trace/loop_watch/spin_ff/runctl) assumes one machine per process [I]; `a6700_runctl` is per process. Snapshots: pair rungs save each machine separately at a boundary; a one-machine savevm would invalidate every pinned rung and no rebind path exists for a topology change [I]. [I] QEMU itself supports heterogeneous SoCs in one process (xlnx-zynqmp); this project's code uses none of that structure.
- [O] Sibling machines (a6400, a7c, a7rm3a, a6000) are single-SoC machines with the sub-micro as an in-process SIO frame source; a6700 is the only machine with a second full CPU domain.
- [O] Investment: `sony-a6700.c` 20,484 lines, `sony-a6700-cp.c` 9,135, headers 3,010; link-specific Python 7,189 lines; 221 link tests (about 3,300 lines); 216 of 531 records E9200..E9864 mention cp-link/co-sim/lockstep; pair rungs are named by epoch.

## Judgement

- [I] The hardware facts (separate DRAM, GIC, timers, boot, an RC/EP PCIe link, overlapping peripheral addresses with separate instances) support two machines as the base: each cluster has its own address map and interrupt controller on the camera, and the existing code, rungs, presets and tooling are built on that split. The problems listed above are transport-level (how frames, doorbells and time cross the boundary), not missing knowledge about either side's hardware, with the doorbell stage as the one physical [U]. A hybrid (two processes, shared memory backends for DRAM/frame buffers, line-level GPIO) is listed in the note as an option that keeps the base; it is not decided here. The note also lists facts that favour a single process (no frame translation, no QMP epoch cost, one savevm); the choice is not proven by this record.

## Assumptions

- [A] Line counts and keyword counts are from the working checkout of 2026-12-12 and a limited grep.

## Failures and gaps

- No measurement of a single-process or hybrid alternative; no record of the original decision; [U] the share of wall time in the Python bridge (M1 mode about 40 % [I]); [U] whether CP bus-master pulls of AP DRAM race the AP vCPU under two host threads (lockstep serialises today); the note's `notes/perf/runtime_analysis.md` reference is not present in this checkout.

## Repeatability

Static reads and greps of the files named in the round note.

## Next boundary

None required; no frontier row depends on this record. If the transport costs keep growing, the hybrid option (shared backends for the large payloads, line-level doorbell) is the smallest step that keeps the base.
