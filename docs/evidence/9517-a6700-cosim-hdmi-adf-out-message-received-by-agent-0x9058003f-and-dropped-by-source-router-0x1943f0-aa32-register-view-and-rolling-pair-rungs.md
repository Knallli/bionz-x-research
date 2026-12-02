# E9517 - ILCE-6700 co-sim: the CP agent loop for queue `0x9058003F` receives the `0x0304` HDMI-format message, and the kind-2 source router `0x1943F0` has no handler for its source `0x928407B9`; `FUN_00174750`/`FUN_00174A10` are never entered. Also: AArch32 register view for the CP and rolling pair rungs

Date: 2026-12-02. Host: Windows PC, QEMU in WSL Debian, run directories on ext4 `~/a6700-runs/e9517-*`. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown. Follow-up of E9516 (open items (a)/(b)/(c)). No camera, no USB. The new QEMU patch adds read-only debug registers only; no guest-visible behaviour changes.

## 0. Answers

| Question | Answer |
| --- | --- |
| Goal 1: CP register reads | **Fixed [O].** `emulators/qemu-a6700/patch_gdb_aa32_view.py` adds the read-only gdb/plugin feature `org.qemu.a6700.aarch32-view` (`r0`..`r15`, `aa32_cpsr`) after all existing features (register numbers unchanged; no bytes in AArch64 state, so reads fail closed; writes refused). `pc_gate_trace.c` logs `<aarch64-core name>=stale(aa32)` instead of the stale value while a vCPU is in AArch32 state (E9516: every CP gate logged `x0=0x108000`). In run `e9517-g1` CP `regs=r0,r1,...` and `deref=r11+0x0:16` return real values (section 1). Tests: `tests/test_a6700_gdb_aa32_view_patch.py`. |
| Goal 2: rolling pair rungs | **Implemented and run [O].** Opt-in `--pair-save TAG --snapshot-at-epoch N --pair-save-every E --pair-keep K`: saves `TAG-e<epoch>` every `E` epochs and writes rungs for the newest `K`; also valid in a run that loaded a rung (first save must lie after the loaded epoch). The pair identity ignores the observer-only arguments (`--gates`, `--pc-gates`, `--pc-gate-plugin`) and blanks the AP identity's `plugin`/`gates_source`, so a rung saved gated serves gated and observer-free runs. Run `e9517-r2` saved `e9517r2-e28746`, `-e28996`, `-e29246`; rungs written for the newest two. Tests: `tests/test_a6700_cosim_snapshot.py`. Documented in `docs/A6700_SESSION_SETUP.md` ("Frontier rungs"). |
| Goal 3: (a)/(b)/(c) | **(a) refuted, (b) refuted, (c) moot.** A fourth cause is indicated: the message is received by the queue's agent loop and dropped by the infra source router (section 2). |
| What the stopped CP step waits for | Nothing: no CP task is blocked on a register, IRQ or queue for this request. The message is consumed (the receive wrapper is re-entered and waits for the next message on `0x9058003F`); the AP waits for a `0x8304`-completion-derived reply that no code path produces for source `0x928407B9`. |
| Missing producer | No device. The CP firmware path from `0x1C7F78` does not reach `FUN_00174750`. The decisive value, the stored source word of the received message, is **[U]** until a run from a rung before the CP receive reads it (gates `w_src`, `w_unknown_src` are prepared in `gates/e9517_cp_gates_r2.txt`). |
| Opt-in model | **None.** No device register is involved and no evidence-backed reply exists; an AP-side reply would be the `cp-seq-reply` stand-in. Stopped at the boundary: the unknown-source log call `0x1944EC` [I], unconfirmed by a run. |

## 1. Observations from the cold run `e9517-g1` [O]

Binary `bins/aa32v-07a4879c` (QEMU 11.1.4 plus `patch_gdb_aa32_view.py`; plugin `artifacts/a6700-boot/plugins/aa32v-07a4879c/libpc_gate_trace.so` `dd8258a1...`), E9516 co-sim configuration (cp-gpe=sync, Backup overlay `a8736fb2...1056`), lockstep 1 ms, 60 s guest, harness pass 12/12 (`bins/current` was not repointed; an earlier build in `aa32v-e9517` is the same sources before the final freeze). Gates: `e9517_cp_gates.txt`, `e9517_ap_gates.txt`. Rung `e9517hdmi` saved at epoch 28745.

