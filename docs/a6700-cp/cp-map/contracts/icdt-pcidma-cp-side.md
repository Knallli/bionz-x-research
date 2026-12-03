# ILCE-6700 CP side of the AP Icdt PCIe-DMA path (bank A, queue 5, cmd 0x300)

Status: static research note, round 5 worker `r5-icdt`. No runtime run. Items marked [U] could not be followed.
Worker file: `artifacts/analysis/cpmap/workers/r5/r5-icdt.json` (20 register/function/INTID updates, 13 skipped).
Image: `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, base `0x108000` (VA = file offset + `0x108000`).
Context: E9551 section 6 (AP refusal `q != 0: not pcie-if (A5/B3)`), E9248/E9249/E9256 (Icdt and cp-dmatx), E9239 (CP DMAC).

## 1. Result

- The CP side of this path has **no register-level step** for an AP-initiated bank-A queue-5 transfer [I]. The CP DMAC (`0xF6780000`, INTID 403) is used only by CP-initiated transfers: publish on bank A queue 0 and pull on bank B. The decoded CP writers never issue q=5; the publish and pull paths take the queue from the static node (issue writes at `0xBD2F40-0xBD2F46` for bank A +0x010 and `0xBD2F58-0xBD2F5E` for bank B +0x030; node `0x016ADDF0`) [O for the writer sites read; the full writer scan of node `+1` is [U]].
- The AP eDMA (`pciedma`, AP model channel block `0xF7380000`) is the master of the AP to CP write. On the CP the transfer is visible only as **writes into CP DRAM** at the list destination, followed by a **doorbell** on INTID 290 (IN0) or 289 (IN1).
- The refusal in E9551 is therefore an AP-side link-model decision, not a missing CP DMAC feature. The CP-side work is: the destination extent exists, the bell is handled, and the consumer reads the OSD record [U].

## 2. Chain: AP request to CP handler

| # | Step | Side | Evidence |
| --- | --- | --- | --- |
| 1 | `interchip_transfer_async` builds a 0x28-byte request, `icdt.ko` builds an 0x18-byte dw-edma list and calls `pcidma_transfer_async(ch 0, bank A, q 5, length 0)` | AP | E9249 |
| 2 | Destination handle resolved through DMM type `0x2a` (reply from CP model `cp-icdt-reply`; CP-side owner of `0x802a` [U]) | CP model / AP | E9248 |
| 3 | AP eDMA issue: model refuses every `q != 0` at `sony-a6700.c:13480-13481` (`why = "q != 0: not pcie-if (A5/B3)"`); `cp-dmatx=on` with stage >= 3 and q=5 goes to `a6700_pciedma_dmatx_issue` (`sony-a6700.c:13473-13478`) | AP model | E9551 s.6, E9256 |
| 4 | Real hardware: eDMA write TLPs into CP DRAM (destination extent `0x39F00000`, model [A] `0x200000`, DmmCfg extent 0x22) | CP DRAM | E9249, E9256 |
| 5 | AP sends its notify (0x2002 fire-and-forget OSD notify) and rings the AP->CP bell | AP | E9248 |
| 6 | CP bell input: INTID 290 = `PCIEIF_INT_IN0_INT` (ch 0), INTID 289 = `PCIEIF_INT_IN1_INT` (ch 1). Names from image strings at VA `0xFCF678` / `0xFCF665`. Model raises these only with `cp-link` (`sony-a6700-cp.c:2973-3027`) | CP | census `intid:0x121/0x122` |
| 7 | INTID 290 handler `0xBD2330`: `bl 0x560654` (once-latch byte `0x019CA570`, then `0xBD2D58` on `0x016ADF84` and `0x016AE024`), then `bl 0xBD27D2(0)` | CP | disasm `0xBD2330`, `0x560654` |
| 8 | INTID 289 handler `0xBD2348`: `bl 0xBD27D2(1)` | CP | disasm `0xBD2348` |
| 9 | `0xBD27D2(idx)`: `mla` index*0x58 on `0x016ADE20` and `0x016ADED0`, then `bl 0x560008` on each. Callee semantics [U] (not in census) | CP | disasm `0xBD27D2` |
| 10 | Consumer task that reads the OSD record after the event [U]. The LINK domain holds 0 tasks | CP | census `domain LINK` tasks: 0 |

CP DMAC (`0xF6780000`) and INTID 403 are **not** in steps 1-10 [I]. They serve only the CP's own publish (`0xBD2F62`, bank A q=0) and pull (bank B).

## 3. CP register, function and INTID inventory for this path

Registers (census LINK, all DECODED; evidence in the worker file):

| Key | Meaning | Site |
| --- | --- | --- |
| `0xf6780000` base | DMAC base word `[0x011A742C]` (context `0x11A729C`, +0x190); read by ISR and init | `0x560D22`, `0x561354` |
| `0xf678004c` / `0xf67800a0` | bank A / bank B status, read-only, bit q done, bit 16+q abort | ISR `0x560D26` / `0x560D28` |
| `0xf6780058` / `0xf67800ac` | bank A / bank B W1C, mask `0x10001<<q` | init `0x56140E` / `0x561412`; ISR `0x560D74` |
| `0xf678000c`, `002c`, `0054`, `00a8`, `0090`, `00c4` | init-only writes (see section 6) | `0x56140C`, `0x561410`, `0x561420`, `0x561422`, `0x56142A`, `0x56142E` |
| `0xf11e0274` | PHY word, `[0x011A7430]+0x20274` (PHY base `0xF11C0000`) low16 OR `0xFFFF` | `0x5613FC`/`0x561400` |
| `0xf81000cc`, `0xf811e700`, `0xf811e704` | loader/DMAC helper `0x0109E40C` (ARM), not reached statically [U] | `0x109E424`, `0x109E458`, `0x109E45C` |

Functions: `0x00561320` (PCIDMA init), `0x00560d10` (INTID 403 ISR), `0x0109e40c` (ARM loader helper).

INTIDs: `intid:0x121` (289, IN1, handler `0xBD2348`), `intid:0x122` (290, IN0, handler `0xBD2330`), `intid:0x193` (403, `PCIE_I`, handler `0x560D10`).

Skipped (not in the LINK shard, reason census-gap): register keys `+0x010/+0x030/+0x128/+0x200/+0xA00` (only the page is known); helpers `0xBD2EEC`, `0xBD2F62`, `0xBD27D2`, `0xBD2D58`, `0x560654`, `0xBD2CFA`. The 16 INTIDs `0x17A..0x189` are `DMAC_F32_0_*`, a separate DMAC, not this path.

## 4. Modelled or not (read-only read of `emulators/qemu-a6700/hw/arm/`)

| Item | Model status | Where |
| --- | --- | --- |
| CP PHY `0xF11C0000` (0x40000) | plain storage; no link-up, no L0 bit | `sony-a6700-cp.c:4556` |
| CP DMAC `0xF6780000` | plain storage by default; `cp-dmac-model=on` replaces it (C1-C16, INTID 403 via GIC line `CP_DMAC_SPI` = 371 [A]) | `sony-a6700-cp.c:4558-4560`, `:533-575` |
| Init writes `+0C,+2C,+54,+90,+A8,+C4` | refused visibly with no state change (E9246) | `sony-a6700-cp.c:2428` (log path) |
| `0xF6400000`, `0xF6500000` | plain storage, only in `loader-exec` | `sony-a6700-cp.c:4937-4938` |
| `0xF8100000`, `0xF811E000` (`0x0109E40C` helper) | **unmapped**, fail-closed at first touch (no window found by grep) | census `page:0xf8100000` / `0xf811e000` |
| INTID 289/290 AP->CP bells | modelled only with `cp-link` (`cp-link-bell-out` is the CP->AP direction) | `sony-a6700-cp.c:2973-3027` |
| CP-side consumer task, DMM `0x802a` owner | [U] not located in LINK census | - |
| AP side refusal q != 0 | modelled as refusal (default); `cp-dmatx` route for q=5 | `sony-a6700.c:13480-13481`, E9256 |

## 5. Needs-runtime probe specs (not run)

Each probe is `{page, register, expected, cp_code}`. Run only under an approved window; none is authorized by this note.

1. `{page: "0xF6780000", register: "+0x04C, +0x0A0", expected: "unchanged across one AP bank-A q=5 transfer", cp_code: "0x00560D10 not entered (count 0)"}`. Tests the claim that the CP DMAC is not involved.
2. `{page: "0xF6780000", register: "+0x058, +0x0AC", expected: "unchanged, no W1C during the AP transfer", cp_code: "0x00560D74"}`.
3. `{page: "CP DRAM 0x39F00000 (DMM extent 0x22)", register: "+0x0, len 0x140000", expected: "AP list payload present after the notify", cp_code: "0x00BD2348 -> consumer [U]"}`.
4. `{page: "INTID 290 / 289 (GIC)", register: "delivery count", expected: "one entry each to 0xBD2330 / 0xBD2348 per AP notify", cp_code: "0x00BD2330, 0x00BD2348"}`.
5. `{page: "0xF6780000", register: "+0x04C / +0x0A0 (publish wait)", expected: "bit q set before 0xBD2CFA returns; return code 0 vs 4 vs 10 with the decoded meanings", cp_code: "0x00BD2CFA -> 0x00BD2D00 -> blx 0x5DDBD4 (timeout argument 0)"}`. Boundedness of this wait is [U].
6. `{page: "0xF8100000 / 0xF811E000", register: "+0xCC, +0x700, +0x704", expected: "no access in a boot that reaches the CP's loader phase; any access is an unmapped abort", cp_code: "0x0109E40C (caller unresolved)"}`.

## 6. Corrections to earlier notes

- **E9239 section 0 and section 2.4** say the enable/mask/error words `+0x00C, +0x02C, +0x054, +0x0A8` are never accessed by the CP. The init function `0x561320` writes them (`0x56140C`, `0x561410`, `0x561420`, `0x561422`), and also `+0x090` and `+0x0C4` (`0x56142A`, `0x56142E`). The statement holds only for the ISR and submit path. `sony-a6700-cp.c` (E9246 comment) already records the init writes.
- **E9239 section 0 and section 2.2**: "queue 0 is the only queue the link uses" is [O] for the publish and pull paths read here. It is not proven for every writer of the node `0x016ADDF0` ([U]).
- **INTID 198 in the Icdt notes** (E9248/E9256, "done bit 5 and INTID 198") is the AP GIC IRQ 198. CP INTID `0xC6` is `VPH_NTSCV` (census, `intid:0x0c6`). Do not read the CP census as the AP completion line.
- **E9551 section 6, item 1** asks for the CP decode of "the bank A q=5 contract". The CP-side contract is memory plus bell, as in section 2 steps 4-9. A CP-side DMAC probe for this path would show no change (probes 1-2).

## 7. Open points [U]

- Which AP->CP bell (IN0 or IN1) carries the OSD notify (step 5) and the CP consumer task (step 10).
- Callees `0x560008`, `0xBD2D58`, `0x5DDBD4`, `0x5DE164`, `0x5D8C0C` (blocking wait, config-word call in init) are not in the census; their waits and timeouts are unknown.
- Whether the topology makes the AP eDMA the bus master for AP->CP writes (step 4 assumes so, [I]).
- The caller of `0x0109E40C` (the function starting before `0x109E4A0`; no xref to `0x109E4A0`).
- `0xBD2EEC` / `0xBD2F62` are not in the census, so the node writer scan (`0x016ADDF0+1`) was not complete.
