# E9632 — P1A SPICA core slice: program/kick write order by Unicorn replay

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, 16,674,456 B, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, flat `ORIL` at base `0x635c6000` (same image as E9631).
- **Method:** indexes in `artifacts/analysis/` only; Capstone 5.0.7 Thumb-2 disassembly (`artifacts/analysis/spica/dis_*.txt`); `knowledge_map query 0xF3810000 / SPICA / 0xF3011204` run before reading evidence. Unicorn 2.1.4 replay of original instructions (`artifacts/analysis/spica/replay_p1a.py`): SpicaHwAccess program method `0x63a1ba50` (modes 0/1, units 0/1), monomial writer `0x63d709c4`, and submit/kick path `0x63a1bd70` → `0x63d70b8a`, with dummy RAM at the SPICA windows and recorded MMIO writes. Stubbed callees (recorded, return 0 unless noted): memset `0x63ab877c` (implemented), pbl acquire `0x63d66df8`, SYSV acquire `0x63d671aa`, register helpers `0x63d4dfae`/`0x63d4dfbc`/`0x63d4e228`/`0x63d4dfe2`/`0x63d4dff0`, notify `0x63a1c428`, poll `0x63a1b638` (configurable 0/1), log `0x63a1c1e4`, clock-select `0x63a1bb24`, tail `0x63a1b2d0`. Everything else ran original code. Read-only; no camera contact.
- **Labels:** [C] read from bytes/disassembly/replay trace. [I] inference.

## Question

P1A: which addresses carry control/kick/IRQ, in what write order; what do `+0x34` (pbl_clkctl) and `+0x38` (SYSV slot) select and must they precede a kick; what are the 3:2 Open Gate height limits.

## Observed

### Unit select (`0x63a1b9f4`, init) [C]

Stores unit byte `[obj+0x48]`; unit 0 → `[obj+0x2c]=0xF3810000`, `[obj+0x30]=0xF3817000`, `[obj+0x34]=0x1E`, `[obj+0x38]=0x27`; unit 1 → `0xF3910000`/`0xF3917000`, `0x1F`, `0x28`; invalid unit logs via `0x63a1c234` and zeroes `[obj+0x2c]`. Tail-jumps to `0x63a1b284` (channel init, E0851). Literal pools resolved with Thumb PC-alignment (word at `0x63a1ba3c = 0xF3810000`, `0x63a1ba40 = 0xF3817000`, `0x63a1ba44 = 0xF3910000`, `0x63a1ba48 = 0xF3917000`).

### Program write order (`0x63a1ba50`, replayed modes 0/1 × units 0/1) [C]

1. **pbl_clkctl acquire first:** `0x63d66df8(id=[obj+0x34], struct{0x000C0004, 0x00300010, 0, 0})` — before any MMIO write.
2. Reset/mask: `[B+0x00]=0x0F`, `[B+0x08]=0xFF` (B = `[obj+0x2c]` unit base).
3. **SYSV acquire:** `0x63d671aa(slot=[obj+0x38], struct{param, 2, 0})` where param is mode-derived (disassembly: mode 2→8, mode 3→0xD, mode 1→1, else 0; replayed mode 0 recorded `{0,2,0}`).
4. `[B+0x14]=0x00111111` (IRQ ack/class word; bit `0x100000` is the tested IRQ bit, below).
5. `[B+0xB0]=0`; if mode==0: `[B+0xBC]=0`; `[B+0xB8]=(mode==0)`.
6. `[B+0x28]=[B+0x78]=[B+0x20]=0`, `[B+0x18]=0x00111010` (config).
7. `0x63d7070a(obj+4, mode)`: stores mode `[obj+0x18]`, clears byte `[obj+0x1c]`, six helper calls (`0x63d4dfae`×3 + `0x63d4dfbc`×3 with `(chan_ptr, 0xF)` for sub-object fields +4/+8/+0xC; stubbed in replay — fake sub-object channel pointers were zero, recorded as an assumption).
8. `0x63d7088a(obj+4, cfg)`: `[obj+0x14]=cfg`; descriptor `{[sp+4]=(cfg?4:6), [sp+5]=7, [sp+6]=1}` → `0x63d4e228` ×2 (sub-object +4/+8); then `0x63d70830(obj+4, cfg)`: descriptor `{[sp+4]=(cfg?4:6), [sp+5]=7, [sp+6]=1, if cfg: [sp+9]=1, [sp+0xa]=0xFFF, [sp+0xc]=0x80}` → `0x63d4e228` ([obj+0xC]). Return 0.
9. Object flags: byte `[obj+0x45]=0`, `[obj+0x46]=0`, `[obj+0x47]=1`, `[obj+0x44]=0`.

