# E9420 - ILCE-6700 M0 (static): `process_power_on` waits in `model::model_future::wait()` for the `model::sequence_boot` promise; the notifier is `sequence_boot::run` after `run_i` returns, and `run_i` is first stopped by the HDMI sync row `0x909a015a` cmd `0x010a` (`hdmi_set_definition_hd`), not by `0x0329`

Date: 2026-12-02. Scope: STATIC ONLY (Ghidra appFw `e65fd595`, Ghidra CP `cpapp-b.bin`, Capstone over `appFw.so`, and the existing E9419 logs `artifacts/a6700-boot/e9419-r1`). No QEMU, no build, no C edit. Labels: **[O]** observed (decompile, disassembly or log), **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Addresses are Ghidra (`ELF VA + 0x100000`) unless marked ELF.

## 1. Answer

1. **[O] The wait object is not the model lock; it is a `model::model_future`.** `process_power_on` (`FUN_029d6aa8`) takes the outer model lock (`FUN_03237990(local_38)`, sp `0x7f6c4854a0` in E9419, 1 ctor hit at that sp) and, in its first branch (`FUN_0306f680()==0 && FUN_0306f630()==0`), calls `FUN_02f49854(.., switch_pos, dial_pos)` (model_api message id `0x1ebc`) -> `FUN_02f4783c` = **`model::model_api::detail::boot_start_seq(shoot_mode_switch_position_t, shoot_mode_dial_position_t)`** (assert string, `model_api.cpp:0x13c6`). At `0x02f48768..0x02f48810` it builds a promise on its stack, binds a future (`FUN_03237130`), starts sequence id `0x20` (`FUN_02de924c` -> `FUN_02dc2b0c(.., 1, promise)` -> `model::create_sequence()` `FUN_02de74f4`), and calls **`FUN_03237d14` = `void model::model_future::wait()`** (assert strings `model_mutex.cpp:0x67/0x76/0x7c`).
2. **[O] Condvar object and predicate.** `FUN_03237130(future, promise)` sets `future = {&promise+0 (u8 ready), &promise+4 (s32 result), &promise+8 (std::condition_variable)}`. The promise is a local of `boot_start_seq` (`&local_38` in the decompile, register `x19` at `0x02f487e8..0x02f48810`; `x20 = x19+8` is the condvar, constructed at `0x02f487e4 bl condition_variable()`; the holder passed to the sequence is `{x19}` at `x29+0xd8`, `0x02f487f4 str x19,[x29,#0xd8]`), i.e. a **stack object of the waiting frame, not a global**. Predicate: **`*(u8 *)promise == 1`** (ready). `model_future::wait()` takes the global model mutex `DAT_139bf6f0`, checks `ready` once; if the caller holds the model lock (count `+0x30` of its per-thread record > 0, which is the case here) it **releases the model lock** (hand-off to the queue front or owner 0), then does a **bare `condition_variable::wait(promise+8)`** (no predicate loop), then re-acquires the model lock (queues itself if owned), then sets `ready = 0`. A spurious wake-up is not re-checked [O].
3. **[O, log] The E9419 hit 21 matches this site.** Stack depth: PPO entry sp `0x7f6c485560` (E9419 `PPO_029d6aa8` tkey), wait-thunk entry sp `0x7f6c485260` (hit 21) = `0x300` below. Frames: PPO `0xc0` + `FUN_02f49854` `0x70` + `boot_start_seq` `0x140` + `model_future::wait` `0x90` = `0x300` [O, prologues]. The owner change at hit 21 (PPO token `0x7f6c4871e0` at hits 4-20, then `0x7f5814d1e0`) is the hand-off inside `model_future::wait()` (the model lock is released, not waited for). Owner `0` from hit 27 is consistent: the PPO thread is no longer in the model-lock queue, it waits on the future's own condvar. **This replaces the E9415 model-lock attribution and the E9419 "lock free so unexplained" gap** [I]. A second candidate with the same depth exists (PPO `0x029d6dc0` -> `FUN_02f3d9e8` (id `0x2595`) -> `FUN_02f3d7b4` -> `FUN_02e87dd0` -> `model_future::wait` at `0x02e87f4c`); it needs `FUN_01a0b00c()==2`, switch position 0 and a dial case 4..7 [O decompile]; the sequence_boot path is preferred because `run_i` (sequence_boot) entered at icount 574.2M, after the wait at 534.7M [I]. Separating the two is item 1 of the next probe.
4. **[O] Sequence id `0x20` is `model::sequence_boot`.** `create_sequence` calls `PTR_FUN_048eccb8[0x20]` = `FUN_02dc09fc` -> `FUN_033db620(mgr, 0x20, &promise_holder, ..)` -> `new(0x638)`, ctor `FUN_033dae48` stores the promise holder at `+0x1b8` and sets vtable `0x04f35398`; vtable slot 2 = **`FUN_03330fd8`**, the only caller of **`model::sequence_boot::run_i` (`FUN_0332dfa4`)**.
5. **[O] The notifier.** `FUN_03330fd8` (sequence_boot run) = `run_i()`; if `+0x20c in {0,3}` and `+0x218 != 1`: `FUN_027cf5e8` (UI-ready wait, see 6); then **`FUN_03237150(*(this+0x1b8))` = promise set_value**: under `DAT_139bf6f0`, `*promise = 1`, unlock, `notify_one(promise+8)`. There is no other writer of this promise [I: the promise address exists only in `boot_start_seq`'s frame and the sequence object]. **So `process_power_on` returns only after `sequence_boot::run_i` returns** (and after the UI-ready gate).
6. **[O] Second gate inside the notifier path.** `FUN_027cf5e8` waits `while (DAT_08494ce8 == 0) wait(DAT_08494c80)` (loop with predicate). `DAT_08494ce8` is set by `FUN_027cf4a0` (a worker thread) after `DAT_08494cb0` becomes 1; `DAT_08494cb0` is set by `FUN_027cdd50` (GOT-resolved writes at `0x027cdda8/0x027cddb4`, same `attr in {0,3}` condition), whose only caller is `FUN_0332c780`, **the first async task that `run_i` itself starts** (`FUN_0332d910(this, this, FUN_0332c780, 0, 0)` at the top of `run_i`). This gate closes inside sequence_boot; it needs no device input [I].
7. **[O] What `run_i` waits on.** `run_i` starts async tasks with `FUN_0332d910` (`i_sequence` task) and joins them with `i_sequence::await` (`FUN_0332dc28`, 4 ids; condvar `this+0x128` in a predicate loop on queue head/tail). Order in the decompile: async `FUN_0332c780`; ... async `FUN_03328b84`, async **`FUN_0332c2bc` = `regist_beep_signals_i`** (sends `0x0329`); sync `0x0165` (`FUN_03594984`), sync-wrapped `0x0150` (`FUN_03594344`); `FUN_035a4ca4` = `infra_wrapper_tp::set_touch_sensitivity` (qid `0x807b002b`); async **`FUN_0332b1ec` = `model::sequence_boot::adf_get_func_i`** (sends `0x0327`); **`FUN_03595784` -> `FUN_035bbed4` = `Infra_HDMI hdmi_set_definition_hd`**: `send_and_wait_cmp_i(0x909a015a, {u16 0x2500, u16 0x010a, u16 0x000c, u16 0x0001, u8 def=0, 0,0,0}, 12, reply)`, reply template `{0x2500, 0x810a, 0x000c, 0x0001, u32 status = 0xefffffff}`, status through `convert_hdmi_err_code` (`FUN_035abd44`: `0` or `1` -> OK, `0xefffffff` -> `0x8c`); then `FUN_03595604` -> `FUN_035bb07c` = `hdmi_init_resolution` (sync, `0x0101`, request len 16, reply 12); 5 x `FUN_03595644` -> `FUN_035bb698` (sync via `FUN_035ad2f8`, `0x0117`, len 12); `FUN_035a7224`; `await(c780, 8b84, c2bc, b1ec)`; later one more async + `await` (`FUN_0332de04`); return.
8. **[I, strong] `run_i`'s first stop is the HDMI row, not `0x0329`.** E9419 ring row idx 38 `0x909a015a` len 12 src `0x81cf61cd` (= run_i's reply qid, same as its `0x0165`/`0x0150` rows) has exactly the `hdmi_set_definition_hd` request bytes `00 25 0a 01 0c 00 01 00 00 00 00 00` [O]. ACKALL acked it without reply, so `run_i` (thread `0x7f5914d8d0`) waits in `osal_rcv_msg_tmo(.., 0xffffffff)`; this explains why the E9419 wait-thunk gate shows **no hit on thread `0x7f5914d8d0` after `S_0150`** (hits 54-67 are other threads) [O-neg, log]. Ring order (idx 38 before the touch row idx 39 and `0x0327` idx 40) differs from code order; the HIGH/LOW queues are merged by the stub, so ring index is not a send order [A].
9. **[I] Device inputs.** The notifier is a sequence completion; no key, power-switch or timer event is on the path. Switch and dial positions (GPIO/ADC, read at PPO entry) only select branches (`boot_start_seq` asserts unless the dial argument is 0..8); they are read, not waited for.

