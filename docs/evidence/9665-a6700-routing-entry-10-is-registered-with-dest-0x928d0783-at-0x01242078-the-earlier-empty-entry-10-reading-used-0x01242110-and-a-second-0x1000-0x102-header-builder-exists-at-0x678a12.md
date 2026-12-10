# E9665 — Routing entry 10 of the table at 0x01241E48 is registered (dest 0x928D0783, at 0x01242078); the earlier "entry 10 empty" reading used 0x01242110 (inside entry 12); the {0x1000,0x102} header has a second builder at 0x678A12

- **Frontier ids:** F31 (row F31-H8). Continues E9661 and E9663.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9708/notes.md` (working id e9708; a smaller local model, not material evidence) and the second-model check `notes/e9717-verify/notes.md` (claims C3, C4). Scripts: `notes/e9708/scripts/` (`s1_route_dump`, `s3_multirung_e10`).
- **Date:** 2026-12-10. **Scope:** static plus offline snapshot reads (`tools.research.a6700_ram`). No simulator run, no camera, USB, SD or `/dev/mem`.
- **Labels:** [O] observed, [O-neg] observed negative, [I] inference, [A] assumption, [U] unknown.
- **Identities:** `cpapp-b.bin` sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; rungs `f085-e81501` and ten others (section 2) of the local snapshot store.

## 1. Verdict

| # | Claim | Verdict |
|---|---|---|
| 4 | Routing entry 10 is at `0x01242078` with dest `0x928D0783`, not at `0x01242110` | **CONFIRMED** [O] |
| 3 | Entry 8 (`0x01242008`) holds dest `0x9080003B`; the only enqueue of `{0x1000,0x102}` is `0x67887E` | Entry 8 **CONFIRMED** [O]. "Only" **REFUTED**: a second builder exists at `0x678A12` [O]; whether it targets entry 8 is [U] |

## 2. Entry 10 (claim 4)

- [O] Table base `0x01241E48`, stride `0x38`: entry 10 = `0x01241E48 + 10*0x38 = 0x01242078`. Rung `f085-e81501` read: `10 0x1242078 00cf5920 0123d994 00000006 00000001 00000000 928d0783 ...` (dest = field at `+0x14`, source topic `0x90590818`). Entries 0..12 are populated (13 entries); entry 13 and above read zero, matching the dispatcher bound `cmp r6,#0xc` at `0x6C8362`.
- [O] Entry 10 is byte-identical in all eleven rungs read (`f085-e81501`, `f085-e81000`, `f142-e80000/79000/78000`, `p003-e60000/55000/50000/45000/40000/e35000`): dest `0x928D0783`, topic `0x90590818`, `+0x08 = 6`, `+0x0C = 1`. The registration predates the oldest stored rung.
- [O] The address of the earlier reading, `0x01242110`, falls inside entry 12 (`0x012420E8..0x01242120`, its zero padding tail) and reads all zero in every rung. This is an address-arithmetic error, not an empty entry.
- [O] Other entries (dest `+0x14`): 0 and 1 `0x905A0048`; 4 `0x91670464`; 5 `0x9058003F`; 7 `0x909A015A`; 8 `0x9080003B`; 12 `0x905A0048`. Entries 2, 3, 6, 9, 11 carry the default-init pattern of `0x677EA0` (`+0x08/+0x0C = 0xFF`, dest 0): registered with a null dest, not unwritten.

**Correction.** The earlier readings "entry 10 empty" and "every per-frame notify is dropped" came from the working notes of the local model (E9668 section 1b, E9673 section 1, E9707; all untracked research notes). A search of the tracked documentation (`docs/`, `AGENTS.MD`) found no record that carries the claim, so no tracked record needed a note. The notes `e9708` and `e9717-verify` state the correction; the consequence for the F31-H8 reading is only that "entry 10 empty" is not a reason for a drop. What entry 10 is wired to stays [U]: dest `0x928D0783` is one of the queues the OSD-pin handshake `0x19D37C` posts to (E9653).

## 3. Second enqueue site (claim 3, "only" refuted)

- [O] `binsearch consts 0x01021000` finds two construction sites: `0x67887E` and `0x678886` in fn `0x678782` (table entry 8, `0x38`-byte body), and `0x678A12` and `0x678A1A` in fn `0x6789A8` (`+0x6A`: `0x678a12 movw r1,#0x1000 / movt r1,#0x102 / movs r1,#0x48 ... bl 0x678f98`).
- [O] Both functions build the same header word and send through the helper `0x678F98` with `[obj+4]`, `[obj+0x14]`. `0x6789A8` uses a `0x48`-byte body and has five callers (`0x6EC9C8`, `b.w 0x68EE5E`, `b.w 0x68EE70`, ...).
- [U] Nothing shows that `0x6789A8` targets entry 8; "only" is unproven for the static census of senders. The key writer `{0x2001,0xF01D}` / `0x6C7A56` / `0x6C7A78` part of the notes was not checked by the second model here (see E9667).
- [O] In the cold co-sim run of E9667 the second site never ran (`E9718_GRM_ENQ_B` 0 hits) while `0x67887E` ran 1976 times.

## 4. Assumptions, failures, repeatability

- [A] Snapshot reads use the identity of the stored rungs listed above; no absent pages were reported. No failure recorded.
- Repeat with `a6700_ram --rung <rung> --cp 0x01241E48 --len 0x1C0 --words` and `a6700_binsearch consts 0x01021000 --cp`.

## 5. Next boundary

Static: who calls `0x6789A8` (five callers) and whether its destination resolves to `0x9080003B` (dest field of the object it receives).

## 6. Provenance

Map claims C9323 and C9324 (`docs/map/sources/qemu-a6700.toml`); frontier row F31-H8. Notes folders `e9708`, `e9717-verify`; `knowledge_map find E9708` lists them.
