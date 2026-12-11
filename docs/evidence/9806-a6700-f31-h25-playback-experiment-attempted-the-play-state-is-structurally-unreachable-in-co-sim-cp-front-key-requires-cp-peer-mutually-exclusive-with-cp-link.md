# E9806 — F31-H25 next experiment attempted: the PLAY/playback state is structurally unreachable in co-sim (cp-front-key requires cp-peer, mutually exclusive with cp-link); the playback branch of the wake-producer candidate list closes as "needs a model decision"

Record: E9806 (2026-12-12). Round E9806 of the a6700 frontier chain, the experiment named in
row F31-H25 (`docs/a6700-cp/frontier/F31.toml`, owner_note by E9805) and NEXT_SESSION step 3:
does ANY UI state (PLAY / playback, the E9451/E9452/E9462 recipe) post the display wake
`0x902804B7`?

**Run kind:** three cold gated-run attempts with the opt-in stand-in input `cp-front-key` and the
E9453 `ap-keys-play` schedule on the co-sim lineage (preset `e9772-head`). All three were refused
at QEMU startup by machine contracts; no guest run happened; every refusal receipt is kept.

## 1. Inputs and identities

- Schedule `artifacts/a6700-boot/keys/ap-keys-play.txt` (E9453, guest ms): enter 40000 (dismiss
  the NTSC notice), PLAY 56000, RIGHT 70000/80000, LEFT 90000, PLAY 100000 (leave playback).
- `A6700_BACKUP=.../artifacts/a6700-boot/keys/Backup-keys-overlay-e9451.bin` (map A + FRONT
  records, hash-pinned by `a6700_backup_keys_overlay`), `--ap-opt cp-front-key=on`, gates
  `e9804_probe_gates.txt` (CP wake chain + control) and `e9805_ap_gates.txt` (AP osal).
- Preset `e9772-head`, pinned binary `bins/lensdet-1521a1ee/qemu-system-aarch64`
  (sha256 `1521a1ee...e0ccb74`), `--epoch 104000 --max-wall 2400 --cold`.

## 2. Observations (all three refusals)

[O] c1 (`gate-e9806-play-c1`, refused, exit 40 at 0.0 s): `--sd-card` routes the E9789 contract
`cp-front-media=16000` to the CP machine and the AP QEMU died: `Property
'sony-a6700-cp-machine.cp-front-media' not found`. The pinned lineage binary predates the
property; the emulator source carries it (`hw/arm/sony-a6700-cp.c:8096`). Receipt:
`/home/simon/a6700-runs/gate-e9806-play-c1*`.

[O] c2 (refused, exit 40 at 0.0 s): without `--sd-card`, the AP QEMU died:
`cp-front-key requires cp-peer=on: the 0x90280132 sync reply rides the peer transport's ack
path`. Receipt: `/home/simon/a6700-runs/gate-e9806-play-c2*`.

[O] c3 (refused, exit 40 at 0.0 s): with `cp-peer=on` added, the AP QEMU died:
`cp-link and cp-peer are mutually exclusive: cp-peer is the in-process producer, cp-link is the
typed frame transport (choose one)`. Receipt: `/home/simon/a6700-runs/gate-e9806-play-c3*`.

[O] Context from E9805 c2: `E9771_AP_OSAL_SND_SYNC_MSG` logged only 34 hits over 60 s where a
10 ms front-key poll would give ~6000 - the front-key poll did not run continuously on this
co-sim stack state; where it starts is [U].

## 3. Inference

[I] STRUCTURAL BOUNDARY: on the co-sim lineage the only AP-side front-key injector is the
`cp-front-key` stand-in, which requires `cp-peer` (the in-process AP-only producer), which the
machine refuses alongside `cp-link` (the co-sim typed frame transport). The `ap-keys`
menu/play/power bits feed only the stand-in word. In co-sim the real CP answers `0x90280132`
with its own front-key server `FUN_0058b6e4` (E9451) whose key-state struct `FUN_00bfc69e()+0x18`
has a hardware producer that is [U] and unmodelled (E9451 M6). Therefore the PLAY/playback UI
state - the E9805-named next candidate for the wake producer - cannot be reached in co-sim with
the current model, and no playback experiment is interpretable there.

[I] The playback branch of the F31-H25 candidate list closes as "unreachable in co-sim without a
model decision". The remaining candidates: (a) the sub-micro ObjPower producer class (L3 lineage,
not connected to co-sim by design), (c) a run-time-config qid this lineage's configuration does
not carry.

[I] Named next work, opened as row F31-H26 (static): find in `cpapp-b.bin` what writes the CAkey
words into the key-state struct (xrefs around the writers of `FUN_00bfc69e()+0x18`, the front-key
server `FUN_0058b6e4` and `FUN_00bf97c8`), identify the source register of the CP key state, and
check whether the emulator CP machine models that register (E9451 M6 contract). If the source is
a modelled register, the co-sim can inject front keys without `cp-peer` and the playback
experiment becomes runnable; if not, the register model behind the M6 contract is the model
decision and the boundary.

## 4. Assumptions, failures, limits

- All three receipts are failed receipts kept unmodified; no guest instruction ran in any of the
  three attempts (both QEMU processes refused the machine options at startup).
- No value was forced; the stand-in never engaged (`cp-peer` never ran); no gate byte was poked.
- [U] Whether the real CP answers `0x90280132` at all on this stack state was not measured
  (E9805 c2 AP gates show the poll barely ran); this does not change the boundary - the CP-side
  key-state producer is [U] regardless.
- DEV_FRICTION (docs/a6700-cp/DEV_FRICTION.md): the option-combination refusals surface only at
  QEMU startup; a plan-time preflight of machine-option combinations would have saved two
  launches.

## 5. Repeatability

Commands are in `artifacts/a6700-boot/analysis/notes/e9806/notes.md` §1-§2 and the three refusal
receipts; working notes §1-§4 beside them. The refusals are deterministic (machine contract
checks at option parse); no timing dependence.