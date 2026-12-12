# E9871 — `Bnb_DwnldReq` key `0xFA0009` is read from Backup map A (the blob at CP PA `0x04000000`, block a) and holds the all-ones sentinel; block b holds `0x8_09108000`, the `bonobo.bin` placement (static analysis, no runs)

**Date:** 2026-12-12 · **Round:** E9871 · **Type:** static analysis of `cpapp-b.bin` plus the existing `gate-e9870-cold` trace; no QEMU run, no camera access, no machine-code change.

Labels: [O] observed (bytes, trace), [I] inferred from disassembly, [U] unknown, [A] assumption.

This record supersedes the two-candidate [U] in the E9870 record (DmmCfg preload, AP link message or SIO payload) and corrects the attribution of the config DB to `DmmCfg.bin` in the e9870 diagnosis note: `DmmCfg.bin` is the `0x09A08E00` unit-config stream parsed by `0x591F04`, not a BK4 map.

## Inputs

- `cpapp-b.bin` (CP VA = file offset + `0x108000`); the existing trace of `gate-e9870-cold` (harness.json `cp` params).
- Backup used by that run: `analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB-ms-lg.bin` (sha256 `942a3723...7712b`); stock `run/fat/Backup.bin` (sha256 `63a1f044...5823`), both under `artifacts/a6700-boot/`.
- `bonobo.bin`: `artifacts/a6700-boot/analysis/cp-sa-block-9313/extract/bonobo.bin`, 172144 B (`0x2A070`), sha256 `7d4e82856c57fef760e2254b194d0330a38180bdd397b4d3a19442243623d9e9`.
- Working scripts of the note: `bk4_lookup.py` (firmware-algorithm lookup), `win_table.py` (table `0xCD0960`), `ww.sh` (who-wrote over the e9870 trace); kept in the round note directory, not tracked.

## 1 The key store and its value

- [I] `0xBCCEDA(key)`: module `(key>>16)&0xFF` selects a per-module mutex (`[0x11A6CF0+4*module]`); `0xBCD466` resolves the key to an entry of BK4 "map A"; `0xBCD4FC` returns the size (must be 8, else not-found path `0xBCCF18` returns 0:0); `0xBCD530` returns the data pointer; `ldrd r4,r5,[r0]` is the 64-bit value (r0:r1 on return).
- [I] Map A is installed by `0x551F48`: `[0x19CA35C]` = header base, `[0x19CA360]` = base + `0x100` (directory, 6-byte records: u16 count, u32 start index), `[0x19CA364]` = base + `0x100` + 6 * count (entry table, 6-byte records: u16 tag, u32 off; top byte 0 or `0xFF` = size read as u16 at base+off, data at +4/+2, other top byte = inline size). Map B (`0x551FC0`, `[0x19CA368/36C/370]`) is NOT read by `0xBCCEDA`.
- [O, trace] who-wrote `0x19CA35C` = `0x4000000` (pc `0x551F60`, icount 156979551); `0x19CA360` = `0x4000100`; `0x19CA364` = `0x4001432` (count 819). So map A is the Backup blob loaded flat at CP PA `0x04000000` (`sony-a6700-cp.c` `backup` param, `CP_BACKUP_ADDR`), that is file block a at file offset 0. It is not `DmmCfg.bin`.
- [O, static; `bk4_lookup.py` and `tools.research.cp_volume` lookup agree] key `0xFA0009` in block a: directory[`0xFA`] = (596 items, start 20742); entry at file `0x1FA8C`, raw `00 00 bc e0 06 08` (tag 0, off32 `0x0806E0BC`: size byte 8, data at file `0x6E0BC`); value bytes `ff ff ff ff ff ff ff ff` = `0xFFFFFFFF_FFFFFFFF` (all-ones sentinel). Size 8 means "found" (`0xBCCF18` never ran, consistent with E9870).
- [O] The same value is in the stock `Backup.bin` block a (entry offset `0x6D5BC`). Block b (map B, file `0xE5000` in the overlay) holds `00 80 10 09 08 00 00 00` = `0x8_09108000` for this key.
- [O] Provision: the harness passes the overlay Backup via `backup=` (harness.json `params.backup`); `cpapp` installs map A from block 0 and map B from block 1 (E9219/E9221). Nothing else (SIO, AP message) writes the entry: the Backup region is a read-only blob and no CP store to the `0x19CA35C` table other than the install was seen.

