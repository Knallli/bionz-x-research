# E9666 — The OSD notify ring at 0x026362E4: layout, one writer (the kind-7 handler 0x56727C), and write = read = 0x180 with count 0 in every stored rung, so all notifies predate epoch 32500

- **Frontier ids:** F31 (row F31-H8). Continues E9661 section 4 and E9663.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9712/notes.md` and `notes/e9713/notes.md` (working ids e9712, e9713; a smaller local model, not material evidence), checked by `notes/e9717-verify/notes.md` (claim C2). Scripts: `notes/e9712/scripts/`, `notes/e9713/scripts/` (`s1_ring_sweep`).
- **Date:** 2026-12-10. **Scope:** static and offline snapshot reads (`tools.research.a6700_ram`). No simulator run, no camera, USB, SD or `/dev/mem`.
- **Labels:** [O] observed, [O-neg] observed negative, [I] inference, [A] assumption, [U] unknown.
- **Identities:** `cpapp-b.bin` sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (identical in all 19 rungs); AP-side images under `usr_full/` for the negative scan (section 3).

## 1. Verdict

| # | Claim | Verdict |
|---|---|---|
| 2a | Ring `0x026362E4`: count `+0x2004`, write `+0x2010`, read `+0x2018`; the only writer is reached from the kind-7 handler `0x56727C` | **CONFIRMED** [O]; "kind-7 handler" for `0x56727C` is the notes' label, verified only as the sole writer |
| 2b | Write = read = `0x180`, count 0 at `f085-e81501` and `e9575-e32500` | **CONFIRMED** [O] (both rungs re-read by the second model) |
| 2c | Hypothesis "the AP delivers the notify through this ring" | **Refuted** [O-neg] for the CP image and the AP images in `usr_full` |

## 2. Layout and writer

- [O] `OsdPinIF::Initialize` `0x5659F0`: ring vtable `0x00E7D804` at `ring+0x00`, count at `+0x2004`, a `SemLock` at `+0x2008`, cursors `+0x2010/+0x2014` (write/next write) and `+0x2018/+0x201C` (read/next read); `hub+0x88 = 0x026362E4`. Slot geometry: 64 slots of `0x80` bytes from `ring+0x04`, advance `+0x80`, wrap at `0x2000`.
- [O] Push side `0xBD5818` (AllocSlot): returns 0 at count `0x40`, else `[ring+0x2014] = [ring+0x2010] + 0x80` and returns the slot. Its only caller is `0x56727C` (`0x5672DA`, `0x5673F0`), which commits with `0x5672F6 str r0,[r6,r1]` (`[+0x2010] = [+0x2014]`) and increments the count. Read side `0xBD5702` (CommitEntry): `[+0x2018] = [+0x201C]`, count--. The reader is `0x564E44`, called from `CpApp::BEAppManager::processMsgFrameBuffer` `0x16BA1C`, which then sets fbChange (E9664).
- [I] The ring sits downstream of the kind-7 delivery (push, then the hub pair fires `updateFrameBuffer`); it is not a delivery channel into it. The offset index returns 0 sites for `+0x2010` (large offsets come from `movw`), so the writer census was done by disassembly, not by the index.

## 3. AP side

- [O-neg] `C_DataflowInfra_StdData_OSD::C1` (`dataflowInfraFramework.so` `0x35488..0x354F4`) wraps a caller-supplied buffer; 0 direct `bl` sites into it or the OsdNotifyOutput setter/getter in the library; the LE word `0x026362E4` occurs 0 times in all 50,549 files under `usr_full/`. The library has no ring, shared-memory, DMA or BAR transport family.
- [O] Correction of the working notes (e9710): rel `0x35550` is `C_DataflowInfra_StdData_AUDIO::C2`, not the OSD constructor.

## 4. Stored rungs

- [O] `f085-e81501`: ring vtable set, count 0, write `0x180`, read `0x180`; nonzero bytes of the slot area: 30 (slots 0 and 1 only). Slot 0 holds one residual sub-entry (count word 1).
- [O] 19 stored pair rungs, oldest to newest (`e9575-e32500` to `f085-e81501`): vtable `0x00E7D804`, hub `+0x88 = 0x026362E4`, count 0, write = read = `0x180` in every rung; fbChange byte `[0x011EBC2C]` = 0 and latch `0x016D25CC` = 0 in every rung; BEAppManager vtable `0x00CEF344` at `0x011EBBE8` in every rung. `cpapp-b.bin` is identical in all rungs.
- [I] The write cursor advanced three slots (3 x `0x80`) before epoch 32500, the oldest stored rung; no rung bracket contains the producer, and a rung-started run cannot catch it. A gated cold start is the only way (done in E9667).

## 5. Assumptions, failures, repeatability

- [A] The BEAppManager object address `0x011EBBE8` is deterministic (pool memory), verified by vtable in all 19 rungs.
- [U] Which of the three early pushes fired the hub pair, and which were the sequence-init push inside `0x56727C`.
- Repeat with `a6700_ram --rung <rung> --cp 0x026382F4 --len 0x10 --words` (`0x026362E4 + 0x2010`) and the scripts of the two notes folders. The ring offsets in the notes (`+0x2010`) are relative to the literal ring address, not to the word stored at `0x026362E4`.

## 6. Next boundary

A gated cold boot (E9667). Static: the origin of the filled output state of `0x56727C` (E9667 section 4).

## 7. Provenance

Map claim C9325 (`docs/map/sources/qemu-a6700.toml`); frontier row F31-H8. Notes folders `e9712`, `e9713`, `e9717-verify`.