## 2. Ranked notifier candidates

| Rank | Candidate | Evidence |
| --- | --- | --- |
| 1 | `sequence_boot::run` (`0x03330fd8`) -> `FUN_03237150` set_value after `run_i` returns and `FUN_027cf5e8` passes | [O] decompile chain items 1-5; [O] depth `0x300` match; [O] `run_i` thread, entered after the PPO wait |
| 2 | Same mechanism on the alternate PPO path `FUN_02f3d9e8` -> `FUN_02e87dd0` (sequence started by `FUN_02dff3ac`, not decoded) | [O] same depth `0x300`; branch preconditions not checked against the run [U] |
| - | CP reply as direct notifier | [O-neg]: no CP reply handler touches the promise; CP replies only unblock `run_i` and its tasks (indirect) |
| - | Key / power event, OSAL model message, timer | [O-neg] not on the path |

## 3. `0x0329` and `0x0327` contracts

- **`0x0329` (`ADF_SYS_SET_TABLE`)**, sender `FUN_035b3a38` <- lock wrapper `FUN_03595404` (lock id `0x62`) <- `regist_beep_signals(beep_sound_id_t, uint64_t)` `FUN_0332b710` <- `regist_beep_signals_i` `FUN_0332c2bc` (async task of `run_i`, own thread, qid `0x81cf61d0`). Request 40 bytes [O, decompile + E9419 raw]: `+0 0d 20 29 03 28 00 01 80`; `+8 u64 table address` (`*(arg+8)`, = beep table entry `+0x148`-field + the `0x033f` payload address `param_3`); `+16 u32 (arg+0x10)`; `+20 u8 (arg+4)`; `+21 u8 (arg+0x18)`; `+22 u8 1`; `+23 u8 (arg+0x1c)`; `+24 u64 (arg+0x20) & 0xffffffff000000ff`; `+32 u32 (arg+0x28)`. E9419 bytes `00.. | 00 01 00 00 01 06 01 00` give **table address 0** (the `0x033f` zero stand-in), u32 `0x100`, id byte 1, `6`, flag 1 [O]. Reply: 12 bytes, only u32 `+8` used via `convert_bb_err_code` (`FUN_035aada8`); the AP does not dereference reply data [O]. Status != 0: `regist_beep_signals` retries twice (flag 0, then flag), then `SEQUENCE FATAL ERROR` and `FUN_0366ecd4` (abort path) [O]. "Valid table pointer" = the CP-RAM address the real CP returns for `0x033f` (8 bytes at CP RAM `0x01a1463f`, E9407) plus the per-beep offset; with 0 the CP handler (E9416 candidate body `0x66d402`, case `0x207` of `0x19952c`) would most likely return an error status [A]. **A status-0 stand-in is meaningful only as a PROBE** (it fabricates "table registered"); it does not crash the AP. After success the function issues `FUN_03595444` (lock wrapper, a further CP call, [U] sync or not).
- **`0x0327`** sender **`model::sequence_boot::adf_get_func_i` (`FUN_0332b1ec`)** -> lock wrapper `FUN_03595004` (lock id `0x52`) -> `FUN_035b1ec4`: request 8 bytes `0d 20 27 03 08 00 01 80`, **synchronous** `send_and_wait_cmp_i(0x92840747, req, 8, reply, 0x1c)`: **28-byte reply**, status u32 `+8`, then flag bytes `+12, +13, +15, +20, +21, +23, +24, +25, +27` decoded into a function-capability struct [O]. CP name: index 306 of the CP table is `MSG_ID_INFRABB_ADF_PRC_GET_FUNC` (index 305 `PRC_SET_PEAK_DETECT`, 307 `PRC_SET_ZOOM_NR_EE`, 308 `SYS_SET_TABLE` = `0x0329`) [O, CP strings `0xf221b6..`]; with the `+501` offset that holds for `0x0329`, wire `0x0327` = `PRC_GET_FUNC` [I]; this corrects E9356's "PRC_GET_FUNC is wire 0x0328" [I, the AP symbol `adf_get_func_i` sends `0x0327`]. Status != 0 -> `SEQUENCE FATAL ERROR` (assert line `0x8fb`). A zero reply is a data-returning fabrication (all capability flags at their zero reading), so it is a PROBE only (consistent with `sony-a6700.c` section 9.1, which lists `0x0327` as data-returning). After success it calls `FUN_0359f944` (another query, [U]).
- **Thread relation to the PPO predicate:** both are `run_i` async tasks joined by `await(c780, 8b84, c2bc, b1ec)`; `run_i` must return before set_value, so both are on the notifier path [I], but neither is the first stop (item 8).

