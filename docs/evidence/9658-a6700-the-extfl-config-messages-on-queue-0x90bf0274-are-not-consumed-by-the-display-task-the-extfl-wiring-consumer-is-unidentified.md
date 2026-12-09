# E9658 - The ExtFl config messages on queue 0x90BF0274 are not consumed by the display task; the ExtFl wiring consumer is unidentified

- **Frontier id:** F29 (row F29-H5, the unit-2 input-15 wiring). Qualifies E9655 and E9657.
- **Date:** 2026-12-09. **Scope:** static work only (typed Ghidra on the CP server 8091, read-only). No simulator run, no camera, USB, SD, `/dev/mem`, firmware write, or tracked-file edit beyond this record, the claim map, the annotation ledger and the frontier table.
- **Labels:** [O] observed; [I] inference; [U] unknown.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (Ghidra address = file offset + `0x108000`). All addresses are Ghidra addresses.

## 1. Queue routing model [O]

`FUN_00BCFBC4(msg, key)` writes the routing key at `msg-0xC`; `FUN_00BCFBBC(obj, msg)` = `FUN_00558CEC(obj, msg, 0, 0)` enqueues. Senders (`SendGlobalMsg` `0x4191C8`, `FUN_00680B18`/`0x6808B0`) tag their messages with key `0x90BF0274`; subscribers receive by key via `FUN_001A35D8(obj, key, buf, timeout)`.

## 2. Consumer census of queue 0x90BF0274 [O]

`FUN_001A35D8` has 12 callers. Decoded the 10 that are not the two already-known tasks:

| Caller | Key passed to `FUN_001A35D8` | Subsystem |
|--------|------------------------------|-----------|
| `0x194674` | `0x90580465` | ADF MsgQ Get |
| `0x22b77c` | `0x909a015a` | DFI Receiver |
| `0x22f7cc` | dynamic (`local_1c`) | HDMI CEC |
| `0x457c20` | `0x905601b2` | SDF WaitImcResponse |
| `0x463694` | `0x90580253` / `0x90050004` | (subsystem main) |
| `0x668a7a` | (see census) | — |
| `0x69a7a0` | (see census) | — |
| `0x6eb340` | `0x905a0048` | VEF_ABT SubsystemMain |
| `0xada476` | dynamic (`param_2`) | generic receive wrapper |
| `0xc0fe26` | `0x91670464` | SCALAR_INFRA SubsystemMain |

Plus the two known: display task `0x6701B4` (key `0x90BF0274`) and osdTrans task `0xBD893A` (key `0x9281074E`).

**No caller other than the display task `0x6701B4` uses the literal key `0x90BF0274`.** The generic wrapper `0xada476`'s five callers (`0xada1e8`/`0xada282`/`0xada34c`/`0xada42e`/`0xadaa58`, all in the `0xadaXXX` region) were decoded: each passes the dynamic per-object key `*(param_1 + 0xd4)`, not the fixed `0x90BF0274`, so none is a confirmed ExtFl consumer. The dynamic-key callers (`0x22f7cc` HDMI CEC, `0xada476`) are the only remaining unconfirmed paths.

## 3. Consequence [I]

- The display task is the identified consumer of `0x90BF0274`, and its five sub-state-machines (E9657) filter on sentinels `0x1100`/`0x1300`/`0x1400`/`0x8041`/`0x8301`/`0x8201..0x8204`/`0x1305`/`0x130B` — none matches the ExtFl message shape (first word `2`). So the ExtFl config messages are **dropped by the display task**, not applied by it.
- This weakens the E9655 reading that the ExtFl command family (`0x82C..0x87F`) is the runtime input-wiring path. Two readings remain: (a) the ExtFl family is a debug/diagnostic command set whose runtime effect is applied elsewhere, or (b) an unidentified subscriber of `0x90BF0274` (possibly via the `0xadaXXX` generic wrapper or a dynamic-key task) applies the router config.
- F29-H5 stays open; the wiring source is still [U]. The `0xadaXXX` generic wrapper is resolved as dynamic per-object keys (not a fixed `0x90BF0274` consumer); the next static step is to find the router-config applier or a dynamically-keyed subscriber of `0x90BF0274`.