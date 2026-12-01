# E9342 - A6700 CP `CAM_INIT`: the E9315/E9316 preload configuration, observer-free to 180 s and 300 s, shows no new guest output after `ADAM_BOOT` end; no `CAM_INIT` marker and no blocker located

Date: 2026-12-01. Two observer-free QEMU `sony-a6700-cp` runs (`tools/research/a6700_cp_run.py`,
SHA-256 `0f7d1dcd28b74e4a1c34669b028283d4901067866cc3bfc9771b604bab5660d3`, unchanged since E9315)
on the pinned snapshot `qemu-system-aarch64-226a2520`. No gdbstub, no single-stepping, no
`--trace-int`, no HMP sampling; the only HMP use is the runner's own end-of-run `pmemsave` dump.
No camera, USB, SD, `/dev/mem`, service mode, firmware write, or emulator change.

Labels: **[O]** observed; **[O-neg]** negative observation; **[I]** inference; **[A]** assumption;
**[U]** unknown.

Builds on [E9316](9316-a6700-bk4-idt-cam-observer-free.md) (same configuration, 20 s and 90 s) and
[E9315](9315-a6700-bk4-idt-cam-preload.md).

## Summary

- **Gate and preload hold to 300 s** [O]: `0x17AF0D8 = 1` and `0x17AF0E0 = 0xB03B003D` at 180 s and
  300 s; the `0x09139000` page is byte-equal to the first 4096 bytes of `idt_cam.bin`, and the
  same `gate.bin` and page hashes as E9315/E9316.
- **No `CAM_INIT` marker** [O-neg]: no `CAM_INIT` text in `boottime.strings.txt`,
  `klog.strings.txt` or `stderr.log` at 180 s or 300 s. `cp-uart.log` is 0 bytes in both.
- **No guest output after `ADAM_BOOT` end** [O]: the boot-time log at 300 s is byte-identical to
  E9316 arm 2 (90 s): 93 lines, last line `1:  2F0 E  ADAM_BOOT`. The 180 s log has the same 93
  lines. The log has no line after the end marker through 300 s.
- **Post-`ADAM_BOOT` klog content is unchanged in kind** [O]: the 300 s klog strings differ from
  the 180 s strings only in the ADC timeout values and in the order of two `uipc_*` thread lines
  (section 4). Each run shows `pbl_adc_open(0)` and `pbl_adc_open(1)` with `ret:-7` once each
  and `BACKUP READ ERROR` once. These are not repeating polls [O].
- **UNMAPPED set unchanged** [O]: `stderr.log` has 64 `UNMAPPED` lines (11 read, 53 write) at 180 s
  and 300 s, byte-identical to the E9316 arm 2 list (90 s). No new unmapped address appears in
  the extra 210 s. The first is still `UNMAPPED write addr=0xf3410158 size=4 val=0x1 pc=0x0076ca86`.
- **Stop field** [O]: both `summary.json` files have `exit_status 0`, `verdict exited`, and
  `stop` = the first UNMAPPED write (`0xf3410158`, PC `0x0076ca86`). That is the runner's
  dump-then-quit condition and the first logged unmapped write; it is not an execution stop
  (E9316 section 0).
- **Blocker not located** [U]: no post-`ADAM_BOOT` MMIO or queue access can be attributed from the
  logs, because `stderr.log` lines carry no timestamp or boot-phase marker. Silence after the end
  marker is not proof of an idle or looping CP: the runs have no PC sampling and this record does
  not claim one (E9211).

## 0. Runs and failed attempts

| Arm | Dump | Timeout | Run dir (git-ignored) | Result |
| --- | ---: | ---: | --- | --- |
| A | 180 s | 210 s | `artifacts/a6700-boot/f25-180/` | exit 0, verdict `exited` |
| B | 300 s | 330 s | `artifacts/a6700-boot/f25-300/` | exit 0, verdict `exited` |

The runner takes one `--dump-after` per run, so the 90 s point is the E9316 arm 2 record, not a
third run here. The 240 s point requested in the brief was replaced by 300 s, because only one
dump time per run is supported.

Failed attempts, kept as receipts of the command rules, not as evidence:

