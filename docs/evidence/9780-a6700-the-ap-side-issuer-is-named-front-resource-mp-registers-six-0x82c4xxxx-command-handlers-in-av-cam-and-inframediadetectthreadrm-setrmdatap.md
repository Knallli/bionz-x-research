# E9780 — the AP-side issuer is named: Front Resource MP registers six 0x82C4xxxx command handlers in av-cam, and InfraMediaDetectThreadRM::SetRMDATAHold sends 0x82C40153

- Date: 2026-12-11
- Round: E9780 (F31-H22 static pass; no new run)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H22 (remaining question: which AP op issues the first mount/CA command)
- Labels: [O] observed/static decode, [I] inference, [U] unknown
- Inputs: `artifacts/a6700-boot/av-cam.bin` (LIRO/ORIL, load VA `0xffffffc001000000`), `artifacts/a6700-boot/analysis/usr_full/lib/libInfraMediaDetect.so`, Ghidra MCP read-only (`av-cam-a6700.elf`/`-v2.elf`), project tools `a6700_disasm`, `a6700_binsearch`, one ad-hoc bl-scan helper (DEV_FRICTION 2026-12-11).

## 1. Question

Row F31-H22 (opened by E9777, progressed by E9778): the candidate set for the first
AP-issued command into the CP command path is exactly the five front sub-command relays
(`0x902808C1..C4`, ADC `0x902802CB`) of the av-cam front/CA key relay `0x2FB2B0`.
Which AP firmware op issues them?

## 2. Findings

### 2.1 The five relay senders are mode-dispatch handlers of one family [O]

Manual AArch64 disassembly of the unanalysed LIRO region (prologue
`str x20,[sp,#-0x20]!`): entries `0x2F9AC8` (->`0x902808C4`, len 0xC, Ghidra
`FUN_ffffffc0012f9ac8`), `0x2F9B78` (->`0x902808C1`, len 4), `0x2F9C00` (->`0x902808C3`,
len 4), `0x2F9D18` (->`0x902808C2`, len 8), `0x2F9DA0` (->ADC `0x902802CB`, len 6).
Each reads the mode byte at `[x0]`; on mode 1 it relays via `0x2FB2B0`, otherwise it runs
the local path `FUN_0x2F8CC8` and writes a status byte at `[msg+2]` — that status byte is
the reply payload the AP caller waits for (see 2.3).

No `bl`/`b` site, no 8-byte pointer word and no 4-byte relative word references any entry
(the bl-scan validates against the five known `0x2FB2B0` call sites). LIRO carries no
relocations; pointers are built pc-relative — an adrp+add scan finds the construction at
`0x2F9274..0x2F92DC`.

### 2.2 `FUN_0x2F9268` = registration; the module is "Front Resource MP" [O]

`FUN_0x2F9268` calls the registration stub (`bl 0x2F014`, a trampoline) six times with
`(command id, bss output slot @0xB9EDB8+8k, handler, 0)`:

| command id | handler | relay queue |
|---|---|---|
| `0x82C40153` | `0x2F9B78` | `0x902808C1` (len 4) |
| `0x82C404D3` | `0x2F9D18` | `0x902808C2` (len 8) |
| `0x82C4046F` | `0x2F9C00` | `0x902808C3` (len 4) |
| `0x82C408C5` | `0x2F9DA0` | `0x902802CB` (ADC, len 6) |
| `0x82C402E1` | `0x2F9AE4` (inside `0x2F9AC8`) | `0x902808C4` (len 0xC) |
| `0x82C408B0` | `0x2F9A50` | (pre-F1 region) |

