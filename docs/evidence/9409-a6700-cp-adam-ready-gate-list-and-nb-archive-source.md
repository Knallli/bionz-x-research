# E9409 - ILCE-6700 CP (M4): the NB archive is a file served by the AP (`/usr/data/ai_dict/default/default.nab`, present in nflasha15), not an OSPI flash offset; ordered gate list from `ADAM_BOOT` to `ADAM_READY`; log channel `0x8F013A` is a pure sink

Date: 2026-12-01. Scope: milestone M4 (CP never reaches `ADAM_READY` at `0x1548EC`), static only (no QEMU, no camera, no USB). Labels: **[O]** observed (bytes, disassembly, decompile, hash); **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation. Supersedes the "NB archive absent in every input" statements of E9355, E9357 section 8 item 3 and E9373 section 3 (they searched only the name `adam_na.bin`).

## 1. Inputs and tool identities

| Input / tool | Identity |
| --- | --- |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, 17,892,024 B, Ghidra `/cpapp-b.bin` (ARM:LE:32:v7, base `0x108000`, file offset = VA - `0x108000`) [O] |
| Update-package image | `artifacts/firmware/a6700-complete/images/nflasha15.bin`, 673,741,824 B, SHA-256 `8dfa61a10f3c91f39e13fc640ad022afcd697168a9d3a3d15353a0ad1e70f872` (equals E9209 table) [O] |
| Live dump image | `artifacts/dumps/a6700-live-2026-11-29-full2/nflasha15.bin`, 749,731,840 B, SHA-256 `e1f6737c119c8a7046dfd9c0ea4b22286a1a764dfba735a8645b4922be312eeb` [O] |
| Ghidra MCP | `ghidra-cp` (port 8091, `a6700-cp`), read-only calls only (`get_functions` with `decompiled_code`, `callers`, `xrefs`; `search_strings`); no rename, comment or save |
| Offline | Capstone 5.0.7 (Thumb), `venv/bin/python -I`; scripts kept in `artifacts/a6700-boot/analysis/notes/m4/` (`2026-12-01_nb_header_scan.py`, `2026-12-01_ext4_file_read.py`) |
| Map query | `venv/bin/python -m tools.research.knowledge_map query ADAM_READY` and `query 0x1548EC` (C1012/C1013, F25), `query default.nab` (no entry) |

**Decompile caveat [O].** Ghidra marks `FUN_00b287b4` as non-returning. Its code returns: it formats into a 0x81-byte buffer, calls the logger `0xB2727E`, and ends with `pop.w {r4,r5,r7,lr}; add sp,#0xc; bx lr` (`0xB2812..0xB28822`). So every `FUN_00b287b4(...)` in the Adam code is a log call, not a halt, and the Ghidra C hides the code after it. Gate behaviour below comes from the disassembly (Capstone), not only from the decompile. Example: `FUN_00159114` returns 0 on a failed receive (`0x159132 movs r0,#0`), while its decompile shows `return 1`.

## 2. Static decode: where the NB archive comes from

### 2.1 Reader and path selection [O]

