# E9495 - ILCE-6700 co-sim CP hot loop decoded: `0xBD7C3C` is the CP GPE (cpgpe/CGL) C-FIFO free-count wait on the unmodelled block `0xF5500000`/`0xF5510000`; missing contract, not an idle loop

Date: 2026-12-02. Scope: static decode of the E9492 hot loop, plus read-only inspection of the existing E9492 run `e9490-co5` and of QEMU source. No QEMU run, no build, no change under `emulators/`. Follows E9492 section 6 item 1.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Question and answer

Question: what is the two-block loop at cpapp `0xBD7C3C` that takes about 80 % of the CP's instructions in the lockstep co-sim (E9492, C8625); what does it poll, who releases it, and is it a legitimate idle loop or a missing contract?

Answer:

1. **[O] The loop is the inner wait of `FUN_00BD7C02`, the CP copy of the CGL library's `cglWaitCFifoAvailableMC`** (same algorithm as AP `libgpe.so` `0x13f20..0x13f48`, E9206 section 1). It re-reads a 32-bit GPE register until the value is at least the requested number of C-FIFO words, then caches `value - request`.
2. **[O/I] The polled register is the C-FIFO free-entry count at `+0x0` of the CP GPE block `0xF5500000` (unit 0) or `0xF5510000` (unit 1).** The base pointer table `0x01A6A398` (stride 8, BSS) is written only by `FUN_00BD7D4E`, which stores `0xF5500000` (unit 0) or `0xF5510000` (unit 1). Which unit vCPU 1 waits on is [U]; the init caller in section 4 passes the unit from its object (`[obj+4]`).
3. **[O] The CP machine maps nothing at `0xF5500000..0xF551FFFF`.** The read falls into the `cp.unmapped` catch-all, whose read returns 0 (`cp_unmapped_read`, `sony-a6700-cp.c` lines 804-812). With the requested count at least 1 the loop can never exit.
4. **[O] The E9492 register dump is stale and must not be used.** The CP cores are `cortex-a53` (`cp-loader-exec`) running cpapp in AArch32. The plugin read `x0..x14`, and QEMU's `aarch64_cpu_gdb_read_register` returns `env->xregs[n]` with no AArch32 check (`qemu-11.1.4/target/arm/gdbstub64.c` lines 35-43); the AArch32 registers live in `env->regs[]` and are copied into `xregs` only on an exception taken to AArch64. The dumped values are the loader hand-off values (x0 `0x00108000` = eret target, x2 `0xFE0494F8` = hand-off release, x4 `0xFE005000` = mailbox; E9492 table, `sony-a6700-cp.c` lines 4110-4119) and stay constant over all 76.6 M hits although the loop reloads `r1` every iteration [O, `e9490-co5/cp/pc_gates.log`]. E9492's `r2 = 0xFE0494F8`, `r4 = 0xFE005000` and the dereference `0xE11F8052` are therefore not the loop's operands.
5. **Classification: (b) missing contract.** On the real SoC the free count of an idle FIFO is non-zero, so this wait ends after a few reads; it is not an idle or park loop. The contract is the CP GPE C-FIFO free count, the same contract the AP machine already provides for its GPE at `0xF3090000`/`0xF3190000` (opt-in FIFO accounting, E9206; `sony-a6700.c` lines 855-890). An exact fast-forward (E9491 style) would only skip a wait that can never end in the current model; it is not the fix (section 6).

## 2. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (as E9480/E9481); Ghidra `/cpapp-b.bin` on 8091, CP address = file offset + `0x108000`; file ends at `0x012182B8`, so `0x0119xxxx..0x01A6xxxx` tables above it are BSS |
| Ghidra (read-only) | MCP `disassemble_function`, `disassemble_bytes` with `dry_run=true` (nothing written), `force_decompile`, `get_functions` (`callers`, `call_context`, `decompiled_code`, `refs`); nothing renamed, retyped, saved or reanalysed |
| Raw scans | `python -m tools.research.a6700_disasm xrefs artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch thumb --space vaddr --max-bytes 0x2000000 0xbd7c02` (callers `0xBD75F2`, `0xBD764E`); a stdlib Thumb-2 MOVW/MOVT pair scanner (session scratchpad, not in the repo) for the tables `0x01A6A398`, `0x019CC484`, `0x011A75C0` |
| Run (read-only) | WSL `~/a6700-runs/e9490-co5/cp/{gates.effective.txt,pc_gates.log,stderr.log}` from E9492 |
| QEMU source (read-only) | WSL `~/qemu-a6700-build/jpeg-e9470/qemu-11.1.4/target/arm/gdbstub64.c` |
| CP model (read-only) | `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` (working tree of 2026-12-02) |

## 3. The loop and its function [O]

