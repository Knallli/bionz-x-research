# E9435 - ILCE-6700 M0 LOOKAHEAD PROBE cycle 4 (opt-in, never default, not a fidelity claim): DMM helpers answered (`free_core` passes), but the CP allocation size `0x200000` [A] fails icdt's `interchip_dmm_size_check` against the 0xc800-byte AP source and the await task asserts

Date: 2026-12-02. Scope: one LOOKAHEAD PROBE cycle (static decode, C change, one incremental build, one ladder, ONE run, not repeated: owner run-minimization order). Labels as in E9429. All replies are stand-ins, not CP replies. Follows E9434.

## 1. Model change (default off)

DMM helper family in `a6700_cp_zsync_build` (decode in E9434 section 3): `0x23` free_core, `0x25` close_core, `0x24` dmm_open, `0x21` alloc_share, `0x18` get_unit_size -> 0x28-byte reply `{type | 0x8000, s16 0, +6 tag echo, +8 count 1, +0xc handle echo, +0x10 unit echo (0x18: size), +0x18 extent, +0x20 size}`; `0x2b` free_without_cmp: no reply (send-only). Handles must have bit 15 set. Binary `bins/g17-66173c8d` (SHA-256 `66173c8d8a46ffcf35cd9f61eff00db3b888bd50a4db2496d532a63bce4952f4`), options `g17-opts.txt` (= `g14-opts.txt`), ladder `ap-g17` (one cold boot: new binary), gates `e9429_gates.txt`. Focused tests 60 OK.

## 2. Run `zs4-r1` [O]

- Replies 1..26 as in E9434. **#27 DMM `0x23` free_core** to `0x81cf61cd`: `23 80 00 00 00 00 cd 61 01 00 00 00 00 81 00 00 ...` (handle `0x8100` echo).
- UART at guest 28.85 s: `[Icdt](987)interchip_dmm_size_check Err size(200000) dma_size(c800)` / `[Icdt](1011)interchip_dmm_size_check src`, then `im.elf: lib_assert.cpp:30: notify_model_system_error(): Assertion 'false' failed.` Gate `MODEL_SYS_ERR_366ecd4` 1 hit on thread `TPIDR_EL0 0x7f550e88d0` (the `BEEP_0329` async thread of E9426), `x30 = 0x7f6a76b840` = Ghidra `0x332b840` [O]. The runner stopped on the `--fail-on-uart Assertion` gate (verdict `fault` at guest 28.98 s, wall 8.5 s).
- Mechanism [O static, E9249 section 3 item 4]: icdt checks, per side, `sum(extent sizes) - offset >= len`. The `src` side (AP extent, 0xc800 bytes) is shorter than `len` = 0x200000, which is the CP allocation size this probe returned (the caller transfers the whole CP allocation [I]). The `0x200000` value is the `cp-dmm-reply` [A] constant, chosen in E9249 for the OSD unit `0x63a`.
- **First row whose stand-in reply led to an error path: the DMM-ALLOC reply (unit `0x00070817`), through its size field** [O for the message, I for the chain].
- Scanout: one all-zero draw, sha256 `34c69899...3b3f`; LDEC 0; frame loop unchanged (`G8_redraw` 1, `L5`/`L6` 2).

## 3. Correction for cycle 5 (E9436)

Allocation, resolve and DMM-helper replies for this probe's handles use size `0xc800` (`A6700_CP_ZS_DMM_SIZE`, [A], equal to the AP source extent of this transfer as observed here; the real unit size is [U]). Cycle 5 also answers the updater UFP rows (E9434 section 3: every `libupdaterufp` sender waits; reply = request echo with `+4` status 0, cmd 0 version bytes zero).

## 4. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3
QBIN=~/qemu-a6700-build/bins/g17-66173c8d/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g17.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/zs4-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g17 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g17-opts.txt)" --gates artifacts/a6700-boot/gates/e9429_gates.txt --scanout --scanout-png --budget 180 --log-level summary --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR"
```

Observer-free; not repeated (owner run-minimization order). Overlays of `ap-g17` and `zs4-r1` deleted after the run (disk; receipts kept).
