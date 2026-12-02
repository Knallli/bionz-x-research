# E9423 - ILCE-6700 CP (M4/M8): Adam boot contract for an opt-in `adam-stub`; G2 code 5 and G3 code 3 are Backup map-A inputs, not missing Adam levels; the "NOR flash" behind `cp-ospi-flash` is Adam's OSPI slave

Date: 2026-12-02. Scope: static only (no QEMU, no build, no C edit). Goal: a register- and GPIO-level contract for an opt-in, fail-closed Adam stub on `sony-a6700-cp`, so that the real CP code runs `Adam::Driver::Initialize` (`0x15401C`) to `ADAM_READY` (`0x1548EC`) through its own logic. Labels: **[O]** observed (bytes, disassembly, decompile, hash), **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Builds on E9409 (gate list) and E9398 (state word 5); corrects the E9409/E9398 reading of G2 and the E9357 device identity (section 7).

## 0. Answer

1. **G2 code 5 is an input failure, not a missing Adam pin level [O].** The three Adam pins come from Backup items `0xF90B0C..0xF90B15` through the map-A lookup `0xBCD466`. Map A of every captured Backup holds the all-ones value `0xFFFFFFFF` for all six items; the GPIO driver refuses any port above 20 (`cmp r0,#0x14; bhi`) and returns 0 without touching the GPIO block. So the BOOT_ERR read returns 0 and G2 stores 5 ("AdamDriver: BOOT_ERR asserted (INTROM)", string `0x153F48`). No Adam device can change that; the pin numbers must come from the input first.
2. **G3 code 3 is the same class [O].** The flag `0x01A12471 = 1` is written by `0x62C730` (the first call of the sequencer task, `0x1551B4`) when `0x54FF0C` fails to read six Backup items `0x02F00000`, `0x02F10000`, `0x02F10001`, `0x02F10010`, `0x02F10011`, `0x02F10012` into the Adam config struct `0x0267475C..`. Map A has no records for modules `0x2F0`/`0x2F1` (directory `n = 0`). This also explains the all-zero config struct of E9398.
3. **Map B (block 1, file `+0xE4000`) carries all of them [O]:** pins P8.4 (out), P9.7 (BOOT_RDY in), P9.4 (BOOT_ERR in, must read 1); the six config items with sizes 64/64/16/16/16/255 that fill `0x0267475C..0x0267490A` exactly. The firmware reads only map A for these ids [O, `0xBCD466` uses `0x019CA35C..64`]. Since the stock camera boots Adam, the retail map A must hold valid values [I]; which component builds the retail map A is [U] (E9219: the loaders do not touch the volume).
4. **After G2/G3 the remaining gates are Adam-device gates [O]:** OSPI STIG commands (RDSR, RDID, config registers `0x100`/`0x200`), memory-mapped Adam registers through the OSPI direct window `0xD4000000..0xDBFFFFFF`, and DMA330 transfers into and out of that window. Two Adam status values cannot be derived from inputs: the loader status word (G11, must become `0`) and the app status word (G17, must reach `3`). They are Adam's own computation (DDR training, app start) and are **[U] for fidelity**; the stub can only offer them as declared [A] values (section 4.5). Everything else is either a constant the CP itself accepts, or derived from the streamed bytes (the CRC-32 reply).
5. **M6 does not need `ADAM_READY` [I].** The decoded AP-row handlers (E9407 `0x033f`, E9416 `0x0142` family) read no Adam state, and E9422 shows the M6 gap is the CP->AP payload pull. The stub is not on the M6 critical path.

## 1. Inputs and tool identities

