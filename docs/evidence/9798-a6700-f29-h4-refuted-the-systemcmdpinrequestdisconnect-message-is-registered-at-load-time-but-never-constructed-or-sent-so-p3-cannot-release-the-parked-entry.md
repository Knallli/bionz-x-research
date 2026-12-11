# E9798 — F29-H4 refuted: SystemCmdPinRequestDisconnect (P3) is registered-but-dead command plumbing; no object is ever constructed or sent in cpapp-b.bin

- Date: 2026-12-11
- Round: E9798 (F29-H4 static refutation; no run, no camera)
- Frontier: `docs/a6700-cp/frontier/F29.toml` row F29-H4 (open -> refuted)
- Labels: [O] observed, [I] inference, [A] assumption, [U] unknown
- Inputs: `cpapp-b.bin` (17,892,024 bytes; Ghidra VA = file offset + 0x108000), read
  with `tools.research.a6700_refs` (vtable / who / check / vcalls),
  `tools.research.a6700_disasm`, `tools.research.a6700_binsearch consts`, and the Ghidra
  MCP (read-only; `variant_ambiguous`, ARM v7 assumed); prior decode E9643 / E9654
  (C9277-C9279, C9309). No camera, no USB, no run.

## 1. [O] The class and its vtable

`a6700_refs vtable 0xE85B48` resolves the vtable to the class
**NS_SCALAR_INFRA::SystemCmdPinRequestDisconnect** (RTTI
`N15NS_SCALAR_INFRA29SystemCmdPinRequestDisconnectE`, typeinfo `0xE85B60`), 6 slots:

| slot | impl | note |
|------|--------|------|
| 0 | 0xC0AE5C | vtable slot only (F-038) |
| 1 | 0xC10DAE | vtable slot only |
| 2 | 0xC0EB4E | prologue |
| 3 | 0xC10DA0 | vtable slot only |
| 4 | 0xC10D82 | prologue |
| 5 | 0x5A542C | prologue - the generic execute wrapper (P3) |

The vtable is **materialized by the static initializer `0xC1244E`** (`a6700_refs vtable`
reports `movw/movt 0xC12536 r0 = 0xE85B40 in fn 0xC1244E`). Slot 5 (`0x5A542C`) is the
entry E9643 recorded as the P3 execute carrying the ungated tag-2 walk at `0x5A5512`
(C9258, C9277).

## 2. [O] The initializer installs a vptr registry (corrects the E9643 "singleton" reading)

Raw disasm of `0xC1244E` (and the adjacent getters) shows the repeated pattern
`movw/movt <vtable base>; adds r0,#8; str r0,[<slot>]` - each step builds a vtable base,
adds 8 (the vptr = first slot), and stores it into the 25-entry vptr array
`0x19DA18C..0x19DA1F0`:

- slot 0 `0x19DA18C` = SystemFactory vptr `0xE85CD4` (base `0xE85CCC` + 8);
- slot 11 `0x19DA1B8` = `0xE85B48` (PinRequestDisconnect);
- slot 20 `0x19DA1D8` is written via `FUN_00C1204C` (`r1 = 0xE85BC4 + 8 = 0xE85BCC`).

So **`0x19DA1B8` is a registry slot holding the class vptr, not a singleton object** -
this corrects the E9643/C9278 "singleton 0x19DA1B8" phrasing (the vptr is stored there;
the object itself is never built). After the array, the initializer calls `FUN_00611814`
(a generic list-insert with **983 callers**) to push a 16-byte record
`{next, 0xC1205A (an empty bx lr), 0x19DA1D8, 0x19DBCE0}` onto the list head `0x19E9AE8`
under lock `0x1ACF144`.

## 3. [O] No object-construction site exists

- `a6700_binsearch consts 0xE85B40 --cp --only-hits`: **exactly one** construction site -
  the initializer at `0xC12536`.
- `a6700_binsearch consts 0xE85B48 --cp --only-hits`: **zero** construction sites.

The vtable base is never materialized outside the load-time registry, so **no object of
the class is ever constructed**. The execute wrapper `0x5A542C` is generic virtual
dispatch (raw disasm: `ldr r0,[r8]; ldr r1,[r0,#8]; blx r1`, then reads vtable offsets
`0x54`, `0x80`, `0x154`) and needs such an object to run.

## 4. [O] The registry/descriptor machinery is consumed only for registration and lookup, never to send

