# E9870 — Sibling-derived CP ports (`cp-adc`, `cp-tpu`, `cp-reg-store` 12 pages, `cp-evsel-u1` default on; `cp-idt-sa` opt-in) and the cold run `gate-e9870-cold`: the SIO boot transfer now completes (3 blocks on channel 0, INTID 444 raised, semaphore `0x74007F` signalled 3 times, boot callback `0xA47BB8` ran), then the CP takes a data abort at icount 169,910,197 because `Bnb_DwnldReq` (`0x3E8728`) gets a value for key `0xFA0009` outside all four windows of table `0xCD0960`; the AP stalls at `[UDTR_MEDIA] end` and the display chain is not judged

**Date:** 2026-12-12 · **Round:** E9870 · **Type:** machine models (six commits) + one cold co-sim run + static diagnosis of the run · **Repo:** research + emulators commits `453e0d5`, `a92abc1`, `116ecab`, `06cb486`, `84cf668`, `e61dce5`

## Question

E9867 ranked the sibling device models that can be ported to the CP. What did the build add, and what does a cold co-sim boot do with the completing SIO model (E9865, start-bit fix `453e0d5`) plus the new ports: does the boot semaphore get released, and does the display chain (F31-H31) move?

## Machine changes (emulators checkout, not pushed)

- [O] `cp-adc` (`a92abc1`, default on, supersedes `cp-adc-irq`): CP PBL ADC units `0xF1040000` / `0xF1041000` (4 KiB each), ported from the AP `a6700-pbl-adc` model and the sibling `cxd90014_adc.c`; INTID 452/453 (GIC input INTID - 32); 12 results per unit; released level `0x3FF` [A]; no key injection (`cp-keys` stays a later opt-in).
- [O] `cp-tpu` (`116ecab`, default on, `=off` restores the unmapped pages): PBL TPU counters `0xF100F000` / `0xF1010000`, ported from the store rules of the sibling `cxd90045_tpu.c`; counter +0x14 reads 0 until written (matches the zero measurement the firmware already got from `pbl_tpu_get_data` `0xBDE9F2`). Block identity, stride and INTID [A].
- [O] `cp-reg-store` (`84cf668`, default on): plain read/write storage for 12 model-less pages: `0xF4810000`, `0xF48A0000`, `0xF48A1000`, `0xF48A2000`, `0xF48A8000`, `0xF48AA000`, `0xF48AB000`, `0xF5412000`, `0xF1250000`, `0xF128C000`, `0xF3003000`, `0xF1001000`. Semantics [U]; no status, interrupt or GO. Keeps the unmodelled reads (E9867 list) from stopping.
- [O] `cp-evsel-u1` (`e61dce5`, default on): event-router unit 1 at `0xF4840000`, mirroring the unit-2 model without an event source; level line INTID `0x27` (status & enable & ~mask), one-shot timers INTID `0x28`. [I] The INTIDs come from the E9598 record for the unit-2 family and were not re-verified for unit 1.
- [O] `cp-idt-sa` (`06cb486`, opt-in, group stand-in): IDT SA `0xF3590000` ported from the null-SA skeleton of `cxd90014_sa.c`: seven interrupt banks X = `0x100, 0x140, 0x200, 0x300, 0x400, 0x500, 0x600` (the sibling has three) with INTIDs `0x6C + n`, command register +0x00C (bit 0 starts job A, bit 16 job B), getters +0x080/+0x084 read 0. [A] job completion raises factor bit 0 of banks `0x100/0x140`; opt-in because completing a job without a DSP fabricates a completion. It was NOT enabled in the cold run below.
- [O] The SIO fix `453e0d5` (E9865) is in the same binary. `tests/test_a6700_default_on.py` classifies the new options (`cp-adc`, `cp-tpu`, `cp-reg-store`, `cp-evsel-u1` default on; `cp-idt-sa` stand-in opt-in).

## Run identity