## 2 The windows of table `0xCD0960` (stride `0x20`) [O bytes]

| # | start64 | xlat64 | size64 | meaning |
|---|---|---|---|---|
| 0 | `0x5_0000_0000` | `0x8000_0000` | `0x7E00_0000` | segment 5 to CP `0x80000000..` |
| 1 | `0x8_0000_0000` | 0 | `0x8000_0000` | segment 8 to CP PA `[0, 0x80000000)`: CP DRAM |
| 2 | `0xFE000000` | `0xFE000000` | `0x500000` | loader window 0 (identity) |
| 3 | `0xFE800000` | `0xFE800000` | `0x500000` | loader window 1 (identity) |

A fifth row (`0x80000000` to 0, size `0x7E000000`) exists, but the loop at `0x3E8748` tests only four rows.

- [I] Translation (`0x3E877A..0x3E8786`): value - start + xlat (64-bit); `beq 0x3E885A` is taken only when the high word of the result is 0; then `blx 0x5F278C(low)`. `0x5F278C` (ARM) calls `0x605A10(addr,&flags)`, a software page-table lookup (walker `0x60ECFC` over `[0x19DF844]`); it returns the address when the call returns 0 and flag bit 2 is clear, else 0. The CP address must therefore be mapped by the CP's own MMU tables [flag semantics U].
- [I] `0x8_xxxxxxxx` is the AP PCIe outbound view of CP DRAM (AP machine `A6700_ICDT_OUT_BASE 0x8_0000_0000`, CP PA = addr - `0x8_0000_0000`), so `0x8_09108000` = CP PA `0x09108000`, which is already RAM in the model (`cp.dram`, `[0, 0x10000000)`). No new window is needed.
- [O] `0x8_09108000` is the `bonobo.bin` placement: E9233 manifest record 0 `\bonobo.bin` `0x8_09108000..0x8_09138FFF` (`0x31000` B); E9311 item `0x7B` = `0x8_09139000` is the next page. `bonobo.bin` (`0x2A070` B) fits. "Bnb" is Bonobo, the H8 IS/lens MCU (R3 section 2.2, flag `uc_BonoboDownloadOK`); `Bnb_DwnldReq` downloads its firmware over CP SIO.
- [I] If the value is `0x8_09108000`: window 1 matches, r5 = `0x09108000`; case 1 at `0x3E88D8` then sets `[0x1944138]` = r5 + `0x29070` = `0x09131070` and `[0x1A0A7E6]` = `0x5400`.
- [I] With the all-ones sentinel every window fails (value - start >= size); with the key absent (`0xBCCF18`, 0:0) every window also fails (0 < start; `0xFE...` > 0). Both end with r5 = 0 and the abort at `0x29070`, the E9870 observation.

## 3 The consumer and the frame builder `0xA50832` [I]

- `0x3E8728(r8 = case 0..5)` is a TBH switch over image segments of the bonobo image at base r5. `0xA50318(i)` builds packet i: i <= 1 an 8-byte control frame `39 0E ..` without data; i >= 2 a data frame from `[0x1944138] + (i-2) * [0xA7E8]` via `0xA50832(src, hdr, words)`, then `bl 0x3E2A40(.., 3)` SIO send (frame buffer `0x11E16E0`).
- `0xA50832` is an SIO frame builder, not a checksum verifier (corrects the "checksum loop" wording of E9870): it writes frame bytes `39 0F`, 16-bit fields, copies `words*4` source bytes with `ldrb [r0]`, folds even and odd bytes into two XOR parity bytes appended after the payload and accumulates a 16-bit sum in `[0x1A0A7F0]`. It has no expected value and no mismatch branch. Chunk size `[0x1A0A7E8]` = `0x10` (trace: pc `0x3E91C8`). A zero source gives a zero frame plus parity `0x36/0x00`, no abort.
- [O] `0xA50832` was called 3 times (icount 169672195..169910119); the third faults.