| Gate | Hits | CP plugin icount | Registers / memory [O] |
| --- | --- | --- | --- |
| `disp_msg` `0x1BBE18` | 1 | 441,450,931 | `r11=0x1e1e8c0`, bytes `0d 20 2f 03 0a 00 01 80 ...` (the AP request) |
| `disp_src` | 1 | 441,450,941 | `r0=0x81cf61ce` |
| `fwd_entry` `0x1C2204` | 1 | 441,451,931 | `r0=0x1e1e8c0 r1=0x81cf61ce r3=1` |
| `seq_msg` `0x1C35EC` | 1 | 441,455,760 | at `0x1e1e840`: `00 00 00 00 c5 00 00 00 ce 61 cf 81 ...` (function id `0xC5`, src `0x81cf61ce`) |
| `c7f78_entry` | 1 | 441,464,761 | `r0=0x1e1e8c0` |
| `c7f78_send` `0x1C8004` | 1 | 441,472,091 | `r0=0x9058003f r1=0x2b41f84 r2=0xc r3=0x928407b9`; bytes at `r1`: `04 20 04 03 0c 00 01 00 00 00 00 00` = `{0x2004, 0x0304, 0x000C, 0x0001, fmt 0}` |
| `rcv_after` `0x559334` (osal receive entry) | hit 6310 | 441,490,382 | `r0=0x9058003f r1=0x2b1dfa8 r2=0xffffffff r14=0x1a3617`: the wrapper `0x1A35D8` re-enters its wait on `0x9058003F` (timeout -1) before the send returns |
| `c7f78_send_ret` | 1 | 441,491,884 | `r0=0` (send succeeded) |
| `c7f78_ret` | 1 | 441,491,890 | `r0=0` |
| `adfout_disp` `0x174750`, `adfout_hdmifmt` `0x174A10`, `audmon_*` (`0x65D794`...), `adf_reply_snd` `0x174A94`, `t28_rcv_ret` `0x685A9E`, `disp_known_src` `0x1BBE5E` | **0** | | whole 60 s |

[O] The only receive entered on `0x9058003F` in the 128 dumped hits after the send is that one, 1,502 plugin instructions before `osal_snd_msg` returns, so the receiver was woken inside the send, ran about 18,300 instructions and returned to waiting. It never entered the ADF-OUT dispatcher, `FUN_00174A10` or `ProcHdmiAudioMon`. Hence (a) "nobody drains `0x9058003F`" and (b) "`FUN_00174A10` hangs in `0x65D794`" are refuted. The register dumps confirm the E9516 [I] message contents.

## 2. Static route of the message after the receive [I; Ghidra `ghidra-cp` read-only and Capstone]

- The queue is drained by the agent task whose loop is at `0x1994C8` (`r5 = 0x9058003F`; loop `0x1994FA`: `0x1A35D8(obj 0x16E57E0, qid, buf 0x16E57E4, -1)`; a zero result logs through `0x5F6DEC` and calls `0x666DC0(0x16E5978, buf)`). The receive wrapper `0x1A35D8` (20 callers) stores the message's source word (`[msg-0xC]`, via `0xBCFBCA`) at `buf+0xC`, copies up to `0x180` body bytes to `buf+0x14` and picks the frame kind: kind 2 (plain message) unless the body word at +4 equals `0xA0A0A0A0` and the source is not one of `{0x80C2019F, 0x61003C, 0xC00695, 0x1590438, 0xC20219}`; kind 1 is a `0x1000` container with sub-type `0x103`/`0x105`.
- Our body word at +4 is `0x0001000C`, so the message is **kind 2**. `0x666DC0` kind 2 calls `0x1943F0(0, hdr)`, which switches **only on the source id** (`hdr+4`): `0x807C0038` (HOTSHOE infra, `0x198F20`), `0x80920021` (class-1 object `0x10A9D38`, vtable +0x1C), `0x905D0046` (`0x64F2F0` object, vtable +0x1C), `0x90FF0481` (`0x665D90` path), `0x928C0786` (flag reset). Any other source: log call `0x66A176(..., 0x20010000, 0x142, src, src)` at `0x1944EC`, no handler, no reply, return.
- The class router `0x666EA8` (u16 at `+8` = `0x2004`, class = `u16(+10) >> 8`, `FUN_0018D47C(3)` = object `0x10A9BB8`, image vtable `0xCF0864`, slot +0x18 = `0x174751` = `FUN_00174750`) is reached only from the kind-1 path of `0x666DC0`. So `FUN_00174750` gets ADF-OUT commands only inside kind-1 containers.
- The send builder `0x69A72E(dst, msg, len, reply)` passes `reply` to `0x677DF4`/`0x677D8C`, which fill the message source word [I]. With `reply = 0x928407B9` (observed `r3` at `c7f78_send`) the router sees source `0x928407B9`, not in its list.
- [I] The timing fits: about 18 k instructions for the wake-up, wrapper, `0x666DC0`, `0x1943F0` and one log call.