| Input / tool | Identity |
| --- | --- |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, VA = file offset + `0x108000` [O] |
| Stock Backup | `artifacts/a6700-boot/run/fat/Backup.bin`, SHA-256 `63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823` (also `setting_x/Backup.bin`, same hash); `Backup.bak` `047c1dfa...`, `Backup-cho.bin` `a3b62910...` |
| Config-E Backup | `analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin`, SHA-256 `3b6c1c4dcc8ddb91b30df25462bed182bd17bc2eb7bec3aa2cf50944b77d729e` (differs from stock only at `0x6D8D4`, `0x6D94C`, `0x70365`) |
| Adam app | `/system/adam_app.bin` = nflasha3 FAT `ADAM_APP.BIN`, 474,076 B, SHA-256 `436c2426611f9fdfd7fee5c855970994f7938002a57ea381ac8c2dc20be693c6` (read-only `mcopy` from `images/nflasha3.bin` `19ea9c50...` into the session scratchpad; not kept in the repository); header `FF00FF00 1 0x0FE10000 0x73BBC` [O] |
| Adam loader | package in the CP image at VA `0xC2EA00`, size word at `0xCE26B0` = `0x1AB88`; header `FF00FF00 0 0x0FEC0000 0x1AB68 1`; SHA-256 of the `0x1AB88` bytes `a97180d9642ff07f021268935309264eab5a8157fd1072bc4bcba7f05b0493b9` [O] |
| NB archive | `artifacts/tests/a6700-nb-archive/default.nab` = `analysis/usr_full/data/ai_dict/default/default.nab`, SHA-256 `1c3d9c7a21c7b80d57397daa53cd6f223a16e1bc9c4332235f4fac6486538271` (E9409) [O] |
| Tools | Capstone 5.0.7 Thumb (`venv/bin/python -I`, throwaway scripts in the session scratchpad); `ghidra-cp` (port 8091) read-only `get_functions` (decompile, callers) and `search_strings`; `tools.research.a6700_cp_backup_overlay.locate_item` plus an inline BK4 walker for block 1; preflight and `ghidra_mcp status --all` PASS for 8089-8091 |
| Map queries | `knowledge_map query Adam`, `query ADAM_READY` (C1012, C1013, C1055-C1057, C1065, C1066, C1090, C1134, C1137, F25) |

Observer status: no run. Every "stops at" or "returns" below is static [O code, I runtime].

## 2. Backup lookups that decide G2 and G3 [O]

The lookup `0xBCD466(id)` uses module = `id >> 16` (16 bits) and item = `id & 0xFFFF` against map A only (`[0x019CA35C]` header, `[0x019CA360]` directory, `[0x019CA364]` records); a record word of `0xFFFFFFFF` returns NULL. Map B is read by a different accessor (`0xBCD5AA`, `[0x019CA368..70]`), which these callers do not use. Record type byte = payload size in bytes.

| Id | Reader | Map A (block 0) | Map B (block 1, `+0xE4000`) | Use |
| --- | --- | --- | --- | --- |
| `0xF90B0C` / `0xF90B0D` | `0xBCCE8C` via `0x628E2C` (G0) | type 4, `0xFFFFFFFF` / `0xFFFFFFFF` | `8` / `4` | pin pair struct `+0x00`: **P8.4**, output |
| `0xF90B14` / `0xF90B15` | same | `0xFFFFFFFF` / `0xFFFFFFFF` | `9` / `7` | struct `+0x08`: **P9.7**, BOOT_RDY input |
| `0xF90B12` / `0xF90B13` | same | `0xFFFFFFFF` / `0xFFFFFFFF` | `9` / `4` | struct `+0x10`: **P9.4**, BOOT_ERR input |
| `0x02F00000` | `0xBCCCD0` via `0x54FF0C` (G3) | module `0x2F0` absent (`n = 0`) | type 64, `00 x10, 01 01 00 ...` | config struct `0x0267475C` (+0 delay byte 0, +1 NB path byte 0) |
| `0x02F10000` | same | absent | type 64 | `0x0267479C` |
| `0x02F10001` | same | absent | type 16, `01 64 00 ...` | `0x026747DC` |
| `0x02F10010` | same | absent | type 16 | `0x026747EC` |
| `0x02F10011` | same | absent | type 16 | `0x026747FC` |
| `0x02F10012` | same | absent | type 255 | `0x0267480C` |
| `0x030C0000` | `0xBCCD8A` in `OctalSPI_Adam_hw_init` (`0x15F87E`) | module `0x30C` absent | type 1, `0x24` | OSPI capture byte `0x011D5A29`; failure only logs "[AOSPI]: Failed to read backup data" (not fatal) |