`FUN_00BD7C02(unit r0, fifo r1, request r2)` (Thumb):

```
bd7c0a mov r4,r2 ; request
bd7c12 bl  0xBD7678         ; mode[unit][fifo] == 2 (software-only buffer)?  -> skip wait
bd7c18 r0 = 0x019CC484 + unit*8 + fifo*4     ; cached free count
bd7c28 ldr r1,[r0] ; cmp r1,r4 ; bcs done     ; cache already large enough
bd7c30 r2 = [0x01A6A398 + unit*8]             ; GPE register base
bd7c3c ldr r1,[r2,#0]     <-- hot loop: read free count (+0x0)
bd7c3e cmp r1,r4
bd7c40 str r1,[r0]        ;   store into the cache
bd7c42 bcc 0xBD7C3C       ;   while count < request
bd7c44 subs r1,r1,r4 ; str r1,[r0]            ; cache = count - request
```

The two TB heads `0xBD7C3C`/`0xBD7C3E` of E9492 are the load and the rest of the body: the load is a device access in the middle of a block, so under `-icount` QEMU recompiles the block split after it (E9492 section 3.3).

Surrounding library (all `0xBD75xx..0xBD80xx`, Thumb):

| Function | Role [O code, I name from the AP `libgpe.so` twin, E9206] |
| --- | --- |
| `FUN_00BD7D4E(unit)` | table `0x01A6A398[unit]` = `0xF5500000` (unit 0) / `0xF5510000` (unit 1, `+0x10000`); only writer of the table |
| `FUN_00BD7C4E` (put) | write to `base + 0x0` (FIFO 0) or `base + 0x120` (FIFO 1) - the AP data ports exactly |
| `FUN_00BD7BE2` | cache[unit][fifo] = read `base + 0x0` (sync of the free count) |
| `FUN_00BD7E2E` | cache = read `base + 0x60` (S-FIFO free count, AP `+0x60`) |
| `FUN_00BD75E2(unit, fifo, word)` | `FUN_00BD7C02(unit, fifo, 1)` then put one word |
| `FUN_00BD7616(unit, fifo, buf, n)` | chunks of at most `0x3C` words, `FUN_00BD7C02(.., chunk)` per chunk (AP: same 60-word bound) |
| `FUN_00BD78EE` | PE register write packet: header `0x48000000 | reg << 12 | count`, data, optional `0xDECAFACE` (AP `cglWritePERegsMC`) |
| `FUN_00BD7B42` | S-FIFO SPC write `0xB000 | reg << 16`, then `FUN_00BD7F40(unit, 0x10000000)` (enable/clear `+0x10`, `+0x0C`), `0xD000` sync, terminator, wait (AP `cglWriteSPCReg1MC`) |
| `FUN_00BD7866(unit, flags)` | prints `CGL-VERSION: "%s"` with `20180404MCA` (strings at `0xFBEFBD`/`0xFBEFD0`); sets the hardware put mode (`FUN_00BD76C4(unit,0,0,1)`), sets the base (`FUN_00BD7D4E`), then by flag bits runs the reset/init table (`0x2`), the 72-entry PE init table `0x00E7DB18` (`0x20`, `FUN_00BD77AE`) and the S-FIFO init (`0x40`, `FUN_00BD77F4`) |
| `FUN_00BD694C(obj)` | `FUN_00BD7866([obj+4], 0x4062)`, then registers `+0x18 = 6`, `+0xFC`, `+0x2E0`, `+0x2E4 = 0`; no direct caller and no literal pointer to it (indirect) |

Neighbouring strings: `cpgpe::BitBlitSPC(Gpe, ...)`, `GpeResourceManager/platform/cp/lock.cpp`, `cpgpe::message::GetDrawMessageId(Gpe, IntCore)`, `cpgpe::message::GetWaitIntrMessageId(Gpe, IntCore)` (`0xFBEDxx..0xFBEFBC`). The CP runs its own instance of the CGL/GPE library against its own two GPE units [I].

**[I] The first blocking call is the first C-FIFO packet of the PE init table** (`FUN_00BD77AE` -> `FUN_00BD797A` -> `FUN_00BD78EE` -> `FUN_00BD75E2` -> `FUN_00BD7C02(unit, 0, 1)`): the reset path before it only reads the free counts into the cache (no wait), and the first put needs a count of at least 1. This is the CP twin of the AP boundary E9205 section 5 (`0xF3090000 + 0x0` reads 0 forever), which E9206 closed on the AP side.

## 4. Runtime cross-check (existing run, read-only) [O]

