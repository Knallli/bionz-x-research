# E9635 - both DevPanel walk tags are literals of the DevPanelCmdOutv execute `0x1F8884`; the tag-2 release walk is gated by a CP firmware flag that is nonzero after the park, so the frontier is that flag

- **Superseded in part by:** none. It corrects E9634 (sections 0, 5, 6 item 1 and 7) and E9637 and E9622 (the "no DevPanel arm writes kind 1" statement; claim C9222 is retracted by C9240). Section 6 lists the corrections in full.
- **Date:** 2026-12-09. **Scope:** CP side. Static decode of `cpapp-b.bin` (`tools.research.a6700_refs` and `a6700_disasm`, read-only) and gate-only co-sim runs from rung `e9590` (epoch 32900 to 60000). No camera, USB, SD, `/dev/mem`, firmware write, Ghidra save, tracked-file edit or commit. No stop claim, so E9211 does not apply.
- **Labels:** [O] observed (decoded bytes, `a6700_refs` output, gate REGS and DEREF lines); [I] inference; [A] assumption; [U] undetermined; [O-neg] zero hits in the stated window.
- **Related:** E9634 (the diagnostic pulse; corrected here), E9637 (the DevPanel park, routes R1 and R2), E9622 (the AWAIT<1> wait and the enum byte), E9638 (the per-tick class-3 accessor; the vt+8 correction of section 6), E9632 (the UpdYuvPin entry), E9620 (the parked entry).
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`; gate binary `bins/e9634-12005d8-on-e9607eq` (sha256 `1e89fd69...`, as E9634), rung `e9590`. Diagnostic option `cp-evr-diag-pulse=15` with a 1 ms period (stand-in, not a hardware model); control is the same binary with no diagnostic option.
- **Gate files:** `artifacts/a6700-boot/gates/e9635_tag_max_cp_gates.txt` (19 CP gates, `max=200000`, sha256 `f6b25b0e...`; used by `e9635-g6`); `artifacts/a6700-boot/gates/e9635_tag_cp_gates.txt` (the same set with `max=50000`, sha256 `22148c3d...`; used by `e9635-g5`). The AP gate set is the E9616 base.
- **Working notes (untracked):** `artifacts/a6700-boot/analysis/notes/e9635/e9635_tag_and_devpanel_release.md` (git-ignored; index in that folder's `README.md`).

## 0. Answer in short

1. [O] **Both walk tags are literals in the caller.** Function `0x1F8884` is the execute (vt+0x14) of `VDF::DevPanelCmdOutv` (vtable `0xD06060`). The same entry is also vt+0x14 of four other DevCmdOutv vtables (`0xD04F5C`, `0xD058E0`, `0xD05D48`, `0xD05D90`). It walks with `movs r1,#0x25` at `0x1F89FE` (blx at `0x1F8A06`, LR `0x1F8A09`), unconditionally, and with `movs r1,#2` at `0x1F8A16` (blx at `0x1F8A1E`, LR `0x1F8A21`) only when the predicate of item 4 is zero (C9237).
2. [O] **The notify message does not supply the tag.** The notify ISR `0x1E396C` only maps the event id to a row. The 0x25 is a constant of `0x1F8884`. The statement of E9634 that "the walker tag 0x25 is the notify message" is withdrawn (C9238).
3. [O] **The walker matches the tag against the kind.** Walker `0x6D138C` walks the pool list at subsystem `this+0x1A0`. For each entry E it sets E+0xA when E+8 equals the tag and E+0xB when E+9 equals the tag. A tag-0x25 walk can release an entry only if its kind is 0x25; no DevPanel entry has that kind (O for the code; O-neg for the entries). Tag 2 matches the kind-2 park of the 0x0119 record (E9637). So the tag-2 walk is the release walk, and the 0x25 walk is not (C9239).
4. [O] **The release walk is gated by a self-maintained flag.** Predicate `fb->vt+0xAC` (getter `0x6CF136`) returns `[[fb+4]+0x30]`; the setter `fb->vt+0xB0` (`0x6CF13C`) writes it. The tag-2 walk runs only if the predicate is zero (`cbnz r0 -> 0x1F8A6E` at `0x1F8A12`). Inside the same function the flag is written with the value read plus 1 or 2 (`blx sb` at `0x1F893E`, caller `0x1F8941`) and is zeroed only on the path that ends at `0x1F892F`.
5. [O] **Uncapped counts (g6, epochs 32901 to 59999).** `E9635_PRED` has 54,198 reads, zero in 2 (both at epoch 32901, the first two executes); every later read is nonzero (last value `0x69DA`). `E9635_T2` (the tag-2 walk site) has 2 hits, both at epoch 32901. `E9635_FLAGSET` has 54,198 writes, 2 of them zero (caller `0x1F892F`), the rest from `0x1F8941`. So the tag-2 walk is never reached after the first two executes, and the flag never returns to zero (C9242).
6. [O] **Correction to E9637 and E9622 ("no DevPanel arm writes kind 1").** That holds for the SetPanelReverse dispatch `0x6C7280`. It does not hold for the DevPanelCmdOutv command. Each notify-generated DevPanel record runs the Outv class-1 arm `0x6BD50C` (`ref->vt+0x74(1)`, which writes kind 1). The executor's kind-1 arm then calls the DevPanel subsystem vt+8 promotion `0x6D1154`, which sets class 3 (`0x6D116F`) (C9240; retracts C9222).
7. [O] **Who runs the DevPanel records.** The row-0 path is the diagnostic pulse: input 15 (unit 2, channel 6) -> notify(0) -> row 0 `0x16E7294` -> a DevPanel record executed from the queue loop `0x1FF415`. `E9635_EXEC` (executor `0x6D100C`) has the caller `0x1FF415` 27,099 times on `0x1239438`. The second DevPanel-type subsystem `0x1230AA8` shows the same count (27,099) (C9241).
8. [I] The shared record address `0x123D788` is reused for the notify-generated records and for the parked 0x0119 record (both appear as `r1 = 0x123D788`). The parked entry is a pool copy (E9620), so the reuse overwrites the receive buffer, not the parked entry.