All five captured Backup files carry the same values for these ids [O]. The struct pointer `[0x010BC9E8] = 0x016C08EC` read in E9398 is this pin struct.

GPIO driver facts used by G2 [O]: per port `0xF101D000 + port*0x1000`; `+0x00` DIR (bit set = output), `+0x04`/`+0x08` DIR set/clear (`0xBDAB7E`), `+0x10` RDATA, `+0x24`/`+0x28` INEN set/clear (`0xBDAC5A`), `+0x40` WDATA with `+0x44` SET / `+0x48` CLR (`0xBDABE2`). Read `0xBDB09A`: port > 20 returns 0; DIR bit clear reads `+0x10`, set reads `+0x40`. Writes skip ports 13..16, 19, 20 (mask `0x30` over `port-13`). Each SET/CLR is followed by a read-back of `+0x40` into `0x019CC7D0`. The CP machine already instantiates `a6700-gpio` at `0xF101D000` with the same layout and unnamed input lines `port*32 + pin` plus named `out` lines (`sony-a6700-cp.c` around `qdev_new("a6700-gpio")`).

## 3. Gate table `ADAM_BOOT` -> `ADAM_READY` (refines E9409 section 3)

State word `0x010BC9EC` (1 at start; each failure stores its code only while it is 1). "Adam addr" is Adam's own address; CP window address in section 4.2. Ticks are OSAL sleep units (`0x5E7D7C`); their length is [U].

| Gate | Code site | Register / pin / transaction | Expected value | Fail code |
| --- | --- | --- | --- | --- |
| G0 | `0x628E2C` | Backup pins (section 2); P9.7, P9.4: DIR clear (`+0x08`), INEN set (`+0x24`), `0xBDB0E4` (pin function, `0xBDACB8`, ports 5/20 only) | pin ids valid (port <= 20) | none (silent: invalid port makes every later pin access a no-op) |
| G1 | `0x153E94` | config byte `0x0267475C` x 0x14 ticks | map B: 0 (no delay) | - |
| G2a | `0x153ECA` `0x628D06` | **P8.4 SET** (`0xF1025044`, bit 4) | - | - |
| G2b | `0x153ED0` `0x628D1A` | **P9.4 RDATA** (`0xF1026010` bit 4), read once immediately after G2a | `1` (not asserted; active low [I]) | 5 "BOOT_ERR asserted (INTROM)" |
| G2c | `0x153EE6` loop | **P9.7 RDATA** (`0xF1026010` bit 7) polled up to 100 times, 1 tick apart; P9.4 re-read after each sleep must stay 1 | P9.7 nonzero within 100 polls | 4 "BOOT_RDY timeout"; 5 if P9.4 drops |
| G3 | `0x1540A2` | state `< 2` and flag `0x01A12471 != 1` (section 0 item 2) | flag 0 | 3 |
| G4 | `0x1540DC` | loader package parse (`0xC2EA00`, magic `0xFF00FF00`, load `0x0FEC0000`) | passes statically [O] | 8 |
| G5 | `0x15410A` `0x628D24` -> `0x153CD0` (write, `0x16294C`, timeout `5,000,000`) | DMA write of the loader body (`0x1AB68` B) to Adam `0x0FEC0000`; then `twai_flg` (pattern 2, 200,000 units) for callback `0x153E18`, result word `0x016C08E4` must become 0 | completion callback with status 0 | 9 |
| G6a | `0x15411C` `0x628D7E` | four CPU 4-byte writes to Adam `0x0101B070/74/78/7C` = `0xD6BE72CF`, `0x8D6EF302`, `0x5DD19753`, `0x609F1793` (security key) | function returns 1 regardless of write status [O]; code 0xA unreachable | (0xA) |
| G6b | `0x154132` `0x628DCA` | CPU write Adam `0x0101B010` = loader entry (`0x0FEC0000` from header +8) | write status 0 | 0xB |
| G7 | `0x154166`, `0x15417A`, `0x1541AA` | DMA write of a parameter block to Adam `0x0FE0A300`; **boot request**: CPU write Adam `0x0101B000 = 0`; DMA write of a second block to `0x0FE0A500` | statuses 0 | 0xC, 0xD, 0x12 |
| G8..G10 | `0x1541B4..0x154248` | AP file service: DMM alloc, LoadFile `/system/adam_app.bin` (infinite reply wait `0x62BE40`), NB LoadFile send (E9409) | AP reply | 0x13, 0x14, 0x1E, 0x1F |
| G11 | `0x154332..0x154350` `0x628E02` -> `0x153B68` | **DMA read** of 8 bytes from Adam `0x0101B000` into CP `0x011DE380`; status = word at `+4` (Adam `0x0101B004`); poll while `0xFFFFFFFF`, 5 ticks apart, <= 100 polls | `0` | 0xE read fail, 0x11 timeout, 0x10 if `0xFFFFFFFB`, 0xF other |
| G12 | `0x1543DC` | prints `ADAM_DRAM_INIT`; app package parse (header of `adam_app.bin`: load `0x0FE10000`, size `0x73BBC`) | - | 0x15 |
| G13 | `0x154408..0x154458` | DMA write app to Adam `0x0FE10000` (`0x628D40`); entry `0x0101B010`; trace block: DMA write of image `0xC2E9C0` data to Adam `0x0FE02080` (`0x153C2C`); time base: CPU write Adam `0x0FE02088` = `0xBD16E0() + 600`; boot request Adam `0x0101B000 = 0` | statuses 0 | 0x16..0x1A |
| G14..G16 | `0x154464..0x15465A` | NB reply (soft gate), NB parse, DMA write to Adam `0x17800000` (bank select, section 4.2) | E9409 | 2, 0x20..0x23 |
| G17 | `0x15466C..0x1546B0` | same DMA read of Adam `0x0101B004` | `< 2` keep polling (100 x 5 ticks), `2` resets the counter, `3` booted | 0x1B, 0x1D, 0x1C |
| G18 | `0x1546F2` / `0x1548EC` | NB load completion (or direct call when G14 failed) | arg word 0 = 0 | 0x24, 0x25 |

