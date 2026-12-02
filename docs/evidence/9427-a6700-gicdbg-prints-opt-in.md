# E9427 - ILCE-6700 `A6700GICDBG` GIC stderr prints are opt-in via `A6700_GICDBG=1` (default off); built in `rc4`, UNRUN

Date: 2026-12-02. Scope: static patch plus one incremental build. **No QEMU guest run.** Labels: [O] observed, [I] inference, [A] assumption, [U] unknown.

## 1. Answer

1. **[O] Origin.** The prints were never in the repository. They are untracked edits of `hw/intc/arm_gic.c` in the shared tree `~/qemu-a6700-build/qemu-10.0.0` (file mtime 2026-11-28), copied by `build_qemu.sh` into every private clone (`rc1`-`rc5`, `snap`, `m0`, `m1`, `m5b` all carry 4 `A6700GICDBG` occurrences; `pristine` carries 0). The oldest record that quotes them is E9209 (GPE/IRQ bring-up: `set line 22`, `intid54`); `dist write` lines are quoted from E9220/E9221. E9396 section 8 called them "another workstream's" prints [I: the GPE/INTID-54 bring-up workstream, E9209-E9221].
2. **[O] Diff against the QEMU 10.0.0 tarball** (only differences): `gic_set_irq` prints for irq 22 and for irq 200-203/232/233 (`set line N (INTID M) level L`), an `intid54` state print after `gic_update`, and `gic_dist_writeb`-path prints for distributor offsets 0x100-0x123, 0x180-0x1a3, 0x830-0x837, 0xC00-0xC0F (`dist write off=.. val=..`). Not every IRQ edge prints, only those listed; the volume comes from the distributor writes and the timer/GPE lines (E9350 counts 405 lines per run, E9220 269).
3. **[O] Switch.** Environment variable `A6700_GICDBG`, read once at first use (static cache in `a6700_gicdbg()`): any non-empty value other than `0` enables the prints. Default: off, nothing printed. With the variable set the output format is unchanged (the print statements are byte-identical; only their condition gained `a6700_gicdbg() &&`).
4. **[O] Source of truth.** `emulators/qemu-a6700/patch_gic_dbg.py` (idempotent), called from `install_machine.sh`. It handles both layouts: a tree with the old unconditional prints (gates them) and a pristine tree (inserts the gated prints). Checked on scratch copies: the pristine copy and the shared-tree copy end byte-identical, and a second run reports "already patched". The capability is not removed.
5. **[O] Build.** `sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc4` (incremental, log `~/qemu-a6700-build/rc4-build6.log`, exit 0; no running QEMU in rc4 before the build). Patched `rc4/.../arm_gic.c` SHA-256 `bc8792e3123691ff31a6d3bf929e37ada8e5289eef4d86bd1f0a36603e319d20`; `patch_gic_dbg.py` SHA-256 `cd9342d1367f18a8e7a6cc237f452f8f296f03884a4f1d7854dc9b1e503cabeb`. `strings` on the binary shows `A6700_GICDBG` (1 hit).
6. **[O] Binary.** `~/qemu-a6700-build/bins/gicq-603a7935/qemu-system-aarch64`, SHA-256 `603a793584c7168017b4d89790833565ca8049119723ed95e6be6a0ae0061716`. Plugins copied from `rc4` to `artifacts/a6700-boot/plugins/gicq-603a7935/` (`libcp_log_trace.dylib`, `libpc_gate_trace.dylib`; unchanged sources). The SHA differs from every earlier binary, so **a snapshot ladder built on another QEMU SHA is refused** (E9396 identity binding); a new ladder is needed before this binary can auto-start from a rung.
7. **[U] Not run.** No guest run: that the off-state removes all `A6700GICDBG` lines and that guest behaviour is unchanged is by construction (the prints only write to stderr) and is not measured. The first run with this binary should confirm `grep -c A6700GICDBG stderr` is 0 without the variable (add to the first run's record).

## 2. TCG translation-cache size (static finding, no measurement)

- **[O]** No runner sets `tb-size`: `rg tb-size` finds nothing in `tools/research/a6700_*.py`, the `.opts` files or `emulators/qemu-a6700`. `a6700_run.py` passes `-smp 4 -m 4G -icount shift=1,sleep=off` (or `-accel tcg,thread=multi` with `A6700_MTTCG=1`).
- **[O]** QEMU 10.0.0 `tcg/region.c` `tcg_region_init`: with `tb_size == 0` the size is `min(DEFAULT_CODE_GEN_BUFFER_SIZE, host_physmem / 8)`; for a 64-bit host in system mode `DEFAULT_CODE_GEN_BUFFER_SIZE` is 1 GiB. It does **not** depend on guest RAM. On this host (`hw.memsize` 16 GiB, arm64) the default is **1 GiB** (`physmem / 8` = 2 GiB, capped to 1 GiB).
- **[I]** No evidence of TB flushes exists in the records; none was measured, so the default is left unchanged. To check later without extra runs, use HMP `info jit` (flush count) on a run that already exposes the monitor (`hmp=True` in `a6700_run`), or `-d` is not needed.

## 3. Files

`emulators/qemu-a6700/patch_gic_dbg.py` (new), `emulators/qemu-a6700/install_machine.sh` (one call added). Python tests untouched; no test run.

## 4. Next boundary

First run on `gicq-603a7935` records the off-state line count; runs that need the GIC trace set `A6700_GICDBG=1` in the run environment (the harness must pass it through to QEMU; `tests/test_a6700_run.py` fixture lines are unaffected).
