# E9510 - ILCE-6700 CP static census: MMIO pages, INTNO table and RTOS task table of `cpapp-b.bin`, with a verified-precision report; 194 INTIDs and 280 tasks hold on the sample, the raw MMIO lead scan does not

Date: 2026-12-02. Scope: one static mass-research swarm (9 Haiku 5.5 workers, 1 Sonnet 5.5 verifier) over `artifacts/a6700-boot/cp-fw/cpapp-b.bin`. No QEMU run, no camera, no USB, no change under `emulators/` or `tools/`. Reserved IDs E9510-E9512; E9511 and E9512 are unused.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Inputs and identities

| Item | Identity |
| --- | --- |
| Image | `cpapp-b.bin` 17,892,024 B, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (as E9480/E9481/E9495); CP VA = file offset + `0x108000` |
| Tools | `tools.research.cp_image_index query mmio` (heuristic raw scan), `a6700_strmap` side-cars, Capstone scratch scripts (in each worker's temp dir, not tracked); Ghidra was allowed for M5/B/C and not used |
| Model reading | `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`, `hw/misc/a6700-*.c` (read only) |
| Outputs | `docs/a6700-cp/cp-map/shards/{M1..M7,B,C}.json`, `denominators.json`, `README.md`; `docs/A6700_CP_RESEARCH_MAP.md` |
| Policy | shards hold IDs, addresses, offsets, counts and short names only; no firmware bytes, no string dumps |

## 2. Results

> **Corrections to the original census (2026-12-11).** [E9520](9520-a6700-cp-static-census-tooling-ghidra-extents-sweep-table-indirect-pages-and-fixed-denominators.md)
> corrects item 2: the static table starts at `0x00E8E0D4` with stride `0x28`, and
> `0x00E9049C` is the record for task `0xE5`. The count of 280 non-null records stands.
> [E9522](9522-a6700-cp-static-census-round-2-fieldscan-reach-and-verified-vph-sync-isr-correction.md)
> corrects item 5: `+0x38` mirrors a RAM debug marker. The status handler reads `+0xA0`
> and writes the result to `+0xA4`.

1. **[O sampled] INTNO table.** One contiguous table at `0x00E8B658`: 195 slots, stride `0x1C`; 194 INTIDs with a name (array `0x00E8CB98`), 193 with a handler. The tables cited earlier (`0x00E8C1F0` in E9224/E9227/E9236, JPEG `0x00E8BD04`, GPE `0x00E8C298`) are slots inside it. 34 INTIDs are raised by an opt-in model (GPE `0x7B..0x7E`, JPEG `0x8E..0x92`, DMA330 18, DMAC 403, link 289/290, timers 413..416); 160 have no model source, including VPH `0xA0/0xC5/0xC6`, VFXMIX `0x76..0x78/0xEF..0xF1`, ADC 452/453. **Verifier 19/19.**
2. **[O sampled] Task table.** `0x00E9049C`, stride `0x28`, ids 1..280 (id 0 null record); 280 entries with an entry word. Boot list 1: 7 tasks, boot list 2: 71, none: 53, unknown: 149; the boot-list functions are `0x0066D87E` and `0x0066DF42` called from phase task `0x00670172` [I, heuristic CFG]. **Verifier 25/25** records and 10/10 `act_tsk` sites (`bl 0x5E2A60`, `mov r0,#id`); boot-list closure not re-derived. E9465's task `0xE5` (`0x005814F4`, prio 155, stack `0x2000` at `0x02CDF000`) and VPH task `0xB1` (`0x0054F828`, prio 12, flag `0x48`) are confirmed.
3. **[I] MMIO pages.** 3,270 lead pages from the raw scan, 921 worker-confirmed (863 unmapped, 37 opt-in, 21 mapped), 25 listed poll loops. **The raw scan is unreliable:** verifier precision M1 0.14, M2 0.13, M3 0.88, M4 0.75, M5 0.50, M6 0.00, M7 0.00; the failure fingerprint is data or misaligned code decoded as Thumb (234 of 712 M1 accesses and 183 of 1,111 M2 accesses use misaligned offsets). A re-check by the supervisor (independent movw/movt pair scan over the image) leaves **128 strong pages** (unmapped 88, opt-in 25, mapped 15) after removing the 78 verifier-failed pages. Pages reached through tables (GPE base table `0x01A6A398`, JPEG `0x00522234`) are real but absent from that set.
4. **[O sampled] Poll loops.** Verified: `0xF35A1000` `+0x284` wait-clear bit 31 (fn `0x0079A0C8`, site `0x0079A0EA`), the three cp-pipe count polls on `0xF5410000/11000` (`+0x400/+0x404/+0x408`). Failed: two of three M1 samples (RMW loop over a mask; base is an argument) and all three M4 `F48A....` samples (plain loads, table walk). The SCU wait-set bit 24 polls (`0x00B58944`, `0x00B58A40`, `0x00B58B88`) and the `0xF4808000` `+0x1E0` wait-clear (`0x00A46F66`) are worker-found and not in the sample [I].
5. **[O B shard] Undocumented VPH register.** ISRs for `VPH_NTSCV`/`VPH_PALV` (`0xC6`, `0xC5`; handlers `0x00BC72AA`, `0x00BC7370`) read and clear `0xF42A0000` `+0x38`; E9481 lists only `+0xA0/+0xA4/+0xA8` [I: second status/clear register].
6. **[O-neg] Corrections to the brief and to earlier text.** `cp.pcie-ep` sits at `0x00107F00` (M6), not at `0xF67xxxxx`; `0xF40A0000` is opt-in through `cp-camtdl-ports`, not `cp-tdlaif-ports` (M3); `tsk_final` `0x0015373C` is not a table task; `0x0066DDF2` (holder of the `0x00BF04EE` wait in E9465) is not reachable from `0x00670172` in the static call graph, so E9465's chain needs recheck [I, C shard note].
7. **Ranked prediction** of the next unmodelled stops: [docs/A6700_CP_RESEARCH_MAP.md](../A6700_CP_RESEARCH_MAP.md) section 3 (1 VPH `0xF42A0000` and its INTIDs, 2 `0xF35A1000` bit-31 wait, 3 `0xF5412000`, 4 VPH sub-pages, 5 `0xF4808000` storage poll, 6 `F48A....`, 7 `0xF4009000`, 8 `0xF3591000`, 9 `0xF1246000..0xF1248000`, 10 ADC IRQs and SCU wait-set). Reachability was not computed; this is a prior, not a measured order.

## 3. Method and verification

- Workers (Haiku 5.5, medium) produced one shard each: M1 `F0..F1`, M2 `F2..F3`, M3 `F4` low (`0xF4000000..0xF47FFFFF`), M4 `F4` high, M5 `F5`, M6 `F6..F8`, M7 `F9..FF` plus loader and link windows; B the INTNO table; C the task table. Shard sizes came from a first-pass count of `cp_image_index` leads per 16 MiB window (F0 842, F1 846, F2 1,197, F3 427, F4 2,810, F5 1,870, F6 488, F7 233, F8 1,294, F9..FD 435, FE 58, FF 1,444 references).
- Verifier (Sonnet 5.5, medium; seed 5510; about 10 % per shard, 8-25 entries; also 3 `unconfirmed` pages per MMIO shard, 0 false negatives): precision table in [cp-map/README.md](../a6700-cp/cp-map/README.md). Mode (arm/thumb) was right on every real site.
- Marks applied by the supervisor: `verify: FAIL` (label `U`) for verifier-failed pages; `verify: unverified-suspect` (label `U`) for pages with no movw/movt constant; the rest keep the worker label. Unsampled entries are not verified.

## 4. Limits and next boundary

- **[U]** Reach from boot lists, task entries and ISR handlers to each page was not computed (`reach` is `unknown` everywhere except GPE `isr`). **[U]** Task-table creation path (no create loop found) and 149 task boot lists. **[U]** Pages whose base is a stack or argument pointer are invisible to this method (the verifier saw this for `F48A8000`, `F55C1000`).
- Next boundary: a call-graph reachability pass from boot lists 1/2 and the ISR/task shards to the strong pages, and an alignment-filtered rescan, before using M1, M2, M6 or M7 for decisions.
- Nothing was committed; other agents' uncommitted files were not touched.
