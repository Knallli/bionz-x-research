# Pages 0xF3590000 (IDT SA block, INTIDs 0x6C..0x72) and 0xF3591000 (APB RAM sub-page)

Round 3 contract, static analysis only (no emulator run, no camera). Image `cpapp-b.bin`
(SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, VA = file offset + `0x108000`).
Labels: **[O]** observed in disassembly or a recorded run; **[I]** inference; **[U]** unknown.

## (a) Identity and evidence

- **[O]** `0xF3590000` is the **IDT SA register block** (the image's own `dgi_idt_sa_init` / `dgi_idt_sa_conv_phys64_to_mmu`
  strings, E9308 sections 3 to 4; the IDT code logs `IDT_SA_MODE`, `S:A_KickIDTSA` per E9308). `0xF3591000` is the
  adjacent 4 KiB page that the same driver uses as an **APB RAM** staging area (`idt_face_*_SetApbRam*Setting`
  `memcpy` to `0xF3591100`, E9308 section 4; 2 KiB word array cleared by `0x00798B2C`).
- **[O]** Seven interrupt sources, INTIDs `0x6C..0x72`, each served by a 16-byte **ack-by-writeback stub** (below). The
  stubs live in `0x00798944..0x007989EA`; the actual handlers are installed at run time into seven RAM pointer slots.
- Evidence: E9308, E9510 item 4, E9522, census `cpmap_query page:0xf3590000` / `page:0xf3591000`, the disassembly cited.

## (b) Current model status

- **[O]** Unmodelled. `cp_aif_family_bases` in `sony-a6700-cp.c` lists `0xF3580000` and `0xF3582000` among its nine pages;
  neither `0xF3590000` nor `0xF3591000` appears in `emulators/qemu-a6700/hw` (source grep). First touch goes to the
  catch-all `cp.unmapped` (fail-closed stop; with `mmio-stop off` reads give 0 and writes are dropped).
- **[O]** E9308 recorded that no `IDT` line appears before the 7B fault in the co-sim run, i.e. nothing touched the
  page in any recorded run (E9350 mmio-trace: not touched in 35.2 s). The page is first reached when the installer
  below runs; its static reach is from `task:0x9a` (entry `0x004AAF3C`, depth 3, reach-summary) and from the seven ISR roots.

## (c) Register table: page 0xF3590000 (all 4-byte words)

The unit has a control bank at `+0x000..+0x16C` and **seven interrupt banks** with the pattern
`status` at `X04` and `mask/control` at `X08` (X = `0x100, 0x140, 0x200, 0x300, 0x400, 0x500, 0x600`).

| Offset | Access | Bits and constants | Meaning | Accessors | Label |
| --- | --- | --- | --- | --- | --- |
| `+0x000` | RMW | bit 0 set | SA control enable | `0x00277964` (`dgi_idt_sa_init`) | [O], E9308 |
| `+0x004` | RMW | bit 0 cleared at entry, set at exit | SA enable | `0x00277964` | [O] |
| `+0x008` | W | `0x80000000` | constant written by init | `0x00277964` | [O] value, [U] meaning |
| `+0x030` | W | low word of translated address (table `0xCD07E0`, E9308 3.2) | SA address register | `0x00277964` | [O] |
| `+0x060` | RMW | bits 1:0 := high word bits 1:0 | address bits 33:32 | `0x00277964` | [O] |
| `+0x00C` | W | `1` (`0x007984B4`), `0x10000` (`0x007984C4`), `2` (`0x00798B08`), `4` (`0x00798B14` and `0x00798C12`), `8` (`0x00798C2A`), `0x10` (`0x00798C42`); stores at `0x007984C0`, `0x007984D2`, `0x00798B10`, `0x00798B1C`, `0x00798C1A`, `0x00798C32`, `0x00798C4A` | **command register**: bit 0 = start job A, bit 16 = start job B, bits 1, 2, 3, 4 = other commands ([U] meaning); each start first stores a job address in `+0x110` (A, from `0x007984B4`) or `+0x150` (B, from `0x007984C4`) | `0x007984B4` (callers `0x00272B7E`, `0x00272CBE`, `0x00272DA0`, `0x00273AC0`, `0x002746E2`, `0x00274A74`, `0x00274D16`, `0x00275048`, `0x002752DE`), `0x007984C4` (caller `0x002742FE`), `0x00798B08` (`0x00797ACE`), `0x00798B14` (`0x00797AD2`); callers of `0x00798C12/2A/42` not traced here [U] | [O] values, [I] meaning |
| `+0x110` | W | job A argument; cleared to 0 by `0x00798498` | job A address word | `0x007984B4`, `0x00798498` | [O] |
| `+0x150` | W | job B argument; cleared to 0 by `0x007984A6` | job B address word | `0x007984C4`, `0x007984A6` | [O] |
| `+0x080` | R | bit 2 tested (`0x00798BFA`, caller `0x00797AEE`) and whole word (`0x00798C08`) | status word [U] | getters | [O] access, [U] meaning |
| `+0x084` | R | whole word (`0x00798BE4`, caller `0x00271D50`) | status word [U] | getter | [O] |

