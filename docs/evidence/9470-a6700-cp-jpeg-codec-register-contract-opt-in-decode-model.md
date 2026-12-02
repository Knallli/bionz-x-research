# E9470 - ILCE-6700 CP hardware JPEG codec: register contract from the CP driver (status `+0x10`/`+0x14`, decode-done = status `0x10000` + AIF bit 4, INTID `0x8E + n`, AIF address slots, 3-level output generator) and an opt-in fail-closed decode model `cp-jpeg` (default off)

Date: 2026-12-02. Scope: static decode of the CP `ddl_jpeg` driver (cpapp-b.bin), one new device model, one private build, focused tests and one qtest receipt. No guest firmware run. Follows E9464 (NEXT_SESSION ranked step 2).
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Inputs and identities

- CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (17,892,024 B; Ghidra `a6700-cp` on port 8091, program `/cpapp-b.bin`, base `0x00108000`, address = file offset + `0x108000`).
- Tools: Ghidra MCP `ghidra-cp` (decompile, read-only), `tools.research.a6700_disasm` (Capstone, Thumb), `tools.research.cp_image_index` (raw xrefs/callers).
- QEMU 11.1.4 source tree `~/qemu-a6700-build/src/qemu-11.1.4` (WSL Debian), private tree `~/qemu-a6700-build/jpeg-e9470` (new tree: the orchestrator assigned it; full build). Binary and test receipts: section 6.

## 2. Corrections to E9464 section 4/5 [O static]

| E9464 statement | Correct reading (address) |
| --- | --- |
| "DMA address slots at `+0x1218` + n" | Slot registers are `+0x1218 + n*0x80`, and they hold the **high AIF address bits** (`hi << 8`); the low 32 bits go to `+0x800` (stream) and `+0x12A0` (output). Conversion `jpeg_common_conv_addr_phys2aif` `0x00528624`, table `0x00CD07E0` |
| "`+0x18` = table base (`0x011FF000`)" | A constant written verbatim (`movw/movt` at `0x00B5BA5E`). The decode path programs **no** quantisation or Huffman table: the codec parses the marker stream itself [I] (the stream address equals the address the CP header check `0x00526514` walks marker by marker). Meaning of `0x011FF000` [U] |
| "Q-table words from `+0x2430`" | `+0x2400..+0x2428` is a 3x3 YC matrix (row stride `0x10`, 10-bit signed, 256 = 1.0, table `0x00CADFC0`); `+0x2430..+0x2438` / `+0x2440..+0x2448` are pre/post offsets (`0x005263F8`, `0x00B593C8`) |
| "`+0x2450` = `param[2]`" | The rate (1/2/4/8 from `0x00B59E12`) |
| "Raise status mask `0x1` (code 1 [I]: done)" | For **decode**, code 1 (mask `0x1`) is an **error**. Decode completion is status bit `0x10000` (code 2) **and** AIF status bit 4 (handler `0x0052747C`, section 3.4). Code 1 is the encode done code (`0x00B5A920`) |
| "Per-unit enable at `0xF300B000 + id*16`" | Indexed by the AIF **port** number in `+0x1200 + s*0x80` bits 19:16 (`0x00B59860`, `0x00B594B8`, `0x00B59A3C`), not by the unit id |
| "The GIC INTID is [U]" | INTID `0x8E + n` for unit n (section 3.5) |

## 3. Register contract (per unit, base `0xF55A0000 + n*0x10000`, n = 0..4) [O static unless labelled]

### 3.1 Decode programming (`dgi_jpeg_decode` `0x00527134` -> `FUN_00B5BA44`)

The unit base comes from `FUN_00522228(id)` (table `0x00522234`); all helpers take it as `r0`. Channel index `param[1]` is 0 in decode (`0x00527266` stores 0).

