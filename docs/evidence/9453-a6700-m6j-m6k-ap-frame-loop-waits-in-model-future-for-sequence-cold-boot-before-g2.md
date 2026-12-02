# E9453 - ILCE-6700 co-sim M6j/M6k: with request A, B and cmd 4 answered by the real CP, the AP frame-loop thread stops before G2 in `model::model_future::wait` for sequence `0x1E` = `model::sequence_cold_boot::run`; the cold-boot sync rows never reach the link; request A's `+4 = 3` does not block the AP

Date: 2026-12-02. Scope: M6 cycles 10 to 12 (co-sim runs `m6j-r1`, `m6k-r1` on QEMU 10.0.0 `rc2` binary `bins/m6d-6fb66407`; `m6l-r1` on QEMU 11.1.4 `q11.1.4b` binary `bins/m6l-b06c0664`) plus static decode. The orchestrator's stop order arrived before cycle 12 started and was retracted; nothing was killed or rerun. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Follows E9446. Claims C8543-C8546, C8550.

## 0. Answer

| Question | Answer |
| --- | --- |
| Does request A's `+4 = 3` block the AP? | **No [O static].** `OptionInstaller::TimeManagement::initialize_time_manager` (`libInfraOptionInstall.so` ELF `0x16fd0`): after `osal_rcv_msg_tmo(0x8277096F, -1)` it checks `s8[+2] == 0` and `u32[+4] == 1`; on a mismatch it logs (`record_log`, line `0x20a`), frees the message, logs `-4` and continues with `w19 = 0` to request B (`0x17134`). B's check (`(byte[+4] & 0xC1) == 0xC1`) fails the same way on the real reply and falls back to AP Backup item `0x02770015` (`get_backup_data`, `0x1719c`). The AP is not held there; the value differs from a passing check [I: retail value of `+4` U]. |
| The four fire-and-forget rows (`0x9101085C`, `0x916C0738`, `0x928708F7`, `0x92F00962`) | Not reply waits: the AP stand-in classes in `sony-a6700.c` (decodes 6.1/6.2/6.4, upm notify) document every sender as async without `osal_rcv_msg` [O static, earlier decodes]. The third `0x90280964` row is `is_empty` (`w0 = 0x301`), send-only. |
| Where the AP stops before G2 (`m6j-r1`) [O] | Gates on the return point of every call between G1 (`FUN_01a0ca5c`) and the first G2 call: `G1` icount 12,237,182,507, `R_c144_vcall` 12,237,182,522, `R_c144_lock` 12,237,182,528, then **no return from `FUN_02f056ec`** (call at `0x01a0c180` in `FUN_01a0c144`) to guest 40 s; every later prologue gate 0 hits. |
| Inside `FUN_02f056ec` (`m6k-r1`, 460 return-point gates) [O] | The model-default init `FUN_02f03f4c` runs to its last steps: `create_sequence` `FUN_02de74f4` returns at icount 13,516,476,598 (`M_2e056b8`); the next call, **`FUN_03237d14` = `model::model_future::wait()`** (`model_mutex.cpp`), never returns (`M_2e056c0` 0 hits). The future belongs to the sequence queued by `FUN_02de90ec(&seq, 1, 0)` -> `FUN_02dc2a5c`, type word **`0x1E`**. |
| Sequence `0x1E` [O static] | Table `PTR_FUN_048eccb8[0x1E]` = `0x02dc0a54` -> `FUN_033da6bc(.., 0x1E, ..)` -> object vtable `0x04f36298`, run method **`0x0333a594` = `model::sequence_cold_boot::run`** (strings). Its steps: `FUN_035a71a4` (table copy `FUN_0366e488`, no wait), three `FUN_0359ee04(8 / 9 / 0x27)` = **`GetMediaIDByAttribute`** (`FUN_0360bb58`: `osal_snd_sync_msg` to the AP-local infra-wrapper queue **`0x80CF016D`**, 0x60-byte `{0x00480003, 0x1004, ..}` request), then `FUN_0359f884`, `FUN_035a1084`, `FUN_0359f8c4`, `power_save_ng` `FUN_035a5384`; E9216 places the cold-boot HDMI/ADF sync rows (`0x909A015A` `0x0102`, `0x92840747` `0x032f`) in this sequence. (`0x20` = `0x02dc09fc`, E9420's `sequence_boot`.) |
| Cycle 12 (`m6l-r1`, QEMU 11.1.4) [O] | `CB_entry` (`sequence_cold_boot::run`) icount 13,376,079,028; `CB_r_tbl35a71a4`, `MEDIA_entry`, `IPC_366d15c_entry`, `MEDIA_r_ipc`, `CB_r_media8`, `CB_r_media9`, `CB_r_media27` and `CB_r_190afac` (13,376,655,130) hit: **the three `GetMediaIDByAttribute` sync calls to `0x80CF016D` return**. `CB_r_359f884` and every later step gate: 0 hits to guest 40 s. The sequence stops between `0x0333a820` and the return of `FUN_0359f884` = `FUN_0361727c` -> **`mpr::Init`** (libmpr; the callback table `initInParam` of 0x1E0 bytes), or in one of the three small calls before it (`FUN_0366f158`, `FUN_036708e8`, `FUN_036708f8`). The real CP answered the capture-ID attach `0x9004015E` cmd `0x1000` (pull #20 `01000000 00100000 00000000 05000000` = `{1, 0x1000, token 0x5_00000000}`, receiver checks pass [I]); pull #21 is 8 B `{1, 0x1001}`. No `0x92850750` capture-ID-table transfer (the next decoded `mpr::capidtbl::Init` step, op 1) is sent [O-neg]. G2 0 hits. CP: 0 exceptions, request A/B and cmd 4 answered as in `m6i-r1`. |
| Cold-boot rows on the link [O-neg] | Neither `0x909A015A` nor `0x92840747` appears in the co-sim AP request list (m6i/m6k), so `sequence_cold_boot::run` stops before its HDMI/ADF rows, most likely in one of its `GetMediaIDByAttribute` sync calls to `0x80CF016D` or earlier [I]; the AP-side server of `0x80CF016D` is not identified (about 70 constant sites, no direct `osal_rcv` receiver found) [U]. In AP-only runs with stand-ins G2 is reached (E9402), so this sequence completes there [O, E9402]. |

## 1. Inputs and runs [O]

| Item | Identity |
| --- | --- |
| QEMU | 10.0.0, incremental `rc2`, frozen `bins/m6d-6fb66407` (E9439); plugin `plugins/m6d-6fb66407/libpc_gate_trace.dylib`. Not yet on 11.1.4 (owner order arrived at the cycle-12 boundary; no 11.1.4 run made). |
| Backup [A] | `...-g29a-tp-lif-l5-ld.bin` `1390c6f8...` (E9446) |
| CP gates | `m6i_cp_gates.txt` `ce7b0b0b...` |
| AP gates | `m6j_ap_gates.txt` `965d494b...` (E9412 set + 28 prologue return points `R_*`); `m6k_ap_gates.txt` `00a0b6dd...` (+ 460 return points `W_*` in `FUN_02f056ec`, `M_*` in `FUN_02f03f4c`); prepared, not run: `m6l_ap_gates.txt` `8f932bac...` (`sequence_cold_boot::run` entry and step returns, `GetMediaIDByAttribute` entry/IPC return, `FUN_0366d15c` entry) |
| Runs | `m6j-r1` (harness 18784): `harness.json` `afca0972...`, `ap/pc_gates.log` `944b6028...`; `m6k-r1` (harness 24355): `harness.json` `074d0cfe...`, `ap/pc_gates.log` `8b58257a...`; both E9437 recipe, 40-s budget, verdict `budget`, harness fail only on `ap-first-publish` (as E9412), cold (new AP gates change the pair identity; rungs `m6j`, `m6k` saved); CP side as in `m6i-r1` (request A, B, cmd 4 answered; 0 CP exceptions) |
| `m6l-r1` | QEMU 11.1.4 (`q11.1.4b`, incremental, `bins/m6l-b06c0664` SHA-256 `b06c0664bd9856e9462ae1845b445c8b7fd76514dbb9f57bca42446058297699`, plugin `plugins/m6l-b06c0664/libpc_gate_trace.dylib` `0ab2fb20...`); AP gates `m6l_ap_gates.txt` `8f932bac...`; harness 63157, verdict `budget`, harness fail only on `ap-first-publish`; `harness.json` `0f5c5d75...`, `ap/pc_gates.log` `5549da91...`, `cp/stderr.log` `438a0fc3...`; cold, pair rung `m6l` saved on 11.1.4. AP icounts differ from the 10.0.0 runs (G1 12,106,951,368 vs 12,237,182,507), as expected across QEMU versions; the known 11.1.4 pair-load CP icount +4 (E9431) does not apply to a cold run. |
| Processes | all three trees ended on budget; `ps` shows none afterwards; no run or build was in progress at the stop order |

## 2. Limits

- Gate hits are an observer run (plugin) [O]; the stop inside `model_future::wait` is shown by a return gate that never hits plus static decode, not by a register dump.
- The thread that runs `sequence_cold_boot::run` and its current call are not observed yet (cycle 12).

## 3. Next step

Gate libmpr `mpr::Init` (return points of its calls, `mpr::capidtbl::Init` steps after the attach: cmd `0x1001`/`0x1002`, op 1 to `0x92850750`) and the three calls before it, from the `m6l` pair rung on QEMU 11.1.4; then supply the missing reply or input (in AP-only runs `cp-capid-reply` + `cp-capidtbl-reply` stand in for these rows, E9216).

## 4. Commands

```text
/opt/homebrew/opt/llvm/bin/llvm-objdump -d -r --start-address=0x16fd0 --stop-address=0x17320 artifacts/firmware/a6700-2.00/rootfs15/lib/libInfraOptionInstall.so
Ghidra appFw.so (MCP): decompile 0x01a0ca5c, 0x01a0c144, 0x02f056ec, 0x02f03f4c, 0x02de90ec, 0x02de74f4, 0x02dc2a5c, 0x03237d14, 0x02dc0a54, 0x033da6bc, 0x033da3e0, 0x0333a594, 0x035a71a4, 0x0359ee04, 0x0360bb58, 0x0366d15c, 0x03660294; read 0x048ecda8 (sequence table), 0x04f36298 (vtable)
llvm-objdump call-site lists -> return-point gates (rel = appFw file offset, 16-byte signatures)
venv/bin/python -m tools.research.a6700_link_harness artifacts/a6700-boot/m6j-r1 ... (E9446 m6i recipe, AP --gates gates/m6j_ap_gates.txt) --pair-save m6j ; same for m6k-r1 with m6k_ap_gates.txt
```