Not decoded here: the parameter blocks of G7 (`0x153A9C`, `0x153978`, `0x1539E8`) [U content], the exact OSPI DMA read check (`OctalSPI_Adam_dma_read_check`, string `0x160F7C`) [U], and the internals of the AOSPI task (requests are 12-byte messages to queue `0x92F0094C`, `0x162AE0`).

## 4. Transport decode [O unless marked]

### 4.1 OSPI controller `0xF1054000` (Cadence xSPI-style register set [I from the offsets])

- STIG executor `0x161C8C`: request `{+0 addr, +4 read bytes, +8 opcode, +9 addr bytes, +0xB dummy (12), +0xC read flag, +0x10 buffer}` (E9357); command word `opcode<<24 | bit23 read | (n-1)<<20 | ...` to `+0x90`, start bit 0; read data `+0xA0/+0xA4`; write data `+0xA8/+0xAC` [I for write].
- **Octal DTR two-byte opcodes:** the second byte is always the bitwise inverse, set through `CSPI_SetConfig` case 0xB (`0x160230`) before the command: `05/FA` (RDSR), `65/9A` (read config register), `72/8D` (write config register), `12/ED` (4-byte page program = write opcode for the direct window), `06/F9` (WREN, restored as the write opcode after each write) [O values; I meaning from the inverse pattern]. RDID `0x9F` (4 address bytes, 4 data bytes) is used by the capture sweep in `OctalSPI_Adam_hw_init` (`0x15FDFE`) and must answer low 24 bits `0x003A80C2` (`0x15FE12`).
- `Adam_ReadStatusReg` (`0x1607F0`): controller-ready wait (`0x1608F8`, CONFIG bit 31), dual opcode `FA`, then RDSR (`0x05`, 1 or 2 bytes); **status bits `0xFC` must be 0**, else error 9.
- `Adam_WriteConfigReg(v)` (`0x160E50`): opcode `0x72`, 4 address bytes, **address `0x100`**, 4 data bytes = `v`. `Adam_ReadConfigReg` (in `0x160C38`): opcode `0x65`, 4 address bytes, **address `0x200`**, 4 data bytes.
- PHY: `+0xB4` bit 30 set, wait `+0xBC` bit 15 (E9357); capture delay `+0xB4[6:0]` swept 256 times.

