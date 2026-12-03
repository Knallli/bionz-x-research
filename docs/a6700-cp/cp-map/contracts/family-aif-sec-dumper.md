# Family AIF-SEC-DUMPER: pages 0xF3822000, 0xF3832000, 0xF3922000, 0xF3932000

Worker c4h-aif-b, retry r4, static analysis only. Labels: **[O]** observed in disassembly; **[I]** inference; **[U]** unknown.
Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (VA = file offset + `0x108000`).

Status: **DECODED.** All accesses to these four pages in the decoded code are reads from one debug-dump function,
`0x0025DB90`, with literal bases, plus one read through a pointer argument (section c, `0x0049699E` -> `0x00AFE89A`). The
census has 0 writes on these pages. The model needs plain storage only. Field meanings beyond the first block are [U].
CONTRACT is withheld: the caller of the dump function is not identified.

## Instance table

| Page | Model status (read only) | Census registers | Writes seen | State |
| --- | --- | --- | --- | --- | --- |
| `0xF3822000` (CAM L1 port page, E9237 section 2) | **opt-in** `cp-aif-family=2` (plain 4 KiB; `sony-a6700-cp.c` family list) | 26 | 0 | DECODED |
| `0xF3832000` (CAM L2 port page) | **opt-in** `cp-aif-family=5` | 25 | 0 | DECODED |
| `0xF3922000` (CAM1 copy of L1) | **opt-in** `cp-aif-family=3` | 25 | 0 | DECODED |
| `0xF3932000` (CAM1 copy of L2) | **opt-in** `cp-aif-family=6` | 25 | 0 | DECODED |

The page list of the reader (`0x0025DB90`) also covers `0xF3411000`, `0xF3511000`, `0xF3580000`, `0xF3582000`, `0xF3A2E000`,
`0xF3A2F000`, `0xF3A58000`, `0xF3C11000`, `0xF3C24000`, `0xF3C32000`, `0xF3C80000` and `0xF40A0000` (not assigned here).

## (a) Identity and evidence

- **[O]** `0x0025DB90` (1279 Thumb instructions, `0x0025DB90..0x0025ECFC`) is a debug logger. It reads a block of port
  words for each port page, gates the block on a word of the flag page, and passes the values to the CP log function
  `0x00B287B4` with a format string (not reproduced).
- **[O]** The log fields are named in the format string; the field-to-register mapping in (c) follows the argument order
  of the call (see (c) and the disassembly sites). The format labels are used here as labels only.
- The same family appears in the AIC port table of E9237 section 2 and the TDL group AIF pages of E9264 (cited from
  `knowledge_map` text).

## (b) Current model status

- **[O]** `sony-a6700-cp.c` maps these four pages as plain storage when `cp-aif-family` reaches their list index
  (`cp_aif_family_bases`: index 1 `0xF3822000`, index 2 `0xF3922000`, index 4 `0xF3832000`, index 5 `0xF3932000`; E9257).
  Without the flag they are unmapped (fail-closed).
- **[O]** Measured: the E9257 family sequence maps these pages one at a time; no stop is recorded at these addresses in the
  reach of boot list 1/2.

## (c) Register table

Width 4 bytes. Read-only. The log block is for the first port of the page (base `page + 0x200`). Offsets are the page offsets
from the census (per page, the same offsets). Each row cites the load instruction(s).

| Offset | Width | R/W | Load sites (ldr) | Log argument (argument order at the call) | Meaning | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x200` | 4 | R (x2 in block) | `0x0025DD20` (F3822200), `0x0025DD22` | `en` = bit 0; `dst` = value shifted right by 8 (`lsrs r3,r1,#8`) | enable (bit 0) and destination field (bits 31:8) | [O] reads and arg order; [I] names |
| `+0x204` | 4 | R (x2) | `0x0025DD1C` (gate, `ldr r0,[r5,#4]` then `cbz`), `0x0025DD24` | gate; `run` = bit 31 (`lsrs r2,r2,#31`) | run status (bit 31) | [O] gate and bit; [I] meaning |
| `+0x210` | 4 | R | `0x0025DD26` (`ldr r3,[r5,#0x10]`) | `cuAdrs` (address field, full word) | address (log label) | [O] arg order; [I] meaning |
| `+0x224` | 4 | R | `0x0025DD28` (`ldr r6,[r5,#0x24]`) | size field (full word) | transfer size [I] | [O] arg order; [I] meaning |
| `+0x22C` | 4 | R | `0x0025DD2A` (`ldr r4,[r5,#0x2c]`) | loop field (full word) | loop count [I] | [O] arg order; [I] meaning |
| `+0x280`, `+0x284` | 4 | R (x2) | other words read by the same function (block not decoded) | [U] | [O] reads |
| `+0x290`, `+0x2A4`, `+0x2AC` | 4 | R | other words read by the same function | [U] | [O] reads |
| `+0x300`, `+0x304`, `+0x310`, `+0x324`, `+0x32C` | 4 | R | other words read by the same function | [U] | [O] reads |
| `+0x380`, `+0x384`, `+0x390`, `+0x3A4`, `+0x3AC` | 4 | R | other words read by the same function | [U] | [O] reads |
| `+0x400`, `+0x404`, `+0x410`, `+0x424`, `+0x42C` (page 0xF3822000 and 0xF3922000); `+0x480`, `+0x484`, `+0x490`, `+0x4A4`, `+0x4AC` (page 0xF3832000 and 0xF3932000) | 4 | R | other words read by the same function | [U] | [O] reads |

