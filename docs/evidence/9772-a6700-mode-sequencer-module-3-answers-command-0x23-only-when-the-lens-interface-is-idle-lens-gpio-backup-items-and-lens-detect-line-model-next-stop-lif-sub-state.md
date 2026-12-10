# E9772 — Mode-sequencer module 3 answers command 0x23 only when the lens interface (LIF) reports "no lens, idle". The lens GPIO pairs come from Backup items that map A lacks; with the camera's own values added (overlay `ms-lg`) and the lens-detect line modelled (`cp-lens-detect-open`), LIF leaves state 0xF1 but parks in state 0x13; next stop: LIF sub-state `0x194FD18` stays 0xB (needs 8)

- **Frontier ids:** F31 (row F31-H17 decided; new row F31-H18, the current stop). Continues E9771.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9771/` (scripts `h17_*.sh`) and `artifacts/a6700-boot/analysis/notes/p9772a/` (mechanical walk, lead only).
- **Date:** 2026-12-10. **Scope:** offline static decoding of `cpapp-b.bin` (Ghidra VA = file offset + 0x108000, Thumb), RAM of pinned rungs, and three QEMU co-sim runs without gdbstub. No camera, USB, SD or `/dev/mem` access. The Backup bytes are a derived input and are not published.
- **Labels:** [O] observed, [O-neg] observed negative (scope given), [I] inference, [A] assumption, [U] unknown.

## 1. Runs and identities

| Run | Binary | Inputs and options | Epochs | Rungs |
|---|---|---|---|---|
| `e9772-w1` (finding run, write watches `cp:0x20115D8+8:w`, `cp:0x2017978+8:w`) | `bins/camv-d6ea5f05` (preset `e9768k-head`) | rung `e9768k-e33001`, CP Backup `ms` | 33001..33480, reached | none |
| `e9772-c1` (cold finding run, `--trace cp`) | `bins/lensdet-1521a1ee` (sha256 `1521a1ee59a08f22aac378ebdd17d2f5bd295c8f37b6f06cba84a1b57e0ccb74`, emulators `e072020`) | CP Backup `ms-lg` (sha256 `942a3723b2c36d4d2a62c881b4643f67860e63bb39ba87cdda55d0a10da7712b`), models default on incl. `cp-lens-detect-open` | 1..38000, reached, harness failures none | `e9772c-e34002`, `e9772c-e36004` (pinned) |

Gate files: `artifacts/a6700-boot/gates/e9770_cp_gates.txt` (sha256 `30c7e6f0...`), `e9771_ap_gates.txt` (sha256 `e5953881...`). Commands: `notes/e9771/scripts/h17_run_w1.sh`, `h17_cold.sh lensdet-1521a1ee c1 38000 --save-tag e9772c --save-from 34000 --save-every 2000 --save-keep 4`. Static reads used run `e9771-r2` (E9771) and rung `e9771r-e37000`.

## 2. Module 3 and its response word ([O], static and rung RAM)

- A step word `0xMMCC` addresses module MM; the response slot index is MM - 1. "Module index 2" of E9771 is module 3.
- HS_Main (`0x4CEBDC..0x4CED5E`, context `0x16A3CF0`) copies twelve response words into the sequencer with SetModeResponse `0xB02F56`. Index 2 reads the u16 at `[ctx+0x10]` = `0x1697558` (flag word `0x199EF2E` bit 2 clear).
- `0x1697558` is written each frame at `0x8ADA18` (function `0x8AD9D2`, called from the module's output stage `0x8AC1D4`) from the first word of a result struct on the stack. `0x8AD9DA` writes the same word back to `+6` of the working object `0x2017978` (getter `0x85C61A`).
- Object layout (master `0x20115D8`, getter `0x85C534`; working copy `0x2017978`; copied both ways each frame, `0x1350` bytes, `0x89263E` and `0x31D5B4`): `+0` request, `+2` previous request, `+4` raw request, `+6` response. `0x31D590` sets `+0/+2/+4` from the sequencer request each frame (`0x31D612..0x31D620`).
- Run `e9772-w1` [O]: at epoch ~33417 the copy wrote `+6 = 0x300` and `0x8AD9DA` then wrote `0x320`. So the response is computed between the collect step `0x8AD684` and the write-back, by `0x344DC0(status, result, obj)`.
- `0x344DC0` is the per-command answer function: a switch on the request word; `*result = request` when the command's condition holds. Commands `0x323`, `0x324`, `0x32C`, `0x32D` answer when status byte `+3` is 1. Status byte `+3` is `obj+0x10AA` (collect `0x8AD684`), copied at `0x320704` from byte `+2` of the capture status struct `S` (getter `0xA5A5AA`, `0x167C370`, 0x520 bytes).
- `S` is copied each frame (`0xA5C508`, from `0xA61292`) from `0x10B844C`, which `0x3F5224(0x10B8448)` fills. Its byte 2 (`0x10B844E`) is 1 when `0xA78E3A()` or `0xA78E62()` is nonzero, or when `0xA78E8C()` is 1, or a pending flag `0x1A63976 / 0x1A63977` is set.
- These three functions read the LIF state word `0x194FD10` and the mount function `0xA779BE`: byte 2 is 1 for a mounted lens in state 6, 7, 0x14, 0xFE or 0xFF, or for no lens (`0xA779BE != 1`, byte `0x194FD70 == 0`) in state 0, 0xF2 or 0xF4. `0x3F5224` logs `"Lens Change"` / `"Lens unmount"`; the state machine is `0x3FD7BC` (strings `LIF: [BL]DETACH RETRY`, `LIF_DETACH_DET`).
- Rung `e9771r-e37000` [O]: LIF state `0x194FD10 = 0xF1` (detach retry), sub-state `0x194FD18 = 0xB`, `S+2 = 0`, response `0x320`, request `0x323`. The same LIF values are already in rung `e9768k-e33001`.

## 3. Why LIF saw a lens ([O], static and rung RAM)

- Lens detect is `0xA2CA9E`: `!GpioRead(port, pin)` with the pair at `0x1939BE4` / `0x1939BE8` (`0xBDB09A`; a port above 20 returns 0 without an MMIO access). 1 means a lens is on the mount (active low).
- Init `0xA2C8AE` loads ten GPIO words `0x1939BC4..0x1939BE8` from Backup ids `0x00F90AA4..0x00F90AAD` through the map-A lookup `0xBCCE8C`; the detect pair is ids `0x00F90AA4` / `0x00F90AA5`.
- In map A of the Backup `ms` these ids are the all-ones sentinel; rung RAM holds `0xFFFFFFFF` in all of them. So the read returned 0 and LIF took "lens on the mount", got no answer from a lens and parked in 0xF1.
- Map B (the camera's own values) holds: `0xF90AA4 = 0x11`, `0xF90AA5 = 0x15` (detect: port 17, pin 21), `AA6 = 3`, `AA7 = 3`, `AA8 = 3`, `AA9 = 2`, `AAA = 0x11`, `AAB = 0x16`, `AAC = 5`, `AAD = 7`, `AAE = 0xB`, `AAF = 0x16`, `AA0 = 0`, `AA3 = 0`.

## 4. Inputs and model

- **[A] input, overlay `ms-lg`:** `ms` plus the 14 map-B items `0xF90AA0`, `0xF90AA3..0xF90AAF` in map A (same pattern as E9428, E9513, E9768: the firmware reads map A, the values are the camera's own, the copy is the assumption). Built from the pinned `6cB` file with `a6700_cp_backup_overlay make-mapb` (command in `a6700_runspec.BACKUPS["ms-lg"]`). It is a named Backup, not the default: it is read at boot and needs its own cold lineage.
- **Model `cp-lens-detect-open` (emulators `e072020`, default on, `=off` is the control):** P17.21 reads 1 from reset through the `reset-high` list of the CP GPIO block. Decoded [O]: the pin pair, the inverted read, the input register (`0xF101D010 + port * 0x1000` when the direction bit is 0). Assumed [A]: no lens is modelled, so the mount is empty; [I] an empty mount reads high (pull-up). File-scope variable, machine state layout unchanged.
- Preset `e9772-head` (binary `lensdet-1521a1ee`, Backup `ms-lg`).

## 5. Run `e9772-c1` ([O]; [O-neg] for epochs 1..38000)

- The GPIO words are loaded: rung `e9772c-e36004` holds `0x1939BE4 = 0x11`, `0x1939BE8 = 0x15` and the other eight map-B values.
- Capcon request `0x3003` at ~33572; mode-sequencer setup ok at ~33578; 21 step commands (~33578..33732); three advances (`E9768_MS_ADVANCE` ~33666..33732).
- The wait then fails to the end (`E9768_CHK_FAIL_MOD` 129 times, ~33601..37979). Rung `e9772c-e36004`: sequencer step index 0x18, requests `0x118 0x282 0x323 0x480 0x580 0x600 0x702 0 0x920 0xA82 0xB00 0xC01 0xD00`, responses equal except module 3 (`0x320`) and module 12 (`0xC00`).
- LIF state `0x194FD10 = 0x13` (was 0xF1), sub-state `0x194FD18 = 0xB`, `S+2 = 0`. Gates for the pending reply and CapconReply have 0 hits.
- So the detect line is read as "no lens" and LIF takes the detach branch (`0x3FD7BC`: state 0x13, `LIF_DETACH_DET`), but it does not reach state 0.

## 6. Decided and new rows

- **F31-H17 decided (supported):** module index 2 is module 3 (the capture module whose answer function is `0x344DC0`); command 0x23 waits for capture status byte 2, the LIF "lens settled" flag.
- **F31-H18 (new, current stop):** in states 0x13 and 0xF1 the LIF machine `0x3FD7BC` (event 1) only moves on when the sub-state word `0x194FD18` is 8 and byte `0x194FD49` is 1; then `0x3FE3C0` must return 2 and the state becomes 0 (or 0xF2). The word holds 0xB in every rung. [U] what moves `0x194FD18` from 0xB to 8 (a second LIF machine; lens power-down or the CA logic sequence are candidates [I]).

## 7. Assumptions, failures, repeatability, next boundary

- [A] rows: the map-B copy; the empty mount; the pull-up level. [U]: whether the camera at the time of the reference dumps had a lens mounted (not needed for the model; a lens model would be a separate device).
- Failures kept: the static search for a store to the response word found none (walk `notes/p9772a/`, 0 sites; the word is written through the result struct, not the object); the first read of the object as the response source was wrong and is corrected in section 2.
- Not checked: which module the late `E9768_CHK_FAIL_MOD` hits name in `e9772-c1` (the per-hit values were not read; the statement above uses the rung RAM); the answer condition of module 12 command 0x01 (not in the wait mask at this step [I]).
- Repeatability: `e9772-c1` is one cold run; the rungs are pinned. Continue with `--preset e9772-head --rung e9772c-e36004`.
- Next boundary: decode the writers of `0x194FD18` (static, the LIF functions `0x3FD4E8..0x400748` and `0xA7885E..0xA78ED4` build the block base `0x194FD10`), then one finding run from `e9772c-e34002` with gates on them.