### 4.2 Direct (memory-mapped) window: Adam address -> CP address

`OctalSPI_Adam_cpu_4b_write` (`0x1600D8`) and `dma_write` (`0x161000..`) translate [O]:

| Adam address | CP address | Bank register |
| --- | --- | --- |
| `0x00000000..0x033FFFFF` | `0xD4000000..0xD73FFFFF` | - |
| `0x03400000..0x0FDFFFFF` | refused (error 6) | - |
| `0x0FE00000..0x0FFFFFFF` | `0xD7E00000..0xD7FFFFFF` | - |
| `0x10000000..0x13FFFFFF` | `0xD8000000..0xDBFFFFFF` | bank 0 |
| `0x14000000..0x17FFFFFF` | `0xD8000000..` | bank `0x101` written to `0xD5010800` (Adam `0x01010800`) |
| `0x18000000..0x1BFFFFFF` | `0xD8000000..` | `0x202` |
| `0x1C000000..0x1FFFFFFF` | `0xD8000000..` | `0x303` |

Addresses must be 4-byte aligned (DMA: 16-byte) and below `0x20000000`. A CPU write is bracketed: write opcode `12/ED`, the store, `dsb`, write opcode `06/F9`, then `Adam_ReadStatusReg` (RDSR `& 0xFC == 0`). Today `sony-a6700-cp.c` maps `0xD4000000..0xDFFFFFFF` as plain RAM `cp.memcfg4` [A], so these writes and the status reads land in RAM and nothing answers.

### 4.3 DMA path and completion

`dma_write` builds a DMA330 job at `0x016C7388` (`{9, count, list}`, chunks <= 8 MiB, bank-register writes inserted as 4-byte list entries to `0xD5010800`), sends it through `0x572BFC`, and the DMA330 completion reaches the waiting `twai_flg` through callback `0x153E18` (stores the status in `[0x016C08E4]`, `set_flg` `0x5DD46C`). The DMA error flag `0x016C6784 == 1` turns `dma_write_check` into error 9. The CP DMA330 pair (`0xF1056000`, `0xF1057000`) is plain storage under `cp-dma-window` with no execution and no completion IRQ, and the per-channel page `0xF1058000 + ctrl*0x1000 + ch*0x20 + 0x110` is unmapped (`sony-a6700-cp.c` header) [O]. **G5, G7, G11, G13, G16 and G17 all need an executing DMA330 on the CP** (the status reads at G11/G17 are DMA reads, not CPU reads) [O].

### 4.4 CRC check (derived reply) [O]

If a write request carries the check flag (`dma_write`, `0x161276`): `0x01A12489 = 1`; CRC = `0xFFFFFFFF`; for each source chunk `0x62D4A4` (reflected CRC-32, polynomial `0xEDB88320`, bitwise) over the source bytes (bank-register entries excluded); stored inverted at `0x010BCA6C`; then `Adam_WriteConfigReg(1)`. After the transfer, `OctalSPI_Adam_dma_write_check` (`0x160C38`) reads config register `0x200` and requires it to equal `[0x010BCA6C]` ("[AOSPI]: CRC32 error", code 0xB), then `Adam_WriteConfigReg(0)` and RDSR. So Adam's register `0x200` is the standard zlib CRC-32 of the payload bytes it received since `0x100 <- 1` [I for the Adam side, from the CP comparison]. Whether the boot transfers (G5, G7, G13, G16) set the flag is [U]: `0x153CD0` writes 0 to request byte `+0x10` (`0x153D20`), which suggests no check [I], but the request seen by `dma_write` passes through the AOSPI task message and the offset match is not proven.

### 4.5 Values only Adam can produce