1. The first arm-A attempt pre-created `f25-180/` with `mkdir`. The runner refused it: `...f25-180
   exists; refusing to reuse a run directory`. No run happened. The directory was removed.
2. The second attempt passed both `--backup` and `--cp-backup-overlay`. The runner refused it with
   `--cp-backup-overlay replaces the Backup input; do not also pass --backup`. No run happened. The
   stderr of that attempt was overwritten by the rerun.

The runs used the E9316 flag set (section 2) with `--backup` omitted, because `--cp-backup-overlay`
replaces it. The overlay SHA-256 was checked by the runner.

## 1. Inputs and identities (SHA-256, full)

| Input | SHA-256 (full) | Note |
| --- | --- | --- |
| `tools/research/a6700_cp_run.py` | `0f7d1dcd28b74e4a1c34669b028283d4901067866cc3bfc9771b604bab5660d3` | runner, same as E9315/E9316 |
| `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-226a2520` | `226a2520c8f78dfb1d9dc206b1678d217a29d25f9a6b2ea60ad6510e1983b9b1` | `QBIN` |
| `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` | summary `image_sha256` |
| `…/Backup-caminit-overlay-6c7b-mapB.bin` | `3b6c1c4dcc8ddb91b30df25462bed182bd17bc2eb7bec3aa2cf50944b77d729e` | overlay (E9312), runner-checked |
| `…/idt-cam-preload-9315/idt_cam.bin` | `a418791bdaabde26582ff1ce3e3d2c68beb9282ba7da91d1ec14be73cd3d485b` | `0x9139000` preload (E9315) |

Preload entries and the other inputs are those of E9316 section 1 (`DmmCfg.bin`, `rec-table.bin`,
`bksb.bin`, `loader_spi.bin`, `MIS.bin`, `tomco.txt`).

Output receipts (SHA-256, full, `shasum -a 256`):

| File | 180 s (`f25-180/`) | 300 s (`f25-300/`) |
| --- | --- | --- |
| `summary.json` | `e1d565d8cc34339982c53a2978dd28ef6811e49558405619d896520cdd78a63b` | `0399a18ca32fdc821c00baa8da5b8caba6ee2ed54aab26a1d3b567dd62f708d2` |
| `gate.bin` | `28964bee32a2cfb423335d33e65548dc1e4586736be36ddba8667d3eacc038a0` | `28964bee32a2cfb423335d33e65548dc1e4586736be36ddba8667d3eacc038a0` |
| `p09139000.bin` | `1d6534d2f243e4db90ee1718cceed7179e9231d971eb23a17ee5a4cc2088a2d1` | `1d6534d2f243e4db90ee1718cceed7179e9231d971eb23a17ee5a4cc2088a2d1` |
| `klog.bin` | `6c8eda2fed449bb14e3a84bca97c293043c2028dfc627f1bde42630b5fd6e302` | `4aae8f6d18a0ef91fb6e923f315113f703b19627b71cfae58231476a356f2109` |
| `boottime.bin` | `ca2ba17d4baff62469437383b7de9cfb1e57b189c09986f442a6d72f266ec41e` | `dccd14019b1d8e98845b950de75d1f6daf527dd06244abd4978ac7767d9931d6` |
| `stderr.log` | `a27e0b0ec3f62e37c4a660c1f8d5ebc38dca38d82c16308bd7b2531d81f9d4ae` | `b0da72828b142b3bc0229025d09d3609ce354c8c3defcae2c42e36151b6687e8` |

`gate.bin` and `p09139000.bin` match E9316 `arm1/arm2` and E9315 `run-idtcam-01`. The
`p09139000.bin` SHA-256 equals `sha256(head -c 4096 idt_cam.bin)` [O]. The `klog.bin` and
`boottime.bin` hashes differ run to run, as they did in E9316.

## 2. Flag set and command

The arm-B command, for arm A replace `--dump-after 300`, `--timeout 330` and the run dir:

```text
QBIN=$PWD/artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-226a2520 \
./venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25-300 \
  --image artifacts/a6700-boot/cp-fw/cpapp-b.bin --tomco artifacts/a6700-boot/cp-fw/tomco.txt --cores 4 \
  --loader --loader-exec --pcie-ep-respond --cp-timer-irq --cp-dma-window --cp-aif-window \
  --cp-aif-window2 --cp-aif-family 9 --cp-f348-window --cp-zpd-window --cp-camtdl-window \
  --cp-tdlaif-ports 3 --cp-camtdl-ports 5 \
  --cp-backup-overlay <6C+7B overlay> --cp-backup-overlay-sha256 3b6c1c4d…d729e \
  --preload 0x9a08e00=…/DmmCfg.bin --preload 0xfe040050=…/rec-table.bin --preload 0xfe048800=…/bksb.bin \
  --preload 0xfe049000=…/loader_spi.bin --preload 0xfe080000=…/MIS.bin --preload 0x9139000=…/idt_cam.bin \
  --no-hmp-sample --mmio-stop off --dump-klog --dump-after 300 \
  --dump-mem 0x17AF0D0:0x20:gate --dump-mem 0x9139000:0x1000:p09139000 --timeout 330 \
  > /dev/null 2> <run>.err
```

`<6C+7B overlay>` and `…` stand for the full paths of E9316 section 2. Stdout went to `/dev/null`,
as in E9316.

## 3. Strings and the memory map

- `CAM_INIT`: zero hits in every run, boot-time, klog and stderr [O-neg]. The strmap query
  (`tools.research.a6700_strmap search CAM_INIT -i --compact`) finds `CAM_INIT` only in the
  `a6700-headless:/e9309-thumb/cpapp-b.bin` copy at file `0xec8013` with `refs=0`. Zero references
  is not proof of absence (H24).
- `ADAM_BOOT`: the strmap hits `a6700-cp:/cpapp-b.bin` and `a6700-headless:/cp/cpapp-b.bin` at
  `0xf079cf` with `refs=2`, both in `FUN_00153e84@0x153e84` [O, strmap]. The guest log writes
  the `ADAM_BOOT` begin line, then `LC start.`, then the end line [O].
- The first UNMAPPED write PC `0x0076ca86` is inside the flat image at base `0x108000` (file offset
  `0x664a86`). `a6700_disasm disasm --space vaddr --base 0x108000 --arch thumb` at `0x76ca70`
  gives `0x76ca82 blx #0x612934` (with `movs r1,#0x16` at `0x76ca80`) and `0x76ca86 str.w r5,[r4,#0x158]`
  [O]. The access address `0xf3410158` gives `r4 = 0xF3410000` [I]. The `strmap func 0x76ca86`
  lookup has no matching function [O]. The model's `--cp-aif-window` maps the page `0xF3411000`
  only; `0xF3410000` is not in any flag set [O, E9316 section 2 and `--help`]. The store is
  therefore the same fail-closed write as the E9312/E9316 baseline.

## 4. Klog detail (180 s vs 300 s)

`diff klog.strings.txt` (180 s vs 300 s) shows only: `ADC0 timeout 1066 -> 1579`, `ADC1 timeout
1036 -> 1240`, and the `uipc_oom_thread` line moves from before `ADC1` to after it. Across E9316
arm 2, 180 s and 300 s, the `ADC0` and `ADC1` timeout values are different in every run (`1714/1108`,
`1066/1036`, `1579/1240`) [O]. Two ADC open attempts and one backup error per run. The values are
run-dependent measurement output, not a loop counter [I].

## 5. Next boundary

- The guest is silent after the `ADAM_BOOT` end line from 90 s to 300 s, with the same 64 UNMAPPED
  writes and reads [O]. Whether the CP is idle, polling a register without logging, or waiting
  on an event is [U]: this run has no PC sampler and the record makes no stop claim (E9211).
- Next decode step (read-only): from the `ADAM_BOOT` function `FUN_00153e84` (strmap), find the
  code that runs after the end line and the `CAM_INIT` caller, if one exists, using
  `a6700_strmap refs` and `a6700_disasm`. Any observed PC would need an opt-in observer run
  (`tools/research/gdb_rsp.py`), which this record does not perform.
- The UNMAPPED write at PC `0x76ca86` (`str.w r5,[r4,#0x158]`, `r4 = 0xF3410000`) stays the
  first fail-closed access. Whether the write is on the `CAM_INIT` path is [U].