| Offset | Written by | Value in decode |
| --- | --- | --- |
| `+0x000` | `0x00B58DE8` | mode: 2, or 3 when the source is 4:2:0 (`param_1[8] == 1`, `0x0052728A`); 3 also selects MCU height 16 (`0x00B5BAF0`) [I: 2 = 4:2:2, 3 = 4:2:0] |
| `+0x018` | `0x00B58DE4` | `0x011FF000` |
| `+0x07C` bit 0 | `0x00B58DF4` | channel index (0) |
| `+0x080` / `+0x084` (low halves, + ch*0x40) | `0x00B58E24` | MCU-aligned height / width of the output descriptor (`0x00526098`: width `+0xF & 0xFFF0`, height aligned to 8 or 16) |
| `+0x090` (+ ch*0x40) | `0x00B58E7E` | descriptor `+0x18` = stream size + `0x22` (`0x00B59D2A`, mode 5); meaning [U] |
| `+0x0A0` bit 0, `+0x0A4` low half | `0x00B58E88` | 0, 0 |
| `+0x0B0` bit 0 (+ ch*0x40) | `0x00B58EE4` | 0 |
| `+0x400` (+ ch*0x40) | `0x00B59006` | byte offset of the stream inside its 16-byte-aligned window (`0x00B59D2A`: `start - (start & ~0xF)`) |
| `+0x490` bit 0, `+0x494`, `+0x498` | `0x00B59010` | trim enable and window (`0x00526360`, "[JPEG]TRIM"); semantics [U] |
| `+0x800..+0x824` (ch 0; ch 1 at `+0x840`) | `0x00B5916E` | `+0x800` = stream AIF low 32 bits, `+0x804` = window length (16-aligned), `+0x808..+0x824` = 0 |
| `+0x1218` | `0x00B598A6` (slot 0) | stream AIF high bits `<< 8` |
| `+0x12A0..+0x12C4` | `0x00B5923A` <- `0x005286D4` | output generator, section 3.3 |
| `+0x1298` | `0x00B598A6` (slot 1) | output AIF high bits `<< 8` |
| `+0x870` bit 0 | `0x00B59362` | 1; meaning [U] |
| `+0x2400..+0x2448` | `0x00B593C8` | matrix and offsets (section 2) |
| `+0x2450` | `0x00B59428` | rate |

Before it, `FUN_00B598B2` writes back `+0x1000` and `+0x1010` low bytes (write-1-to-clear [I]), zeroes `+0x1008` and `+0x1018` low bytes, and sets bit 31 of `+0x1208`/`+0x1288` when bits 2:0 are non-zero.

### 3.2 Start (`FUN_00B5B8D4`, decode passes 1)

`FUN_00B59B10`: `+0x1008 |= 0x10` (AIF interrupt enable bit 4), `+0x1200 |= 0x2000`, `+0x1280 = (x & ~6) | 3`; then `+0x008 |= 1`, mirrored to `0x019C2004`, DSB. Busy poll before a reset: `+0x1204 + s*0x80` bit 31 (`0x00B59826`, `0x00B5B7C8`).

### 3.3 Output address generator (`FUN_005286D4`, "[JPEG]CANVAS[%d,%d]TARGET[%d,%d]ACCESS[%d,%d]rate[%d]MCU[%d]")

With S = output stride in pixels, Tw/Th = target width/height, r = rate, m = MCU height (8 or 16):
`+0x12A0` = output AIF low 32; `+0x12A4` = `0x100 / r` (bytes per access); `+0x12A8` = `2S - 0x100/r`; `+0x12AC` = `m/r - 1`; `+0x12B0` = `-2S(m/r - 1)`; `+0x12B4` = `2Tw / (0x100/r) - 1`; `+0x12B8` = `2(S - Tw)`; `+0x12BC` = `Th / (m/r) - 1`; `+0x12C0`/`+0x12C4` only when the descriptor `+0x1C` is non-zero (0 in decode).
[I] These are the steps of a 3-level nested address generator: lines of one access unit inside a block, blocks across the strip, strips down the image; the step is applied between iterations, not after the last one. Only this reading places pixel (x, y) at `base + 2(yS + x)`. The factor 2 (also in `0x00526098`) makes the output **2 bytes per pixel** [I: packed YC 4:2:2].