| Value | Where | Derivable? |
| --- | --- | --- |
| BOOT_RDY rise on P9.7 after P8.4 | G2 | timing only; level 1 is the accepted value [O]; the delay is Adam INTROM time [U] |
| P9.4 = 1 | G2 | accepted value [O]; a real error case is [U] |
| RDID low 24 bits `0x003A80C2` | hw_init sweep | the CP's own accepted constant [O]; that Adam answers it is [I] |
| RDSR `& 0xFC == 0` | every write/check | accepted value [O]; real bits [U] |
| CRC-32 in config reg `0x200` | dma_write_check | **derived** from the streamed bytes [I] |
| loader status word Adam `0x0101B004`: `0xFFFFFFFF` -> `0` | G11 | **[U]**: result of Adam's loader and its DDR training; `0` is the only accepted value, `0xFFFFFFFB` is a named failure |
| app status word: `<2`, `2`, `3` | G17 | **[U]**: result of the Adam app start; `3` is the only success |

## 5. Contract spec: `adam-stub` (CP machine property, default off)

Property `adam-stub=on` (bool, default off) on `sony-a6700-cp`; requires `cp-ospi-model=on`, `cp-ospi-flash=on` (STIG engine), and a new `cp-dma330` (section 6 step 2). Optional string `adam-stub-status=<path>`: a declared status script (below). Without it the stub refuses at the first G11 read.

**Prerequisite input (not part of the device):** a derived Backup volume whose map A carries the map-B values of `0xF90B0C..0xF90B15`, `0x02F00000`, `0x02F10000/01/10/11/12` and `0x030C0000`, built by a tool from the stock file (hash-pinned, new file, records appended and offsets rebuilt: map A has 8 bytes of slack between the record array end `0x37B58` and the first payload `0x37B60` [O], so an in-place patch cannot add the module `0x2F0`/`0x2F1` records). Labelled [A]: the retail map A is assumed to equal map B for these ids.

**GPIO (wired to the existing `a6700-gpio`) [O pins, A behaviour]:**
- Input `out` line P8.4 (`8*32+4`) -> stub `boot_req`.
- Stub drives GPIO input lines P9.4 (`9*32+4`) and P9.7 (`9*32+7`).
- Reset: P9.4 = 1 (no error), P9.7 = 0. On P8.4 0->1: start Adam INTROM; after `adam-stub-rdy-ns` (default 1 ms of virtual time [A]) set P9.7 = 1. On P8.4 1->0: P9.7 = 0 (reset) [A]. P9.4 never drops unless a refusal occurs (then the stub stops the machine instead).

**OSPI STIG (extends `cp-ospi-flash`):**
- Accepted commands (exact shape, else refuse): RDSR `0x05` (1 or 2 bytes, returns 0); RDID `0x9F` (4 addr, 4 data, returns `0x003A80C2`); `0x72` write config reg at `0x100` (4 addr, 4 data; `1` = arm CRC accumulator and reset it to `0xFFFFFFFF`, `0` = disarm); `0x65` read config reg at `0x200` (4 addr, 4 data; returns `~acc`). Any other opcode, address or byte count refuses.
- Write-opcode register (`CSPI_SetConfig` case 0xD) accepts only `12/ED` and `06/F9`; dual-opcode config accepts only the inverse pairs listed in section 4.1.

**Direct window `0xD4000000..0xDBFFFFFF` (an overlap region above `cp.memcfg4`) [O decode, A contents]:**
- Backing store: Adam memories as sparse buffers keyed by Adam address (section 4.2 translation, bank from `0x01010800` with values 0, `0x101`, `0x202`, `0x303` only).
- Writes accepted only while the write opcode is `12/ED`, into: loader region `0x0FEC0000..` (<= `0x1AB68`), app region `0x0FE10000..` (<= `0x73BBC`), parameter blocks `0x0FE0A300`/`0x0FE0A500`, trace block `0x0FE02080..`, time base `0x0FE02088`, register page `0x0101B000..0x0101B07F`, bank register `0x01010800`, NB region `0x17800000..` (<= `0x2800000`). Every write updates the CRC accumulator when armed (bank-register writes excluded).
- Register page: `0x0101B000` boot request (value must be 0, counts boots 1 and 2); `0x0101B010` entry (must equal the load address of the image just written: `0x0FEC0000` for boot 1, `0x0FE10000` for boot 2); `0x0101B070..7C` security words (must equal the four constants of G6a; mismatch refuses); `0x0101B004` status (reads only, section below).
- Reads: only `0x0101B000..0x0101B007` (status), anything else refuses.

