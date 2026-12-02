# E9465 - ILCE-6700 co-sim: the mpr::capidtbl op-1 body (0x1000 B) now reaches the real CP through the opt-in link pull split; the AP then waits on 0x8285074F because the CP-side capidtbl server task (0xE5, entry 0x5814f4) is never started: the CP boot phase task stops in boot list 1 on its second wait for 0x00BF04EE, which only the low-priority task tsk_final signals

Date: 2026-12-02. Host: Windows PC, QEMU in WSL Debian. Scope: NEXT_SESSION step 1 (gate `mpr::Init` / `mpr::capidtbl::Init`). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Follows E9453; overlaps E9485 (static triage of the same 0xFF8 cap, written in parallel).

## 0. Answer

| Question | Answer |
| --- | --- |
| Where does `mpr::capidtbl::Init` block? | **In the op-1 table transfer** (libmpr `0x10e2b4`): `osal_rcv_msg_tmo(0x8285074F, -1)` at `0x10e49c` never returns [O run e9465-r1..r4: `OP1_r_snd` hits with x0 = 0, `OP1_r_rcv` 0 hits]. Before it, cmds `0x1000` and `0x1001` to `0x9004015E` return 0 (`SC_r_rcv`, `CI_r_1000`, `CI_r_1001` x0 = 0), the token block is set up, and valloc/send of the 0x1000-byte op-1 message return 0 [O]. |
| Why did the CP never answer in E9453 (m6l-r1)? | **Link-model cap, not CP behaviour [O receipt m6l-r1]:** the AP wrote the op-1 slot (WRITE #72, `{addr 0x4081fd380, len 0x1000, dst 0x92850750, src 0x8285074F}`), but `cp-link-peer-pull` recorded only slots of len 1..0xFF8 (one READ_RESP frame = 0x1000 - 8 header), logged "length outside 1..0xff8, not recorded", refused the bank-B pull and the CP DMAC aborted it. The guest send core admits len <= 0x1000 (cpapp-b `0x5591AE`, `a6700_link.py` MAX_PAYLOAD). Corrects E9453's "no 0x92850750 table transfer is sent" (also E9485). |
| Fix (opt-in, transport only) | CP `cp-link-peer-pull-split` + AP `cp-link-serve-pull-split` (both default off): a 0xFF9..0x1000 slot is recorded and pulled as consecutive READ_REQ chunks on the 0xFF8 grid; done bit and INTID 403 after the last chunk. **[O e9465-r1]** `SPLIT id 51 ... chunk 1 len 0xff8`, `SPLIT READ_REQ id 52 ... len 0x8 = chunk at offset 0xff8`, `DONE #51 ... len 0x1000 ... first 16 bytes: 00 00 00 00 05 00 00 00 01 00 00 00 00 00 00 00` = `{u64 token 0x5_00000000, u32 op 1, 0, 0}` as sent by libmpr. |
| Does the real CP answer op 1 now? | **No [O-neg e9465-r1/r2, 40 s guest budget]:** after the DONE the CP sends nothing to the AP (no CP-written descriptor), while its transport stays live (it keeps pulling the periodic `0x92B4086F` requests). G2 0 hits. |
| CP consumer of `0x92850750` [O static] | cpapp-b.bin has one `movw/movt 0x92850750` (Ghidra `0x581510`, no Ghidra function): the task at **`0x5814f4`** = static task-table record `0xE9049C` `{entry 0x5814f5, prio 0x9B, stack 0x2000 @0x2CDF000, 0, 0, 1, 0xF, 0, 0}`, **task id `0xE5`** (table indexing of E9437: id `0xF7` -> `0xE9076C`, stride 0x28). It attaches itself (`0xbdfb16` = CP-local `0x9004015E` command helper, cmd 0x1000, then 0x1001), runs an init path at `0x5816c2` (Backup-style reads `0xbccdca` with ids `0x02F90017`/`0x02F90019` [I]) that ends with cmd 0x1002 and `b 0x581540`, then loops `rcv(0x92850750, -1)` (`0x559334`) -> op switch at msg `+8` (1, 3, 4) -> 24-byte reply `valloc(src, 0x18)` / `snd` (`0x559190`, `0x558ac4`) -> `rcv` again. |
| Does task `0xE5` run? | **No [O-neg e9465-r2]:** `capsrv_entry` (`0x5814f4`) and every gate inside it and in `0xbdfb16`: 0 hits for the whole run. |
| Who starts `0xE5`? [O static] | One `act_tsk(0xE5)` site (`0x5E2A60` callers with r0 immediates, 146 sites scanned): `0x66e384`, unconditional, in **boot list 2** `0x66df42`, called only from the CP boot phase task `0x670172` (`0x67019c`), after boot list 1 `0x66d87e` (`0x670188`) and milestone `0x39`. |
| Where does the phase task stop? | **[O e9465-r3, 152 return-point gates over list 1]:** last hit `L1_140` (return of `0x66ff92` at `0x66de5c`); `L1_141` (return of `0x557028(0x00BF04EE, -1)` called at `0x66de66`) and every later list-1 gate: 0 hits; `ph_r_list1`, `list2_entry`, `list2_acttsk_e5_r`: 0 hits. In `0x66ddf2` the phase task creates two OSAL objects `0x00BF04EF` / `0x00BF04EE` (`0x66dec8` -> `0x556f94(id, {1, 0, 0})`), waits once on `...EF` (`0x66de18`, returned), once on `...EE` (`0x66de4a`, returned) and a **second time on `0x00BF04EE`** (`0x66de66`): never returns. |
| Who signals `0x00BF04EE`? [O static] | Only `0x66df36` (`0x557294(0x00BF04EE)`), called only at `0x15376c` in **`tsk_final`** (entry `0x15373c`, strings `tsk_final begin` / `tsk_final end`; record `0xE91580` of a stride-0x14 table `{entry, prio 0xFFFFFFFC, 1, 0, 0}`, i.e. a relative low priority [I]). Before the signal it formats a string and calls `0x1538ec`, which does `valloc(0x008F013A, 0x34, wait=1)` + send (log queue). Whether `0x557294` is a signal (and `0x557028` a wait) is [I] from the call pattern; the names are not decoded. |
| Does `tsk_final` run? | **[O-neg, partial run e9465-r4, stopped by owner order]:** `tf_entry` 0 hits up to the stop, which came after the AP had sent op 1 (AP icount 13.93 G); no final GATE table (SIGTERM). Starvation by a busier higher-priority CP task vs. never-created is [U]. |

## 1. Pass criterion

Not met: the AP does not leave step 0x1E. **Stop boundary (evidenced):** AP thread in `mpr::capidtbl` op-1 `osal_rcv_msg_tmo(0x8285074F, -1)` (libmpr `0x10e49c`) because CP task `0xE5` (`0x5814f4`, the `0x92850750` server) is never activated; its `act_tsk` sits in CP boot list 2, behind the phase task's second wait for `0x00BF04EE` (`0x66de66`), whose only signaller is `tsk_final` (`0x15376c`), which did not run by guest ~28 s. Missing fact: why `tsk_final` is not scheduled (or where it blocks).

## 2. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| Binary | `~/qemu-a6700-build/bins/e9465-1f45134f/qemu-system-aarch64` SHA-256 `1f45134fe84b4945a76efdd511c730b26c36e6caf3438525e9d22d76c91c9bbe`; QEMU 11.1.4, new private tree `~/qemu-a6700-build/cosim-e9465` (reason: this host had no co-sim tree; the brief named it), all `install_machine.sh` patches incl. `patch_icount_det`; build-time sources `sony-a6700.c` `15520bfd...`, `sony-a6700-cp.c` `587e1e79...` (this change only; the later `cp-jpeg` edits of E9470 are not in it: `strings` has no `cp-jpeg`) |
| Plugin | `artifacts/a6700-boot/plugins/e9465-1f45134f/libpc_gate_trace.so` `8d64b391...` |
| CP image | `cpapp-b.bin` `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` |
| libmpr.so | `95756ae25a7ca0fbf226918cba37409e0b8c619d28fba8a11e3c73c4800eb99d` (ELF VA == file offset) |
| Backup [A] | `Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld.bin` `1390c6f8...` (E9446) |
| AP gates | `gates/e9465_ap_gates.txt` `18762e30...` = `m6l_ap_gates.txt` `8f932bac...` + 20 libmpr gates (`MPR_*`, `CI_*`, `SC_*`, `OP1_*`) |
| CP gates | r1: `m6i_cp_gates.txt` `ce7b0b0b...`; r2: `e9465_cp_gates.txt` `4f03ef1f...` (+16 `capsrv_*`/`capcmd_*`); r3: `e9465_cp_gates_r3.txt` `1b067889...` (+ list-1 return points `L1_001..152`, `ph_*`, `list2_*`); r4: `e9465_cp_gates_r4.txt` `f0470163...` (+ `tf_*`) |
| Pair rung | `snapshots/cosim/e9465` (saved by r1 at `link-first-ap-publish`); r2..r4 booted cold because the CP gate list is part of the pair identity (harness NOTICE) |

## 3. Runs [O]

All: `a6700_link_harness --side both --peer protocol --timebase lockstep --quantum-us 1000`, the m6l-r1 recipe (E9453) with `cp-link-serve-pull-split=on` added to the AP machine options and `--qemu-arg=-machine --qemu-arg=cp-link-peer-pull-split=on` on the CP; `--budget 40 --idle 0`, `--max-wall 7200`, detached; launch scripts `artifacts/a6700-boot/e9465-r[1-4].sh`.

| Run | Purpose | Verdict | Receipts |
| --- | --- | --- | --- |
| `e9465-r1` | cold, `--pair-save e9465`; split on; AP libmpr gates | budget (exit 11/11) | `harness.json` `26e0450d...`, `ap/pc_gates.log` `f9c72817...`, `cp/pc_gates.log` `91ce6010...` |
| `e9465-r2` | + CP server/helper gates | budget | `8f331918...`, `3c43b15f...`, `46f02d8c...` |
| `e9465-r3` | + list-1 return points | budget | `7b7e4229...`, `7b20357f...`, `8273fb70...` |
| `e9465-r4` | + `tsk_final` gates, PC samples 30.0..30.2 s | stopped by SIGTERM on the owner's order (simulator too slow); verdict `error` (link ended without runctl verdict); partial HIT lines only | `e9465-r4/` |

Processes: every harness ended; `pgrep` shows no `e9465` process afterwards. AP icounts differ slightly between cold co-sim runs (`CI_entry` 13,929,452,376 in r1 vs 13,980,827,275 in r2): co-sim lockstep is not bit-identical across runs (E9393 13/15), so this is expected, not a determinism finding.

## 4. Limits

- Gate runs are observer runs (pc_gate_trace plugin); no separate observer-free run was made for the new stop (owner stopped the loop). The AP stop matches E9453's m6l-r1 position and the receipt-level cause [O]; a plain observer-free co-sim run is still owed per E9211.
- CP `regs=` dumps are not usable on the AArch32 CP (x0 reads `0x108000` at every hit); only hit counts were used.
- No Ghidra function exists at `0x5814f4`; the decode is from Capstone (`a6700_disasm`).
- `0x557028` / `0x557294` / `0x556f94` semantics (wait / signal / create) are [I] from call patterns.

## 5. Next boundary

1. Why `tsk_final` does not run: gate `0x15373c` and the `0x1538ec` valloc return in one run (or a late PC-sample window on all four CP cores) to tell "never scheduled" (higher-priority CP task busy, [I] candidate) from "blocked in `valloc(0x008F013A)`" (pool exhaustion, cf. F28).
2. Then: CP task `0xE5` starts -> its own attach/init -> `rcv(0x92850750)` -> 24-byte reply to `0x8285074F` -> AP cmds 0x1002/0x1003 -> `mpr::memory::init` -> rest of `sequence_cold_boot::run` (HDMI/ADF rows) -> G2.
3. Keep `cp-link-peer-pull-split` / `cp-link-serve-pull-split` on for every co-sim run after this (transport only).

## 6. Commands

```text
aarch64-linux-gnu-objdump -d -C --start-address=0x110d10 --stop-address=0x110e14 rootfs15/lib/libmpr.so    # capidtbl::Init
aarch64-linux-gnu-objdump -d -C --start-address=0x10e1cc --stop-address=0x10e500 rootfs15/lib/libmpr.so    # token block, op-1 sender
python -m tools.research.a6700_disasm disasm cp-fw/cpapp-b.bin --base 0x108000 --space ghidra --arch thumb --addr <0x5814c0|0x581552|0x58174a|0x66e310|0x670172|0x66ddc8|0x153700|0x1538ec>
python -m tools.research.a6700_disasm xrefs cp-fw/cpapp-b.bin <0x5e2a60|0x66df42|0x66df36|0x15373c> --base 0x108000 --space ghidra --arch thumb --max-bytes 20000000
Thumb-2 movw/movt + literal scans for 0x92850750, 0x9004015E, 0x005814F5, 0x00BF04EE, 0x0015373D (scratch scripts)
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/src/qemu-11.1.4 ~/qemu-a6700-build/cosim-e9465   # then bins/e9465-1f45134f
QBIN=.../bins/e9465-1f45134f/qemu-system-aarch64 python -m tools.research.a6700_link_harness artifacts/a6700-boot/e9465-r1 ... --pair-save e9465 --snapshot-on link-first-ap-publish
```
