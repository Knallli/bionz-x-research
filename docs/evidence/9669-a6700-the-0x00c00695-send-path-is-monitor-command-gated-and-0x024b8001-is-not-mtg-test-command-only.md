# E9669 — The 0x00C00695 send path hangs off a CP monitor command table ('pre'/'post') and the MTG test-command family and ran 0 times in the 15 s window; the claim that 0x024B8001 comes only from MTG_TestCommand is weakened (10 of 29 callers lie elsewhere)

- **Frontier ids:** F31 (row F31-H8, producer search). Continues E9663 and E9668.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9702`, `e9703` (run `e9703-g1`), `e9704`. Working ids of a smaller local model; not material evidence.
- **Date:** 2026-12-10. **Scope:** offline: `a6700_refs who`, `a6700_disasm xrefs`, `a6700_binsearch consts --cp` on `cpapp-b.bin` and the stored gate log of `e9703-g1`. No simulator run, no camera, USB, SD or `/dev/mem`.
- **Labels:** [O] observed, [O-neg] observed negative, [I] inference, [A] assumption, [U] unknown.
- **Identities:** `cpapp-b.bin` sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; run `e9703-g1`, rung `f085-e81501`, window 81501..96501.

## 1. Verdict

| # | Claim of the notes | Verdict |
|---|---|---|
| R3a | The feeders `0x6CB3A4` / `0x6CB434` (pointer words `0x6CB3A5` / `0x6CB435`) are stored once each, in the table words `0x010C4B38` / `0x010C4B44`, with no call, `b.w`, `movw/movt` or literal reference | **CONFIRMED** [O] (`a6700_refs who`; `0x6CB3A4`/`0x6CB434` resolve to the same words) |
| R3b | That table is a CP monitor command table, the feeders being the handlers of the commands 'pre' and 'post' ("clkctrlwrapper pre/post instruction.") | **CONFIRMED** as the table shape [O from notes: name/help/handler triples); "debug-only" is [I]: how a typed command reaches the handler (the table consumer) is [U] |
| R3c | The whole path (both feeders, K send, branch, both fan-out senders) never ran in window 81501..96501 | **CONFIRMED** [O-neg]: `e9703-g1` `E9703_KFEED`, `LFEED`, `QSEND`, `ENTRY`, `BRANCH`, `PASSTHRU`, `FANOUT3`, `FANOUT4` all 0 hits; controls `E9703_CTL_POST` 899 and `ctl_cp_sys_ev_notify` 1798 |
| R3d | The record word `0x024B8001` is produced only by the MTG test-command path | **WEAKENED**: the only builder is `0x6747D4` (`movw r0,#0x8001` / `movt r0,#0x24b`, notes `0x674842`), whose single caller is `0x673994` in fn `0x6738F2`; but `0x6738F2` has **29** direct callers, of which 19 are in `MTG_TestCommand` `0x1A25E0` (notes) and ten lie in other functions (`0x1A1DA0`, `0x1A213C`, `0x1B2E48`, `0x1F9604`, `0x4B1418` x2, `0x67436A`, `0x674E1A`, `0x675080`, `0x6D36B4`); what those callers do with the argument is not examined |

## 2. Facts [O]

- `a6700_binsearch consts 0x024B8001 --cp`: 2 construction sites; the notes place one at `0x674842`; `0x1A1F3E` / `0x1A1F84` are the dispatcher compares for the neighbouring ids.
- `a6700_disasm xrefs cp 0x6738F2`: 29 call sites (`0x1A1DBA`, `0x1A2572`, `0x1A296C..0x1A323A` (19), `0x1B2F52`, `0x1F9748`, `0x4B16CE`, `0x4B172A`, `0x674430`, `0x674F62`, `0x6750FA`, `0x6D36CE`).
- `a6700_disasm xrefs cp 0x6747D4`: one call, `0x673994`.

## 3. Assumptions, failures, repeatability

- [I] The frames carry display-output selection (Panel/EVF/HDMI/SDI) and are produced by test/monitor commands, not by a camera event; this explains the zero hits but does not exclude a retail producer among the ten other callers.
- [U] The consumer of the command table; the class behind vtable `0x010BEBF8`; whether retail boot runs an MTG test command; any hardware-side producer outside `cpapp-b.bin`.
- Repeat: `a6700_refs who 0x6CB3A5`, `a6700_disasm xrefs cp 0x6738F2`, `a6700_binsearch consts 0x024B8001 --cp`.

## 4. Next boundary

Name the ten non-MTG callers of `0x6738F2` and what arguments they pass; this decides whether the `0x00C00695` record has a non-debug source. It is a static step, no run needed.

## 5. Provenance

Map claims C9331 to C9332 (`docs/map/sources/qemu-a6700.toml`); frontier row F31-H8 context.