Every getter below is a 4-instruction leaf (`movw`/`movs`, `movt #0xF359`, `ldr r0,[r0]`, `bx lr`; `0x00798BFA` adds a `ubfx`). Each register has its **own** load site; the sites of one offset are not valid for another offset.

| Offset | Getter function (load site) | Label |
| --- | --- | --- |
| `+0x120` | `0x007984D6` (`0x007984DE`), `0x00798B54` (`0x00798B5C`) | [O] |
| `+0x124` | `0x00798B60` (`0x00798B68`) | [O] |
| `+0x128` | `0x007984E2` (`0x007984EA`), `0x00798B6C` (`0x00798B74`) | [O] |
| `+0x12C` | `0x00798B78` (`0x00798B80`) | [O] |
| `+0x160` | `0x00798B84` (`0x00798B8C`) | [O] |
| `+0x164` | `0x007984EE` (`0x007984F6`), `0x00798B90` (`0x00798B98`) | [O] |
| `+0x168` | `0x00798B9C` (`0x00798BA4`) | [O] |
| `+0x16C` | `0x00798BA8` (`0x00798BB0`) | [O] |
| `+0x220` | `0x00798AF0` (`0x00798AF8`), `0x00798BB4` (`0x00798BBC`) | [O] |
| `+0x224` | `0x00798BC0` (`0x00798BC8`) | [O] |
| `+0x320` | `0x00798BCC` (`0x00798BD4`) | [O] |
| `+0x324` | `0x00798AFC` (`0x00798B04`), `0x00798BD8` (`0x00798BE0`) | [O] |
| `+0x380` | `0x00798BEE` (`0x00798BF6`) | [O] |
| `+0x510` | `0x00798C5A` (`0x00798C62`) read; `0x00798C4E` (`0x00798C56`) writes it | [O] |
| `+0x520` | `0x00798C66` (`0x00798C6E`) | [O] (r4: getter `movw #0x520` + `ldr r0,[r0]`; not listed before) |

The `+0x120..+0x12C` words are [I] job A results and `+0x160..+0x16C` job B results (by the `+0x110`/`+0x150` pairing); `+0x220`, `+0x224`, `+0x320`, `+0x324`, `+0x380` are [U] per-bank words. No getter result is tested by a poll. Additional write-only registers seen in the same getter/setter block: `+0x310` (`0x00798C1E`, store at `0x00798C26`), `+0x410` (`0x00798C36`, `0x00798C3E`), `+0x510` (`0x00798C4E`, `0x00798C56`), all storing the argument (variable) [O]; the page contains further registers that this table does not enumerate (census: 41 registers).

### Interrupt banks (the seven stubs)

Stub shape [O] (all seven identical): `ldr r0,[status]; str r0,[status]; ldr r1,[slot]; bx r1`, i.e. the status word is
read, **written back unchanged** (write-1-to-clear acknowledge, [I] W1C: the writeback of the read value is the only ack the
code performs), then control is passed to the handler pointer held in a RAM slot with `r0` = the status value.

| INTID | Stub | Status reg | Mask reg | RAM slot | Setter | Handler installed by `0x008552E8` | Label |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `0x6C` | `0x00798944` | `+0x104` | `+0x108` | `0x0170B2CC` | `0x007989EC` | `0x00855170`: `r1 = r0; r0 = 0x19; b 0x522370` (forwards status to a generic service) | [O] |
| `0x6D` | `0x0079895C` | `+0x144` | `+0x148` | `0x0170B2D0` | `0x007989F8` | `0x00855178`: calls `0x007976D8` (4-bit completion of the APB slot words `F35914F0..FC`); when it returns 0 (`cbnz r0` at `0x00855184` skips otherwise) it posts a message to the object `0x017B1188` via `0x00503F14` ([I] the 0 return means not all slots complete) | [O] |
| `0x6E` | `0x00798974` | `+0x204` | `+0x208` | `0x0170B2D4` | `0x00798A04` | `0x008551B8`: calls the callbacks held at `0x017B11A8`/`+4` (clears them after the call), posts to `0x017B1188` | [O] |
| `0x6F` | `0x0079898C` | `+0x304` | `+0x308` | `0x0170B2D8` | `0x00798A10` | `0x00855200`: same shape, only when `r0 == 1` (callbacks `0x017B11A8+8/+0xC`) | [O] |
| `0x70` | `0x007989A4` | `+0x404` | `+0x408` | `0x0170B2DC` | `0x00798A1C` | `0x0085528C`: `0x005DD6B4(0x19, status)` | [O] |
| `0x71` | `0x007989BC` | `+0x504` | `+0x508` | `0x0170B2E0` | `0x00798A28` | `0x008552A4`: callbacks `0x017B11A8+0x10/+0x14` | [O] |
| `0x72` | `0x007989D4` | `+0x604` | `+0x608` | `0x0170B2E4` | `0x00798A34` | `0x008552E6`: `bx lr` (empty handler) | [O] |