## 4. Row layout for the `cmd` decode (C logging fix)

From E9419 raw bytes (model.log lines 395-427) and E9418 [O]:

| Row family | Layout | `cmd` field |
| --- | --- | --- |
| `0x92840747` ADF (`magic 0x200d`) | `u16 0x200d, u16 cmd, u16 len, u16 0x8001` | u16 at `+2` (current code: `w[0] >> 16`, correct) |
| `0x909a015a` HDMI infra (`magic 0x2500`) | `u16 0x2500, u16 cmd, u16 len, u16 0x0001` (reply cmd = `cmd | 0x8000`) | **u16 at `+2`** (row idx 38: `0x010a`; current code logs `0`) |
| `0x9059000e` VDF dataflow (`u32 +4 == 0xa0a0a0a0`) | 24-byte dataflow header `u32 reply qid, u32 0xa0a0a0a0, u16 1, u16 total len, u32 0x18, u32 len, u32 0x7f`, then `u16 0x2001, u16 cmd, u16 sublen, u16 1` | **u16 at `+26`** (idx 32: `0x020b`; current code logs `+10` = total length `0x0028`) |
| `0x912503d0` updater / word rows | `u32 cmd, u32 arg ...` | u32 at `+0` (idx 42 `4`; idx 43 all zero) |

