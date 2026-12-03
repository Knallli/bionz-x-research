# Family AIF-F3850000-SETTERS: page 0xF3850000 (and instances 0xF3950000, 0xF3A50000)

Worker c4h-aif-b, retry r4, static analysis only. Labels: **[O]** observed in disassembly; **[I]** inference; **[U]** unknown.
Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (VA = file offset + `0x108000`).

Status: **DECODED** for the census page `0xF3850000`. Fourteen write-only setter functions and two read-back getter
functions, all with literal offsets. The two other instances (`0xF3950000`, `0xF3A50000`) are reached through the same
functions but are not in the census page list (section h). CONTRACT is withheld for that reason.

## Instance table

| Page | Index | Model status (read only) | State |
| --- | --- | --- | --- |
| `0xF3850000` | 0 (`r1` for setters, `r0` for getters) | unmapped (`cp.unmapped`, fail-closed at first touch) | DECODED |
| `0xF3950000` | 1 (adds `0x100000` to the base) | unmapped; not in census page list | [U] instance (see h) |
| `0xF3A50000` | 2 (adds `0x200000` to the base) | unmapped; not in census page list | [U] instance (see h) |

## (a) Identity and evidence

- **[O]** Fourteen setter functions, each with the same shape: `movw r2,#off; movt r2,#0xF385` (`0xF3850000 + off`);
  `cmp r1,#2; beq` -> `add r2,r2,#0x200000`; `cmp r1,#1; beq` -> `add r2,r2,#0x100000`; `cmp r1,#0; streq r0,[r2]`.
  Disassembled in this retry (full shape, index-0 store and index-1/2 path): `0x00794726` (`+0x1FC`), `0x00794772`
  (`+0x610`), `0x007947E4` (`+0xA04`), `0x0079480A` (`+0xA08`), `0x0079487C` (`+0xA14`), `0x007948A2` (`+0xB00`). The
  other setters have the same shape at their store VA **[I]** (census site plus the same three-branch pattern).
- **[O]** Two getter functions with the same base form, index in `r0`:
  - `0x0079474C` (`movw r1,#0x604`, `movt r1,#0xF385`): `cmp r0,#2` -> `+0x200000`; `cmp r0,#1` -> `+0x100000`;
    `cbz r0` -> the read at `0x0079476E` (`ldr r0,[r1]`); any other index returns -1 (`mov.w r0,#-1` at `0x0079475E`).
  - `0x00794798` (`movw r1,#0x610`, `movt r1,#0xF385`): same index tests; read at `0x007947BA` (`ldr r0,[r1]`);
    index > 2 returns -1 (`0x007947AA`).
- **[O]** Setters store their argument `r0` to one register only. Getters load one register and return it.
- **[I]** The index selects one of three identical units (the same register offset in three pages). The identity of
  the unit is not decoded.

## (b) Current model status

- **[O]** `sony-a6700-cp.c` has no mapping for `0xF3850000`, `0xF3950000` or `0xF3A50000`. First touch goes to
  `cp.unmapped` (fail-closed).

## (c) Register table (page 0xF3850000, index 0 access)

Width 4 bytes. Setter rows give the store VA for index 0 (`r1 == 0`, `streq`); the index 1/2 store is the same instruction
after the `add`. Getter rows give the load VA.

