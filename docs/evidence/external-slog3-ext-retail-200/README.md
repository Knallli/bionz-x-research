# External receipt: S-Log3 Ext (`SLog3Ext.mod`) on ILCE-6400 retail FW 2.00 (`8.2.5.7`)

Date: 2026-11-30. Contributor: the author of the change that adds this file, working with AI
assistants. Scope: a new RAM-only mod `mods/slog3_ext/` that continues Sony's S-Log3 tone record
above input 4096, checked with Sony's own EC evaluator, and a persistence check in the E0786
emulator. This record is **not an upstream a6400 milestone** and does not change the status
snapshot or its test count. **No physical camera, no recorded picture, no measured image quality.**

Target: public-updater build `8.2.5.7`, `av-cam.bin` SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`. Tools: retail disassembly,
Unicorn (the mod's own code and Sony's original routines), the E0786 QEMU machine with Mod Loader
v2, the `nfc-rfdet-idle` machine option (#678) and the read-only `avtrace` plugin. Run `p1` also
loaded `MovieNR.mod` (`mods/movie_nr/`, proposed separately); its persistence result bounds both
mods together.

## S-Log3 record 31 and `SLog3Ext.mod`

- QEMU (o2, PP8 selected in the menu): the EC work record `0x643E910C` selects slot 63 = record 31
  (`+0x639 = 31`, `+0x636 = 1`), holds codes (`+0`) 84 … 799, 803 ×9 and knot positions (`+0x330`)
  4, 8 … 4096, 4608 … 8191, an identity middle curve, input `+0x6BE = 800` and result 798. Five copies
  of the curve (`0x643E5B34`, `0x643E7C98`, `0x643E8818`, `0x643E910C`, `0x6440AF64`), each followed by the
  pair-swapped exponents; none in Backup RAM (PP off or PP8). Wide flag `0x64490B5A = 0`.
- Fit of Sony's knots 40..87 to the published S-Log3 formula (B): `x = 0.0013508·(L − 5.0)`, rms 0.27
  code, max 0.50. Clip at `L = 4096` = 4.94 stops over 18 % grey; `L = 8191` = 5.94.
- Extension (anchored at 803): knots 88..95 = `816 828 839 849 858 867 874 882` (unanchored formula
  gives the same within 1 code). 8-bit, quantiser `round(v/4)` assumed (C): top stop 1 → 21 codes,
  168 → 188 distinct, top code 201 → 221 (≈201 is the output of that assumed quantiser, not a
  measured level); every code at or below `L = 4096` identical.
- Sony's three-stage EC evaluator (`0x63BA88B8`, Unicorn, the QEMU work record): identical result for
  all 1,024 inputs with the live wide flag 0 (A for that evaluator call). This is a safety property —
  exposure control is not disturbed at the live flag value — not a statement about the picture; with
  wide flag 1 (not observed) 71 inputs ≥ 803 differ.
- `SLog3Ext.mod` 1,624 B, `d7df39d4d9482d9d091527b3ccb6a1d788e08903222f4bf4ee0d70b073ba1f8b`: writes words
  88..95 of record 31 after checking the build, slot 63 and an FNV-1a of the other 97 words. After a
  write error it writes every top word back to stock and reads each back: `rb=stock` only when all
  eight read back stock, else `rb=fail` (error code 8). OFF also restores a partial application (each
  top word stock or ours). Unicorn (`tests/test_slog3_ext_mod.py`, 11 tests): only those 32 bytes
  change, OFF restores the image, Sony's evaluator unchanged for 0..1023 (and 800 → 798 as in QEMU),
  fail-closed cases, a failed write with a verified rollback, a failed rollback reported as `rb=fail`,
  OFF after a partial application, `/dev/mem` open failure (`err=open`), wrong-address mutant.
- Package history: QEMU run p1 below ran the earlier package (1,456 B,
  `dcb3656d7b3ad3774c94ccdc357ceb10a8ccce050765cf47f0844c775f9d2900`), which wrote the same eight words on the success
  path; the current package changes only the error paths and OFF's acceptance of a partial
  application. It is checked in Unicorn only; QEMU was not re-run.
  QEMU p1 (earlier package): `SL3X_ON rsn=1 top=0000c8c0 st=ok w=00000008 now=0000dc80`; after PP8 all five copies
  end `… 799, 803, 816, 828, 839, 849, 858, 867, 874, 882`.

## Persistence (p1 = SLog3Ext and MovieNR ON through power-off, c1 = fail-closed builds, same keys)

| Check | p1 | c1 |
| --- | --- | --- |
| Mod logs | `st=ok` (SLog3Ext 8 words, MovieNR 26) | `err=got`, `err=slot` |
| eMMC written | 2,800 ranges, 2,827,235 B | 2,800 ranges, 2,827,236 B |
| `/setting` files | `Backup.bin` rewritten, `Backup.bak`, `gps/` | same |
| Saved `Backup.bin`/`.bak` vs packaged | `+0x8`, `+0x20..21`, `+0x2C`, `+0x65E00..03` | same offsets |
| Saved `0x3002E` (offset `0x36448`) | = packaged | = packaged |
| Backup RAM `0x3002E` live copy T5 vs T1 | identical | identical |
| Backup RAM bytes changed only in p1 | 6 (`0xBE02A`, `0xBE03F`, `0xBE043`, `0xBE08A`, `0xBE09F`, `0xBE0A3`) | — |

The two runs changed the same number of eMMC ranges (2,800); the changed byte counts differ by
1 B. The run kept only totals (all outside a mapped partition), not the ranges, so where that byte
lies is unexplained; a byte rewritten with its old value (e.g. in Sony's clip records) is one
possible cause (C).

The six Backup RAM bytes changed during the recording; a stock run without mods (o2) changed the same six
offsets during its recording, so they are Sony's recording bookkeeping, not the mods (inference from
that control). The power-off save does not reach `/setting` in this emulator (as in E0797); the
Backup RAM comparison is evidence for it, not proof.

## Boundaries

- No physical camera. The emulated ISP applies no gamma to the picture: QEMU shows the curve
  copies, not the image.
- Whether a real body's EC input exceeds 4096 (S-Log3 headroom) is unknown; if it never does, the
  mod changes nothing visible. The 8-bit quantiser `round(v/4)` is assumed.
- If a mode sets the EC wide flag (`0x64490B5A = 1`, not observed), Sony's evaluator gives
  different results for 71 of 1,024 inputs at or above 803 with the extension.
- Upstream E0505 (a camera): record 31 drives the Movie gamma buffer every frame and a RAM change
  of it was gone after a restart; it also notes a data cache could delay the change until
  eviction. QEMU rebuilt all five copies at once.