- Run `~/a6700-runs/gate-e9870-cold` (+ `.out`, `.runspec.json`, `.gate.json`, `.launcher.log`, `e9870-launch.log`); binary `e9870-cp-ports-e9b8b45e` (sha256 prefix `e9b8b45e`); plugin dir with `libpc_gate_trace.so`. Cold, preset `e9772-head` (`--cp-backup ms-lg`), `--cp-opt cp-sio-window=on --cp-opt cp-sio-xfer=on`, `--trace cp` (a window-trace plugin built from the emulators source), `--epoch 60000`, `--save-tag e9870c --save-from 10000 --save-every 10000 --save-keep 6`; recipe as E9865 (wrapper `gate_run_wrap.py` for the F-224 false alarm; gate file `e9870-cold.cp_gates.txt`). Scripts under `notes/e9870/scripts/`.

## Observations

- [O] End state: verdict reached at `--stop-at-epoch 60000`, 401.4 s wall (6.69 ms/epoch), skew 0 ns. AP does NOT reach `rep_shooting`: gate `kernel-boot`, AP uart 374 lines (E9865c: 411), ends at `[UDTR_MEDIA] end` after `Media DevicePath=[/nondev/rm2]`, no `BTM_SetTraceLevel`; 136 diff lines against E9865c. CP uart empty; no new CP stderr error strings. The CP gates stop updating at epoch about 434.
- [O] SIO: first-block B+0 write sequence `0x80000000` ack, `0x40000000` ack, `0x18000000` none, `0x98000000` ack, `0x58000000` ack, `0x38000000` start. Block 1 starts at 339054110 ns (len 8, div 1 -> 5446 ns), completes at 339059556 ns, 8 bytes `0x00`, INTID 444 raised; write `0x18000000` = stop. Block 2: 339082128 / 339087574 ns; block 3: 339342124 / 339347570 ns. All channel 0, len 8, div 1: 3 started, 3 completed, 0 cancelled; channels 1..5 zero; "not a start" 0, "while busy" 0; 27 B+0 writes logged.
- [O] Gates (hits, first epoch): `0xBDC556` 3@337, `0x579C28` 3@337, ISR `0xBDC364` 3@337, `0xBDC5E6` 3@337, `0xBDC6C4` 3@337, `0xA47BB8` 1@337, `0x5795C4` 3@337, `0xBDBD8C` 6@337, `0xBDC590` 3@337, `0x73218C` 1@335, `0x7308F8` 1@335; `0x557294` r0 = `0x74007F` 3 hits (icount 169673285, 169804479, 169905358): the semaphore is signalled. Zero: `0x731D52`, `0x731C3C`, `0x730A96`, `0x731F68`, `0x731F62`, `0x731962`, `0x730BBA`, `0x731898`, `0x58FD94` (daemon; E9865c 1), `0x730DB8`, `0xBFC908`, `0xBDC57E`, `0x57961E`; control `ctl_cp_sys_ev_notify` 6 hits (E9865c 14308). 22 of 36 labels zero (launcher prints 12 plus "+10 more").
- [O] `cp-adc`: unit 0 and 1 each "scans started 2 completed 5968" at exit; first scans: unit 0 start 1 mask `0x1` at 326237460 ns, start 2 mask `0xfff` mode 2 at 336012772 ns, results `0x3ff`, INTID 452/453 raised; ADC ISR `0xBD8EA6` 6 hits @ 325..434. The firmware writes +0x08 = 2 (continuous mode) on both units (pc `0xBD8A90`) and +0x0C = `0x111` acks (pc `0xBD8BF0`); the completed count is the model repeating continuous scans every 10 ms.
- [O] `cp-evsel-u1`: start-up line present, no timer lines. Start-up lines also for `cp-reg-store` (12 pages) and `cp-tpu`.
- [O] AP uart: `pcie_set_link ERROR` x101, `AL_EMMC_SEQ ... Refresh context cannot be used` and `sus_error address: 0x403e21064` appear (not diffed against earlier runs). Unmodelled MMIO (trace): `cp.unmapped` pages `0xF34100AC..` (pc `0x76C39C`), `0xF3820000`/`0xF3920000` blocks (pc `0x76D19A..`), `0xF3590004`, `0xF3830808/10`, `0xF30024A4..` (pc `0xB44C70`); none of the 12 stored pages in the first 40 entries.
- [O] Saved rungs `~/a6700-xfs/store/cosim/e9870c-e10000 .. e9870c-e60000` (keep 6). They are saved from a hung state (below) and must not be pinned.

