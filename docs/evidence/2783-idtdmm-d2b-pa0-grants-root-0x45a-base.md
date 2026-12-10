# E2783 - The PA-0 grants of DMM units 0x324 and 0x320 come from root extent 0x45a's configured base (D2B)

2026-12-09. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2780](2780-idtdmm-d2b-avcam-path-grants-replay.md) replayed unit `0x324`
through av-cam's `AllocNew` into the original `dmm.ko` and got a 24 MiB grant at
physical address 0. It left the unit `DECOMPILED` because that address was not
explained.
[E2782](2782-idtdmm-d2b-avcam-list-and-mode-grants-replay.md) found the same for
`0x320`, while `0x12e`, read as being on the same `0x45b → 0x45a` extent tail,
was granted at `0x1B295000`.

This record reads `dmm.ko`'s own data after each grant to find which extent
supplies the address. In short:

- The address is configured. `DmmConfig.bin` gives root extent `0x45a` a base
  of `0x00000000`. `dmm.ko` places `0x324` and `0x320` at the start of that
  root, so the grant is at 0. No input is missing from the VM.
- `0x12e` is not on that tail at run time. `dmm.ko` allocates its extent
  `0x16c` as a leaf under root `0x2f`, whose base is `0x1A000000`.

`0x324`'s call path is now also checked by a test. With its PA explained, it
becomes `SPEC_READY`. `0x320` and `0x12e` stay `DECOMPILED`, because their
requests go through other wrappers whose arguments are not checked.

## Inputs

As in E2779–E2782: ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`
(`c5cb6257…`), `DmmConfig.bin` (`3e68b4f4…`), and the rest of the 7-binary
VM's inputs. The local `avcam_map.sqlite` index (not committed) was used only
to find the owner function's extent.

## Tools

- **VM:** the accepted 7-binary VM of `tests/test_avcam_s2d_seven_binary_tags_and_contracts.py`, built fresh for each unit. The new test wraps the builder the same way as `tests/test_idtdmm_d1b_seven_binary_register._build_vm`, and also keeps `dmm.ko`'s symbol table so that it can call `dmm_ext_tbl_GetRootExtentTbl`.
- **Test:** `tests/test_idtdmm_d2b_avcam_root_base_grants.py` (new).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_root_base_grants -v
```

6 tests, OK. Run three times, all OK.

## How `dmm.ko` holds the address (read in the code, checked by the test)

- **Root table.** `dmm_ext_tbl_GetRootExtentTbl` returns the address of the module's pointer to the root table that `dmm.ko` parsed from `DmmConfig.bin`. Each row is 20 bytes: `(base, parent, id, size, attribute)`, and a row whose id is `0xffffffff` ends the table. `dmm_ext_ctrl_Init` (`.text+0xaf34`) copies the row's base to word `+0x08` of each run-time root record, the id to `+0x20`, the size to `+0x0C` and the attribute to `+0x10`, and stops at the `0xffffffff` id. The table has 25 rows. E0866 counted 25 root extents in a live QEMU `/proc/udm/dmm_extents`.
- **Root `0x45a`.** Its row is base `0x00000000`, parent field `0x14`, size `0x20000000` (512 MiB), attribute `0x00020000`. It is the only row at base 0 and the only row with that attribute. The DDR roots such as `0x2f` (`0x1A000000`, 96 MiB) use attribute `0x01000001`. The two on-chip roots at `0xFE000000` and `0xFE800000` use `0x01010000`.
- **Extent records.** A run-time extent record holds `base` at `+0x04`, `offset` at `+0x08`, size at `+0x0C`, attribute at `+0x10`, a parent pointer at `+0x1C` (0 at a root) and the id at `+0x20`. The `/proc/udm/dmm_extents` header string in `dmm.ko` labels the address `base + offset`. For a root, `base` is 0 and `offset` holds the configured base. After each grant, the test finds the one record whose `base + offset`, size and id match the grant, then follows the parent pointers to the root.

## Results

| Unit | Granted (PA, size) | Extent records from the grant to its root: id (base, offset, size, attribute) |
| --- | --- | --- |
| `0x324` | `0x0`, `0x1800000` | `0x461` (0, 0, `0x1800000`, `0x20000`) → `0x45b` (0, 0, `0x2EF9200`, `0x20000`) → `0x45a` (0, 0, `0x20000000`, `0x20000`) |
| `0x320` | `0x0`, `0x2EF9200` | `0x459` (0, 0, `0x2EF9200`, `0x20000`) → `0x45b` (0, 0, `0x2EF9200`, `0x20000`) → `0x45a` (0, 0, `0x20000000`, `0x20000`) |
| `0x12e` | `0x1B295000`, `0x300000` | `0x16c` (`0x1A000000`, `0x1295000`, `0x300000`, `0x01000001`) → `0x2f` (0, `0x1A000000`, `0x6000000`, `0x01000001`) |