## 1. Tag sources

| caller | how the tag is set | tag | runs when | label |
| --- | --- | --- | --- | --- |
| DevPanelCmdOutv execute `0x1F8884`, walk at `0x1F8A06` | `movs r1,#0x25` at `0x1F89FE`, `r2 = 0` | 0x25 | every DevPanel Outv execute: 27,099 (g6), 0 in control | [O] |
| same function, walk at `0x1F8A1E` | `movs r1,#2` at `0x1F8A16`, `r2 = 0` | 2 | only when `[[fb+4]+0x30] == 0`: 2 times (epoch 32901), never after | [O] |
| SystemCmdSysv execute `0x1F5910` (vt+0x14 of vtable `0xD0480C`), call at `0x1F5980` | constant 2 (`ref->vt+0x78(ref,2,0)`) | 2 | 813 times per run, VdfDisplay `0x1201540` | [O] (E9634, E9637) |
| MsgAccessor forwarder `0x6CEF26` (vt+0x78) | passes r1 through; forwards only if `[ref+0xC] != 1` | caller's | DevPanel ref class 3: forwarded 27,099 times | [O] |

## 2. Chain, uncapped run g6 (epochs 32901 to 59999)

| link | gate | count | note |
| --- | --- | ---: | --- |
| input 15 pulse -> notify(0) | `E9635_NOTIFY` | 27,912 | 27,099 from the pulse and 813 from the tick |
| row 0 | `E9635_ROW0` | 27,912 | row `0x16E7294` |
| DevPanel executor, caller `0x1FF415` | `E9635_EXEC` (`0x1239438`) | 27,099 (+1 from caller `0x1FF361`, `r2 = 0x80000000`, the 0x0119 record) | |
| accessor built class 1 | `E9635_CTOR` | 27,100 (class 1 each) | caller `0x6D1031` |
| validate | `E9635_VALID` | | class 1 -> dispatch `vt+0x10` |
| Outv class-1 arm (kind 1) | `E9635_OUTV10` (`0x6BD50C`, cmd `0x16E7D7C`) | 27,099 | caller `0x6D105B` |
| promotion (subsystem vt+8) | `E9635_PROMO` (`0x1239438`) | 27,099 | caller `0x6D10BF` |
| class 3 | `E9635_SETCLS` | 27,099 (DevPanel) | caller `0x6D116F` |
| forwarder class 3 | `E9635_FWD` | 27,099 (DevPanel) | tag 0x25, caller `0x1F8A09` |
| walk tag 0x25 on DevPanel | `E9635_WALK` | 27,099 | the first-stage walk |
| Outv execute | `E9635_OUTV` | 54,198 (both subsystems) | |
| predicate read | `E9635_PRED` | 54,198, 2 zero | section 3 |
| tag-2 walk site | `E9635_T2` | 2 (epoch 32901) | not reached after |
| 0x0119 record dispatched and parked | `E9635_DISP_DP`, `E9635_SINK` | 1 each (epoch 32931) | as E9637 and E9634 |
| DevPanel SetPanelReverse execute `0x6C746A` | `E9635_DPEXEC` | 0 | [O-neg] |

Positive controls: in control g4 the same gates show 0 for OUTV, T25, FWD (DevPanel), PROMO (DevPanel) and SETCLS (DevPanel). The VdfDisplay chain (813 ticks, tag 2 through SysV) fires in every run [O].

## 3. The release gate, and why it stays closed

- The release walk (tag 2, the only tag that matches the parked kind 2) is structurally present in `0x1F8884`. It runs only when `[[fb+4]+0x30] == 0` at an Outv execute on DevPanel [O].
- The two zero reads are the first two executes at epoch 32901, before the 0x0119 request parks (epoch 32931). At that time no entry is parked, so these walks cannot release anything [O] / [I].
- After the park, every Outv execute reads a nonzero flag, and the same function writes a nonzero flag back on each execute (path `0x1F8930` to `0x1F893E`, or `0x1F8912` to `0x1F893C`). So the release walk does not run [O] for the counts; [I] for the path, since the status branch `[fb+4]+0x3C` (vt+0xC4) was not gated.
- The writer of the zero (`0x1F8922`, `movs r1,#0`) runs only at the start. Its branch condition was not decoded [U] (C9244).