- `Adam::Driver::Initialize(NBCallback)` is `FUN_0015401c` (pretty-function string `0x1549C8`; called once from the sequencer task at `0x1552DE`). At `0x154218..0x154248` it picks the path: byte `0x0267475D` (the `+1` byte of the global config struct at `0x0267475C`) `== 0` selects `/usr/data/ai_dict/default/default.nab` (string `0xF07B91`); nonzero selects `/log/adam_na.bin` (`0xF07BB7`). The struct is outside the file image (`0x0267475C` is above the image end `0x1208xxx`), so the initial value is bss zero unless a writer sets it; no writer of `+1` was found among the 54 `movw #0x475C` sites [U for writers, I that the default path is `default.nab`].
- The file is **not read by the CP from flash.** `FUN_001590a8` (`0x1590A8`) calls `FUN_0062be3a` (`0x62BE3A`), which builds a message of type `0x41` (a 0x60-byte path copy at `+0x20`, DMM unit handle, size) and sends it with `FUN_00558ac4` to queue id `0x80BD017A`; DMM allocations (`FUN_00158f90` -> `FUN_00158590` -> `FUN_00158B04`, qid `0x2A`) are also messages to the other core. The reply is read by `FUN_0062be40` (`0x62BE40`, type `0x8041`, status field 0) with an infinite receive (`FUN_00559334`, timeout `-1`). [O for the code; I that queue `0x80BD017A` is an AP-side service, because the CP image holds no file-system or flash driver for `/usr`.]
- After the file lands in the DMM buffer, `FUN_00159324` (`0x159324`, via `FUN_0062c39c`) parses it. Header check `FUN_0062c5a2` (`0x62C5A2`), words of the first 0x30 bytes: `[0] == 0x414E` ("NA"), `[2] == 1`, `[3] = N != 0`, `[4] == 0x30`, `[5] == 0x80`, `[6] == 0xB0`, `[7] == 0x20`, `[8] == N*0x20 + 0xB0`, `[9] == 0x20`, `[10] == N*0x40 + 0xB0`. Then a resource-id block at `+0x30` (count <= 12), a table of N 0x20-byte entries at `+0xB0` (word 3 = binary size, word 4 must be `0x20`), and N binaries each preceded by a 0x20-byte header. The archive size must be <= `0x2800000` (check at `0x1545BA`) [O].
- The parsed archive is then written to the Adam device at `0x17800000` (`FUN_00628d5c`, `0x154630`), and `FUN_00629462(&list, 0x1548ED)` (`0x1546F2`) queues the NB load request whose completion callback is `0x1548EC` (Thumb bit set). `0x1548EC` prints `ADAM_READY` only if its argument's first word is 0 (`0x154914`) [O].

### 2.2 Candidate sources with hashes [O]

| # | Candidate | Where | Size | SHA-256 | Reader's header/magic |
| --- | --- | --- | --- | --- | --- |
| 1 | **`default.nab`**: ext4 inode `0x17D02` of nflasha15 (1 KiB blocks, ext4 without extents, direct + indirect block map; `/data/ai_dict/default/default.nab` in the image, which is the `/usr` volume: root has `bin codec data kmod lib local sabin sbin scenario share tool wifi-scripts wlan`) | update image `nflasha15.bin` and live dump `nflasha15.bin` (identical file content in both) | 31,331,088 B (inode size) | `1c3d9c7a21c7b80d57397daa53cd6f223a16e1bc9c4332235f4fac6486538271` | **Matches.** Header words `[0x414E, 75, 1, 15, 0x30, 0x80, 0xB0, 0x20, 0x290, 0x20, 0x470, 0]`; `0x290 == 15*0x20+0xB0`, `0x470 == 15*0x40+0xB0`; resource ids 1..10 at `+0x30`; 15 entries (ids 1..15) with sizes summing to `1136 + sum(size + 0x20) = 31,331,088`, which equals the inode size exactly [O]. Archive size `<= 0x2800000` (41,943,040) passes. |
| 2 | Same header at nflasha5 offset `0x5DE1200` (WBI2 container, in both images; path strings `ai_dict/default/default.nab` at `0x1B1C04A`, directory entry at `0x567C220`) | `nflasha5.bin` (update image `f0f728ac...`) | first 31,331,088 B from that offset hash to `8f42633a7e2e87d3670d3e152d799a5ef5b6fd592d6159b14a1f442018684f38` in both images | not equal to candidate 1 | Header words identical to candidate 1; the body differs from candidate 1 or is not contiguous [U]; not used |
| 3 | `/log/adam_na.bin` (alternate path, used only if config byte `0x267475D != 0`) | `Log` partition `nflasha11` (FAT16): only `ACCESS~1.DAT/.BAK` | - | - | **Absent** in the update package (it has no `nflasha11`) and in the live dump [O-neg, E9355/F25 note C4] |
| 4 | Constructed NOR image `artifacts/tests/a6700-nor-image/nor_flash.bin` (E9357) | OSPI flash model | 33,554,432 B | `8c279736...` | Not a source: nothing in it carries an NA header, and the CP does not read the NB archive from the flash controller [O-neg] |

Derived input prepared for the next run (new path, source untouched): `artifacts/tests/a6700-nb-archive/default.nab`, written by `2026-12-01_ext4_file_read.py` from `images/nflasha15.bin` inode `0x17D02` (block-map walk, 30,597 blocks, not contiguous), SHA-256 `1c3d9c7a21c7b80d57397daa53cd6f223a16e1bc9c4332235f4fac6486538271` (same value computed from the live dump, [O]).

