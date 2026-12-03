# Family AIF-F3581000-DUMPER: page 0xF3581000 (debug-dump reads, G9 FOPD group)

Worker c4h-aif-b, static analysis only. Labels: **[O]** observed in disassembly; **[I]** inference; **[U]** unknown.
Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (VA = file offset + `0x108000`).

Status: **DECODED, not CONTRACT.** All accesses are reads from one debug-dump function (`0x00766434`). The dump also reads a
block sweep whose base is computed, so the census does not list all of its offsets (section h1); and the same function reads
words of the neighbouring page `0xF3580000` (not assigned here).

## Instance table

| Page | Model status (read only) | Census keys | State |
| --- | --- | --- | --- |
| `0xF3581000` | unmapped (`cp.unmapped`; `cp_aif_family` has `0xF3580000` and `0xF3582000` but not `0xF3581000`) | `+0x400`, `+0x410`, `+0x418`, `+0x41C`, `+0x420` (all LOCATED) | DECODED |

## (a) Identity and evidence

- **[O]** `0x00766434` (a debug logger; 3 + 4 loops, one log call `0x00B287B4` per block) reads the words below and passes
  them to the log function. Its format string is not reproduced.
- **[I]** Block identity: the G9 FOPD read group (E9228 range; `cp_aif_family` lists `0xF3580000`/`0xF3582000` as the
  G9_FOPD read/write pages, the comment in `sony-a6700-cp.c` around line 226 "G9_FOPD read page").

## (b) Current model status

- **[O]** Unmapped. First touch: read at `0x0076644E`, fail-closed.

## (c) Register table (page 0xF3581000)

Width 4 bytes, all reads.

| Offset | Read at (VA) | Log argument position | Meaning | Label |
| --- | --- | --- | --- | --- |
| `+0x400` | `0x0076644E` | `r1` (value) | word 0 of the G9 block [U] | [O] read; [I] role |
| `+0x410` | `0x00766450`, `0x00766452` | `r0`, `r3` (`lsrs r3,r3,#0x10` -> upper half printed) | word with a 16-bit field (upper half) | [O] read and field; [U] meaning |
| `+0x418` | `0x00766454` | `r2` (stack) | word [U] | [O] read |
| `+0x41C` | `0x00766456` | `r5` (stack) | word [U] | [O] read |
| `+0x420` | `0x00766458` | `r6` (stack) | word [U] | [O] read |
| `+0x200`, `+0x204`, `+0x210`, `+0x224`, `+0x22C` (plus `+0x80`, `+0x100`, `+0x180` block offsets) | sweep at `0x007664FC..0x0076651E` (`r6 = 0, 0x80, 0x100, 0x180`) | `r1`, `r3`, `r2`, `r4`, `r0` | block sweep: the same five offsets as the `0xF3822000` dump block, four blocks | [O] offsets from the code; [I] block role |

The sweep offsets come from `r0 = 0xF3581224 + r6` with the displacements `-0x24`, `-0x20`, `-0x14`, `+0x0` (via `r6`) and
`+0x8` (`0x0076650C`). So the sweep reads `0xF3581200+r6`, `0xF3581204+r6`, `0xF3581210+r6`, `0xF3581224+r6` and
`0xF358122C+r6` [O].

Words of the neighbouring page `0xF3580000` read by the same function (not assigned here): `0xF3580D00`, `0xF3580D10`,
`0xF3580D18`, `0xF3580D1C`, `0xF3580D20`, each plus `r6` (`0x000`, `0x100`, `0x200`) [O].

Field semantics: **[U]**; the code tests no bit.

## (d) Access sequences in CP code order

1. Block 1 (`0x00766434..0x0076646C`): reads `+0x400`, `+0x410` (twice), `+0x418`, `+0x41C`, `+0x420`; calls the log
   function. [O]
2. Loop A (`0x00766494..0x007664E2`, `r6 = 0, 0x100, 0x200`): reads `F3580D00/10/18/1C/20 + r6`; logs. [O]
3. Loop B (`0x007664F8..0x0076652A`, `r6 = 0, 0x80, 0x100, 0x180`): reads the five sweep offsets per block; logs. [O]

Reach: not reached statically from any root (census). **[U]** callers.

## (e) Polls and waits

- **None.** Both loops are counted (`cmp #0x300` and `cmp #0x200`) and read once per iteration; no exit depends on a
  device value. The census "0 poll candidates" is correct.

## (f) IRQ sources

None identified.

## (g) Minimal model spec (opt-in, fail-closed)

- Map `0xF3581000` as plain 4 KiB storage, reset 0, word access (reads return 0 until written).
- Reads of `0xF3580000..0xF3580FFF` belong to the neighbouring family; leave that page to its own contract.
- Unmodelled: the log output; field meanings.

## (h) Open questions

1. **Census gap.** The sweep reads (`+0x200`..`+0x22C`, `+0x80`..`+0x1AC` blocks) and the neighbouring-page reads are
   computed-base accesses. They are not in the census register list of `0xF3581000` and must be added or confirmed by the
   census owner.
2. **[U]** Callers of `0x00766434` and the task that runs it.
3. **[U]** Meaning of all words (no bit test is present in the code).
