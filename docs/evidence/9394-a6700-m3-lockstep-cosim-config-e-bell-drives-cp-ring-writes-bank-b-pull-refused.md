# E9394 - ILCE-6700 co-sim M3: with config-E CP inputs (passed through `--cp-extra`) the lockstep co-sim runs past the 286 ms CP stop; the AP doorbell (cp-link-bell) changes the CP from the first bell (epoch 4474) and makes it write ring entries into the AP ring; the AP's bank-B pull of the CP descriptor `0x01E1FEC0` is refused by the AP model, so no READ_REQ reaches the CP

Date: 2026-12-02. Scope: milestone M3 (AP doorbell into a CP with complete inputs, under the M1 lockstep time base), host-only (two QEMU processes, no camera, no USB). Measurement only: apart from naming known gates and devices, no static decoding. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Builds on E9393 (lockstep), E9398 (CP config E), E9397 (config-D abort), E9376 (bell), E9409 (Adam gates). Harness default unchanged; no code change.

## 1. Inputs and tool identities [O]

| Item | Identity |
| --- | --- |
| QEMU | `~/qemu-a6700-build/m1fix/qemu-10.0.0/build/qemu-system-aarch64`, SHA-256 `51198f6fd258b434b393d3d9aeb79dff6d600a3670f8bf89305c8270f0b7ef65` (E9393 B3; full hash verified with `shasum -a 256`; used read-only, not rebuilt) |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin` `61b7fe5c...3559` |
| CP backup (config E) | `analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin` `3b6c1c4d...` |
| CP preloads | the harness `CP_PRELOADS` set plus `0x9139000=analysis/idt-cam-preload-9315/idt_cam.bin` (`a418791b...`) |
| NOR image | `artifacts/tests/a6700-nor-image/nor_flash.bin` (`8c279736...`) |
| AP | harness defaults (stock 2.00 boot), `AP_MACHINE_OPTS` + `cp-link-bell=on|off` (the c9376f set of E9376) |
| PC-gate plugin (failed run only) | `artifacts/a6700-boot/plugins/m1fix/libpc_gate_trace.dylib` (built with the m1fix tree, default `icount=on`) |
| Receipts (git-ignored) | `artifacts/a6700-boot/m3-a` (failed), `m3-b`, `m3-c`, `m3-d` |

## 2. CP command diff: link harness vs config E (E9398) [O]

The QEMU `-M` options of `m1-v10/cp/summary.json` (harness, host mode) and `m4-q1/summary.json` (E9398), compared option by option:

| Option | Harness (`_cp_qemu_command`) | Config E (E9398) | How to get config E in the harness |
| --- | --- | --- | --- |
| `backup` | `cp-preload-smoke/Backup-mapB.bin` (item 0xFA006C all-ones, the E9397 NULL-store input) | caminit overlay `Backup-caminit-overlay-6c7b-mapB.bin` | `--backup <overlay>` (argparse keeps the last value) |
| `cp-preload` | 5 entries | same 5 plus `0x9139000=idt_cam.bin` | `--preload 0x9139000=<idt_cam.bin>` (append) |
| `mmio-stop` | `on` (the `0xF3A2F804` pc `0x0054017c` stop of E9393) | `off` | `--mmio-stop off` |
| `cp-camtdl-ports` / `cp-tdlaif-ports` | 1 / 1 | 5 / 3 | `--cp-camtdl-ports 5 --cp-tdlaif-ports 3` |
| `cp-ospi-model`, `cp-ospi-flash(-image)`, `cp-dram-window` | absent | on, NOR image, on | `--cp-ospi-model --cp-ospi-flash <abs nor_flash.bin> --cp-dram-window` |
| `cp-dmac-model`, `cp-link` | on, `chl_2` | absent | not removable: the CP machine refuses `cp-link` without `cp-dmac-model` (`sony-a6700-cp.c`, "cp-link is on but cp-dmac-model is ..."); a link-free config E has no co-sim. This is the one remaining difference [O]. |
| `cp-pc-sample(-window)` | absent | on (log-only) | optional `--cp-pc-sample --cp-pc-sample-window S:E` |

Every other option (`cp-loader`, `cp-loader-exec`, `cp-pcie-ep=respond`, `cp-timer-irq`, `cp-dma-window`, both AIF windows, `cp-aif-family=9`, F348, ZPD, CamTdl windows, `cp-cores=4`, `tomco`) is identical. **Fix:** no new harness option is needed; the existing `--cp-extra` reproduces config E exactly (apart from the link pair). Limit [O]: the harness receipt `harness.json` (`commands.cp_qemu`, `inputs` backup hash) is built from the constants and therefore still shows Backup-mapB and five preloads; the runner's `cp/summary.json` holds the true command. A default-off `--cp-config E` would make the receipt truthful; not added (task rule: existing options first).

## 3. Runs (all lockstep, quantum 1000 us) [O]

| Run | Bell | Guard | Result | Epochs (= guest ms) | `trace_sha256` |
| --- | --- | --- | --- | --- | --- |
| `m3-a` | on | 3600 s | **failed**: CP QEMU exited at epoch 4-5 with `qemu-system-aarch64: Bad icount read` (stderr). Only difference to `m3-b`: `--gates <list>` (the log-only `pc_gate_trace` plugin, default `icount=on`). The harness was then stopped with SIGTERM | 4 | n/a |
| `m3-b` | on | 3600 s | ran; the harness process was **killed externally by the owner** at wall about 700 s (wrap-up request), so no `harness.json`; runners orphaned with both machines paused at a boundary. CP state read over each machine's own QMP socket (section 4.5), then both runners stopped with SIGTERM | 24,579 (both vclocks `24579000000` ns, both `paused`) | samples only (`timebase-samples.jsonl`, 24,445 rows) |
| `m3-c` | on | 90 s | `pass: 0 of 12 checks failed`, verdict guard (wall) from cp, skew 0 at every boundary, `errors []` | 9,897 | `b5299859fa3a65ec...` |
| `m3-d` (control) | **off** | 90 s | `pass: 0 of 12`, guard from cp, skew 0, `errors []` | 7,900 | `1bd9b7fd5e541715...` |

Neither CP stopped at `0xF3A2F804` (`mmio-stop off`), and no `Data Abort`/`Prefetch Abort` appears in any CP `stderr.log` (0 in `m3-b/c/d`) [O-neg]. In the bell-on runs the rate was 250 epochs per wall second at first and fell to about 27 after epoch 15,000 (both guests busy) [O].

## 4. Findings

### 4.1 AP first publish and doorbells [O, I]
- First AP doorbell (`AP doorbell P18.9 -> 1`, bridge `ap->cp: DOORBELL ch 0 (INTID 290)`): the control `m3-d` departs from `m3-c` at **epoch 4474** (first differing sample: identical `ap_icount 2188339432`, `cp_icount 172833050` (bell) vs `172700214` (control)). So the first bell reaches the CP at the boundary of epoch 4474, i.e. guest about 4.474 s [O for the departure; I that the bell causes it, since the bell flag is the only difference]. Wall interpolation of the harness log agrees (about epoch 4447-4488).
- First AP bank-A publish (`a6700-pciedma: issue bank A`, bridge `ap->cp: WRITE (space CP_RING)`): between epoch 5000 and 6000, about 5.05 s guest by wall interpolation [I]; the same in the control. **The first doorbell precedes the first publish** [O, order in `harness.log`].
- Counts: `m3-b` (to 24.6 s) 15 doorbells, 15 CP `BELL ch 0 -> INTID 290`, 14 AP->CP WRITEs; `m3-c` (to 9.9 s) the same 15/15/14; control `m3-d` (to 7.9 s) 0 doorbells, 0 CP bells, 14 AP->CP WRITEs [O]. The AP's 14 bank-A publishes are independent of the bell flag.

### 4.2 The bell changes the CP: CP->AP ring writes [O, I]
- With the bell on, the CP sends `WRITE #n to the peer: 3 parts, 40 data bytes` frames into the AP ring page (`space AP`, PA `0x403F82020`, `0x403F82040`, ... with the 4-byte index words `0x403F82004` and `0x403F83CE8`): 29 by 9.9 s (`m3-c`), 44 by 24.6 s (`m3-b`), the first one 9 ms of wall after the first doorbell. Control: **0** [O]. So the CP's writes into the AP ring follow the bell [I, flag-only difference].
- First CP entry payload (AP `model.log` WRITE #1): `c0 fe e1 01 00 00 00 00 28 00 00 00 fd 08 92 80 a5 a5 a5 a5 01 00 ...`, i.e. a CP address `0x01E1FEC0`, length `0x28`, a word `0x809208FD`, source filler `0xA5A5A5A5` [O, raw bytes; field names are not decoded here].

### 4.3 Handler `0xBD2330` [O-neg, U]
- The PC-gate plugin could not be used on this binary under lockstep (`m3-a`, section 3). This fits C1070 (E9399: the QEMU 10.0.0 `plugin-gen.c` defect hit by `icount=on` without `CF_PARALLEL`, fixed only in the rc5 tree) [I]; not re-tested with `icount=off`.
- `m3-c` used the log-only 1 ms sampler instead (`--cp-pc-sample-window 4300000000:6500000000`; 8,164 samples to t = 9.5 s): **0 samples in `0xBD2xxx`**; 21 non-idle samples, the rest at the OS idle `0x005E94F8` [O]. A handler that runs shorter than the sampling interval is invisible here, so whether `0xBD2330` runs is [U]; the CP-side effect (section 4.2) shows that the bell is consumed by something on the CP [I].

### 4.4 READ_REQ and replies into the AP bank [O]
- CP `READ_REQ` frames: **0** in every run (the two matching lines are the backend banners) [O-neg].
- The AP issues one bank-B pull (`issue bank B <- q=0 (count 15)`) in both bell-on runs and **refuses it in its own model**: `link REFUSE bank B q=0 cmd=0x300: B2: bank B src is neither the CP pool nor a CP ring page (refused #1) [kind 9 len 0x28 src 0x1e1fec0 dst 0x4081fcf00]` [O]. The refused source `0x1E1FEC0`/length `0x28` equals the address/length in the CP's first ring entry (section 4.2) [O]. So the AP tries to pull the CP's announced descriptor, and the fail-closed AP model rejects the source address as outside its declared CP pool, so no READ_REQ is sent and nothing lands in the AP bank by a pull [O + I]. Control: no bank-B pull and no refusal [O].
- The only data landing in AP memory from the CP are the ring WRITEs of 4.2 (into the AP ring page, not a bank-B destination such as `0x4081FCF00`) [O].

### 4.5 CP failure word at the end (`m3-b`) [O]
QMP `pmemsave` on the paused CP at guest 24.579 s (no HMP, no stop by me; the machine was already paused at a lockstep boundary): `0x010BC9E0..9FF = 0, 0, 0x016C08EC, 0x00000005, 0x0000FFFF, 3, 0x016C5B90, 0x01A1246E`; flag byte `0x01A12471 = 1`. So **`0x010BC9EC = 5`**, the same window as E9398 at 150 s: under co-sim with bells the Adam Initialize still ends at the G2 (BOOT_ERR) code by the E9409 table [I]. (VA = PA assumed as in E9398 [A].)

### 4.6 Determinism [O]
- `m3-b` and `m3-c` (bell on, same inputs) are identical on all 9,897 common epochs of `timebase-samples.jsonl` (first-7,900-row digest `c8a33e020d85b9a4` for both), with the same bell/WRITE timing; no divergence like the 2/15 of E9393 in this pair.
- `m3-d` (control) differs from epoch 4474 on the CP only (expected, section 4.1).

## 5. Limits, assumptions, failures
- `m3-a` is a failed receipt (plugin abort). `m3-b` has no harness receipt because the harness was killed externally; its counts come from `harness.log`, the model logs and the samples file. The 3600 s guard was never reached: no run reached the AP's appFw stage (100+ s guest), so **AP behaviour after the first 24.6 s is not observed** [U].
- Guest times of publish/doorbell other than the 4474 departure are wall interpolations [I].
- `cp-dmac-model=on` is present in the co-sim and absent in E9398 (section 2); its effect on the Adam path is [U].
- [A] The CP pool/ring rule that refuses `0x1E1FEC0` is the AP model's declared contract (E9376 family); whether the real CP pool covers that address is [U].

## 6. Repeatability and next boundary
- Repeatable: the bell-on pair is identical, and the control departs only at the first bell.
- Next boundary (M5): the AP model's bank-B source check rejects the CP descriptor at `0x01E1FEC0` (len 0x28). Next: decide from the CP side which DRAM range holds the descriptors that the CP announces (the CP ring entry of 4.2) and whether the AP bank-B contract should accept it as an opt-in, fail-closed range. Then rerun this recipe (it is cheap: `m3-c` shape, 90 s wall); a READ_REQ should then appear. Separately: check the handler with the plugin on a tree that has the C1070 fix (rc5) or with `icount=off`.

## 7. Commands
```text
# CP extra = config E (E9398) through the existing option; S = session scratchpad
CPX="--backup $B/analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin --mmio-stop off \
 --cp-camtdl-ports 5 --cp-tdlaif-ports 3 --cp-ospi-model --cp-ospi-flash $R/artifacts/tests/a6700-nor-image/nor_flash.bin \
 --cp-dram-window --preload 0x9139000=$B/analysis/idt-cam-preload-9315/idt_cam.bin"
QBIN=$HOME/qemu-a6700-build/m1fix/qemu-10.0.0/build/qemu-system-aarch64 \
venv/bin/python -m tools.research.a6700_link_harness artifacts/a6700-boot/<run> --side both --peer protocol \
  --timebase lockstep --quantum-us 1000 --machine-opts "<AP_MACHINE_OPTS>,cp-link-bell=<on|off>" \
  --qemu-timeout <3600|90> --cp-extra "$CPX <extra> --max-wall <3600|90>" --ap-extra "--max-wall <3600|90>"
# m3-a: <extra> = --gates <list: abs bd2330, 1282f0, 44c536, 62556c, 153ed0, 1548ec>; m3-b: none;
# m3-c (on) / m3-d (off): --cp-pc-sample --cp-pc-sample-window 4300000000:6500000000
# m3-b end state: QMP (the machine's own -qmp socket) query-status, qom-get /machine vclock-ns,
#   pmemsave 0x010BC000 0x1000 and 0x01A12000 0x1000
```
Processes: started and stopped only by me (`m3-a` harness 6175 by SIGTERM; `m3-b` runners 7200/7201 by SIGTERM after the owner's kill of harness 7196, which ended QEMU 7204/7205; `m3-c`/`m3-d` ended by their guard). After every run, `ps` showed no QEMU of mine; no SIGKILL was used.