- A static **descriptor table at VA `0x11C6E30`** (file offset `0x10BEE30`) enumerates the
  registry slots as 8-byte `{slot_ptr, 0}` records (`0x19DA190, 0x19DA194, ...,
  0x19DA1B8, ...`); E9643 already identified entry index 10 = `0x11C6E80` = `0x19DA1B8`.
  The lone word `0x19DA1B8` at `0x11C6E80` has **zero references** (`a6700_refs who`).
- Two small getters sit before the initializer: **`0xC12436`** returns the descriptor
  table base `0x11C6E30` (it is SystemFactory vtable `0xE85CD4` slot 3, **zero direct
  callers** - `a6700_refs who`), and **`0xC12440`** returns the registry base `0x19DA18C`.
- The registry getter's **only direct caller** is the load-time init **`FUN_00C0EA54`**
  (zero direct callers, init-list called): it stores four table bases (registry `0x19DA18C`
  + `FUN_00C0BB84` / `FUN_00C0B224` / `FUN_00C0E9BC`) into `0x19D9B4C..B58`, then loops
  4x calling vtable slots `+8` and `+0xC` on each base (`r4 = [0x19D9B4C + r6*4]`,
  `this = r4`) and stores the slot `+0xC` results - for `r6 = 0` that is SystemFactory
  `0xC0B232` / `0xC12436`, yielding the descriptor table `0x11C6E30` - into `0x19D9B5C..B68`.
- The collected table base `0x19D9B5C` has exactly three construction sites
  (`a6700_binsearch consts`): the writer `FUN_00C0EA54` (`0xC0EA80`), the key-lookup
  **`FUN_00C0EAB4`** (`0xC0EABE`, zero direct callers), and a sibling at `0xC0EB3C`.
  `FUN_00C0EAB4` is a **key->entry lookup**: it walks the four tables as 16-byte
  `{ushort key, ushort key, ptr payload, ...}` records, matches two keys taken from the
  query object's vtable slots 7/8 (`0x1c` / `0x20`), and returns the payload or the
  default `0x11C6FB0`. This is registry **lookup** infrastructure - it neither constructs
  nor posts a message.

## 5. Disposition and residual [U]

**F29-H4 -> refuted.** SystemCmdPinRequestDisconnect is registered command plumbing that
is **never constructed or sent** in `cpapp-b.bin`: the vtable is materialized only by the
load-time initializer into a registry slot, no object-construction site exists, the
factory descriptor getter has no direct caller, and the registry's only consumers are a
load-time accessor-collection pass and a key lookup. The ungated tag-2 walk at `0x5A5512`
therefore never runs and **P3 cannot release the parked 0x0119 entry**. This agrees with
C9277 (E9643: `0x5A542C` / `0x5A5512` / `0xC1244E` never ran in e9643-sa / e9643-na) and
**resolves E9643/C9279's [I] "the sender is a SystemFactory lookup"** - no runtime lookup
sends this message.

Residual [U] (narrow): a register-indirect runtime dispatcher (using adrp/add/arithmetic,
which `a6700_binsearch consts` does not index) and any AP-side or dynamically loaded
sender are not fully excluded from CP static analysis alone. But the class is
CP-internal (NS_SCALAR_INFRA), carries no command id (E9654/C9309), the descriptor
getter has zero direct callers, and the wrapper never ran - so no positive evidence
supports a live sender.

With P3 eliminated, the live release-capable walk sites (C9258) reduce to **P1** (DevPanel
execute `0x1F8884`, gated by the flag that H2's counter model resolves) and **P2**
(SystemCmdSysv execute `0x1F5910`, ungated).

## 6. Reproduction

```
# class + vtable + materializer
python -m tools.research.a6700_refs vtable 0xE85B48
# no construction site
python -m tools.research.a6700_binsearch consts 0xE85B40 --cp --only-hits
python -m tools.research.a6700_binsearch consts 0xE85B48 --cp --only-hits
# getters: descriptor table (slot 3) + registry base; callers
python -m tools.research.a6700_refs who 0xC12436      # zero direct calls, vtable slot 3
python -m tools.research.a6700_refs who 0xC12440      # one caller: fn 0xC0EA54
# load-time collection + lookup consumers of the collected base
python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --addr 0xC0EA54 --count 26 --cp
python -m tools.research.a6700_binsearch consts 0x19D9B5C --cp --only-hits
# descriptor table enumerates the registry slots (entry index 10 = 0x19DA1B8)
python -c "import struct; f=open('artifacts/a6700-boot/cp-fw/cpapp-b.bin','rb'); f.seek(0x10BEE30); print([hex(x) for x in struct.unpack('<8I', f.read(32))])"
```

Ghidra read-only; `variant_ambiguous` (ARM v7 assumed); no camera; no run.