## Diagnosis: the CP aborts and parks in the exception monitor (static, existing data; `uart-spin-diagnosis.md`)

- [O] The hot MMIO register is PL011 `0xF1000018` (FR), 20,957,639 reads (last value `0x90`, pc `0x1521FC`), CP icount 30.1 G against 218 M at the last gate. The poll is `0x1521E4` (ARM) non-blocking getc: FR `& 0x10` (RXFE); `0x90` = TXFE|RXFE = empty, so the UART model is correct and the poll does not wait on a bit the model fails to change. Callers: `0x625B80` <- `0x5F4E74`, an endless console-input loop with no sleep: 20,957,639 iterations = 20,957,639 FR reads. It is the Sony exception monitor console (strings "exception_task", "Exception>", "Entering Exception Monitor").
- [O] Chain, all first executed in this run (none in the healthy e9866 trace): data-abort vector `0x128190` -> stub `0x1282F0` -> common `0x1281D4` -> `0x60996C` -> handler `0x625C00` (icount 169910255) -> `0x625D58` -> `0x6258B0` (219267236) -> `0x625958` -> `0x5F4E74` getc spin. So the spin is not a model defect and not the ADC: the CP crashed with a data abort at icount **169,910,197** (epoch about 338, 5 k instructions after the third `0x74007F` signal) and parks in the monitor. The ADC ISR first ran at icount 163,208,549, 6.7 M instructions before the abort.
- [O] Exception frame (stack `0x1AEEFB4`, via `who-wrote --value 11e16e0 --pc 128000-128400`): r0 = `0x29070`, r1 = `0x541E`, r2 = `0x1A6235B`, r3 = `0x62`, r7 = `0x2BD3F80`, r9 = `0x1A0A7F0`, r10 = `0x78`, r12 = `0x11E16E0`, sp_sys = `0x2BD3F64`, lr_sys = `0x1944140`, abort lr = `0xA5089A`, spsr = `0x6000003f` (Thumb, system). Faulting instruction `0xA5089A` `ldrb r2,[r0]` with r0 = `0x29070` in thumb function `0xA50832` (header + checksum loop over a buffer), called from `0xA50318` at `0xA503F6` (3 calls, icount 169672195..169910119; the third crashes). `0xA50832`, `0xA50318` and the whole Bnb path never run in e9866.
- [O] r0 origin: buffer pointer [`0x1944138`] = `0x29070` stored by `0x3E88F0` (`add r4,r5,sb` with sb = `0x29070`, r5 = 0) in `Bnb_DwnldReq` (string at `0x3E9520`), function `0x3E8728`, executed once at icount 169670982 via `0xA500E8` (169636446) -> `0x3E80E4` -> `bl` at `0x3E84D8`, about 2 k instructions before the first `0x74007F` signal.
- [O] Why r5 = 0: `0x3E8738..0x3E876C` calls `0xBCCEDA(0x00FA0009)` (a 64-bit configuration-DB lookup; DB header [`0x19CA35C`] = `0x4000000` = `DmmCfg.bin`; category `0xFA` key 9; found, the not-found path `0xBCCF18` never ran) and range-checks the returned 64-bit address against the four windows of table `0xCD0960` (stride 0x20: start64, xlat64, xlat64, size64): {`0x5_0000_0000` +`0x7E000000` -> `0x80000000`}, {`0x8_0000_0000` +`0x80000000`}, {`0xFE000000` +`0x500000`}, {`0xFE800000` +`0x500000`}. No window matched: the loop ends at `0x3E876E`, an error report `0x1531A0` level 3 (output off, CP uart log empty) and `b 0x3E8788` `movs r5,#0` (`0x3E885A`, which would fetch the base via `0x5F278C`, NEVER RAN; r5 is replaced by [`0x1944130`] only if byte `0x193EDB5` != 0, it is 0 (zeroed at icount 11.7 M by `0x612994`)). Case 5 at `0x3E88D8` then uses base `0x29070`, which the CP maps to nothing: external abort -> data abort -> exception monitor.
- [O] cp-reg-store, cp-tpu, cp-evsel-u1: no evidence of involvement; the fault path reads only RAM and the RAM configuration DB, and static reading of `0x3E8728`/`0xA50318`/`0xA50832` shows no MMIO access (per-register not verified; the 9160 reads of `0xF4810180` come from byte-copy helpers elsewhere).
- [I] SIO completion is the enabling change: it lets the boot task proceed to the Bnb download request, a path that was unreachable before. The crash is a firmware-visible consequence of a missing or mismatching input to that path, not of the SIO model itself.