### 3.4 Interrupt and completion

- **Per-unit handlers** `0x00B5B522`/`0x00B5B560`/`0x00B5B566`/`0x00B5B56C`/`0x00B5B572` call `0x00B5B528(unit)`. It sends message `{1, unit, status, aif}` (12 bytes) to queue `0x00640100` (`0x00B5B4B2`).
  - `status` comes from `0x00B5BCD6`: it reads `+0x10` (byte-assembled, `0x00B58DCC`) and writes the value back to `+0x14` (`0x00B58DA2`) [I: write-1-to-clear].
  - `aif` comes from `0x00B5BD2E`: it reads byte `+0x1000` (`0x00B596B4`) and writes it back (`0x00B59530`).
- **`tsk_jpeg`** (`0x005287B4`) dispatches message type 1 to the decode handler `0x0052747C` (call at `0x005289C2`).
  - The handler maps the status through `0x00B5BCF6` (table `0x00E71544`) and switches on the code with a `tbb` table at `0x005274C8`:
    - codes 0 and 2 continue;
    - codes 1, 3..6 and `0xA` are error `0x20`;
    - code 7 reads `+0x28` bits 3:0 (`0x00B594A8`);
    - codes 8/9 are errors `0x23`/`0x24`.
  - It then latches status bit 16 (`0x10000`) and AIF bit 4 into context `+0x148` bits 0/1. Decode is **done when both are set** (`0x00527504`); otherwise it returns `0x22` (pending).
- The type-2 message (`0x00B5A284`) is a timer callback that leads to `tsk_jpeg_proc_reset`. It is armed through the OS service `0x00910040` with period `DAT_010E862C` [I: watchdog]. It is not a hardware interrupt.
- **Reset** (`0x00B5B75A`): clears the AIF port enable, waits for not-busy, `+0x1280` bit 0 clear / `+0x1284` bit 30, then `+0x004 |= 1`.
- **Encode-side registers** seen in passing (not modelled): `+0x030` (`0x00B58DEC`), `+0x038`, `+0x040` (ack), `+0x044` bits 5:0 (done), `+0x04C` (size) (`0x00B59430`).

### 3.5 Interrupt numbers

Static INTNO table (entry layout as the PBL-timer entries cited at `CP_TIMER_INTID0` in `sony-a6700-cp.c`: 0x1C bytes, `+0x0C` INTID, `+0x14` Thumb handler):

| Entry | INTID | Handler | Unit |
| --- | --- | --- | --- |
| `0x00E8BD04` | `0x8E` | `0x00B5B523` | 0 |
| `0x00E8BD20` | `0x8F` | `0x00B5B561` | 1 |
| `0x00E8BD3C` | `0x90` | `0x00B5B567` | 2 |
| `0x00E8BD58` | `0x91` | `0x00B5B56D` | 3 |
| `0x00E8BD74` | `0x92` | `0x00B5B573` | 4 |

- GIC input = INTID - 32.
- The other words of each entry (`+0x00` = -31, `+0x04`/`+0x08` = `1, 1` for unit 0 and `2, 2` for units 1..4, `+0x10` = `+0x18` = 0) are [U]. Level trigger is [A].

### 3.6 AIF addresses (`0x00528624`, table `0x00CD07E0`, 4 records of 8 words)

| Segment (phys) | AIF address | Length |
| --- | --- | --- |
| `0x5_00000000` | `0x1_00000000` | 4 GiB |
| `0x8_00000000` | `0x0_00000000` | 4 GiB |
| `0xFE000000` | `0x3_FE000000` | `0x500000` |
| `0xFE800000` | `0x3_FE800000` | `0x500000` |

- With window table row 1 (`0x00CD0960`/`0x00CD0980`: `0x8_00000000` -> CP PA 0), AIF hi 0 is a CP physical address [I].
- AIF hi 3 is the identity windows [I].
- What CP PA backs segment `0x5_...` is [U].

## 4. The model (`cp-jpeg`, default off)