**Status words (the [U] part):** the stub never invents them. With `adam-stub-status=<path>` it reads a declared text file of `(boot, polls, value)` lines (for example `1 3 0xFFFFFFFF`, `1 - 0x0`, `2 2 0x1`, `2 - 0x3`), labelled [A] in every log line, and answers `0x0101B004` from it after the matching boot request; without it, the first status read refuses. Before the first boot request the status read refuses.

**Derived responses:** RDSR 0 and RDID `0x003A80C2` are constants the CP accepts [O]; the CRC reply is computed from the received bytes [I]; image identities are logged as SHA-256 of the bytes received per region, compared against the loader package hash `a97180d9...` and `adam_app.bin` `436c2426...` (a mismatch is logged, not refused).

**Refusal policy:** any unaccepted STIG command, window address, write while the write opcode is not `12/ED`, entry or security mismatch, bank value, or status read without a declared script prints `adam-stub: REFUSE <what> pc=0x%08x adam=0x%08x val=0x%08x` and stops through the existing `cp_unmapped` path (runctl `refused`, name `adam-refuse`, exit 2).

**Log lines (stderr, bounded):** `adam-stub: P8.4 <lvl> -> boot_req`, `adam-stub: P9.7 <- 1 (BOOT_RDY [A])`, `adam-stub: STIG op=0x.. addr=0x.. -> 0x..`, `adam-stub: region <name> adam=0x.. len=0x.. sha256=..`, `adam-stub: boot <n> entry=0x..`, `adam-stub: status[<boot>,<poll>] = 0x.. [A script <path>]`, `adam-stub: crc armed/read 0x..`.

**Plug-in points in `sony-a6700-cp.c`:** the `a6700-gpio` instance created after `cp_create_pcie_ep` (connect `out` 8*32+4 and inputs 9*32+4, 9*32+7); the OSPI handlers `cp_ospi_read`/`cp_ospi_write`/`cp_ospi_flash_start` (`CP_OSPI_BASE 0xF1054000`); an overlap subregion over `cp.memcfg4` (`cp_ram[]` entry `0xD4000000`, size `0x0C000000`); the DMA330 pages `CP_DMA0_BASE 0xF1056000`, `CP_DMA1_BASE 0xF1057000` and the unmapped channel page `0xF1058000`.

## 6. Implementation plan (for the orchestrator; shared file)

1. Tool `a6700_cp_backup_overlay make-adam`: rebuild block 0 with the ten map-B records (section 2), new file, hash-pinned; static check prints the ten values.
2. `cp-dma330=on`: QEMU `pl330` at `0xF1056000`/`0xF1057000` (IRQs INTID 312..319/344, 345..352/377 from the image table), plus `0xF1058000` channel pages as storage [A]; confirm the driver's CR0..CR4 reads match before wiring.
3. `adam-stub=on`: GPIO wiring P8.4 -> P9.7 rise, P9.4 = 1.
4. Extend the STIG engine: `0x65`/`0x72` config registers, CRC accumulator, write-opcode tracking.
5. Overlap MemoryRegion `0xD4000000..0xDBFFFFFF` with the translation, regions, register page and refusals of section 5.
6. `adam-stub-status=<path>` parser and per-boot poll counters; refuse without it.
7. Log lines and per-region SHA-256; flag-off byte-identical (no region, no wiring).
8. Focused tests: Backup rebuild (values, hashes) and the status-script parser only.
9. One co-sim or standalone config-E run (section 8).

## 7. Corrections to earlier records

- **E9409 G0/G2 and E9398 item 1** ("BOOT_ERR pin must read 1; pins read low -> code 5"; "first missing contract is the GPIO levels"): the pins never reach the GPIO block. Code 5 comes from map-A pin ids `0xFFFFFFFF` (driver returns 0 for port > 20). The decisive input is the Backup, not a level. E9409's description of G2 (BOOT_ERR read must be 1, BOOT_RDY within 100 polls) stays correct.
- **E9409 G3 / E9398 item 2** ("writer of `0x01A12471` unknown"): writer `0x62C730` -> `0x54FF0C`, failing on six module `0x2F0`/`0x2F1` items absent from map A.
- **E9357 identity:** the "NOR flash" answered by `cp-ospi-flash` (RDSR, the 256-step RDID sweep) is issued by `OctalSPI_Adam_hw_init` (`0x15F854`, function-name string `0x160074` referenced from `0x15FBE4`); it is Adam's OSPI slave interface, not a boot flash. The constructed NOR image is not an Adam input. `0x003A80C2` stays the CP's accepted constant.
- **INVENTORY C8** said the OSPI DMA path is "DMA write path (`0x16294C`/`0x162BE4`)": those are message senders to the AOSPI task; the data path is DMA330 into the direct window (section 4.3).