- Every request returns 0 with handle `0x0403` and one extent. None logs and none hits an ORIL slot stub. Only the declared harness imports are reached (`__memzero`, `memset`, `memcpy`, `hwtimer_read_clock_cpu`, and balanced `_raw_spin_lock`/`_raw_spin_unlock`).
- **Why PA 0.** The granted extents of `0x324` and `0x320` sit at offset 0 in `0x45b`, which sits at offset 0 in root `0x45a`. Every offset on the chain is 0, and the root's configured base is 0. So the grant address is exactly what the configuration says.
- **Why `0x12e` differs.** Extent id `0x16c` appears twice in the tables `dmm.ko` parsed: as an extent header whose parent is `0x45b`, and as a 3 MiB (`0x300000`) child row elsewhere. When an id names both, the configured-chain resolver (E0847/E0870) keeps the header reading, which gave `0x16c → 0x45b → 0x45a`. At run time, the record `dmm.ko` made for the granted extent `0x16c` is 3 MiB and its parent pointer is root `0x2f`. So E2782's comparison of `0x12e` with `0x320` did not compare two units on one tail, and its conclusion ("a shared root with no base does not explain it") is superseded by this record.

## `0x324`'s request path (checked by the test)

In function `0x638a6b18`:

- `bl 0x63d1ff94; mov r5, r0; cmp r0, #0; bne 0x638a6be0`: on the fall-through `r5` is 0.
- `movs r3, #5; movs r1, #1; str r3, [sp]; mov.w r0, #0x324; mov r2, r5; add r3, sp, #8; bl 0x63940284`.
- No branch in the function lands in `(0x638a6b72, 0x638a6bb2]` (the E2780 entry scan), and no instruction in that segment writes `r5`. The one call there (`0x63d1fd28`) is a normal AAPCS call, so `r5` is callee-saved.
- So the request is `AllocNew(0x324, count 1, flag 0, out, rule 5)`, as E2780 stated. The site is in the direct-caller list of `AllocNew`.

## Contract (`dmm-unit-0x324`, `SPEC_READY`)

When function `0x638a6b18` takes the path above, it requests unit `0x324` with count 1, flag 0 and rule 5. The original `dmm.ko` grants one extent of `0x1800000` bytes (24 MiB), which is the unit's allocation budget. On the VM's post-build state the extent is at PA 0. That is the configured base of root `0x45a` plus zero offsets, not a missing input.

## Failures and corrections

- **First root-table read.** The first draft read the root table at the address the getter returns and found 4 rows with repeated ids. The getter returns the address of the module's pointer to the table. The test now dereferences it.
- **First root-row layout.** A first reading of the raw `DmmConfig.bin` words grouped each root row with the attribute first. `dmm_ext_ctrl_Init` reads the base at row `+0`, the id at `+8`, the size at `+0xC` and the attribute at `+0x10`, so the attribute is the last word. With that grouping, root `0x45a`'s attribute is `0x00020000` (not `0x01010000`, which belongs to `0x392`).
- **Root ids repeat.** Ids `0xc1` (three rows) and `0x1f1` (three rows) occur more than once in the root table, so the test requires exactly one row only for the roots it checks.
- **E2782 superseded in part.** See "Why `0x12e` differs" above.

## Assumptions and limits

- **Attribute not decoded.** What `0x00020000` means is not established. A scan of `dmm.ko`'s functions found no `tst`/`and`/`bic`/`orr`/`cmp` with `#0x20000` or `#0x10000`, so the code that reads it was not found. `dmm.ko` also has memory-hotplug code (`dmm_memplug_Main`, which writes `online`/`offline` to `/sys/devices/system/memory/0x<addr>/state`) and an extra-map loader (`DmmConfigExtra.bin`, `dmm_ext_tbl_InitExtra`). Whether either one changes root `0x45a` on a camera is not traced. If one did, the PA would change but the granted size would not.
- **PA 0 overlaps kernel DRAM.** `arch_phys_to_va` (E2776) maps PA `0..0x40000000` to kernel virtual `+0x60000000`, and the kernel image sits at the bottom of that range. So a buffer that really sits at PA 0 would overlap kernel memory. Together with the unique attribute, this suggests the root is not a fixed DDR carve-out. That is an inference. The contract claims only the size.
- **Replay, not live rows.** Same as E2779–E2782. The evidence is a replay of the original code, not a live QEMU row (E0886 asked for live QEMU for D2B). Promoting by replay is a reviewer judgement.
- **Path condition not shown to occur.** Which camera state makes `0x638a6b18` take the path is not traced.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

`dmm-unit-0x324` goes from `DECOMPILED` to `SPEC_READY`. `dmm-unit-0x320` and `dmm-unit-0x12e` stay `DECOMPILED`, with corrected notes. Their av-cam requests go through `0x63d368e8` and `0x638e7830 → 0x63d3681a` rather than `AllocNew`, and their arguments are not checked in code.

D2B goes from 59.87% to 59.94%. The overall maturity goes from 61.68% to 61.75%
(624 items: 82 LOCATED, 443 DECOMPILED, 99 SPEC_READY).

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **The other DMM wrappers.** `0x63d368e8` (used for `0x320`) and `0x63d3681a` (behind `0x638e7830`, used for `0x12e`) are av-cam DMM entry points other than `AllocNew`. Decoding them, and replaying their callers, would extend this method to units requested that way.
- **Attribute `0x00020000`.** Trace whether the memory-hotplug or extra-map paths read root `0x45a`.
