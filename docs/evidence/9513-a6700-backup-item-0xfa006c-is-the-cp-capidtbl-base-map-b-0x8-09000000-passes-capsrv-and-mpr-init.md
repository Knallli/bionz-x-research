# E9513 - ILCE-6700 Backup item `0x00FA006C` is the CP physical base of the capture-ID table (capidtbl); the camera's own map-B value `0x8_09000000` satisfies every reader; with it as map A ([A]) capsrv task 0xE5 passes `0x5816d2`, the op-1 reply reaches the AP and `mpr::Init` returns, but G2 is not reached in 60 s (AP inside cold-boot step `0x323A450`)

Date: 2026-12-02. Host: Windows PC, QEMU in WSL Debian, run directories on ext4 `~/a6700-runs/e9513-*`. Scope: the E9507 next boundary (the retail value of Backup item `0x00FA006C`). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Static work is read-only (Capstone through `tools.research.a6700_disasm`, `aarch64-linux-gnu-objdump`, scratch scanners). Nothing was renamed or saved in Ghidra. No C source change, no build, no camera, no USB.

## 0. Answer

| Question | Answer |
| --- | --- |
| Readers of the item (CP) | [O static, `notes/e9513/id_scan.py`; Thumb `movs/movw` + `movt`, ARM `movw/movt`, literal words] two direct constructions of `0x00FA006C` in `cpapp-b.bin`: **(1) CAM_INIT `FUN_0044C4D0`** (`0x44C4DA`): `V = FUN_00BCCEDA(id)`, window rows at `0x00CD0960`, on a match `0x5F278C(V - src + dst)` (`blx` at `0x44C53E`), stores the pointer at `[r8+4]` and writes `0x400` to it; no match: the NULL path at `0x44C536` (E9297). **(2) the getter wrapper at `0xAC43DA`** (`movs r0,#0x6c; movt r0,#0xfa; b.w 0xBCCEDA`), whose only caller is `0xAC571A` in `0xAC5708`, which builds the `0xD00F` answer `0xAC7B9A(sp, ..., lo, hi)`. The `0x9004015E` server forwards this answer as the cmd-0x1000 reply (E9507). The scanner's third hit at `0x506750` is a false positive: the halfword `0x206C` sits inside `movw r0,#0x126c`. No literal word `0x00FA006C` exists. [U] Indirect readers (ids computed at runtime) are not ruled out. |
| How capsrv uses the value [O static, `0x5814F4..0x5816D6`] | Task 0xE5 converts the **low word of the cmd-0x1000 reply** to a VA with `0x5F278C` and, in its init path, writes the 20-byte header `{0x400, 0x3FF, 0x3FF, 0x3FF}` (`strd` at `0x5816D2`/`0x5816D6`). In its `rcv(0x92850750)` loop it takes **the low word of each message's u64 token (`msg+0`)** through `0x5F278C` again as the table base. Op 1 stores `msg+0x10/+0x14` at `+0/+4`. Op 3 copies 16-byte entries (`ldm/stm` of four words) to `base + 0x14 + idx*16`, with `idx < [msg+0x10]` and `idx <= 0x3FF`, then updates `+0`, `+8`, `+0xC`, `+0x10`. Op 4 needs no table. The reply copies the 20-byte header back. **The table is `0x14 + 0x400*0x10 = 0x4014` bytes.** |
| AP reader [O static, libmpr `95756ae2...`] | `mpr::capidtbl::Init` (`0x110D10`) stores the cmd-0x1000 reply (u64) at `[0x353738]` and passes it to `0x10E1CC`. That function requires only `token != 0`, allocates a **local `0x4014`-byte shadow** with `operator new(0x4014)`, keeps the token at `[0x3536A8]` and sets `0x3FF` at `[0x3536E0]`. `Init` then writes the same header `{0x400, 0x3FF, 0x3FF, 0x3FF, 0}` into the shadow. The op-1 sender (`0x10E2B4`) puts the token in the first 8 bytes of the message (E9465: `00 00 00 00 05 00 00 00 01 ...` with the old value). **The AP treats the value as an opaque non-zero 64-bit token and never maps it.** It neither constrains nor translates the address. |
| Semantics | [I from the matching headers and sizes] **Item `0x00FA006C` is the CP-bus physical base of the CP copy of the capture-ID table (capidtbl), `0x4014` bytes.** CAM_INIT initialises word 0 (`0x400` = capacity). The capsrv task owns the table and serves AP ops 1/3/4 on it. The AP mirrors it in a private buffer and names it to the CP only by the token. |
| Window rows (re-read) [O, cpapp-b `0xCD0960`] | `{src, dst, -, len}`: `0x5_00000000 -> 0x80000000` len `0x7E000000`; `0x8_00000000 -> 0` len `0x80000000`; `0xFE000000 -> 0xFE000000` len `0x500000`; `0xFE800000 -> 0xFE800000` len `0x500000`. The DTB (`cxd90057.dtb` `c5735ad9...`, scratch FDT parser `notes/e9513/fdt_dump.py`) has **no `reserved-memory` node**. AP DRAM is `/memory@400000000` (`0x4_00000000`, size `0x2_00000000`) and `/esram@0xfe000000` has size `0x1000000` [O]. Rows 2/3 are therefore eSRAM identity windows [I], and row 1 is CP DRAM (the model's `cp.dram` `[0, 0x10000000)`, E9311). The `pcie_*_ep` `memory-region` points at `/pcie_ep_dummy` (`0x4_00000000`, `0x1000`), not at a CP-shared buffer. |
| Constrained candidate set [I] | `V` with low word = the CP VA that both consumers use: (a) `V in [0x8_00000000, 0x8_80000000)` (row 1, VA = `V - 0x8_00000000`); or (b) `V in [0xFE000000, 0xFE500000)` or `[0xFE800000, 0xFED00000)` (eSRAM identity). In addition, `0x5F278C` must accept the VA (walk OK, bit 2 clear), and `VA .. VA+0x4013` must be writable and unshared. **Excluded:** row 0 (`0x5_xxxxxxxx`: CAM_INIT and capsrv disagree, E9507); the sentinel and space-4 (`0x4_xxxxxxxx`) values, which have no row (CAM_INIT takes the NULL path); and 0 (AP `0x10E1CC` refuses a zero token). |
| Authentic value? | **Yes, as a camera-origin value; not in the block the CP reads.** [O E9311 section 3.2, re-read here] Map B (chained block 1) of every camera-origin BK4 copy (FAT `Backup.bin`/`.bak`/`-cho`, `nflasha2` both files, both eMMC images) holds `0x6C = 00 00 00 09 08 00 00 00 = 0x8_09000000`. Map A holds the all-ones sentinel in all of them. The CP reads only map A (E9311 section 7). |
| Chosen value | **`0x8_09000000` (the measured map-B payload), used as the map-A value: [A].** Reasons: (1) it is copied from the camera's own store and was not chosen by us; (2) it is in class (a): row 1 gives VA `0x09000000` for both consumers; (3) `0x09000000` is the base of the `tomco.txt` window `memcfg=0x7000000@0x09000000:uc` (uncached, as a table shared between tasks and DMA needs) [O E9311]; (4) map B's next object is item `0x00FA0200 = 0x8_09008000` and `0x7B = 0x8_09139000` [O `notes/e9513/mapb_range.py`], which leaves 32 KiB `>= 0x4014`; (5) the same address scheme already worked for `0x7B` (E9312/E9315: `0x09139000` passed `0x5F278C`). Map B also gives `0x8_09000000` to ids `0x00FA0146` and `0x00FA01B5`, whose map-A values are `0x4_10200000`/`0x4_10020D00`. No direct CP construction of those ids exists (scan), so the overlap is [U] and not on this path. |
| Probe result | **[O `e9513-g1`, matched by the observer-free `e9513-of`] The E9507 stop is gone.** On the CP, capsrv 0xE5 gets the cmd-0x1000 reply (`capsrv_r_1000`, icount 236.24 M), gets the cmd-0x1001 reply, runs its init past `0x5816D2` (`capsrv_r_bk1` at `0x5816E8`, 236.51 M), sends cmd 0x1002 (`capsrv_init_1002`), enters `rcv(0x92850750)` (`capsrv_rcv1`), receives op 1 (`capsrv_r_rcv1`, 439.55 M) and **sends the 24-byte reply** (`capsrv_reply_snd`, 439.55 M). It then waits in its next `rcv` (`capsrv_r_rcv2` 0 hits, the expected wait). On the AP: `MPR_Init_entry` (13.45 G), cmds 0x1000/0x1001 (`CI_r_1000`, `CI_r_1001`), **`OP1_r_rcv` (14.094 G) = the op-1 reply to `0x8285074F` arrived**, then `CI_r_op1`, `CI_r_1002`, `CI_r_1003`, **`MPR_r_capidtbl_init` (14.097 G), `MPR_r_memory_init`, `MPR_r_dbg_init` (14.110 G): `mpr::Init` completes its capidtbl/memory/dbg steps**. Sequence gates then continue: `CB_r_359f884`, `CB_r_35a1084`, `CB_r_359f8c4`, `CB_r_pwrsave` (14.127 G). **`CB_r_done` 0 hits and G2 0 hits** up to the 60 s budget (AP icount 29.80 G). The CP has no exception-monitor hit. `capsrv_r_bk2` has 0 hits because `capsrv_r_bk1` (`0xBCCDCA(0x02F90017)`) took the branch to 0x1002 directly [O gates]; its value is not recorded. |
| New boundary | [O gates, I position] The AP spends about 15.7 G instructions after `CB_r_pwrsave` without returning from cold-boot step **`0x323A450`** (appFw, called at `0x323AB38` and returning to `CB_r_done` `0x323AB3C`; the only other code between the two gates is logging calls to `0x36156AC` and the `cbz` at `0x323AA50`). `0x323A450` calls `0x3494504` and possibly `0x3495AC4`, then logs, runs `usleep(100000)` and calls `0x356ECD4`. Which callee does not return is [U]: they are not gated. |

## 1. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| Binary | `~/qemu-a6700-build/bins/cpgpe-sync-e943e155/qemu-system-aarch64` `e943e155...` (E9503/E9507). No build |
| Plugin (g1 only) | `artifacts/a6700-boot/plugins/cpgpe-sync-e943e155/libpc_gate_trace.so` (E9507) |
| CP image | `cpapp-b.bin` `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (CP address = file offset + `0x108000`) |
| AP libraries | `analysis/usr_full/lib/libmpr.so` (E9465 pin `95756ae2...`), `analysis/usr_full/lib/appFw.so` (gate list `e9465_ap_gates.txt` signatures) |
| Base Backup [A] | `Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld.bin` `1390c6f8dd5f5b97ee4c67d446421682f9f1cb5207a692a2c3c43adccbcf374e` (E9446; the E9465/E9507 input) |
| **New Backup [A]** | `artifacts/a6700-boot/analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB.bin` **`a8736fb2bf47d847371db95742e47d877b78179a9e01583374e71eb92d301056`**: map-A item `0x00FA006C` (record `00 00 b4 db 06 08`, payload file `0x6DBB4`) `00 00 00 00 05 00 00 00 -> 00 00 00 09 08 00 00 00`. 2 bytes differ (`cmp -l`: file offsets `0x6DBB7`, `0x6DBB8`). The base is unchanged after the write (re-hashed by the tool). `check`: `V=0x0000000809000000`, window 1 -> `0x9000000`; item `0x7B` is unchanged at window 1 -> `0x9139000` |
| Tool | `python -m tools.research.a6700_cp_backup_overlay repin-mapb` (new subcommand): hash-pinned base (`REPIN_BASES` = E9446 ld + the `make-adam` bases); map A must hold `--expect-old` exactly; the payload must be referenced by exactly one map-A record; changed bytes are only that payload range; map B must hold a different non-sentinel payload; afterwards `classify_mapb == "already"`; the output is created exclusively (`xb`). Test `tests/test_a6700_cp_backup_repin.py` (5 tests) |
| Gates (g1) | CP `gates/e9465_cp_gates_r4.txt`, AP `gates/e9465_ap_gates.txt` (unchanged E9465/E9507 lists) |
| Launcher | `artifacts/a6700-boot/analysis/notes/e9513/cosim.sh` (`ccdc6e9f...`). It is a copy of E9507 `cosim.sh` with two changes: the Backup (env `BACKUP`, default the new file) and the run prefix `e9513-`. Option set: E9465 r4 + `cp-gpe=sync` |
| Static helpers (read-only, new) | `notes/e9513/id_scan.py` (`77bfd2a4...`), `mapb_range.py` (`e028a2bc...`), `item_vals.py` (`7dd113be...`), `fdt_dump.py` (`85d945e7...`) |

## 2. Runs [O] (lockstep, quantum 1 ms, cold)

| Run | Observer | Budget | Verdict | Receipts |
| --- | --- | --- | --- | --- |
| `e9513-g1` | pc_gate_trace on both sides | 60 s | budget, 59999 epochs, harness 0/12 checks failed; 27 min wall | `harness.json` `4796b518...`, `cp/pc_gates.log` `e3ade025...` (copied to `notes/e9513/g1.cp.pc_gates.log`), `ap/pc_gates.log` `1b7759d8...` (copied to `notes/e9513/g1.ap.pc_gates.log`), `cp/stderr.log` `e9d304cb...`, `ap/uart0.log` `5f223b65...` |
| `e9513-of` | **none** (no plugin, no extra QMP; E9211) | 60 s | budget, 59999 epochs, harness 0/12 checks failed; 25 min wall | `harness.json` `1dc13039...`, `cp/stderr.log` `b5a5ebac...` |

`e9513-of` and `e9513-g1` are **byte-identical** in AP `uart0.log` (`5f223b65...`, 30,407 B), AP `runctl.jsonl` (`a3a3e93c...`) and CP `runctl.jsonl` (`5d8ba40f...`), and they have the same end state (AP icount 29,798,132,201 at 60 s guest time). The gate plugin did not change the trajectory, so the gate positions above describe the observer-free run (same method as E9503/E9507). After the runs `ps` showed no QEMU or harness process.

## 3. Limits

- The chosen value is [A] **as a map-A value**. The bytes come from the camera's map B [O], but which block a retail boot installs at `0x04000000` is still [U] (E9311 section 8, E9233 probe 1).
- `0x5F278C`'s acceptance of `0x09000000` and the table contents at `0x09000000` were not read live. Acceptance is [I] from the gates: `capsrv_r_bk1` follows the `strd` at `0x5816D2`, with no abort.
- Indirect readers of `0x00FA006C` (ids built from a base plus an index) were not searched. Only direct constructions were.
- The AP stop position is bounded by two gates (`CB_r_pwrsave` hit, `CB_r_done` not hit). Which callee of `0x323A450` blocks is [U]. One budget (60 s) and one observer-free run.
- The remaining map-B items that equal `0x8_09000000` (`0x146`, `0x1B5`) are not explained.

## 4. Next boundary

1. Gate `0x323A450`'s callees (`0x3494504`, `0x3495AC4`, `0x356ECD4`, their returns) in a new AP gate list (new file; the gate list is part of the pair identity). Then decode the call that does not return. With `CB_r_done` this is the last E9453 cold-boot step before G2.
2. Optionally confirm the table at CP `0x09000000` with a read-only HMP `x` (header `0x400, 0x3FF, ...`) in a `SAMPLE=1` twin.

## 5. Commands

```text
python -m tools.research.knowledge_map query 0x00FA006C | Backup
python artifacts/a6700-boot/analysis/notes/e9513/id_scan.py artifacts/a6700-boot/cp-fw/cpapp-b.bin 0x108000 0x00FA006C   # also 0x00FA007B (2 known readers), 0x00FA0146/01B5/0200/006D/0147/01B6
python -m tools.research.a6700_disasm xrefs artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch thumb --space vaddr --max-bytes 0x2000000 0xac43da
python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space vaddr --arch thumb --addr <0xac43c4|0xac5708|0x44c4d0|0x44c53c|0x5814f4>
aarch64-linux-gnu-objdump -d -C --start-address=<0x110d10|0x10e1cc> ... analysis/usr_full/lib/libmpr.so
aarch64-linux-gnu-objdump -d -C --start-address=<0x323aa30|0x323a450> ... analysis/usr_full/lib/appFw.so
python artifacts/a6700-boot/analysis/notes/e9513/mapb_range.py artifacts/a6700-boot/run/fat/Backup.bin 1 0x808F80000 0x809200000
python artifacts/a6700-boot/analysis/notes/e9513/item_vals.py <E9446 ld Backup> fa006b fa006c fa006d fa0145 fa0146 fa0147 fa01b4 fa01b5 fa01b6 fa01ff fa0200 fa0201
python artifacts/a6700-boot/analysis/notes/e9513/fdt_dump.py artifacts/a6700-boot/cxd90057.dtb [reserved-memory]
python -m tools.research.a6700_cp_backup_overlay repin-mapb --base analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld.bin --id 0x00FA006C --expect-old 0000000005000000 --out analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB.bin
python -m tools.research.a6700_cp_backup_overlay check [--item 7b] <new Backup>
GATES=1 notes/e9513/cosim.sh g1 60 --cold "E9513 ... gated"
notes/e9513/cosim.sh of 60 --cold "E9513 observer-free twin (E9211) ..."
```
