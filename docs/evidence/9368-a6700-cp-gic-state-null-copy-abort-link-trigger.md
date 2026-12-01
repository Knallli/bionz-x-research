# E9368 - ILCE-6700 CP: the GIC CPU interface is not stuck; the data abort on CPU 2 is a NULL-source copy that the link attachment triggers, not the bell

> **SUPERSEDED in part (2026-12-03, E9372, claim C1004 refuted):** section 4 and the title claim "the link attachment triggers the abort" are refuted. The compared runs used different CP inputs; an eight-run matrix (`artifacts/a6700-boot/f25b-A..H`) shows the abort whenever the caminit overlay backup or the `idt_cam.bin` preload is missing, with or without the link. The GIC-consistency findings (sections 1-2) stand. The memcpy attribution is also unproven (E9369 window run: CPU 2 in a table lookup at 0x5FB4xx).

Date: 2026-12-02. Scope: the question after E9363 (INTID 290 latched but never dispatched; a NULL data abort on CPU 2): whether the GIC state is the guest's real state or a model bug, what the abort is, and whether the bell causes it. Map entry C1004 (see section 6).

Outcome: (1) the GIC is consistent: the priority mask toggles are the guest's critical sections, every EOIR matches an acknowledge, and INTID 290 is enabled and latched. It is simply never acknowledged because the cores halt before the bell can be taken. (2) The data abort is a read of address 0 from a memcpy whose source is null. It appears with the link attached, with or without a publish and bell, and it is absent in the three runs with no link. The bell does not cause it. (3) The caller that passes the null source is not identified yet.

Labels: **[O]** observed; **[I]** inference; **[U]** unknown.

## 1. Runs (all `artifacts/a6700-boot/`, E9358 CP flags; `--trace-int` on the abort runs)

| Run | Link | Publish / bell | Trace | Result |
| --- | --- | --- | --- | --- |
| `e9363-nobell-cpuif` | none | none | `gic_cpu_write`, `gic_cpu_read`, `gic_acknowledge_irq`, 40 s | no abort; 27,413 CPU-interface writes |
| `e9363-noint150` | none | none | `--trace-int`, 150 s | no abort |
| `e9364-linkonly` | HELLO only | none | `--trace-int`, 90 s | data abort on CPU 2 |
| `e9364-linkonly-s` | HELLO only | none | sampler (0.5 s), probes `0x03F82020;0x03F82004;0x03F83CE8`, `--trace-int`, 60 s | data abort; CPUs 0, 1, 3 in `wfe` from 17.5 s |
| `e9364-barrier-link` | HELLO only | none | probes at the per-core records, 60 s | records at `0x016BDBB0 + k*0x128` go 0 -> 3 at about 18 s |
| `e9364-nodmac` | HELLO | publish + bell | `--cp-dmac-model` removed (runner list), `--trace-int` | data abort on CPU 2 |
| `e9364-nosample` / `e9364-probe` / `e9364-ctx` / `e9364-fast` / `e9363-bell-ev` | HELLO | publish + bell | `--trace-int` (+ sampler or GIC events in some) | data abort on CPU 2 in each |

Binary: the `b4a3bb7a...` build of `sony-a6700-cp.c` with the log-only probe and the 1 ms post-bell sampler (committed with this record, see section 5); the QEMU core is the E9358 build.

## 2. GIC state [O]
- GICv2, revision 2, four CPUs, no security extensions (`sony-a6700-cp.c`, `CP_GIC_CBAR 0xF13A0000`, `CP_GIC_CPU = CBAR + 0x2000`).
- CPU 0 writes PMR 0x00 7,418 times and 0xF8 5,106 times in the no-bell run: the guest's critical-section toggling. The earlier "priority mask 0 / running 0" trace lines (`gic_update_bestirq`) are inside those sections, not a stuck state.
- EOIR matches acknowledges: INTID 30 (1,405 acks, 1,404 EOIR), INTID 413 (136 / 136), SGI 15 (28 / 28, with the CPU id in the EOI value). Nothing is left active.
- INTID 290 is enabled (`gic_enable_irq irq 290 enabled`), and the bell latches it (`gic_set_irq irq 290 level 1`, then `0`). It is not acknowledged in any run. The cores that could take it are halted (section 3).
- Verdict [O]: the GIC CPU interface behaves as programmed. The non-delivery of INTID 290 is a consequence of the halt, not a GIC model bug.

## 3. The abort and the halt [O]
- Abort: `Taking exception 4 [Data Abort] on CPU 2`, ESR `0x25/0x9600007f`, DFSR `0x807` (section translation fault, read), DFAR `0x0`.
- Location: in the link-only sampler run, CPU 2 is at `0x612270` (the `ldm r1!, {r3,r4,ip,lr}` / `stm r0!, ...` loop of the memcpy `FUN_00612240`, 576 bytes, 1,943 callers in Ghidra) at 17.04 s with `lr = 0` (the value copied from a zeroed source). A read of address 0 is the first `ldm` with `r1 = 0`. [I] The copy source pointer is null.
- Halt: at 17.5 s CPUs 0, 1 and 3 are at `0x62556C` (`wfe`). The code before it is `bl 0x5F9874` with `"Exception detected from other core"` and `"%s loc\n"`, so the loop is the exception-halt path, not an event wait.
- Per-core records polled at `0x60D314` (`ldr r7,[r2],#0x128`, `cmp r7,#1`, base `0x016BDBB0`, stride `0x128`): 0 until about 17 s, then 0x00000003 for all four at about 18 s (probe, link-only). [O] Not decoded further.
- The exception dispatcher `0x5E957C..0x5E95CC` reads a per-CPU pointer from the table at runtime RAM `0x1A79E3C` (CPU 0 `0x1A6A3A8`, CPU 2 `0x1A6B498`). The CPU 2 context has `+0x10 = 0`, so the helper `0x5E2038` returns before its own dereference. The dispatcher is not the faulting load [I].

## 4. The link, not the bell, triggers the abort [O]
- Link attached with no WRITE and no BELL (`e9364-linkonly`, 90 s): abort.
- Bell and publish with the DMAC model removed (`e9364-nodmac`): abort, so the DMAC model is not the cause.
- No link, no bell, no publish (`e9363-noint150`, 150 s, `--trace-int`): no abort.
- So the chardev / HELLO attachment changes what the CP's boot reads at about 17 s, and the bell is not needed for the abort. [U] the link-visible state that the copy reads.

## 5. Changes committed with this record (log-only; default off; no behaviour change when off)
- `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`: `cp-pc-sample-probe` (a semicolon list of guest addresses whose words are printed at each sampler tick) and a 1 ms guest-time sampler window for 2 s after the first BELL, both only when `cp-pc-sample=on`.
- `tools/research/a6700_cp_run.py`: `--cp-pc-sample-probe A;B;...` (passes the property).
- The run scripts (`bell_inject.py` and variants) are session scratch files, not committed.

## 6. Map entry
- Claim C1004 in `docs/map/sources/qemu-a6700.toml`: the GIC CPU interface is consistent (PMR toggles are guest critical sections, EOIR balanced, INTID 290 enabled and latched); the CPU 2 data abort is a read of address 0 inside the memcpy `FUN_00612240` at about 17 s; the link attachment, not the bell, triggers it; the caller of the null source is open.

## 7. Next
1. Log r0..r3 and lr of each CPU in the sampler line, one link-only run: the source pointer of the copy at 17.0 s names the table or section that is zero.
2. Find the caller of that copy from that source (a section copy in the image, or a region the link maps).
3. The awaited condition for the CP after the halt is the same: a fault-free boot to the barrier at `0x60D314`.
