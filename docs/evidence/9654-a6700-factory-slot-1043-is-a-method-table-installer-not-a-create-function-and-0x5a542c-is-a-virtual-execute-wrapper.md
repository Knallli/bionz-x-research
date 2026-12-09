# E9654 - Factory slot 1043 is a method-table installer, not a create function; 0x5A542C is a virtual execute wrapper

- **Frontier id:** F29 (`docs/a6700-cp/frontier/F29.toml`), row F29-H4 (the static discriminator: decode the create function at factory slot 1043 to its class/cmd id). Continues E9643 (the slot/table facts) and E9635 (the `0xC1244E` static-initializer finding).
- **Superseded in part by:** corrects the F29-H4 discriminator premise: the slot-1043 target has no class/cmd id to extract; the sender of `SystemCmdPinRequestDisconnect` is not reachable through this slot.
- **Date:** 2026-12-09. **Scope:** static work only (typed Ghidra on the CP server 8091, read-only; offline byte scans of the pinned image). No simulator run, no camera, USB, SD, `/dev/mem`, firmware write, or tracked-file edit beyond this record, the claim map, the annotation ledger and the frontier table.
- **Labels:** [O] observed (a disassembly, a decode, a byte scan); [I] inference; [U] undetermined.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (Ghidra address = file offset + `0x108000`; the 8091 server uses these addresses directly). All addresses below are Ghidra addresses.

## 1. The factory table and slot 1043 [O]

- The factory table base is `0xFD15C4` (F29-H4 statement); slot 1043 is at `0xFD15C4 + 1043*4 = 0xFD2610`. The word there is `0x00C1244F` (Thumb pointer to `0xC1244E`). The neighbouring slots hold the same kind of pointers (`0xC1240B`, `0xC1234D`, `0xC11FF7`, `0xC10AE5` before; `0x5A700D`, `0x5A8A29`, `0x5B1901`, `0x5BC179`, `0x5CAB85`, `0x5CF531` after).
- `0xC12436` (SystemFactory slot 3 per E9643) is a two-instruction getter returning `0x11C6E30`; `0xC12440` returns `0x19DA18C`.

## 2. `FUN_00C1244E` is a method-table installer [O]

Decompiled: it stores 25 pointers into the array `0x19DA18C..0x19DA1F0`, each pointing at a 16-byte group in the `0xE85888..0xE85CD4` region; every group holds four Thumb pointers (e.g. `0xE85CD4 = {0xC0B219, 0xC1244B, 0xC0B233, 0xC12437}`, `0xE85C50 = {0xC0AE5D, 0xC12349, 0xC0EB4F, 0xC1215D}`). It then calls `FUN_00C1204C(0x19DA1D8)` and `FUN_00611814(&LAB_00C1205A, 0x19DA1D8, 0x19DBCE0)`.

- This confirms E9643/E9635: `0xC1244E` is a C++ static initializer, not a constructor, and it carries no class id or command id.
- The array `0x19DA18C` is referenced only from `0xC12440` (getter) and from inside `0xC1244E` itself (movw/movt pairs at `0xC12440/0xC12444` and `0xC12456/0xC12462`); no other construction site exists in the image.
- [I] The installed groups are per-class method tables (four entry points each); the object at `0x11C6E30` (slot 3) and the array at `0x19DA18C` belong to the same subsystem family. The exact class identity stays [U].

## 3. `0x5A542C` is a virtual execute wrapper [O]

`0x5A542C` has no Ghidra function (pointer-only reachability) but disassembles as a wrapper: it calls `[[r8]+0x8](r8)`, reads bytes `+0`, `+4`, `+8` of the result, then calls `[[r0]+0x154](r5)` and continues through `[[r0]+0x54]` calls with NULL checks. This is a generic message-execute shape, consistent with the F29-H4 description of `SystemCmdPinRequestDisconnect` execute, but the wrapper carries no command id either.

## 4. Consequence for F29-H4

The discriminator's premise fails: there is no create function with a class/cmd id at slot 1043 to record and look up in the AP ADF tables. The row stays **open**; the sender of `SystemCmdPinRequestDisconnect` must be found through the execute wrapper's callers (vtable installation sites) or through the message-construction sites of the `0x5A542C` path, not through the factory table. The E9643 verdicts (entry `0x5A542C`, walk `0x5A5512` and `0xC1244E` never run in the windows; the singleton comes from slot 3) stand.