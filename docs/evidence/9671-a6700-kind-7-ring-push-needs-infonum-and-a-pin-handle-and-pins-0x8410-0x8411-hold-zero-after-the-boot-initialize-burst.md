# E9671 — The kind-7 ring push needs a nonzero InfoNum (entry+0x34) and a nonzero per-pin handle (entry+0x3C); pins 0x8410 and 0x8411 hold zero after the boot Initialize burst, so a notify for 0x8410 takes the 'Initialize PIN Duplicate' skip and one for 0x8411 the 'InfoNum = 0' skip (corrects the pairing in the working notes)

- **Frontier ids:** F31 (row F31-H8). Continues E9666 and E9667 (their open question "what fills `[sp+0x88]`/`[sp+0x90]`").
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9719/notes.md` and `e9721/notes.md` (working ids; a smaller local model, not material evidence); `e9722` (a parallel round on the fill question) is not used here.
- **Date:** 2026-12-10. **Scope:** offline: host disassembly of `cpapp-b.bin` and `a6700_refs strings`; rung values of `e9718-e5000`, `e9718-e10000`, `e9718-e30000` are taken from the notes (`a6700_ram` reads of the pair rungs of the cold run were not repeated; the one rung re-read in this session is `f085-e81501`, E9670). No simulator run, no camera, USB, SD or `/dev/mem`.
- **Labels:** [O] observed, [O-neg] observed negative, [I] inference, [A] assumption, [U] unknown.
- **Identities:** `cpapp-b.bin` sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; run `e9718-g1` (E9667).

## 1. Verdict

| # | Claim of the notes | Verdict |
|---|---|---|
| R6a | The push at `0x5672F6` needs the local word `[sp+0x88]` (copy of entry+0x34) != 0 and the halfword `[sp+0x90]` (copy of entry+0x3C) != 0 | **CONFIRMED** [O] (`0x5672C4 ldr r0,[sp,#0x88]` / `cmp r0,#0` / `beq.w 0x567450`; `0x5672CC ldrh.w r0,[sp,#0x90]` / `cmp r0,#0` / `beq.w 0x56745E`) |
| R6b | The `[sp+0x88]` word is "InfoNum" and the halfword is a per-pin Initialize handle | **CONFIRMED for the strings, [I] for the names**: `a6700_refs strings 0x56727C` resolves the `adr` at `0x567450` to 'Output Change Notify Error[Cause:InfoNum = 0]' and the `adr` at `0x56745E` to 'Output Change Notify Error[Cause:Initialize PIN Duplicate]' [O]; that the halfword is an Initialize handle (and not another per-pin index) is the notes' inference from the small distinct values 1 and 2 |
| R6c | `HandleReceivePinMsg` passes `r2 = 0` through `movs r2,#0` at `0x566B68` | **CONFIRMED** [O] (`0x566B5E movs r2,#0`, `0x566B68 movs r2,#0`, `0x566B6A bl 0x56727C`; return address `0x566B6F` is the observed `lr` of E9667) |
| R6d | Pins `0x8410` and `0x8411` keep handle 0 after the boot Initialize burst (rungs `e9718-e5000`, `e10000`, `e30000`), so their output-change notifies are dropped with 'Initialize PIN Duplicate' | **WEAKENED** (pairing corrected): the notes' table is word0/halfword `0x8410` = 1 / 0, `0x8411` = 0 / 0, `0x8412` = 1 / 1, `0x8413` = 1 / 2, byte-identical at the three rungs [O from notes]. The word is tested first, so **0x8410 takes 'Initialize PIN Duplicate'** (word nonzero, handle 0) and **0x8411 takes 'InfoNum = 0'** (word zero). Only one such notify was observed (pin `0x8410`, epoch ~29995); no notify for `0x8411` ever arrived, and the 'drop' is a static prediction from the stored values, not a logged line (the UART strings were not read). Pins `0x8412` and `0x8413` would pass both tests, and the two pushes of the cold run match them [I] |

## 2. Facts [O]

- `HandleReceivePinMsg` `0x566B08` calls the handler with `r2 = 0`; the pre-connect `HandleReceivePinMsgInitialize` `0x566E84` takes the buffer from `0xBD57DC` and translates it with `0x564200` (the four boot buffers `0x1007DD00..0x1007E000`).
- `0x56727C` strings: `0x56736E`, `0x567384`, `0x5673DC`, `0x56743C`, `0x567450` (InfoNum = 0), `0x56745E` (Initialize PIN Duplicate), `0x5674B4`.
- Hub `0x019CC1BC`, entries `0x02638820`, `0x026388D8`, `0x02638990`, `0x02638A48` (pins `0x8410..0x8413`), embedded vtable `0xCF5640` at entry+0x18 (notes).
- [O, notes] No runtime store to entry+0x34/+0x38/+0x3C exists in the osdpinif region except zero initialisation; the nonzero values appear between epoch 386 and 10000 through a generic copy path (`0x67736E`/`0x677372` into `0x677020`) [I]. In particular `0x6766F6` copies **out of** entry+0x34, correcting the E9667 wording "what 0x6766F6 fills".

## 3. Assumptions, failures, repeatability

- [A] The entry values at epoch 30000 are those at the late notify (epoch ~29995); the notes bound this by the frozen ring cursor.
- [U] The instruction that wrote word0 = 1 and the handles 1/2 during epochs ~348..10000, and why `0x8410`/`0x8411` never got a handle; the per-frame producer `VDF::PinMemMgrCmdOsdNotifyOutputInfo` is absent from every emulator run [I].
- Repeat: `a6700_disasm disasm cp --addr 0x5672C4 --len 0x12`; `a6700_refs strings 0x56727C`; `a6700_ram --rung e9718-e30000 --store <store> --cp 0x02638854 --len 0x10 --words` (and `+0xB8`, `+0x170`, `+0x228` for the other entries).

## 4. Next boundary

Why pins `0x8410`/`0x8411` get no Initialize handle while `0x8412`/`0x8413` do: compare their Initialize messages in the boot burst (epochs ~348..386, the `0x677020` dataflow path) with a gated cold boot or a data watch on `0x02638854..0x0263885C`. A parallel local-model round (`e9722`) is on it.

## 5. Provenance

Map claims C9336 to C9338 (`docs/map/sources/qemu-a6700.toml`); frontier row F31-H8.