**Verdict (1).** The NB archive is a **declared input**: nflasha15 file `/data/ai_dict/default/default.nab` (CP path `/usr/data/ai_dict/default/default.nab`), hash above, header matches the reader's checks. It reaches the CP through the **AP's** file service (queue `0x80BD017A`, [I]), so the co-sim needs the AP side to answer the LoadFile request from that file; it is not supplied through the CP's OSPI flash model. What is **not** established: (a) that the AP QEMU machine attaches nflasha15 and mounts it as `/usr` [U, check the AP drive list]; (b) which AP process answers queue `0x80BD017A` and whether it runs in the stock-kernel boot [U].

## 3. Ordered gate list `ADAM_BOOT` -> `ADAM_READY` (CP image addresses)

Task body (sequencer) `0x1551B4`: `bl 0x62C730`, `bl 0x15B060`, **`bl 0x153E84` (ADAM_BOOT stage, `0x1551C6`)**, `bl 0x629AF2`, a message-drain loop (`0x1551EC..0x1552D2`), **`bl 0x15401C` (Initialize, `0x1552DE`)**, then the receive loop on queue `0x92F00954` (`0x155328`). Error state variable: `0x010BC9EC` (initial 1; each failing step stores its code only while it is 1; success clears it to 0 in `0x1548EC`). The state value after a stall therefore names the failed gate (a read-only watch of `0x010BC9EC` in the CP is a cheap next-run observation).