Unit 1 replay is identical modulo base (`0xF3910000`) and ids (`0x1F`/`0x28`).

### Monomial writer (`0x63d709c4`, replayed x=1000, y=2000, z=3000, w=4000) [C]

- `[B+0x100] = cfg[0]` verbatim; then two 9-word Q11 tuples. Tuple 1 from `(x=cfg+0x0C, y=cfg+0x14)`: `+0x104=x, +0x108=(x²>>11)&0xFFF, +0x10C=(x³>>22)&0xFFF`-style sequential Q11 terms …, `+0x11C=y, +0x120, +0x124` (recorded: 1000, 488, 238, 476, 976, 952, 2000, 1953, 1907). Tuple 2 from `(z=cfg+0x10, w=cfg+0x18)` at `+0x128..+0x148` (recorded: 3000, 298, 436, 582, 1763, 1347, 4000, 3716, 3161). Spot checks scripted: `+0x100/+0x104/+0x108/+0x11C` exact.
- All four coordinates are masked to 12 bits (`lsl #0x14; lsr #0x14`) before use — the engine-side coordinate bound is 4095. **No height compare** (2160/3376/4000) exists in this function or in `0x63a1ba50`/`0x63a1bd70` (disassembly + index `literal_ref` query for those constants in the consumer functions: none). Tile-height limits for 3:2 are therefore enforced upstream (resizer geometry), not in the SPICA programming path sampled here.
- Tail: `[B+0x38]=0` write after the tuples, then `0x63a1b2d0(obj+4, 0, 0)` (stubbed), return 0. If `[obj+0x3c]` (mode) is 0, the writer sets byte `[obj+0x45]=1` early.

### Submit/kick (`0x63a1bd70` → `0x63d70b8a`, replayed) [C]

- `status = [B+0x10]`; ack write `[B+0x14] = status` (W1C; bit `0x100000` tested).
- Notify `0x63a1c428(unit, maskA, status)`; if bit set and byte `[obj+0x47]==0`, notify again (maskB) and clear `[obj+0x47]`.
- Poll `0x63a1b638(obj+4, status & ~0x100000)`: return 0 → return that masked status, no kick writes. Return nonzero → log `0x63a1c1e4`, clock-select `0x63a1bb24(obj)`, then kick: `[B+0x20]=0`, `[B+0x04]=8`, sync helpers `0x63d7078c` (per-channel `0x63d4dfe2`/`0x63d4dff0` probes, stubbed 0 → skip path), `[B+0x04]=0xF`, `[B+0x0C]=0xFF`; return −1. Replay recorded exactly this sequence for poll=1 and its absence for poll=0.

## Assumptions

- Fake object/cfg contents as in `replay_p1a.py` (channel pointers inside obj+4 zeroed, so helper-call arguments for `0x63d4dfae`/`0x63d4e228` record 0 — order/count only, not channel identity).
- Stubbed callees return 0 (poll configurable); MMIO is dummy RAM recording writes, no device model.
- Unit-1 monomial/kick symmetry is by shared code through `[obj+0x2c]`; only the ba50 program path was replayed for unit 1.

## Still open

- Semantics of the pbl/SYSV acquire structs beyond ids/params above; what breaks on SYSV frame-clock disagreement (no consumer of `[obj+0x44]` sampled here beyond E0874's `0x63a1bbb2` citation).
- Who reads the monomial block in hardware terms (engine-internal; no firmware reader expected, cf. E0846 pattern).
- `0x63a1bb24` clock-select internals (table lookups by `[obj+0x4c]`/`[obj+0x50]`, tail into `0x63a1b568`) — stubbed in the kick replay.
- Tile-height enforcement upstream in the resizer (P2A/P1B territory).

## Shard update

P1A items `0xf3810000`, `0xf3910000`, `spica.unit0.pbl_clkctl`, `spica.unit0.sysv_slot` → `SPEC_READY` (original-code replay above); E9632 added to those four items.
