# E9664 — F31-H8 anchor re-verified: the phase-2 reader 0x16B09E is reached only through latch 0x016D25CC, the only nonzero writer of fbChange (BEAppManager +0x44) is 0x16BB36, and updateFrameBuffer 0x16A3B8 has no direct caller

- **Frontier ids:** F31 (row F31-H8). Continues E9650/E9651 (anchor definition) and E9661.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9705/notes.md` (working id e9705, written by a smaller local model; not material evidence) and the independent second-model check `artifacts/a6700-boot/analysis/notes/e9717-verify/notes.md` (claim C1). The verdicts below are the second model's. Scripts: `notes/e9705/scripts/` (`s1`..`s9`).
- **Date:** 2026-12-10. **Scope:** static only. No simulator run, no camera, USB, SD or `/dev/mem`.
- **Labels:** [O] observed, [O-neg] observed negative, [I] inference, [A] assumption, [U] unknown.
- **Identity (sha256):** `artifacts/a6700-boot/cp-fw/cpapp-b.bin` `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (Ghidra address = file offset + `0x108000`).

## 1. Verdict

| # | Claim | Verdict |
|---|---|---|
| 1 | The phase-2 reader `0x16B09E` is reached only through the latch word `0x016D25CC` | **CONFIRMED** [O] |
| 2 | The only nonzero writer of fbChange (`[BEAppManager+0x44]`) is `0x16BB36` | **CONFIRMED** [O], with the caveat in section 3 |
| 3 | `CpApp::AppUpdateIf::updateFrameBuffer` `0x16A3B8` has no direct callers | **CONFIRMED** [O] |

## 2. Observations

- [O] Object: `CpApp::BEAppManager` (vtable `0xCEF344`, slot 2 = main `0x16AA5C`). fbChange = byte `[obj+0x44]`; the gate is the global word `0x016D25CC`.
- [O] Stores to `+0x44` inside BEAppManager code: `0x16BB36 strb.w r0,[r4,#0x44]` in `processMsgFrameBuffer` `0x16BA1C` with `0x16bb2e movs r0,#1` (the only nonzero write), and two clears in main `0x16AA5C` (`0x16B130`, `0x16B13C`, `strb.w fp`, `fp=0` from `0x16acec mov.w fp,#0`). Width-2/4 stores at `+0x44` in these functions: 0 sites.
- [O] `0x016D25CC` is built at four sites, all in main (`0x16AD8A`, `0x16ADAA`, `0x16AE98`, `0x16AF5C`; `binsearch consts 0x16D25CC`); the only CPU store is `0x16AEB0 str r0,[r5]`. A raw scan finds 0 literal-pool words `CC 25 6D 01`, so there is no `ldr`-from-pool access.
- [O] Phase-2 gate: `0x16af92 ldr r0,[r5]; cmp r0,#0; beq.w #0x16b138` skips the loop that contains `0x16B09E`. `0x16B09E` has no direct, `b.w` or `movw/movt` xref; it is a fall-through inside main's loop (`xrefs`: no matches).
- [O] The store at `0x16AEB0` carries two guards the E9650/E9651 anchor text did not name: `0x16aeaa ldrh.w r0,[sp,#0x38]; cbz r0 -> 0x16aed2` (the per-buffer vcall at `0x16ae28` must report a change) and `0x16aea6 ldr r0,[r5]; cbnz r0 -> 0x16aed2` (the store happens only while the latch is zero). The loop entry is gated by the framebuffer count `[sl+0x40]` (`0x16adc2`).
- [I] The latch is never cleared in the image (no store zeroes it), so the first kind-7-driven content change would open phase 2 permanently.
- [O] `who 0x16A3B8`: `direct calls: 0, b.w: 0`; one `movw/movt` construction at `0x16A970` (the BEAppManager ctor `0x16A94C`), which registers it through `0x565780` (`cpgrm::fbm::FBM_API_Regist_Output_Change_Cb`). The callback slot `0x016AE0E4` has one writer (`0xBD4924`) and one reader (trigger wrapper `0xBD4932`). The fire site is `0x5674a6..0x5674b0` (`ldr.w r1,[r4,#0x84]`, `blx r1`) in `0x56727C`.
- [I] The complete caller chain is one indirect path: GRM task `0x5686C8` (queue `0x9080003B`) -> executor `[hub+0xB8]` -> case 7 (decoder `0x566698`, type `0x102` -> kind 7) -> `0x56727C` -> trigger `0xBD4932` -> `0x16A3B8`. Non-code writers of `0x016D25CC` (DMA, AP link into CP DRAM) are not excluded statically [U].

## 3. Caveat on "only" and "sole" (second-model note)

The offset index of the static tools has a hidden far-entry and does not index register-built offsets. "Sole nonzero writer" and "only reader" therefore rest on the region scan of the BEAppManager functions plus the independent 14,896-hit linear sweep of E9651, not on one tool alone [I-strong].

## 4. Assumptions, failures, repeatability

- [A] The pinned `cpapp-b.bin` is the identity of the E9661 session. No failure was recorded for this re-check.
- Repeat with `a6700_binsearch consts 0x16D25CC --cp`, `a6700_refs who 0x16A3B8`, `a6700_refs writes --offset 0x44 --width 1 --in 0x16BA1C` and the scripts `s1`..`s9` of the notes folder.

## 5. Next boundary

The chain stays single-source: whatever opens the latch needs a kind-7 delivery on queue `0x9080003B`. The per-frame producer is the open question of E9663 section 8 and E9665/E9667.

## 6. Provenance

Map claim C9322 (`docs/map/sources/qemu-a6700.toml`); frontier row F31-H8 (`docs/a6700-cp/frontier/F31.toml`). The notes folders `e9705` and `e9717-verify` hold the source notes; `knowledge_map find E9705` lists them.