All six ids sit on the base `0x82C40000` (verified: `movz` upper half + `add w0,w19,#off`
lower half at `0x2F9288..0x2F9318`). The sole caller of `FUN_0x2F9268` is `bl 0x2FB198`
inside `FUN_0x2FB160`, whose name strings at `0x458C91` read **"Front Resource MP
Initialize"** / **"Front Resource MP Exit"** (setup/teardown flag w0=0/1; the teardown
wrapper `FUN_0x2FB1B8` uses queue `0x8F013A`). `FUN_0x2FB160` has exactly one caller:
the init function at `0x72388` (a LIRO entry point, no static callers) calls it at
`0x723A8` between module
marker calls `FUN_0x733A0(1,0,2,0x4C,0x93)` and `FUN_0x733A0(1,0,2,0x4F,0x2C4)`.
`FUN_0x2F93BC` (called right after the registrations) builds `0x02C40003` and calls
`0x2F1CC(id, bss, 0x10)`.

### 2.3 The AP-side issuer: `libInfraMediaDetect.so` (unstripped ELF) [O]

`a6700_binsearch consts 0x82C40153` over the AP tree: exactly one real construction site,
`lib/libInfraMediaDetect.so .text 0x10608+0x10610` (all other hits are "one half found"
false positives in dhcpd/libstdc++/libmpr). With symbol names (`.dynsym`):
**`InfraMediaDetectThreadRM::SetRMDATAHold(RMDATAInfo*)`** at `0x10508` calls
`MWF::EventWrapper::SetSendId(0x82C40153)` then `MWF::EventWrapper::SendAndRecv(wrapper,
buf, len=4, …, 0)` — **the AP op waits for a reply** (E9778's "none reply-waiting"
described only the CP relay; av-cam answers with the status byte at `[msg+2]`, 2.1).
The len-4 payload matches the `0x902808C1` relay length exactly.

All `SetSendId@plt` call sites of the library, symbolised: `StartThreads`→`0x48`,
`CreateDebugInfo`→`0xAF816F`, `NotifyInOutEvent`→`0x2008`, `GetDevicePath`→`0xCC`,
`InfraMediaDetectThreadDefault::Init`/`GetCurrentDeviceIDEj`/`InfraMediaDetectThreadRM::Init`
→**`0x80CF016D`** (three sites), `SetRMDATAHold`→`0x82C40153`.
**`0x80CF016D` is not constructed anywhere in av-cam.bin** (movk scan over the whole
image): `RM::Init` therefore does not enter the Front Resource MP path; its routing is `[U]`.

## 3. Conclusion

- [O] The command family the five relays serve is the **Front Resource MP** module of
  av-cam: six `0x82C4xxxx` command ids registered by `Front Resource MP Initialize`
  (`0x2FB160`) in the av-cam LIRO init chain (entry `0x72388`).
- [O] The first-in-time candidate on the AP side is **`InfraMediaDetectThreadRM::SetRMDATAHold`**
  (media-detect service, removable-media data hold) sending `0x82C40153` via
  `MWF::EventWrapper::SetSendId/SendAndRecv`; `RM::Init` sends `0x80CF016D`, which does not
  reach Front Resource MP.
- [I] The full chain: app service -> MWF event `0x82C40153` -> av-cam Front Resource MP
  handler `0x2F9B78` -> relay `0x902808C1` (len 4) -> CP `Front_SubCmd1_Handler 0xBF21C6`
  (registered queue, E9778) — with the av-cam handler answering the app's `SendAndRecv`
  locally from the status byte.
- [U] Senders of the other five ids (background tree search running; `a6700_binsearch`
  covers ~9-32 files per id, not av-cam.bin or ELFs). [U] how MWF routes `0x82C40153` to
  av-cam (MWF library not inspected). [U] whether the co-sim AP stage starts
  `InfraMediaDetectThreadRM` at all (run question, next stop).
- Tools: `a6700_disasm disasm` (arm64, file space), `a6700_binsearch consts` (AP tree),
  Ghidra MCP read-only, ad-hoc bl/adrp scans (`notes/e9773/scripts/h22_bl_xref.py`,
  DEV_FRICTION 2026-12-11). No new run, no machine-code change.