| Offset | Function (VA) | Store VA, index 0 (`r1 == 0`, `streq`) | Access | Label |
| --- | --- | --- | --- | --- |
| `+0x1FC` | `0x00794726` | `0x0079473A` | W (caller value) | [O] |
| `+0x4E0` | `0x007946B4` | `0x007946C8` | W | [O] |
| `+0x4E4` | `0x007946DA` | `0x007946EE` | W | [O] |
| `+0x4F0` | `0x00794700` | `0x00794714` | W | [O] |
| `+0x504` | `0x00794668` | `0x0079467C` | W | [O] |
| `+0x508` | `0x0079468E` | `0x007946A2` | W | [O] |
| `+0x604` | `0x0079474C` (getter) | load `0x0079476E` (index 0) | R (returns the word) | [O] |
| `+0x610` | `0x00794772` (setter) | `0x00794786` | W | [O] |
| `+0x610` | `0x00794798` (getter) | load `0x007947BA` (index 0) | R (returns the word) | [O] |
| `+0x614` | `0x007947BE` | `0x007947D2` | W | [O] |
| `+0xA04` | `0x007947E4` | `0x007947F8` | W | [O] |
| `+0xA08` | `0x0079480A` | `0x0079481E` | W | [O] |
| `+0xA0C` | `0x00794830` | `0x00794844` | W | [O] |
| `+0xA10` | `0x00794856` | `0x0079486A` | W | [O] |
| `+0xA14` | `0x0079487C` | `0x00794890` | W | [O] |
| `+0xB00` | `0x007948A2` | `0x007948B6` | W | [O] |

Index 1 and 2 store/load VAs: the same instructions after `add r2,r2,#0x100000` (index 1) or `#0x200000` (index 2).
Verified for `+0x504` (`0x0079468A`, `0x00794680/0x00794686`), `+0xA14` (`0x0079489E`) and `+0xB00` (`0x007948C4`).

Setters: 14 (`+0x1FC`, `+0x4E0`, `+0x4E4`, `+0x4F0`, `+0x504`, `+0x508`, `+0x610`, `+0x614`, `+0xA04`, `+0xA08`,
`+0xA0C`, `+0xA10`, `+0xA14`, `+0xB00`). Getters: 2 (`+0x604` and `+0x610`). The register `+0x610` has both a setter and
a getter.

Meaning of each register: **[U]** (no bit test; the value written is the caller's; the getters return the stored word).
Consumers are not identified (section h).

## (d) Access sequences in CP code order

1. A caller selects a unit (`r1` = 0, 1 or 2) and a register (the setter), passes a value (`r0`), and the setter performs
   one store. A getter takes the index in `r0` and returns one loaded word (or -1). No sequence or ordering is enforced
   by the functions themselves. The callers are **[U]**.

Reach: none of the sixteen functions is reached statically from any root (census). **[U]** callers.

## (e) Polls and waits

- **None found.** Each setter is a three-compare branch and one store. Each getter is a three-compare branch and one load;
  no loop, no back-branch.

## (f) IRQ sources

None identified. No interrupt is raised or acknowledged here. **[U]** whether a consumer of these registers raises an
interrupt.

## (g) Minimal model spec (opt-in, fail-closed)

- Map `0xF3850000` as plain 4 KiB storage, reset 0, word access. Writes are accepted; reads return the last written value
  (this covers the getters at `+0x604` and `+0x610`, which return the stored word).
- For the instances, map `0xF3950000` and `0xF3A50000` only after their census page is recorded (section h); until then
  keep them fail-closed.
- Unmodelled: the meaning of each register, the consumers, and any side effect of a write.

## (h) Open questions and needs-runtime probes

1. **Census gap.** The instances `0xF3950000` and `0xF3A50000` are reached by the same functions (index 1 and 2) but are not
   in the census page list. Their register set is the same offsets [O], their page range is [I].
2. **[U] Callers and index value.** Which task calls these setters and getters, and with which index. Needed before any of
   them can be scheduled in a co-sim.
3. **Probe p5 (needs-runtime, optional).** Page `0xF3850000`, register `+0x504`, expected: a write of a non-zero value from a
   caller with index 0 is accepted; CP code `0x00794668`. Only if a caller is found that reads it back.
4. **Probe p6 (needs-runtime, optional).** Page `0xF3850000`, register `+0x604` (getter `0x0079474C`): expected: value
   returned equals the value last written (if any register write exists in a run); CP code `0x0079476E`.