- **Files:** `emulators/qemu-a6700/hw/misc/a6700-cpjpeg.c` (device `a6700-cpjpeg`) and `a6700-cpjpeg-dec.h` (decoder engine).
  - Wiring in `sony-a6700-cp.c` under `if (s->cp_jpeg)`: QOM child `/machine/cp-jpeg-dev`, `sysbus_mmio_map_overlap` priority 1 above the `cp.unmapped` catch-all, IRQ n -> `qdev_get_gpio_in(gic, 0x8E + n - 32)`, DMA link = CP system memory.
  - `install_machine.sh` copies both files and adds the meson line.
  - With the property off, nothing is created [O static: the only other change is the property registration].
- **Registers:**
  - Byte-addressable storage in the decoded windows `+0x000..0x0FF`, `+0x400..0x49F`, `+0x800..0x873`, `+0x1000..0x101F`, `+0x1200..0x12FF` and `+0x2400..0x2453`.
  - Any access elsewhere in the [A] 64 KiB window is refused: a `REFUSED` line with the guest PC and `MEMTX_ERROR`.
  - Special registers:
    - `+0x10` is read-only (a write is refused);
    - `+0x14` is W1C on the status [I];
    - the low bytes of `+0x1000`/`+0x1010` are W1C [I];
    - `+0x04` bit 0 is a unit reset (cancels a pending job, clears both statuses; self-clearing [A]).
  - IRQ level = status != 0 or (AIF status & AIF enable `+0x1008`) != 0. The codec status has no known enable register [A].
- **Start (`+0x08` bit 0, 32-bit write):** refused unless every decode value of section 3.1/3.2 holds:
  - mode 2/3;
  - `+0x18` = `0x011FF000`;
  - `+0x7C`/`+0xA0`/`+0xB0` bit 0 and `+0xA4` = 0;
  - trim off;
  - `+0x870` bit 0 set;
  - `+0x808..+0x824` = 0 and `+0x12C0`/`+0x12C4` = 0;
  - rate 1 (scaled decode [U]: refused);
  - AIF slots started.
- **Job (QEMU virtual timer, 100 µs [A] after start):**
  1. Map the stream AIF address (hi 0 -> CP PA; hi 3 -> the FE windows; anything else refused).
  2. Read `+0x804` bytes and decode from offset `+0x400` with the header engine (section 5).
  3. Check the frame against mode and `+0x80`/`+0x84`.
  4. Run the generator of section 3.3 exactly as programmed (span bounded and mapped before any write).
  5. Write 2 bytes per pixel `{Y, C}`, C = Cb on even and Cr on odd x [A]. 4:2:0 chroma repeats on both lines of a pair [A]. A non-identity matrix uses [A] arithmetic: chroma centred, `(M·(in+pre)+128)>>8 + post`, clamp.
  6. Pixels of the generator outside the decoded MCU-padded picture are not written [U what the codec does]; the log counts them.
  7. Set status `0x10000` and AIF bit 4, update the IRQ.
  - Any failure logs `REFUSED` and sets **no** status. The CP's own watchdog then runs; nothing is fabricated.
- **Snapshots:** VMState `a6700-cpjpeg` v1 (registers, enable words, pending flags, job counters, timers). Decode reads guest memory at completion, so no host buffer has to be saved.

## 5. Decode engine (`a6700-cpjpeg-dec.h`)

- **Header-only baseline decoder.**
  - Accepts SOF0, 8-bit tables, three components with luma 2x1 or 2x2 and chroma 1x1, one interleaved scan, and DRI/RSTn (the classes the CP header check lets through, E9464 section 4).
  - The IDCT is the IJG `jpeg_idct_islow` integer algorithm [A: hardware IDCT rounding is unknown].
  - It errors (never a partial picture) on any other SOFn, 16-bit tables, other sampling, an undefined table, a marker inside entropy data, or truncation.