## Contradiction between two round notes

The run note (`run-gate-e9870-cold.md` section 7) read the stall as a CP spin in a PL011 flag poll that "started right after SIO block 3 and the ADC results" and left the cause untested [I]. The diagnosis note shows the poll is the exception monitor after a data abort. The diagnosis supersedes the run note's reading; the run note's observations (counts, icounts) stand.

## Open: the source of the key `0xFA0009` value [U]

> 2026-12-12 update: superseded by E9871 (key from Backup map A block a, all-ones sentinel; the config DB is not `DmmCfg.bin`; `0xA50832` is a frame builder, not a checksum verifier).

The value actually returned by `0xBCCEDA(0x00FA0009)` was NOT extracted (held in registers only; the static decode of the `DmmCfg.bin` category/entry layout (header +0x10 = 256 categories, category table at file `0x100`, entry table [`0x19CA364`] = `0x4001432`) was not conclusive). Candidate sources, none established: (1) the `DmmCfg.bin` preload (`0x9A08E00` per `cp-preload`) holds no valid value for category `0xFA` key 9, or the AP is expected to set it by a link message; (2) the value depends on the SIO payload (the model returned 8 bytes of `0x00` for blocks 1..3 where the firmware may expect a device response) [U]. Separating facts to find: which call writes key `0xFA0009` into the DB (`find_fa0009.py` lists 1293 `movt #0xFA` sites), and whether the DB value comes from a static preload. The source is being analysed separately; this record does not decide it. A cheap run-side read is one gate on `0x3E8748` with regs r0,r1 (not run). Safe regardless: no change to `cp-adc`, `cp-reg-store` or the UART; do not "fix" by mapping `0x29070`.

## Consequences

- [O] The AP stalls at `[UDTR_MEDIA] end`; the display handler `0x731D52` is not reached, so the display chain of F31-H31 is NOT judged by this run: whether the id-4 wait is gone cannot be said.
- The saved rungs `e9870c-e10000 .. e60000` are from a hung state and must not be pinned or used as a base for the next run.

## Assumptions

- [A] Released ADC level `0x3FF`, TPU layout (one channel per 0x1000 base), the SA job completion factor, and the unit-1 INTIDs, as stated above. [A] Idle SIO RX level 0x00 (E9865).

## Failures and gaps

- Single run; no control with the new models off, so "which change enabled the crash" rests on the static trace (SIO completion), not on an A/B run. The key value, the AP-side expectations and the DmmCfg content are not extracted. The `--trace` plugin was built from a different tree than earlier runs (friction); `a6700_trace` needed `--dir`; no register capture without `insn.bin` (the exception frame was recovered from the `stm` stores). Observer-free control: this run had no gdb, so the stop claim stands as an observer-free observation.

## Repeatability

Same recipe, binary `e9870-cp-ports-e9b8b45e` and options. The abort icount 169,910,197 should reproduce exactly on a cold boot of the same binary (deterministic icount), the monitor spin counts need not.

## Next boundary

[U] Resolve statically which input defines the `0xFA0009` value (DmmCfg preload, link message, or SIO payload), implement the missing piece, then one short cold run past icount 169.9 M with gates `0x3E8748`, `0x731D52`, `0x731C3C`. No new rung is pinned until the CP survives the Bnb request.