Fix rule: `0x200d` or `0x2500` at `+0` -> `+2`; `0xa0a0a0a0` at `+4` and `0x2001` at `+24` -> `+26` (needs `rawlen >= 28`; the probe log captures only 24 bytes today); else `u32 +0`.

## 5. Next single probe run (needs one incremental build; not done here)

Opt-ins (new, default off, PROBE stand-ins; each row exact-matched on dst, len, header words): keep `g12-opts.txt` (incl. `cp-seq-probe-ackall=on`) and add
- `cp-hdmi-probe-zero=on`: `0x909a015a` from run_i's qid: `0x010a` len 12, `0x0101` len 16, `0x0117` len 12 (bound 5) -> reply 12 bytes `00 25 0a 81 0c 00 01 00 00 00 00 00`, `00 25 01 81 0c 00 01 00 00 00 00 00`, `00 25 17 81 0c 00 01 00 00 00 00 00` (AP's own reply template header, status 0). The existing R2 premium-photo row replies 12 zero bytes; the AP does not check the header [O E9416], so either form works.
- `cp-adf-probe-0329-zero=on`: `0x0329` len 40 -> 12 bytes `00 00 00 00 00 00 00 00 00 00 00 00`.
- `cp-adf-probe-0327-zero=on`: `0x0327` len 8 -> 28 zero bytes.
- The ACKALL sync tag must exclude rows that now have a reply (contracts run first, as for `0x033f`/`0x0165`).