## 4. AP side

- [O] The AP child sends (SENDWAIT, `E9582`) run from epoch 32902 to 32925. `E9582_VDFPANEL_WRAP` (the 0x0119 send chain) fires once, at 32925. `E9574_AWAIT1_ENTRY` at 32935. `E9574_RET_AWAIT1` has 0 hits: the AP never leaves AWAIT<1>. The E9616 `0x0329` builder fires once at 32908, before the park.
- [O-neg] No labelled AP ADF send after 32935 (the E9616 gate set has no 0x0101 send gate).
- [U] 56 `OSAL_SND_SYNC_6458` hits from 33028 to 59053 are not resolved to an ADF message. They could include a second DevPanel message. Next boundary: a payload dereference on that sender (gate-only).
- Reading: the AP is blocked in AWAIT<1> and does not send. Any second DevPanel message would still face the flag (section 3) [I] (C9246).

## 5. Frontier

- First unreached link for the release: a DevPanel Outv execute with `[[fb+4]+0x30] == 0` after epoch 32931 [O] (not reached in 27,099 DevPanel executes) (C9247).
- Side: CP. The gating flag is a counter maintained by the firmware function itself. Nothing in the window sets it back to zero, and the zeroing branch is not decoded [I] (C9243).
- Hardware: not shown. The input-15 source is a stand-in pulse in these runs, and E9626 found no hardware source. The status read `[[fb+4]+0x3C]` (vt+0xC4) selects one of the write paths but was not gated [U].
- So the frontier is on the CP side, at the firmware state flag, with the AP blocked behind it. A real camera would need either a zero write of the flag that this decode does not reach, or another release path [I].

## 6. Corrections to earlier records

1. E9634 "walker tag 0x25 is the notify message" (sections 0 and 5, and section 6 item 1 as a working question): withdrawn. The 0x25 is a constant of `0x1F8884` (C9238, C9237).
2. E9634 "SysV handler is vt+0x40 of `0xD047E0`": wrong. `0xD047E0` is `SystemCmdInit`. The SysV execute is vt+0x14 of `0xD0480C`, which is `0x1F5910` (C9245).
3. E9638 section 1.5, "command vt+8 SysV handler `0x1F5910`": wrong. vt+8 of `0xD0480C` is `0x1F575C` (C9245).
4. E9637 and E9622, "no DevPanel arm writes kind 1": true for the 0x0119 SetPanelReverse dispatch only. The DevPanelCmdOutv class-1 arm `0x6BD50C` writes kind 1 on each notify-generated record (C9240; claim C9222 is retracted).
5. E9634 "DevPanel accessor always class 1 and no promotion for DevPanel": refined. The DevPanel accessor is class 1 at construction and class 3 after the Outv promotion, on each notify-generated record (C9240).

## 7. Runs

| run | binary | diagnostic | gates | verdict | note |
| --- | --- | --- | --- | --- | --- |
| `e9635-g3` | `e9634-12005d8-on-e9607eq` | none | capped | not used | `CP_MORE` was empty (shell expansion error, F-061), so the run is not a valid diagnostic. Not used as evidence. |
| `e9635-g4` | same | none | capped | reached | control |
| `e9635-g5` | same | input 15, 1 ms | capped (`max=50000`) | reached | valid diagnostic (banner in the CP stderr). Logs capped (F-072). |
| `e9635-g6` | same | input 15, 1 ms (`--cp-opt`) | uncapped (`max=200000`) | reached | authoritative set; the option check passed (the CP QEMU command line has both options) |
| `e9635-g1`, `g2` | earlier E9635 passes (the E9632 gates) | - | - | - | left as found; cited in E9632 (C9227) |

Launch detail: `g5` was launched with `CP_MORE` built by hand, before the coordinator's update. `g6` used `--cp-opt` and `--new-gates`. The first `g6` launch never started (F-073); the second start succeeded. Runs are in the WSL run roots (not tracked); logs are `cp/pc_gates.log.gz` in each run.

## 8. Open questions

1. [U] Writer of the zero flag `[[fb+4]+0x30]`: the branch condition for `0x1F8922`, and the status `[[fb+4]+0x3C]`. Next: gate `0x1F8922` and `0x1F88F0` (`cmp r0,#4`), with the `vt+0xC4` result (C9244).
2. [U] Identity of the 56 `OSAL_SND_SYNC_6458` sends after 33028 (AP side). Next: payload dereference on that label.
3. [U] Identity of the third DevPanel-type subsystem `0x1230AA8`.
4. [U] What makes the DevPanelCmdOutv object (`0x16E7D7C`) the notify's command. The notify enters row 0 through `0x16E7294`; the mapping from row to command object was not decoded.
