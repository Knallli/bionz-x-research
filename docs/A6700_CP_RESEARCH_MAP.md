# ILCE-6700 CP static census map (`cpapp-b.bin`)

Static mass census of the CP firmware, written to predict where the `sony-a6700-cp` co-sim
will hit unmodelled hardware next. Pattern of [DFEOUT_RESEARCH_MAP.md](DFEOUT_RESEARCH_MAP.md);
shards, schema, method and verification: [docs/a6700-cp/cp-map/](a6700-cp/cp-map/README.md);
evidence record: [E9510](evidence/9510-a6700-cp-static-mmio-intno-task-census.md).
Nothing here was run: no QEMU, no camera, no USB. Labels: **[O]** observed in disassembly,
**[I]** inferred, **[U]** unknown.

| Item | Value |
| --- | --- |
| Input | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c...3559`, CP VA = file offset + `0x108000` |
| Swarm | 9 Haiku 5.5 workers (7 MMIO range shards, INTNO, tasks), 1 Sonnet 5.5 verifier (seed 5510) |
| Quality | INTNO and task shards 100 % on the sample; MMIO shards 0-88 % (below). Treat the raw MMIO counts as leads |

## 1. Denominators

| Area | Leads | Worker-confirmed | Movw/movt-supported, not failed | Model (confirmed pages) |
| --- | ---: | ---: | ---: | --- |
| MMIO pages `0xF0000000..0xFFFFFFFF` | 3,270 | 921 | **128** | unmapped 863, opt-in 37, mapped 21 (of the 128: unmapped 88, opt-in 25, mapped 15) |
| INTIDs (table `0x00E8B658`, 195 slots, stride `0x1C`) | 195 | 194 (193 with handler) | verified 19/19 sample | raised by an opt-in model: 34; none: 160 |
| RTOS tasks (table `0x00E9049C`, stride `0x28`) | 280 | 280 | verified 25/25 sample | boot list 1: 7, boot list 2: 71, none: 53, unknown: 149 |

The raw MMIO lead scan decodes data and misaligned code as Thumb, so 78 pages are failed by
the verifier or its flags and most single-reference pages are noise (M6 `F6..F8` 0 of 25
sampled, M7 `F9..FF` 0 of 8, M1 `F0..F1` 3 of 22, M2 `F2..F3` 3 of 23; M3 `F4` low 7 of 8,
M4 `F4` high 6 of 8, M5 `F5` 4 of 8). A page counts as strong only if its constant is built
by a movw/movt pair in the image and the verifier did not fail it. Pages reached through tables
or arguments (GPE `0xF5500000` via `0x01A6A398`, JPEG `0xF55A0000` via `0x00522234`) are real
but not constant-visible; they come from the evidence records.

## 2. Per-window summary (strong pages, CP model status)

| Window | Strong pages | What is there | Model |
| --- | ---: | --- | --- |
| `F0..F1` (`M1`) | 22 | SCU `0xF1388000` (polls bit 24 of `+0x100/+0x104/+0x10C`, wait-set [O sampled]), ADC `0xF1040000/1000` (35 functions on ADC1), timers `0xF1042000`, GIC, DMA330, OSPI; unmapped `0xF1246000..0xF1248000`, `0xF138A000`, `0xF13A8000` | mapped: GIC, timers, SCU, DMA330, GPIO; the rest `cp.unmapped` |
| `F2..F3` (`M2`) | 41 | AIF/AIC ports, CamTdl, IIF/SGC (E9228-E9277); unmapped `0xF35A1000` (wait-clear bit 31 at `+0x284`, fn `0x0079A0C8` [O]), `0xF3591000` (26 functions, APB RAM, E9308), `0xF3000000/10000/35A0000` | AIF/TDL/CamTdl/JPEG opt-in; `F2xxxxxx` has no model |
| `F4` low (`M3`) | 34 | **VPH `0xF42A0000` (227 functions, 740 lead refs)** and sub-pages `0xF42A6000` (207), `0xF42AE000` (151), `0xF42A7000` (103); per-ISP indexed block `0xF4009000` (33, stride `0x100000` [I]); `0xF4331000` | unmapped (only `0xF40A0000` opt-in via `cp-camtdl-ports`) |
| `F4` high (`M4`) | 11 | HS block `0xF4800000..0xF480FFFF` (storage), unidentified `0xF48A0000..0xF48AC000` block (init `0xB46A82` touches `F48A3000/4000/A000/B000`) | `cp-hs` storage mapped; `F48A....` unmapped |
| `F5` (`M5`) | 15 | GPE `0xF5500000/10000` (E9495/E9502/E9503), VFXMIX `0xF5540000+n*0x10000`, JPEG `0xF55A0000+n*0x10000` (E9470), cp-pipe `0xF5410000/11000` (polls pass), unmapped `0xF5412000` (64 functions) | GPE/JPEG/ZPD opt-in; clock/reset and cp-pipe mapped; VFXMIX unmapped |
| `F6..F8` (`M6`) | 2 | PCIe DMAC `0xF6780000` (config pointer `0x011A742C`, ISR `0x560D10`, E9239), loader PCIe0 `0xF6400000` | `cp-dmac-model` opt-in |
| `F9..FF` (`M7`) | 3 | `FE000000..FE8FFFFF` loader/mailbox RAM windows, `FFFF0000/8000/F000` (mask-like) | `cp.loader0/1` opt-in |

## 3. Pages the co-sim CP is most likely to stop on next (ranked)

Ranking rule: **model status unmapped** (fail-closed at first touch) or a mapped-storage poll
that cannot complete; then verified access in real code; then polling loop; then function
fan-out; then evidence of an early or required path. **Reachability from the early init or boot
lists was not computed by any worker** (`reach` is `unknown` everywhere), so this is a prior,
not a measured order. Unverified entries stay [I].

| # | Page / event | Why (evidence) | Label |
| ---: | --- | --- | --- |
| 1 | **VPH `0xF42A0000`** (first touch; frame IRQ core `+0xA0/+0xA4/+0xA8`, INTIDs `0xA0`, `0xC5`, `0xC6`) | 227 functions; ISRs `0x00BC7524` (0xA0) and `0x00BC72AA`/`0x00BC7370` (0xC6/0xC5) touch it; the VPH task `0xB1` (`0x0054F828`) waits on flag `0x48` set by that IRQ; all three INTIDs have no modelled source. The `+0x38` status/clear used by the NTSCV/PALV ISRs is **not** in E9481 [B shard, verified table fields] | O/I |
| 2 | `0xF35A1000` `+0x284` wait-clear bit 31 | fn `0x0079A0C8`, `ldr; cmp #0; blt` after `orr` bit 30 [O, verifier PASS]; page fully unmapped, stops at first touch | O |
| 3 | `0xF5412000` (cp-pipe upper page) | 64 functions on the unmapped page next to mapped `0xF5410000/11000`, whose count-polls at `+0x400/+0x404/+0x408` pass verification [I] | I |
| 4 | VPH sub-pages `0xF42A6000`, `0xF42AE000`, `0xF42A7000`, `0xF42A5000`, `0xF42A1000` | 207/151/103 accessor functions; same unit as #1, hit right after the first touch [I] | I |
| 5 | `0xF4808000` `+0x1E0` poll (mapped storage page) | fn `0x00A46BD0`: writes 1 then spins while the bit reads 1; the model keeps the written value so the loop never ends (`cp-hs` plain storage) [I; poll not in the verifier sample] | I |
| 6 | `0xF48A2000/3000/4000/A000/B000` (unidentified block) | init routine `0x00B46A82` writes four unmapped pages; the poll loops listed there failed verification (plain loads), the pages exist | O/I |
| 7 | `0xF4009000` per-ISP indexed block (`+idx*0x100000`) | 33 functions, `cmp #7` index check in fn `0xB5BDCC` [M3] | I |
| 8 | `0xF3591000` (APB RAM) | 26 functions, E9308 records it as written by `idt_face` setup | I |
| 9 | `0xF1248000`, `0xF1246000`, `0xF1247000`, `0xF138A000` | unmapped, verified access through pointer table `0x00DC7900[0]` for `F1248000`; its listed poll loop failed verification | O/I |
| 10 | ADC `0xF1040000/F1041000` IRQs (INTIDs 452/453) and SCU wait-set bit 24 at `0xF1388100/104/10C` | ADC handlers `0x00BD8EA0`/`0x00BD8ED2` have no modelled source; SCU poll sites `0x00B58944`, `0x00B58A40`, `0x00B58B88` need the bit set by the model (range `0xF1388100..0xF138811F` is special-cased in the CP model, check the semantics) [I] | I |