Gates (`rel`, ELF VA, 16-byte signatures from appFw `e65fd595`, each with `tkey`):

```text
SB_RUN_3330fd8      rel 3230fd8 fd7bbaa9fd030091f35301a9f30300aa tkey
RUN_I_ret_3330ff0   rel 3230ff0 600e42b91f0000710418437aa1000054 tkey
SETVAL_call_3331010 rel 3231010 60de40f94f18fc97611e42b9207200f0 tkey regs=x0
PROMISE_SET_3237150 rel 3137150 fd7bbea9fd030091f35301a9533c0890 tkey regs=x0
UIREADY_27cf5e8     rel 26cf5e8 fd7bbca9203c01f0fd03009100e844f9 tkey
FUT_WAIT_3237d14    rel 3137d14 fd7bb7a9413c089021c01b91fd030091 tkey regs=x0,x30
FUT_WAIT_ret_2f48814 rel 2e48814 e00314aa2a8aa497e00315aa5913ae97 tkey
HDMI_DEF_35bbed4    rel 34bbed4 fd7bbca9fd030091f35301a9b3830091 tkey
HDMI_INIT_35bb07c   rel 34bb07c fd7bbca9fd030091f35301a9b3c30091 tkey
HDMI_0117_35bb698   rel 34bb698 fd7bbba9fd030091f35301a9b3c30091 tkey
ADF_GETFUNC_332b1ec rel 322b1ec ffc308d1fd7bbca9fd030091f55b02a9 tkey
BEEP_0329_35b3a38   rel 34b3a38 fd7bbaa9fd03009102004039f30b00f9 tkey
AWAIT4_332dc28      rel 322dc28 fd7bb7a9fd030091f55b02a9f57200b0 tkey
AWAIT1_332de04      rel 322de04 fd7bb9a9fd030091f55b02a9f57200b0 tkey
PPO_029d6aa8        rel 28d6aa8 fd7bb4a9fd030091f35301a9b3830291f40300aae00313aa tkey regs=x0
PPO_ret_029d79f4    rel 28d79f4 f30b40f920008052fd7bc2a8c0035fd6 tkey
```

`FUT_WAIT` `x30` separates the two PPO candidates (return address Ghidra `0x02f48814` = ELF `0x2e48814` for `boot_start_seq`, Ghidra `0x02e87f50` = ELF `0x2d87f50` for `FUN_02e87dd0`; module base + ELF). Pass criteria: `HDMI_*` hit on thread `0x7f5914d8d0`, `AWAIT4` returns, `RUN_I_ret` and `SETVAL_call` hit, `FUT_WAIT_ret` and `PPO_ret` hit, then a second `G8_redraw`. If it stops earlier, the first unanswered sync row after `0x0117` (`FUN_035a7224`, `FUN_03595444`, `FUN_0359f944`, the later `await`) is the next decode.

## 6. Method, identities, limits

- appFw `artifacts/firmware/a6700-2.00/rootfs15/lib/appFw.so` SHA-256 `e65fd595...` (Ghidra `a6700-appfw-full`, port 8090, `v8A`, `variant_ambiguous` flagged by the tool [A]); CP `cpapp-b.bin` (Ghidra port 8091). Capstone stack-depth and GOT-xref scripts in the session scratchpad (not kept; reproducible from the addresses above). E9419 logs read only (`pc_gates.log` lines 47-18300, `model.log` 384-430).
- `python -m tools.research.a6700_preflight`: WARN (disk 14.2 GiB), Ghidra 8089-8091 up. `knowledge_map query 0x029d6aa8`: no entry (C1110/C1111/C1130 found by `process_power_on`).
- Frame sizes come from prologues; the depth match is exact for two paths (item 3), so the path is [I] until `FUT_WAIT x30` is logged.
- Not decoded: the CP handlers for `0x010a/0x0101/0x0117` on `0x909a015a`, `FUN_03328b84`/`FUN_0332c780` rows, the post-`await` part of `run_i` [U].
- No QEMU was started by this work.