Mask writers: `+0x108` by `0x00798A4C` (caller `0x002746B8` writes `0xFF`), `+0x148` by `0x00798A58` (callers `0x002746BE`,
`0x0027527C`), `+0x144` by `0x00798A40` (caller `0x002746B2`; a status write, i.e. clear). The remaining banks are written
only by init.

## (d) Access sequences in CP code order

1. **Installer `0x008552E8`** (entered by `b.w` from `0x002F9508`, the tail of a larger function whose start is not in the
   census; the function is not reached statically from boot lists 1/2 [O, reach: not reached statically from any root]):
   stores the seven handler addresses into the slots (`0x007989EC`, `F8`, `0x798A04`, `10`, `1C`, `28`, `34`), calls the
   bank init `0x00798A94`, then enables INTNO `0x6C..0x71` through `0x005D8C0C` (ARM, called with `blx`) and `0x72` through
   a tail call `0x005223A0`.
2. **Bank init `0x00798A94`**: status registers `+0x104`, `+0x144`, `+0x204`, `+0x304`, `+0x404`, `+0x504`, `+0x604` :=
   `0xFF` (clear all, [I]); then mask registers `+0x108`, `+0x148`, `+0x208`, `+0x308`, `+0x408`, `+0x508`, `+0x608` := 0
   (masked); no other word is stored by the init.
3. **SA init `0x00277964`** (`dgi_idt_sa_init`, no direct caller found, E9308 Q2): `+0x004` bit 0 cleared, `+0x000` bit 0
   set, `+0x008 = 0x80000000`, address table lookup, `+0x030`, `+0x060` bits 1:0, `+0x004` bit 0 set.
4. **Job start** `0x007984B4` / `0x007984C4`: store address into `+0x110` / `+0x150`, write the command word `+0x00C`.
5. **Runtime**: the seven ISRs above; the APB RAM page writes by the IDT face code (section below).

## (e) Polls and waits

- **None** [O]: the census has 0 poll candidates on `0xF3590000` and 0 on `0xF3591000`. The getters return the raw word and no
  loop tests them. The unbounded loops of the neighbouring PRC0 unit are on `0xF35A....` (see its contracts).
- Consequence of plain-storage read-back: every status read returns what was written (the init `0xFF` stays set), so with
  plain storage the **ISR stubs would see `0xFF`** and forward it to the handlers (only relevant if an IRQ is raised).

## (f) IRQ sources

INTIDs `0x6C..0x72` (table above). **[O]** Acknowledge = write the read value back to the status word. **[I]** level or edge
type and the bit meanings of each status word are [U]; the handler for `0x6D` shows that its low four bits are four
independent completions (slot `i` = bit `i` of `F35914F0 + 4*i`). No enabling write to the mask words is visible except
the `0xFF` stores by the callers listed above, so the sources are enabled by those callers, not by the installer.

## (g) Minimal model spec (opt-in, fail-closed)

Proposed opt-in `cp-idt-sa` (4 KiB at `0xF3590000` plus 4 KiB at `0xF3591000`, default off, unmapped otherwise):

1. `0xF3591000` page: **plain storage**, reset 0, word access (it is RAM written and read back by the CP: slot words
   `+0x4F0..+0x4FC`, `+0x06C`, `+0x050..+0x074`, `+0x080/+0x084`, `+0x100..`, `+0x540`, and a 512-word array from `+0x000`).
2. `0xF3590000` page: plain storage for `+0x000..+0x16C` with these rules: status words
   (`+0x104`, `+0x144`, `+0x204`, `+0x304`, `+0x404`, `+0x504`, `+0x604`) are **write-1-to-clear**; reset value 0; mask words
   are storage. IRQ line `n` = `(status & mask) != 0`; default no source raises it.
3. No engine: `+0x00C` writes only store; results (`+0x120..`) read 0. Never raise INTIDs `0x6C..0x72` by default: the status payload
   and the APB slot words they act on are not modelled, and handler `0x00855178` posts to the CAM object `0x017B1188` via `0x00503F14`. That
   object is started by `0x00855164` -> `0x00B27816` (call at `0x002F9484`, E9309 / E9301 11.4), so a consumer exists after that point;
   whether it is running when a modelled IRQ would fire is [U].
4. Not modelled: the SA address translation, jobs, result words, the meaning of `+0x080/+0x084`.

## (h) Open questions and needs-runtime probes

- Probe 1: page `0xF3590000`, register `+0x144`, expected: status bits clear on write-back after a job completion; CP code
  `0x0079895C`, handler `0x00855178` (decides rule 2).
- Probe 2: page `0xF3590000`, register `+0x080`, expected value around a started job (bit 2); CP code `0x00798BFA`.
- Which function encloses `0x002F9508` and when it runs [U]. Which task runs `0x007984B4` callers (`0x0027xxxx`) [U].
- The mask-enable value for the seven banks and the bit meanings of each status word [U].
