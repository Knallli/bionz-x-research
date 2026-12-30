# E6700075 - ILCE-6700 simulator: the same 42 guest seconds take 254 s from ROM and 183 s from the checkpoint

**Date:** 2026-12-30 · **Type:** host performance; emulator harness, TCG, storage and build changes.

Labels: [O] observed; [I] inferred. Runs `int-spd-base`, `int-spd-final`, `int-spd-final2` under
`artifacts/a6700-runs/`. Times are wall time on an Apple M1 laptop **while other runs and builds used the host**
(load 5 to 30), so the factors are approximate.

## 1 Result

- [O] Base from ROM 559 s; new from ROM 254 s (x2.2); new from the boot checkpoint 183 s (x3.05).
- [O] Same icounts on all three machines (the resumed run: CP +3), the same epochs, all stored raw panel pictures
  byte-equal (sidecars differ only in wall time), same memory, register, log and card contents.

## 2 Method

- The machines run batches of lockstep boundaries among themselves instead of a round trip per epoch (`356db5f`;
  launcher `--boundary-channel fast`).
- CP delay-loop and AP `WFE` lock passes that cannot differ within an icount slice are counted without being
  executed; interrupt-mask changes stay in the TB loop (`0635eda`).
- One host write per ADMA pass and 1 MiB link sockets; the SD write-protect map keeps its address, so a boot
  checkpoint works with a 64 GB card (`c25af9b`). The checkpoint had been refused since 2026-12-25 [O].
- Profile-guided, thin-LTO build for Apple silicon; `A6700_PGO=0` gives the plain build (`2ae1663`).

## 3 Limits and dropped

- [O] A plugin does not see the skipped wait passes.
- Dropped: ending TBs behind known I/O instructions; it changed the AP and CP timing and the cause was not found.
- [I] x100 is out of reach with TCG (an ideal TCG about x20). Running the AP beside the CP would give at most x1.35
  and would change AP to CP timing; not built.