- **Why not libjpeg:** libjpeg headers are not installed on the WSL build host (`libjpeg62-turbo` runtime only) and the default configure has `--disable-vnc`. A header engine keeps the build dependency set unchanged.
- **Inputs:** the decode uses only the stream bytes read from guest memory at the guest-programmed address, length and offset.

## 6. Build, tests and receipts [O]

- **Build `jpeg`:** `~/qemu-a6700-build/bins/jpeg-5d559c92/qemu-system-aarch64`.
  - SHA-256 `5d559c92aa5779693248aa4e55384c7e4e77f57740fbe3693e0e781c17b742ef`, QEMU 11.1.4, WSL Debian x86_64.
  - Private tree `~/qemu-a6700-build/jpeg-e9470` (full first build, then incremental). The first build failed on a string literal in the `sony-a6700-cp.c` hunk; it was fixed and rebuilt (logs `build-jpeg-e9470{,-2,-3,-4}.log`).
  - Plugins in `artifacts/a6700-boot/plugins/jpeg-5d559c92/` (`libpc_gate_trace.so` `8d64b391...`, `libcp_log_trace.so` `23dad599...`).
  - Sources: HEAD `7359bc97` plus the working tree, which includes **other agents' uncommitted edits** to `sony-a6700.c`/`sony-a6700-cp.c`. So this binary is not a clean `7359bc97`+E9470 build.
  - `strings` shows the `cp-jpeg` property and the creation line.
  - File SHA-256 prefixes: `a6700-cpjpeg.c` `37f690d7...`, `a6700-cpjpeg-dec.h` `812af047...`, `cpapp-b.bin` `61b7fe5c...`.
- **Focused tests (WSL, `~/venvs/bionz-x`):** `python -m unittest tests.test_a6700_cpjpeg_dec tests.test_a6700_cpjpeg_qtest` with `A6700_QEMU_TESTS=1 QBIN=<jpeg build>`: 5 tests OK.
  - `test_a6700_cpjpeg_dec` (host `cc`, no QEMU):
    - The luma plane equals Pillow/libjpeg-turbo byte for byte for 4:2:2 and 4:2:0, at 64x32 and 61x37, and with restart markers every MCU.
    - Chroma is within a mean of 1.0 of the reference's fancy-upsampled planes on a smooth field.
    - Progressive, 4:4:4, grayscale, truncated and no-SOI streams are rejected.
  - `test_a6700_cpjpeg_qtest`: the real machine under `-accel qtest`; no guest instruction runs.
    - **On:** the decode is programmed with the section 3.1/3.2 sequence (unit 2, stream at CP PA `0x02000003`, 3,640-byte PIL 4:2:0 JPEG of 200x72, output at `0x03000000`, stride 256).
      - Before `clock_step` the status is 0. After 200 µs: status `0x10000`, AIF byte `0x10`, `IRQ raise 2`.
      - Luma bytes equal Pillow's for every row. Bytes beyond the MCU-padded width keep the fill pattern. The MCU padding rows 72..79 are written.
      - W1C via `+0x14` and `+0x1000` gives status 0 and `IRQ lower 2`.
      - Mode 1 (encode) is `REFUSED` with no status. A read at `+0x3000` is `REFUSED`.
      - Device log: `unit 2 job 1 done: 200x72 (4:2:0, MCU-padded 208x80, DRI 0) stream PA 0x2000000+3 len 3648 -> PA 0x3000000 2x5 blocks of 256 B x 16 lines, 16640 px written, 3840 px outside the picture not written, matrix identity`.
    - **Off (default):** `readl 0xF55C0010` hits the existing catch-all: `a6700-cp: UNMAPPED read addr=0xf55c0010 ...` and QEMU stops. There is no `a6700-cpjpeg` line.
- **No firmware run** (Step C):
  - No guest path reaches the codec without the co-sim (E9464). A default-off identity run against an older binary would not isolate this change, because the build also carries other agents' uncommitted edits.
  - Default-off identity therefore rests on the code (`if (s->cp_jpeg)` is the only creation site) and the qtest off receipt. No QEMU process was left running (`pgrep` empty after the receipts).