| Gate | Address | What it does / waits on | State code on failure | Kind |
| --- | --- | --- | --- | --- |
| G0 | `0x153E90` -> `0x628D00` | Resolve three GPIO pin pairs (ids built from the constants `0xF90B0C/0D`, `0xF90B14/15`, `0xF90B12/13`; Ghidra's string labels there are wrong) and configure them | - | model: GPIO |
| G1 | `0x153E94..0x153EB2` | Config byte `0x267475C` (delay) `*0x14` ticks sleep via `0x5E7D7C` after printing `ADAM_DELAY`; zero skips it | - | time |
| G1b | `0x153EBC` | prints `ADAM_BOOT` (level 0, the E9373 hit) | - | log sink |
| G2 | `0x153ED0..0x153F00` | BOOT_ERR pin (struct `+0x10`) must read 1; BOOT_RDY pin (struct `+8`, read by `0x628D10`) must go nonzero within 100 x 1-tick polls | 4 (BOOT_RDY timeout), 5 (BOOT_ERR asserted) | **device: Adam boot GPIOs** |
| G3 | `0x1540A2` | `state < 2` (a G2 failure makes Initialize skip everything and log `OSPI boot failed`, tail `0x15479E`) and backup flag byte `0x01A12471` (`0x62C724`) must not be 1 | 3 ("Backup data is not ready") | state |
| G4 | `0x1540DC/0x1540E8` | Loader package in the CP image at VA `0xC2EA00` (size `0xCE26B0` = 109,448): `FUN_00628F30` checks magic `0xFF00FF00`, load address in `0xFE00000..0xFEFFFFF` | 8 | **static, verified** (header `00ff00ff 0 0x0FEC0000 0x1AB68 1 ...`, size 109,416 + 0x20 <= 109,448) [O] |
| G5 | `0x15410A` (`0x628D24` -> `0x153CD0`) | Transfer loader over OSPI: `clr_flg` (`0x5DD8FC`), OSPI transfer (`0x16294C` or `0x162BE4`, the E9355/E9357 controller), then `twai_flg` (`0x5DE164`, timeout 200000 us) for the completion flag set by the callback `0x153E18` | 9 (transfer), generic `OSPI transfer error` | **device: OSPI DMA completion event** |
| G6 | `0x15411C`, `0x154132` | security register (`0x628D78`), entry address (`0x628DCA`) | 0xA, 0xB | OSPI |
| G7 | `0x15413E..0x1541AA` | backup (loader) to `0xFE0A300` (`0x154166`), boot request (`0x15417A`), backup (app) to `0xFE0A500` (`0x1541AA`) | 0xC, 0xD, 0x12 | OSPI |
| G8 | `0x1541D2` + `0x1541E0` | `/system/adam_app.bin` LoadFile request to queue `0x80BD017A`, **infinite wait for the reply** (`0x62BE40`) | 0x13 (alloc), 0x14 (load) | **AP file service; blocks forever without an AP reply** |
| G9 | `0x1541F4`, `0x1541FE`, `0x15420E` | prints `ADAM_ODL_APP`; allocate the `adam_na.bin` and interchip buffers (DMM messages) | 0x1E | AP DMM service |
| G10 | `0x154218..0x154248` | send the NB LoadFile request (path chosen by byte `0x267475D`); reply is collected later at G15 | 0x1F | AP file service (send) |
| G11 | `0x15434A` loop (`0x628E02`) | Adam `GetRegStatus02` over OSPI until status != `0xFFFFFFFF` (<= 100 x 5 ticks); status must be 0 | 0xE (read), 0x11 (timeout), 0xF (unexpected), 0x10 (status `0xFFFFFFFB`) | **device: Adam loader status register** |
| G12 | `0x1543DC` | prints `ADAM_DRAM_INIT`; app package parse (`0x1543EE`, magic as G4) | 0x15 | package |
| G13 | `0x154408..0x154458` | app transfer (`0x628D40`), entry (`0x628DCA`), trace interface (`0x628E08`), time base (`0x628E0E`, from `0x5F976C`), boot request (`0x628DE6`) | 0x16, 0x17, 0x18, 0x19, 0x1A | OSPI |
| G14 | `0x154464` | **receive the NB LoadFile reply** (`0x159114`); returns 0 on a failed reply | none: **soft gate**, logs "Network Archive ODL transfer failure ignored" and sets `sb = 0` (`0x15454E`); success sets `sb = 1` (`0x15446C`) | AP file service |
| G15 | `0x15455C` | prints `ADAM_ODL_NA` | - | log sink |
| G16 (only if `sb == 1`) | `0x154564..0x15465A` | acquire the NB control interface (`0x62BEBA`), parse/add the archive (`0x62BEDE` -> `0x159324`, header check G-NB), size `<= 0x2800000`, transfer to Adam `0x17800000` (`0x628D5C`), register the wait (`0x62BF32`), `0x62BF4A` | 2, 0x20, 0x21, 0x22, 0x23 | **NB archive bytes** + OSPI |
| G17 | `0x15466C..0x1546B0` | app-boot status poll (`0x628E02`): `<2` counts to 100 x 5 ticks, `2` resets the counter, `3` = booted, other fails | 0x1B (read), 0x1D (timeout), 0x1C (unexpected) | **device: Adam app status register = 3** |
| G18a (`sb == 1`) | `0x1546F2` `FUN_00629462(..., 0x1548ED)` | queue the NB-load request (type 9, via `0x6292E2`); `-1` is failure | 0x24 | CP task TSK_ADAM_DRV |
| G18b | callback `0x1548EC` | on the NB transfer completion (argument word 0 == 0): prints `ADAM_READY` (`0x154914`), `0x010BC9EC = 0`, calls the user callback stored at `0x016C0904` | 0x25 ("NB transfer failed") | completion |
| G18c (`sb == 0`) | `0x154746..0x154760` | **direct call** of `0x1548EC` with a zeroed result (`0x154760`), i.e. `ADAM_READY` without any NB transfer | - | skips G16/G18a |
| G19 | `0x154786` | prints `ADAM_BOOT` (level 1, text from `0xF079CF`), Initialize returns | - | log sink |

**Findings from the list.**
1. [O] `ADAM_READY` is reached by two paths: the NB completion callback (G18a/b, needs the NB archive bytes and the Adam device) or the direct call G18c when the NB file reply failed (soft gate G14). Both require G17 (Adam app status 3).
2. [O] The first hard blocker in a no-AP configuration is G8 (infinite wait for the AP's reply to the `/system/adam_app.bin` LoadFile), and before it G2 (BOOT_RDY pin) and G5 (the OSPI DMA completion event). [I] This matches the E9359 observation of an idle CP without AP input; which of G2, G5, G8 is the actual stop point in the E9373 config D run is [U] (it needs a PC sample, see section 5).
3. [O] The sequencer queue `0x92F00954` producers (E9359) are the later message loop; they are not part of the Initialize gates.

## 4. Log channel `0x8F013A` (E9373)

[O] `0x153F90` (the printer, called with the milestone text for G1b, G9/G12/G15/G19 and `0x1548EC`) allocates a record from pool `0x559190`, formats `%4X %s %s`, sends it with `0xBCFBBC` and then frees it with `0x55928C`. The send's return value is not stored or tested (`0x153FEE..0x153FF6`); the function is `void`. **Verdict (3):** the missing callback on `0x8F013A` only drops text; it does not gate progress. The only dependency is that the pool allocation returns 0 (otherwise the line is skipped, also without effect on flow). It matters for observation (no UART line for `ADAM_*`), not for progress.

## 5. Input or model needed for the next run

Priority order (smallest first); each item names what exists and what does not:

1. **Observation first.** The state variable `0x010BC9EC` and the PC give the failing gate. Use `--cp-pc-sample` windows (log-only) and a read-only dump of `0x010BC9EC`/`0x01A12471`/`0x0267475C..0x02674774` at 150 s on config E; one run names the stop gate (G2, G5, G8 or G11) without any new model.
2. **G8/G9/G10/G14 (AP file service).** The co-sim must make the AP answer LoadFile on queue `0x80BD017A` and DMM allocation messages (qid `0x2A`). Needed inputs (all declared): `/system/adam_app.bin` = nflasha3 `ADAM_APP.BIN` (474,076 B, SHA-256 `436c2426611f9fdfd7fee5c855970994f7938002a57ea381ac8c2dc20be693c6`, E9209 note) and `/usr/data/ai_dict/default/default.nab` = `artifacts/tests/a6700-nb-archive/default.nab` (hash above). The reply path (AP process and message format `0x8041`) is [U]; do not fabricate a reply; first check that the AP QEMU attaches nflasha3 and nflasha15 and which AP process owns the queue.
3. **G2, G11, G17 (Adam device).** No declared input gives the Adam GPIO levels or the Adam status register values (loader status 0, app status 3). They need an explicit opt-in model under the AGENTS rules (no canned status): a three-line contract (BOOT_RDY nonzero after the boot request, status register `0xFFFFFFFF` until the loader runs then 0, app status 2 then 3) with every value labelled [A]. Not in any image [O-neg].
4. **G5 (OSPI DMA completion).** The E9357 OSPI model covers RDSR/RDID/PHY-ready only; the DMA write path (`0x16294C`/`0x162BE4`) and the completion flag `0x153E18` are not modelled [O-neg from E9357 section 5]. Whether the OSPI that the Adam driver uses is the flash the E9357 model answers (`OctalSPI_Adam_*` function names at `0x160074..0x160F7C`) is [U].
5. The NB archive itself is only needed at G16/G18a; without it the soft gate G14 gives `ADAM_READY` through G18c once G17 passes. [I] That makes the NB archive input optional for a first `ADAM_READY`, and the Adam device model (items 3 and 4) the blocker.

## 6. Limits and failures

- Static only; no run in this record, so no gate is observed. All "stops at" statements are [I].
- The ext4 reader is a minimal block-map walker (no extents, no inline data) validated by inode size equal to the archive total and by identical hashes from two independent images; it was not cross-checked against `debugfs` (not installed).
- The nflasha5 copy was not resolved [U]; its container (WBI2) was not parsed.
- The DAT_0267475D writers and the pin identities of G0 are [U].
- First hash printed during the work (6 MB read window) was invalid and is not used; the reported hashes come from the full inode walk and the `default.nab` file.

## Commands

```text
venv/bin/python -m tools.research.ghidra_mcp status --all
venv/bin/python -m tools.research.knowledge_map query ADAM_READY ; ... query 0x1548EC ; ... query default.nab
# ghidra-cp read-only: get_functions(functions=0x15401c,0x1548ec,0x153e84,0x153f90,0x159324,0x62c5a2,0x62be40,0x628f30,0x628e02,0x153cd0,0x62c39c,...; fields=decompiled_code,callers,xrefs); search_strings(adam|ADAM|...)
venv/bin/python -I artifacts/a6700-boot/analysis/notes/m4/2026-12-01_nb_header_scan.py artifacts/firmware/a6700-complete/images/*.bin artifacts/dumps/a6700-live-2026-11-29-full2/*.bin
venv/bin/python -I artifacts/a6700-boot/analysis/notes/m4/2026-12-01_ext4_file_read.py artifacts/firmware/a6700-complete/images/nflasha15.bin 0x17d02 artifacts/tests/a6700-nb-archive/default.nab
```

Claims C1055-C1057 in `docs/map/sources/qemu-a6700.toml`. Supersedes the "NB archive absent" reading of C1013 for the archive source; it does not change C1012.
