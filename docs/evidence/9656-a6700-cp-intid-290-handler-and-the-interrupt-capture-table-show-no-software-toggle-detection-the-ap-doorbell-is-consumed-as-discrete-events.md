# E9656 - CP INTID 290 handler and the interrupt capture table: no software toggle detection; the AP doorbell is consumed as discrete events

- **Frontier id:** F31 (row F31-H7, the AP-to-CP doorbell line contract). Continues E9647 (C9306) and the F31-H7 discriminator.
- **Date:** 2026-12-09. **Scope:** static work only (typed Ghidra on the CP server 8091, read-only; Capstone Thumb decode of the handler; offline byte scans of the pinned image). No simulator run, no camera, USB, SD, `/dev/mem`, firmware write, or tracked-file edit beyond this record, the claim map, the annotation ledger and the frontier table.
- **Labels:** [O] observed (a disassembly, a decode, a byte scan); [I] inference; [U] unknown.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (Ghidra address = file offset + `0x108000`). All addresses below are Ghidra addresses.

> **Corrected in part (E9663, 2026-12-10).** The table at `0xCF5DA8` has 123 entries (not 44) with ids `0x100..0x501`, and it is the functional id-dispatch table of task `0x1BBDD8` (queue `0x92840747`, walker `0x68755E`), not only a capture table; this record decoded the first 44 entries. The handler-shape finding stands, but "no software toggle detection" is established for the handler layer only: the layer that produces the `{id, payload}` messages is not in the application image, so F31-H7 stays open (claim C9319 retracts C9312).

## 1. The interrupt handler table at `0xCF5DA8` [O]

A 44-entry table at `0xCF5DA8 .. 0xCF5F08` of `{intid u32, handler thumb u32}` pairs, INTIDs `0x100 .. 0x168`:

```
0x100->0x686226  0x102->0x6862EE  0x103->0x68630E  0x132->0x686336  0x133->0x686354
0x104->0x1BC90C  0x106->0x1BCA84  0x107->0x1BCB1C  0x108->0x1BCBB4  0x109->0x1BCC48
0x111->0x1BDC6C  0x112->0x1BDC04  0x110->0x686374  0x11E->0x1BCCE0  0x121->0x686392
0x10A->0x1BCA84  0x15D->0x1BCA84  0x11F->0x686A74  0x120->0x686ACE  0x11C->0x686BD4
0x114->0x686C3E  0x115->0x686CC6  0x11D->0x686D14  0x122->0x1BDE14  0x113->0x686DEA
0x123->0x686E0A  0x125->0x1BDE7C  0x126->0x1BDED0  0x117->0x686F0C  0x116->0x686EE8
0x128->0x686F2C  0x12A->0x686F72  0x12B->0x686F92  0x12C->0x686FB2  0x12E->0x686B20
0x12F->0x686B60  0x135->0x686B9A  0x137->0x6870C8  0x163->0x687108  0x134->0x68714E
0x15F->0x1BE324  0x166->0x687196  0x167->0x68720E  0x168->0x68722E
```

**INTID 0x122 (290) maps to handler `0x1BDE14`.** No direct pointer reference to the table base was found in the image (the only nearby word hits are string-pointer-directory coincidences), so the table is reached by computed access or from a structure whose base is not a literal [U].

## 2. Uniform handler shape [O]

Every handler in the table has the same shape (verified on `0x686226`, `0x6862EE`, `0x686374`, `0x1BC90C`, `0x1BDC6C`, `0x1BDE14`, `0x1BDE7C`):

1. Read frame byte(s) from the interrupt context passed in `r0` (`[r0+8]`, `[r0+9]`, `[r0+0xA]`, ... depending on the entry).
2. Build the base `0x01FF2298` (`movw rX, #0x2298` + `movt rX, #0x1FF`) and store the bytes to per-interrupt capture registers inside that block (offsets `+0xC/+0x10/+0x14`, `+0x40/+0x44`, `+0x68`, `+0x18C/+0x190`, `+0x19C`, `+0x1F4..+0x200`, `+0x2FC`, `+0x5C0`, ...).
3. Call `FUN_0069A4CE` -> `FUN_0069A4EA`, which builds a category-`0x284` event message (type 2, 0x2C bytes: type, category, two zero words, an 8-byte timestamp via `thunk_FUN_005F976C`, then 12 bytes of payload) and posts it to the queue/pool object `DAT_008F013A` (fallback pool `LAB_008F0312` with type 0xF).

The block `0x01FF2298` is constructed only at runtime (no literal word `0x01FF2298` or `0x01FF2594` exists in the image).

## 3. INTID 290 handler `0x1BDE14` (Thumb, Capstone decode) [O]

```
push {r4, r6, r7, lr}
ldrb r2, [r0, #8]          ; interrupt-context payload byte
movw r4, #0x2298 ; movt r4, #0x1FF   ; r4 = 0x01FF2298
str  r2, [r4, #0x2FC]      ; capture register 0x01FF2594 <- payload byte
bl   0x69A4CE              ; (r0=3, r1=0x48, r2=byte, r3=0) -> event message
ldr  r0, [r4, #0x2FC]      ; read back the capture register
bl   0x69A484              ; (r0=8, r1=0x284, {0x18, value}) -> 0x81-byte record via FUN_0061B644
movs r0, #1 ; pop {r4, r6, r7, pc}
```

The sibling INTID `0x125` (293) handler `0x1BDE7C` is identical except `r1 = 0x4C` and the capture register `+0x19C` (`0x01FF2434`).

## 4. No software toggle detection [O]

The INTID 290 handler performs **no GPIO pin-level read and no comparison against a stored previous level**: it reads one payload byte from the interrupt context, snapshots it into a capture register, and emits an event message. There is no state memory, no edge/level comparison, no debounce. The interrupt is consumed as a **discrete event carrying a payload byte**.

## 5. Consequence for F31-H7 [I]

- The "software toggle detection on a level input" branch of the F31-H7 discriminator is **not present** in the CP firmware: the CP does not reconstruct a level from toggles in software.
- The consistent reading is the E9580 edge-per-toggle model: a hardware stage turns each CP P18.3 toggle into one discrete interrupt event, and the CP consumes it as such. This supports (does not prove) the pure-line-model replacement of cp-stub.
- Remaining [U]: (a) whether the hardware stage sits in the CP or the AP/link layer; (b) whether any task consumes the `0x01FF2594` capture register or the category-`0x284` messages (the functional consumer was not located); (c) whether this table is the functional GIC vector table or a diagnostic capture table - its uniform capture+notify shape suggests capture/trace, but it is the only INTID->handler table found in the image.