## 4 SIO involvement

- [O/I] Nothing from SIO RX reaches the key, the windows or the base: the key comes from the static Backup blob, the windows are static, r5 comes from the window math. `[0x193EDB5]` (= `[0x193ED14+0xA1]`) and `[0x1944130]` show only the BSS clear (pc `0x612994`, icounts 11726585 and 11729591).
- [I] `0x1944130` has one static writer, the setter `0xA502BA` (called twice from `0x3E1840` at `0x3E2144` / `0x3E216C`, the debug job `job_tc_set_Debug_Bonobo_dynamic_update`, value `[0x167BC48+0xD8]`, gated by byte `[0x1943C1C]` == 1); it overrides r5 only if `0x193EDB5` != 0.

## Conclusion

The missing piece is a data input, not a hardware window: (a) which BK4 block the loader places at `0x04000000` as map A (the harness uses the stock order, where block a is a stale write-cycle generation with 202 sentinels in module `0xFA` and `0xFA0009` = all-ones; the real loader selection is [U]); (b) the loader-placed `bonobo.bin` at CP PA `0x09108000` (no `cp-preload` entry; zeros otherwise).

## Proposal (NOT implemented, untested)

1. Backup slot choice: implement the specified `cp-backup-slot=a|b|ring` (E9233; not present in `sony-a6700-cp.c`) as opt-in, or rebuild the ms-lg overlay on the slot-ring layout (existing artifact `Backup-configE-slot-ring.bin`: map A `0xFA0009` = `0x8_09108000` [O]). Opt-in or harness-set, because the real selection is [U]; default stays the stock order.
2. Preload `bonobo.bin`: `--cp-preload 0x9108000=<bonobo.bin path above>` (ends `0x9132070`, no overlap with `idt_cam` at `0x9139000`); a harness-level data input, no new C code.
3. No memory is mapped and the abort behaviour is unchanged. Expected result [I, untested]: window 1, r5 = `0x09108000`, `0x605A10` must report it mapped (tomco memcfg1 region, uc), frames built from real bonobo bytes, SIO sends with 8 x `0x00` RX; the next boundary is the CP reaction to the absent Bonobo reply (INVENTORY X2).

## Open unknowns [U]

- Which block is map A on real hardware (owner decision pending on the Backup layout).
- The result of `0x605A10` for `0x09108000`.
- Why `0xA50832` calls 1-2 did not fault.
- Other writers of `0x193EDB5`.
- Whether the real loader places `bonobo.bin` at `0x09108000` before `cpapp` (the manifest says so; the loader trace was not seen).
- CP behaviour after `0x3E2A40` on a missing or zero Bonobo reply (timeout path not traced).

## Siblings

In the a6400 / a7c / a7rm3a sibling images `0xFE000000` appears only as the CXD90045 SRAM base; no bonobo or `0x8_` shared window and no comparable AP/CP shared region was found.

## Assumptions, failures, repeatability

No run was made; every statement rests on bytes of the named inputs and the existing trace. The note's scripts are one-off and untracked. Repeat: run `bk4_lookup.py` on the two Backup files with key `0xFA0009`, and `win_table.py` on `cpapp-b.bin` at `0xCD0960`.

## Next boundary

Owner decision on the Backup block used as map A (F31-H32), then the `bonobo.bin` preload and one short cold run past icount 169.9 M with gates `0x3E8748` (r0, r1), `0x731D52`, `0x731C3C`.
