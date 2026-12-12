# E2793 - av-cam sets dmm.ko's allocation rule: eight rule-gated units granted (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

On the 7-binary VM, `dmm.ko`'s current allocation rule is 0. Under that rule it
refuses `0x166` (E2787) and queues `0x195` (E2788), `0x236` and `0x23e` (E2789),
and `0x2b7`, `0x196` and `0x155` (E2792). It also queues `0x167` (E2788). This
record shows that av-cam sets the rule itself, decodes which rules it can set,
and replays those eight units under each of them.

## Inputs

As in E2779–E2792. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## The rule path (read in the code, checked by the test)

- **`dmm.ko`.** The dispatch table at `.rodata+0x80` maps opcode `0x14` (`+0xd0`) to `dmm_ctrl_SetAllocRuleHdlr`.
- **The sender `0x63941064`.** It builds a message with opcode `0x14` at `+0`, the rule byte at `+2` and kind `0x55` at `+0x14`. It sends the message to `dmm.ko`'s queue (`0x63cd3b8a`) and waits for the reply (`0x63cd3b98`, called at `0x639410da`). Its only caller is the wrapper `0x63d368ba(rule, out)`, which calls `0x63941064(rule, 5, out)`.
- **The wrapper's callers.** It has four, in `0x638b61b0`, `0x638b6364`, `0x638b6570` and `0x638b680e`. In `0x638b61b0`, the rule is the return value of `0x638b5f7c`, narrowed with `uxtb`.
- **The mode → rule map `0x638b5f7c`.** If the override byte `[g+0xaf]` is non-zero, it returns that byte. Otherwise it takes `cmp r1, #0x21; bhi → 0`, then `tbb [pc, r1]`. The test reads the 34-byte table:

| Rule | Modes (`r1`) |
| --- | --- |
| 1 | `0`, `3`, `0x12`, `0x17`, `0x19`, `0x1c`, `0x1e` |
| 2 | `2`, `0x18`; also `1` when `r2 != 0` |
| 4 | `5` |
| `0xc` | `9` |
| `0xd` | `8`, `0x14`, `0x1b` |
| 4 or 5 (through `0x638b5f54`) | `0x13`, `0x1a`, `0x1f`–`0x21`, and `1` when `r2 == 0`: 4 if a global flag is set or `[r0] - 1 <= 1`, else 5 |
| 0 | `4`, `6`, `7`, `0xa`–`0x11`, `0x15`, `0x16`, `0x1d`, and modes above `0x21` |

So av-cam can set rules 0, 1, 2, 4, 5, `0xc` and `0xd`.

## The replay

- **The contract.** E2788's declared `DMM_RECEIVE_LOOP`, now applied at two reply receives: AllocNewWait's (return `0x63940e58`) and SetAllocRule's (return `0x639410de`). Everything else is unchanged.
- **Each run** uses a fresh VM. It calls `0x63d368ba(rule, scratch)` and reads `dmm_ext_ctrl_GetCurrentAllocRule`. It then requests the unit through the same entry its owner uses:
  - AllocNew with count 1, flag `0xffffffff` and rule 5 for `0x166`;
  - AllocNewWait in mode 1 for `0x195`, `0x236` and `0x23e`;
  - AllocNewWait in mode 0, then Open (E2791), for `0x167`, `0x2b7`, `0x196` and `0x155`.
- **Coverage.** Each unit runs under each non-zero rule av-cam can set (1, 2, 4, 5, `0xc`, `0xd`), and once without SetAllocRule as a rule-0 control.
- **Test:** `tests/test_idtdmm_d2b_avcam_setallocrule_grants.py` (new, 5 tests, about 26 s for 56 VMs).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_setallocrule_grants -v
```

5 tests, OK. Run three times, all OK.

## Results

In every run, SetAllocRule returns 0, and `dmm_ctrl_SetAllocRuleHdlr` runs
once. Afterwards `dmm.ko`'s current rule is the one requested (it was 0
before). Every `dmm_ctrl_Main` run stops back at `dmm_uipc_RcvMsg`, and there
are no ORIL slot stub hits.

| Unit | Owner site (checked) | Grant (PA, size) | Granting rules |
| --- | --- | --- | --- |
| `0x166` | `0x63ac5528`, selector argument 2 (E2787) | `0x1B7FFA00`, `0x2A0C00` | 1, 2, 4, 5, `0xc`, `0xd` |
| `0x195` | `0x638d92d4`: `movw r1, #0x195; movs r2, #1` (mode 1) | `0x1B74B000`, `0xB4A00` | all six |
| `0x236` | E2789 sites (mode 1) | `0x1B800000`, `0x1800000` | all six |
| `0x23e` | E2789 sites (mode 1) | `0x1B800000`, `0x600000` | all six |
| `0x167` | `0x638d7712`: `movw r0, #0x167`, `r1 = r2 = 0`, `r3 = -1` (mode 0), then Open | `0x1BAA0600`, `0x14B80` | all six |
| `0x2b7` | `0x638af7b0`, argument `0x17` (`movs r4, #5; movw r5, #0x2b7`) | `0x1A000000`, `0xC5C100` | all six |
| `0x196` | `0x638af7b0`, argument `0x22` | `0x1AC5C100`, `0xAEE460` | all six |
| `0x155` | `0x638af7b0`, argument `0x31` | `0x1B800000`, `0xC5C100` | `0xc` and `0xd` only; refused under 1, 2, 4 and 5 |

- Each unit gets the same grant under every rule that grants it.
- Under rule 0 (the control), none is granted.
- The two new sites are checked like E2788's: their setters, no branch entries, and the last writes.

## Contract (eight units, `SPEC_READY`)

When av-cam has set one of the listed rules, the owner's request is granted one
extent of the listed size, which is the unit's allocation budget. As in E2779,
the PA is first placement on the VM's post-build state.

## Assumptions and limits

- **Replay, not live rows**, plus E2788's declared contract (now at two receives). For the mode-0 units, it also relies on E2791's declared Open arguments. E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **Which mode a camera is in when each owner requests its unit is not shown.** The promotion says the unit is granted under rules av-cam itself can set; it does not say the camera is in one of them at that moment.
- **`0x63d26b32(5, …)`.** The `0x638af7b0` cases for `0x2b7`, `0x196` and `0x155` call it before the request and leave if it returns 0. What it does is not examined here.
- **Linear disassembly**, function extents from the local index. ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

`dmm-unit-0x166`, `0x195`, `0x236`, `0x23e`, `0x167`, `0x2b7`, `0x196` and
`0x155` go from `DECOMPILED` to `SPEC_READY`.

D2B goes from 63.93% to 64.47%. The overall maturity goes from 65.53% to 66.04%
(624 items: 82 LOCATED, 376 DECOMPILED, 166 SPEC_READY). That figure assumes
E2783–E2792 (#1360, #1368, #1369, #1371, #1385, #1388–#1391 and the E2792 PR)
are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **The other three callers** of `0x63d368ba`, and where the camera mode passed to `0x638b5f7c` comes from.
- **`0x63d26b32`.**