Block bases (all [O]): `0xF3822000`: `r5 = 0xF3822200` (`movw r5,#0x2200; movt r5,#0xF382` at `0x0025DD14..0x0025DD18`).
`0xF3832000`: `r5 + 0x10000` (`ldr r0,[r5,r0]` at `0x0025DE4A`, r0 = `0x10000`, `r5 = 0xF3822200`, so `0xF3832200`). `0xF3922000`
and `0xF3932000`: the same block form at the sites in the census (`0x0025E078` for `0xF3922200`; `0x0025E1B6` for `0xF3932200`
via `0xF3922200 + 0x10000`).

The `+0x200`-block reads are the decoded part. The other offsets are read by the same function, but their block
structure is not decoded. Full read-site list per register: `artifacts/analysis/cpmap/scratch_r4/sec_sites.json` (all 101 keys, each with
one or two `0x0025DB90` sites).

Argument order of the `+0x200` block (`0x0025DD14..0x0025DD6E`, page `0xF3822000`):
`[sp+0]` = `run` (`+0x204` bit 31), `[sp+4]` = `+0x210`, `[sp+8]` = `+0x224`, `[sp+0xC]` = `+0x22C`; registers `r1`
(name pointer), `r2` = `en`, `r3` = `dst`. [O]

### c2. Pointer-argument read (not a literal base)

| Access | Function (VA) | Sites | Meaning | Label |
| --- | --- | --- | --- | --- |
| `F3832380 .. F383239C` (8 words, `+0x380..+0x39C` of `0xF3832000`) | `0x00AFE89A`, called from `0x0049699E..0x004969A8` with `r0 = r4 = 0xF3832380` | ldr `0x00AFE8AE` (`[r4]`), `0x00AFE8B0` (`[r4,#4]`), `0x00AFE8B4` (`[r4,#8]`), `0x00AFE8B8` (`[r4,#0xC]`), `0x00AFE8BA` (`[r4,#0x10]`), `0x00AFE8BC` (`[r4,#0x14]`), `0x00AFE8BE` (`[r4,#0x18]`), `0x00AFE8C0` (`[r4,#0x1C]`) | copies a 0x20-byte block into a stack frame; the caller `0x0049699E` runs after `0x00B28824` [U] | [O] reads; [U] caller purpose |

This access is outside the literal census of these pages (it is not a `movw/movt` base at the read site).

## (d) Access sequences in CP code order

1. **`0x0025DB90`** is one function that reads all four pages in blocks. Its prologue sets `r8 = 0xF3411300`
   (`movw r8,#0x1300; movt r8,#0xF341` at `0x0025DB9A..0x0025DB9E`) and reads the gate word **`0xF3411304`**
   (`ldr.w r0,[r8,#4]` at `0x0025DBA2`); if that word is 0 the function branches to `0x0025DC60`. The same function also
   reads `0xF3411300` (`0x0025DBAA`, `0x0025DBAE`), `0xF3411304` again (`0x0025DBB2`, bit 31 at `0x0025DBC2`),
   `0xF3411310` (`0x0025DBB6`), `0xF3411324` (`0x0025DBBA`) and `0xF341132C` (`0x0025DBBE`), then calls `0x00B287B4`.
   For `0xF3822000` the block base is `r5 = 0xF3822200` (`movw r5,#0x2200; movt r5,#0xF382` at `0x0025DD14..18`); the
   same pattern at `0xF3832200`, `0xF3922200`, `0xF3932200` (sites `0x0025DE4A..`, `0x0025E078..`, `0x0025E1B6..`). [O]
2. Per block: read `+0x200`, `+0x204` (gate), `+0x210`, `+0x224`, `+0x22C`; call the log function. No write, no branch
   that waits on a device value.

Reach: `0x0025DB90` is not reached statically from any root [census]. The callers and the task that runs the dump are **[U]**.

## (e) Polls and waits

- **None.** The census "0 poll candidates" is correct for all four pages. The `+0x204` gate is a value test on a word
  that is read once per block; it does not loop.

## (f) IRQ sources

None identified. No interrupt is raised or acknowledged by these reads.

## (g) Minimal model spec (opt-in, fail-closed)

- Map each page as plain 4 KiB storage, reset 0 (already the `cp-aif-family` behaviour).
- Reads return 0 until written (reset 0). With reset 0, the flag word `0xF3411304` is 0, the `+0x204` gate is false and the
  block log is skipped, which is the expected no-dump state. No side effect of any read.
- The flag page `0xF3411000` (`0xF3411304`) is an RdcL0 page of `cp-rdcl0-groups`; a plain-storage model of it must keep
  `0xF3411304` at 0 unless the dump is intended to run.
- Unmodelled: the log output itself (`0x00B287B4` is not modelled); the register meanings beyond the `+0x200` block.

## (h) Open questions and probes

1. **[U]** The callers of `0x0025DB90` and the task that runs it: not identified (`reach` census: not reached statically).
2. **Probe p4 (needs-runtime, optional).** Page `0xF3822000`, register `+0x204` bit 31, expected: read 0 with the port
   idle, 1 during a transfer; CP code `0x0025DD1C..0x0025DD26`. Only needed if the dump runs and its output matters.
3. **[U]** Meaning of the second and later blocks (`+0x280`..`+0x4AC`).
4. **[U]** The `0x00AFE89A` caller `0x0049699E` (purpose of the `0xF3832380` block copy) and the meaning of the `0xF3411300`
   words (`+0x000`, `+0x010`, `+0x024`, `+0x02C`) read by the dump gate.