- `e9490-co5/cp/pc_gates.log`: gate `CPH_poll` at `0xBD7C3C`, first hit vCPU 1, icount 172,124,609; 76,595,030 hits to icount 729,985,861; register values constant (section 1 item 4).
- `e9490-co5/cp/stderr.log`: exactly 64 `UNMAPPED` first-seen lines (the list cap, E9492 section 3.3); none is in `0xF550....`/`0xF551....`, none has a PC in `0xBD7xxx` [O-neg]. Because the list was already full, the absence does not show that the loop reads elsewhere; it shows only that the run did not log it.
- `sony-a6700-cp.c`: no region at `0xF5500000..0xF551FFFF` [O-neg, grep]. Neighbouring CP blocks that are modelled: `0xF5400000` clock/reset, `0xF5410000` pipe, opt-in JPEG `0xF55A0000..0xF55EFFFF` (E9470), opt-in ZPD `0xF5800000`.

## 5. Classification and the missing contract

**(b) missing contract [I, strong].** The waiting agent is the CP's own GPE hardware: the free count rises when the engine consumes C-FIFO words. Nothing else (another core, the AP, an IPI or SEV) releases this wait; there is no WFE in the loop.

Proposed opt-in fix (for the owner of `sony-a6700-cp.c`; not implemented here):

- `-machine sony-a6700-cp,cp-gpe=fifo` (default off; the default keeps the fail-closed catch-all): two 4 KiB register blocks at `0xF5500000` and `0xF5510000` with the E9206 accounting contract: read `+0x0` = depth - C-FIFO fill (one count for both FIFOs, as the library reads one), read `+0x60` = depth - S-FIFO fill, writes to `+0x0`/`+0x120`/`+0x60` accepted and counted, drained by a `QEMU_CLOCK_VIRTUAL` timer after a fixed latency, logged as not executed; every other register stores and returns what was written. Depth 64 and 1000 ns are the E9206 assumptions [A]; the derived lower bound is 60 (the `0x3C` chunking, section 3).
- The CP register window must cover at least `+0x2E8` (`FUN_00BD694C`, `FUN_00BD67C4` write `+0x2E0..+0x2E8`); 4 KiB is enough [O].
- Reuse rather than a second implementation is preferable: the AP `A6700Gpe` code (`sony-a6700.c`) has the same register layout; factoring it into a shared device file would serve both machines [I].

Next boundary after the fix [I/U]: `FUN_00BD7990`/`FUN_00BD7B42` then wait for completion bits (`0x01000000` PE-unit sync, `0x10000000` S-FIFO SP sync) through `FUN_00BD7582`/`FUN_00BD75A2` (the IntrWaitBit twin). On the AP these need the opt-in `gpe-execute` and `sfifo-complete` models plus an interrupt path (E9209, E9212). The CP GPE interrupt number, its handler and the message path to `GetWaitIntrMessageId` are [U] and not decoded here.

## 6. Fast-forward is not the answer

An E9491-style exact fast-forward needs a loop that exits on a device-side change. With the catch-all the value is constant 0, so the wait is endless and a fast-forward would only make an endless wait cheaper. It could save co-sim wall time (about 80 % of CP instructions, E9492) but cannot change any guest-visible outcome, and it would hide the boundary. The contract in section 5 removes the loop and is the correct next step. The `cp_unmapped_read` first-seen memoisation (E9492 section 4 item 3) stays independently worthwhile.

## 7. The single confirming probe (not run; another agent owns the co-sim now)

Purpose: turn section 1 item 2 and the unit number from [I] to [O] without perturbing the guest.

- One lockstep co-sim with the E9492 `co5` CP option set to guest 0.5 s (past 0.34 s), observer-free (no gdbstub).
- At the end, on the CP QMP socket: `{"execute":"human-monitor-command","arguments":{"command-line":"cpu 1"}}` then `info registers`. HMP prints the AArch32 view (`env->regs`) for a core in AArch32 state, unlike the plugin's `x` registers.
- Expected: `PC 0x00BD7C3C` or `0x00BD7C3E`; `R2 = 0xF5500000` or `0xF5510000` (gives the unit); `R1 = 0`; `R4 = 1` (first PE packet header) or up to `0x3C`; `R0 = 0x019CC484 + unit*8 + fifo*4`; `LR` in the `FUN_00BD75E2` or `FUN_00BD7616` frame.
- Refuted if R2 is any other address; then the loop waits on a different register and section 5 does not apply.
- Equivalent alternative: the same run with `cp-pc-sample=on` (E9358, log-only virtual timer) gives PC and LR but not R2.

## 8. Failures and limits

- The raw `a6700_disasm xrefs` scan took more than 100 s per target while the other agent's co-sim was running, and one batch was stopped; Ghidra `callers` was used instead.
- `FUN_00BD694C` has no direct or literal-pointer caller; the object that owns it and the unit number it passes are [U].
- No run was made; every runtime statement is from the E9492 artifacts.