## 7. Findings

- The JPEG register contract needed for the decode path is decoded with addresses (section 3). Five E9464 readings are corrected (section 2), the most material being the completion bits: decode-done is status `0x10000` plus AIF bit 4, and status `0x1` is a decode error.
- The model is built and statically verified, and exercised over qtest against the real machine (section 6). No firmware path runs it yet: the CP reaches the codec only through the SDF decode modules, which need the co-sim playback request (E9464 section 3/4; AP-only runs have no real CP).

## 8. Limits

- [U]:
  - the meaning of `+0x18` = `0x011FF000`, `+0x90`, `+0x870`;
  - trim semantics;
  - scaled decode (rate 2/4/8);
  - the codec's behaviour for generator pixels outside the MCU-padded picture;
  - the backing of AIF segment `0x5_...`;
  - the INTNO entry flag words.
- [A]:
  - 64 KiB unit windows and a 4 KiB enable page;
  - level IRQ;
  - 100 µs decode latency;
  - output byte order `{Y, C}` with Cb on even pixels;
  - 4:2:0 vertical chroma replication;
  - the matrix arithmetic;
  - the IJG integer IDCT;
  - the codec status interrupt always enabled.
- No firmware execution touched the model (no co-sim run). The qtest receipt proves the device contract as written here, not that the CP driver agrees with it.

## 9. Next boundary

- One co-sim run (after NEXT_SESSION step 1 gets the AP past `mpr::Init`) that issues a playback decode on the real CP with `cp-jpeg=on`.
- Expected first evidence:
  - `a6700-cpjpeg: unit n job 1 start` from `pc` inside `0x00B5B8D4`;
  - then `tsk_jpeg` taking code 2 + AIF bit 4 (`0x0052747C` -> `0x005275A6`), without "[JPEG]DEC INT" error codes.
- Any `REFUSED` line names the first unmodelled field (likely rate != 1 for a full-size photo, or AIF hi 1 for an AP-side buffer).

## 10. Commands

```text
# static (read-only)
Ghidra MCP ghidra-cp get_functions 0x00B5BA44,0x00B5B8D4,0x00B5BCF6,0x00527134,0x00B59D2A,0x00526098,0x005286D4,0x00B593C8,0x00528624 ...
venv/Scripts/python.exe -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space vaddr --arch thumb --addr 0x52747c --count 110
venv/Scripts/python.exe -m tools.research.a6700_disasm disasm ... --addr 0x5287b4 --count 200
venv/Scripts/python.exe -m tools.research.a6700_disasm disasm ... --addr 0xb5b4f0 --count 70
venv/Scripts/python.exe -m tools.research.cp_image_index artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 query xref 0x5275d0
python (raw words): 0x00E8BD00..0x00E8BDA0, 0x00CD07E0 (32 words), 0x00CADF60, 0x00CADFC0 (22 x 9 words), 0x00E71544

# build (WSL Debian, login shell)
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/src/qemu-11.1.4 ~/qemu-a6700-build/jpeg-e9470   # 4 passes, last = 5d559c92
cp ~/qemu-a6700-build/jpeg-e9470/qemu-11.1.4/build/qemu-system-aarch64 ~/qemu-a6700-build/bins/jpeg-5d559c92/
cp artifacts/a6700-boot/plugins/jpeg-e9470/*.so artifacts/a6700-boot/plugins/jpeg-5d559c92/
# tests
A6700_QEMU_TESTS=1 QBIN=~/qemu-a6700-build/bins/jpeg-5d559c92/qemu-system-aarch64   ~/venvs/bionz-x/bin/python -m unittest tests.test_a6700_cpjpeg_dec tests.test_a6700_cpjpeg_qtest   # 5 OK
# map
python -m tools.research.knowledge_map build && python -m tools.research.knowledge_map check   # claims C8591-C8593
```

Map: claims C8591-C8593 (entity `qemu.a6700-cp-jpeg`) in `docs/map/sources/qemu-a6700.toml`; INVENTORY row C19 updated.
