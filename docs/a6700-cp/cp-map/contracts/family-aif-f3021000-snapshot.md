# Family AIF-F3021000-SNAPSHOT: page 0xF3021000 (read-only snapshot words)

Worker c4h-aif-b, static analysis only. Labels: **[O]** observed in disassembly; **[I]** inference; **[U]** unknown.
Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (VA = file offset + `0x108000`).

Status: **CONTRACT.** Read-only: ten words read by two literal-base functions, with no write, no loop and no poll.

## Instance table

| Page | Model status (read only) | Census keys | Accessors | State |
| --- | --- | --- | --- | --- |
| `0xF3021000` | unmapped (`cp.unmapped`, fail-closed at first touch) | `+0xB80`, `+0xB84`, `+0xB88`, `+0xB8C`, `+0xB90`, `+0xB94`, `+0xB98`, `+0xB9C`, `+0xBA0`, `+0xBA4` (all DECODED) | `0x0079845C`, `0x00798476` | CONTRACT |

## (a) Identity and evidence

- **[O]** `0x0079845C` copies four words from `0xF3021B80` (`movw r1,#0x1B80; movt r1,#0xF302`) into a caller structure.
- **[O]** `0x00798476` copies six words from `0xF3021B90` (`movw r1,#0x1B90; movt r1,#0xF302`) into the same kind of
  structure.
- **[I]** A status/configuration snapshot of the AIF unit at `0xF3021000`. Block identity: no E-record names it.
  The census classifies the page in the AIF block (E9228 range).

## (b) Current model status

- **[O]** No mapping in `sony-a6700-cp.c` for `0xF3021000`. First touch is a read at `0x00798464`, fail-closed.

## (c) Register table

Width: `ldr` 4 bytes; stores into the structure use the width shown.

| Offset | Read at (VA) | Stored as (structure) | Meaning | Label |
| --- | --- | --- | --- | --- |
| `+0xB80` | `0x00798464` | 16-bit (`strh [r0]`) | snapshot word 0, low half | [O] |
| `+0xB84` | `0x00798468` | 16-bit (`strh [r0,#2]`) | snapshot word 1, low half | [O] |
| `+0xB88` | `0x0079846C` | 32-bit (`str [r0,#4]`) | snapshot word 2 | [O] |
| `+0xB8C` | `0x00798470` | 16-bit (`strh [r0,#8]`) | snapshot word 3, low half | [O] |
| `+0xB90` | `0x0079847E` | 16-bit (`strh [r0]`) | snapshot word 4, low half (second function) | [O] |
| `+0xB94` | `0x00798482` | 32-bit (`str [r0,#4]`) | snapshot word 5 | [O] |
| `+0xB98` | `0x00798486` | 32-bit (`str [r0,#8]`) | snapshot word 6 | [O] |
| `+0xB9C` | `0x0079848A` | 16-bit (`strh [r0,#0xC]`) | snapshot word 7, low half | [O] |
| `+0xBA0` | `0x0079848E` | 32-bit | snapshot word 8 | [O] |
| `+0xBA4` | `0x00798492` | 32-bit | snapshot word 9 | [O] |

The census masks (per the DECODED records: `0x0000FFFF` for halfword words, `0xFFFFFFFF` for word words) are consistent
with the store widths above. Field meanings: **[U]**.

## (d) Access sequences in CP code order

1. `0x0079845C(dst)`: reads `+0xB80`, `+0xB84`, `+0xB88`, `+0xB8C`, stores each to `dst`.
2. `0x00798476(dst)`: reads `+0xB90`, `+0xB94`, `+0xB98`, `+0xB9C`, `+0xBA0`, `+0xBA4`, stores each to `dst`.

Reach: not reached statically from any root (census). **[U]** callers.

## (e) Polls and waits

- **None.** Straight-line reads only.

## (f) IRQ sources

None identified.

## (g) Minimal model spec (opt-in, fail-closed)

- Map `0xF3021000` as plain 4 KiB storage, reset 0, word access. Reads return the last value written (reset 0).
- No side effect.

## (h) Open questions

1. **[U]** Meaning of the ten words. Callers of `0x0079845C` and `0x00798476` not identified.