Already handled (do not expect a stop): GPE FIFO/sync (E9502/E9503), JPEG (E9470, opt-in),
PCIe DMAC (opt-in), AIF/TDL port pages (opt-in).

## 4. Research contracts per area (next work)

1. **VPH (`F42A....`, INTIDs `0xA0/0xC5/0xC6`):** decode `+0x38` in ISRs `0x00BC72AA`/`0x00BC7370` and the first-touch order from the VDF init; add the E9481 section-9 IRQ/frame-tick core as an opt-in fail-closed model; confirm the VPH task wake path (flag `0x48`).
2. **cp-pipe `F541....`:** classify the count polls at `+0x400/+0x404/+0x408`; decide whether `0xF5412000` needs a page.
3. **`F35A....`/`F359....`:** identify the owner of `0xF35A1000` and `0xF3591000`; decode the bit-31 wait.
4. **`F48A....`:** identify the block from the init `0x00B46A82` and the table-driven code `0x00B47782`; re-verify the poll candidates (all sampled ones failed).
5. **SCU and ADC:** read the SCU `+0x100..+0x10C` semantics in `sony-a6700-cp.c` against the wait-set at `0x00B58944`; decide ADC status/IRQ.
6. **Reachability:** compute call-graph reach from boot lists 1/2 (`0x0066D87E`, `0x0066DF42`, phase task `0x00670172`), task entries (shard C) and ISR handlers (shard B) to each strong page so the ranking becomes measured.
7. **Re-scan with the movw/movt rule:** the lead scan needs an alignment/prologue filter before M1, M2, M6, M7 can be trusted.
8. **Task table:** the creation path of the table `0x00E9049C` is unknown (no create loop found); 149 tasks have no resolved boot list; find the owner of TCB `0x01A6CD2C` (candidates `0xD1` entry `0x00BD756C`, `0xD2` entry `0x00BD7576`); the chain to `0x00BF04EE` in E9465 needs rechecking (`0x0066DDF2` is not reachable from `0x00670172` in the static graph, C-shard note).

## 5. INTNO and task highlights

- One contiguous INTNO table at `0x00E8B658` (195 slots, stride `0x1C`, names at `0x00E8CB98[intid]`); the bases cited in E9224/E9227/E9236 (`0x00E8C1F0`), JPEG (`0x00E8BD04`) and GPE (`0x00E8C298`) are slots inside it. Only 34 INTIDs have a modelled source and all are opt-in: GPE `0x7B..0x7E`, JPEG `0x8E..0x92`, DMA330 18, DMAC 403, link 289/290, timers 413..416. Unmodelled include VPH, VFXMIX `0x76..0x78/0xEF..0xF1`, ADC 452/453, SIO, UART, I2C, TIMER9..15.
- Task table ids 1..280 (id 0 null). `tsk_final` `0x0015373C` is not in it; task `0xE5` (entry `0x005814F4`, prio 155) is activated at `0x0066E384` in boot list 2; VPH task `0xB1` (entry `0x0054F828`, prio 12) waits flag `0x48`; GPE candidates `0xD1`/`0xD2`.