**[U]:** (1) the source word actually stored in the received buffer (the `reply` -> source mapping is read from the builder, not observed); (2) which sender/format the real firmware uses to reach `FUN_00174750` with an HDMI-format command (callers of `0x69A72E` with `dst 0x9058003F` and their `reply` arguments were not enumerated); (3) whether a boot/Backup [A] value changes the path.

## 3. Runs

| Run | Why | Result |
| --- | --- | --- |
| `e9517-cold-aborted` (about 2 min, 2.5 MB) | the previous agent's first launch, aborted before data | no data |
| `e9517-g1` (cold, 60 s guest, about 25 min wall) | the single cold co-sim run: CP gate set with register reads, plus rung `e9517hdmi` | pass 12/12; section 1; rung `e9517hdmi` (436 MB) |
| `e9517-r2` (loads `e9517hdmi`, epochs 28745 -> 29400, rolling saves, 37 s wall) | check the rung and the rolling saves; carries the routing gates `w_*` | rolling saves worked (rungs `e9517r2-e28996` and `-e29246`, 1.7 GB each). **Rung finding [O]:** no HDMI-path gate hit (AP `IH_entry`..`SW_r_snd` 0, CP `disp`/`c7f78` 0) and the first AP request recorded after the load is `#64` (`0x92b4086f`), so request `#63` (the HDMI request) was already delivered before the epoch-28745 boundary. `e9517hdmi` is a **post-event rung**: the epoch was chosen from plugin icounts, which run ahead of the machine icount under `-icount` (the plugin header documents the drift). It cannot answer the source-word question; the `w_*` gates were not exercised. |

No QEMU or harness process is left (`pgrep` empty).

## 4. Next boundary

One run from a rung before AP request `#63` (WRITE #124), which needs a new cold run with rolling saves (`--pair-save-every 250 --pair-keep 4`, first save at an epoch well before 28000) and the gates `gates/e9517_cp_gates_r2.txt`: `w_src` shows the stored source word, `w_kind2`/`w_kind1` the frame kind, `w_by_src` and `w_unknown_src` the router outcome. The one-cold-run allowance for this task is used, so that needs a go-ahead. Cheap static work first: enumerate the `0x69A72E` call sites with `dst 0x9058003F` and their `reply` arguments (`python -m tools.research.a6700_disasm xrefs`).

## 5. Files

`emulators/qemu-a6700/patch_gdb_aa32_view.py` (new), `emulators/qemu-a6700/install_machine.sh`, `emulators/qemu-a6700/tools/pc_gate_trace.c`, `tools/research/a6700_cosim_snapshot.py`, `tools/research/a6700_link_harness.py`, `tests/test_a6700_gdb_aa32_view_patch.py`, `tests/test_a6700_cosim_snapshot.py`, `docs/A6700_SESSION_SETUP.md`, `artifacts/a6700-boot/gates/e9517_{ap,cp}_gates.txt`, `e9517_cp_gates_r2.txt`, `artifacts/a6700-boot/analysis/notes/e9517/cosim.sh`.

## 6. Commands

```text
build: emulators/qemu-a6700 install_machine.sh (with patch_gdb_aa32_view.py) -> ~/qemu-a6700-build/bins/aa32v-07a4879c
GATES=1 notes/e9517/cosim.sh g1 60 --cold --pair-save e9517hdmi --snapshot-at-epoch 28745   # extra arguments reconstructed from the harness log (pair snapshot 'e9517hdmi' saved at epoch 28745)
CP_GATES=gates/e9517_cp_gates_r2.txt GATES=1 notes/e9517/cosim.sh r2 32 --load-pair e9517hdmi --pair-save e9517r2 --snapshot-at-epoch 28746 --pair-save-every 250 --pair-keep 2 --stop-at-epoch 29400
python -m unittest tests.test_a6700_cosim_snapshot tests.test_a6700_gdb_aa32_view_patch -q
ghidra-cp force_decompile 0x1a35d8 0x666dc0 0x666ea8 0x1943f0 0x18d47c 0x558ac4 0xbcfbca (read-only)
```
