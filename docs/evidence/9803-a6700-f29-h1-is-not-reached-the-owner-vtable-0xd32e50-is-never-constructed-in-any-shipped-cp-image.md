# 9803 — F29-H1 is not-reached: the owner vtable 0xD32E50 is never constructed in any shipped CP image

Date: 2026-12-11 · Round: E9803 · Row: F29-H1 (readiness reset) · Mode: static, no run.

## Observations

1. [O] **Vtable identity re-verified** (mapping convention): file offset `0xC2AE50` (`cpapp-b.bin`, VA = offset + `0x108000`) holds the E9639 vtable — 55 Thumb slots, zero terminator at slot 55, slot 10 = `0x760092`, slot 25 = `0x76040E`.
2. [O] **The vptr value `0x00D32E50` is never constructed or stored in `cpapp-b.bin`:**
   - `a6700_binsearch consts 0xD32E50 --cp` → 0 construction sites (every partial MOVT hit implies another constant: `0xD33404`, `0xD324CC`, `0xD32E04`, `0xD32E2C`, ...).
   - Whole-file LE literal scan `50 2E D3 00` → 0 hits (17,892,024 B).
   - `a6700_disasm xrefs --cp` (ghidra space) → no matches.
3. [O] **All 9 other CP images are negative** for the same LE literal: `DGU.bin_`, `DmmCfg.bin`, `loader_spi.bin`, `mini_ldr.bin`, `MIS.bin`, `OldAmtCL.bin`, `pcie_phy_fw.bin`, `SysSound.bin`, `cpImg.dat`.
4. [O] **Nearby constants are table dispatches, not vptr bases:** `0xD32E04` (built at `0x2535AA`) and `0xD32E2C` (at `0x2536A4`) are typed-decoded as `ldr r5,[r1,r0,lsl #2]; blx r5` dispatch reads. A hypothetical `+0x50` base `0xD32E00` has 0 construction sites.
5. [O] Prior gate evidence stands: E9639 `e9639-g2` (11 of 13 gates zero, control fires), E9643 `e9643-sa`/`e9643-na` (none of the four stores or their callers executes; readiness and release flag stay 0).

## Inferences

6. [I] The owning class of the four `+0x5C` stores cannot be instantiated from any shipped CP image; the stores are statically unreachable, not merely window-unreached. A "rebuilt accessor" reset has no write source in any shipped image.
7. [I] With H2 held (E9644 counter model) and sufficiency already shown (E9645, C9282), no simulation progress depends on H1. Row F29-H1: `open` → `not-reached`.

## Unknowns

8. [U] Runtime arithmetic vptr writes (generic `base + offset` loops) are not excludable statically; a real-camera H-restart reset, if it exists, would originate from host-/loader-side object creation outside the shipped images.

## Boundary and next

- F29-H1 closed as `not-reached` with this record and E9639/E9643 as `evidence_against`.
- Open rows remain F29-H5 (input-15 wiring; needs physical mux decode) and F31-H7 (doorbell edge semantics; needs owner approval). Candidate new frontier: AP kernel UIPC / appFw host-osall routing decode (E9802's remaining producer class for queue `0x902804B7`).

Inputs: `artifacts/a6700-boot/cp-fw/cpapp-b.bin` and the 9 sibling CP images; tools `tools.research.a6700_binsearch consts --cp`, `tools.research.a6700_disasm disasm/xrefs --cp`. Notes: `artifacts/a6700-boot/analysis/notes/e9803/notes.md`. No run; prior receipts referenced, not re-run.