## 8. Can one run verify it?

Yes for the device contract, with three conditions [I]: the rebuilt Backup (step 1), `cp-dma330` (step 2) and a declared status script. One standalone config-E CP run (no AP needed for G2..G7, G11) shows: P8.4 set, BOOT_RDY, loader region hash `a97180d9...`, boot 1, status script consumed, `ADAM_DRAM_INIT`. It then blocks at **G8** (infinite LoadFile wait for `adam_app.bin`) unless the AP file service answers on queue `0x80BD017A` (E9409, [U] AP side). So `ADAM_READY` itself needs either a co-sim with a working AP file service and the E9422 CP->AP pull (AP request bodies), or it is out of reach in one run. Expected observable stop for the single standalone run: state word stays 1 and the sequencer task waits in `0x62BE40` (G8), observable with `--cp-pc-sample` and the E9398 dump of `0x010BC9EC`.

## 9. M6 without `ADAM_READY`

[I] Yes for the rows decoded so far: `0x033f` (E9407) and the `0x0142` family (E9416) read no Adam state, run on the ADF/VDF dispatcher task, not on the Adam driver task, and E9422 locates the M6 gap in the missing CP->AP payload pull. [U] for any AP row that is routed to the Adam driver's own queue `0x92F00954` (sensing, NB control): none is decoded.

## 10. Limits

- Static only; no run, no build. Runtime claims are [I].
- The retail map-A content and its producer are [U]; the stub's prerequisite input is [A].
- Tick length, the AOSPI task internals, the DMA330 program format, the G7 parameter blocks and the DMA read check are not decoded.
- Ghidra lacks function bodies for parts of `0x160C38..0x1614F0`; Capstone over the file bytes was used there.

## Commands

```text
venv/bin/python -m tools.research.a6700_preflight ; venv/bin/python -m tools.research.ghidra_mcp status --all
venv/bin/python -m tools.research.knowledge_map query Adam ; ... query ADAM_READY
# Capstone Thumb over cpapp-b.bin: 0x153E84, 0x153F14, 0x628D00..0x628EB4, 0xBDAB7E..0xBDB0FA, 0xBCCE8C, 0xBCD466, 0xBCD4FC..0xBCD5CA,
#   0x15401C, 0x62C6C0..0x62C7A4, 0x54FF0C, 0xBCCCD0, 0x153CD0, 0x153E18, 0x16294C, 0x162AE0, 0x160AB4, 0x1608F8, 0x160BC4..0x160DD2,
#   0x160E50..0x160EFC, 0x161000..0x1614EC, 0x62D4A4, 0x153B68, 0x153C2C, 0x154154..0x1541E0, 0x154320..0x1543DC, 0x154408..0x154464, 0x15F854
# movw/movt reference scans for 0x01A12470..74, 0x010BCA6C, 0x01A12489, 0x016C6784, 0x019CA35C..70; adr scans for the [AOSPI] name strings
# ghidra-cp: get_functions(0x162C78, 0x1600D8, 0x1607F0, 0x161BC0; decompiled_code), search_strings(OctalSPI|AOSPI|CSPI_|Adam...)
# Backup: tools.research.a6700_cp_backup_overlay.locate_item(module 0xF9, items 0xB0C..0xB15) on five files; inline BK4 walk of block 1 (+0xE4000)
mcopy -n -i artifacts/firmware/a6700-complete/images/nflasha3.bin ::/ADAM_APP.BIN <scratchpad>/adam_app.bin ; shasum -a 256
```

Claims C1151-C1155 in `docs/map/sources/qemu-a6700.toml`.
