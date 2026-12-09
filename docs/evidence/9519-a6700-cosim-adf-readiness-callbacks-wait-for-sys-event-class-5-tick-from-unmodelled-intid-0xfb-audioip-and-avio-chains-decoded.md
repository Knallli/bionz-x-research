# E9519 - ILCE-6700 co-sim: both ADF readiness callbacks (AUDIOIP `0x6669C9`, AVIO `0x66694D`) are driven only by the ADF per-tick cycle, which runs only on a SYS_EVENT class-5 broadcast; class 5 is raised only by the ISR of CP INTID `0xFB` (`INT_NO_ZPD_GENERAL`), which no model raises. 13.5 s of gated co-sim after the E9518 rung show 0 ticks. No evidence-backed source/period contract exists yet

Date: 2026-12-03. Host: Windows PC, QEMU in WSL Debian, run directory `~/a6700-runs/e9519-r1`. Labels: **[O]** observed, **[O-neg]** negative observation, **[I]** inference (static), **[A]** assumption, **[U]** unknown. Follow-up of E9518 section 4. No camera, no USB, no SD. No emulator or runner source change; new files are one gate list, one launcher copy and the notes below.

**Superseded in part by:** E9550 (INTID `0xFB` is the MTG `RECV` channel, not `INT_NO_ZPD_GENERAL`) and E9625 section 0, item 3 (the `INT_NO_ZPD_*` names belong to INTIDs 5, 6 and 7 and do not apply to `0xFB`). The `0xFB` class-5 chain of this record stands; its name does not.

## 0. Verdict

| Question | Answer |
| --- | --- |
| What invokes the two registered completion callbacks? | **[I static]** Neither object calls its callback by itself. Both are advanced by the **ADF tick handler `0x666990`** (kind-4 entry of the ADF handler table `0x10B1470`, registered at the end of `0x666896`). It calls AUDIOIP(1) and AUDIOIP(2) vtable `+0x1C`, the AVIO wrapper vtable `+0x18` and the `0x53F11C` object vtable `+0x14`. The AUDIOIP callback fires inside the AUDIOIP tick; the AVIO callback fires when the 13th queued init record is dequeued by the AVIO "ProcVsync" tick. |
| What runs the tick handler? | **[I static]** `0x669D1A` (loop over handler kinds 0..4 of table `0x10B1470`), called only from the kind-2 source router `0x1943F0`, case source word `0x928C0786` (the SYS_EVENT queue id). The kind-2 path in `0x666DC0` does not look at the ADF mode word, so the tick is independent of the mode-0 parking found in E9518. |
| Who sends a frame with source `0x928C0786` to queue `0x9058003F`? | **[I static]** The SYS_EVENT service (task `0x33`, entry `0x1E3258`, mailbox `0x928C0786`). ADF subscribed at `0x669C8C` with `{op 1, qid 0x9058003F, value 1, class 5}`. The service broadcasts a class to its subscribers when it receives `{op 0, class}`. |
| Who sends `{op 0, class 5}`? | **[I static]** Only the notify routine `0x1E396C(class id)` builds op-0 messages, and class 5 is reached only through the stub `0x6A7A42` (`movs r0,#5; b.w 0x1E396C`). That stub is the handler of INTNO slot 7: CP **INTID `0xFB`, name `INT_NO_ZPD_GENERAL`** [A: names array `0x00E8CB98` aligned with the slots]. One data reference to the stub (`0x00E8B730`), no direct BL/B xref (H24 caveat: indirect references would not show). The SYS_EVENT task enables INTID `0xFB` (and `0xCA`, `0xCD`) at its start (`0x6A78F0(0xFB)` in `0x1E3258`). |
| Is the dependency satisfied in the simulation? | **[O-neg]** No. Run `e9519-r1` (below): from the E9518 frontier rung `e9518-e28500` to epoch 42000 (13.5 s guest, about 9.5 min wall) all 13 new gates have 0 hits: the SYS_EVENT dispatcher `0x1E3494`, the notify routine `0x1E396C`, the ADF cycle `0x669D1A`, the tick handler `0x666990`, the AUDIOIP tick/handler/callback site, the AVIO tick and the Glee power ring consumer. **[I]** The model list of E9510 (34 raised INTIDs) has no source for `0xFB`. |
| Classification | **(a) unmodelled device IRQ, CP INTID `0xFB` (251), common to both chains.** Secondary and still open: (b) Backup items for the AVIO system (`0x5E028A` and about 300 `0x5E01xx..0x5E02xx` items read by the Glee boot init `0x6F739C`), which decide the inner AVIO object and the Glee state guard, and which this static pass cannot show to block anything before the tick runs. |
| Minimal opt-in model or overlay value? | **None justified as an evidence-backed contract yet.** The ISR stub reads no register [I static], so a pulse on INTID `0xFB` would need no register model, but the **source, period and edge/level type of the real event are [U]**. Only a labelled PROBE stand-in (period [A]) is possible; see section 5. No Backup overlay value is justified. |

E9518 [I static] claim C8824 ("root-cause candidate: Backup item `0x5E028A` / device state") is superseded as the first cause: the tick that would let any AVIO or AUDIOIP work progress is absent regardless of the Backup state. The Backup items remain a possible second blocker after ticks run.

## 1. Inputs and identities

| Item | Value |
| --- | --- |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`; Ghidra address = file offset + `0x108000`, program `cpapp-b.bin` on `ghidra-cp` (8091), read-only queries only |
| QEMU | `bins/aa32v-07a4879c`, `qemu-system-aarch64` sha256 `07a4879cfc33be42398120691d6f950868262e66c91d04cef6258a73e5246c71`, plugin `artifacts/a6700-boot/plugins/aa32v-07a4879c/libpc_gate_trace.so` |
| Rung | `artifacts/a6700-boot/snapshots/cosim/e9518-e28500` (manifest sha256 prefix `499dd225df7a2d6c`), first load |
| Backup overlay [A] | `Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB.bin` `a8736fb2...1056` |
| Gate list | `artifacts/a6700-boot/gates/e9519_cp_gates.txt` (E9518 list plus 13 new gates) |
| Launcher | `artifacts/a6700-boot/analysis/notes/e9519/cosim.sh` (copy of e9518, prefix `e9519`) |
| Logs | `artifacts/a6700-boot/analysis/notes/e9519/cp_pc_gates.log`, `harness.log` |
| Tools | `a6700_disasm` (Capstone, thumb, `--base 0x108000 --space vaddr`), ghidra-cp `get_functions`, a local movw/movt pair scan and raw little-endian word scan of `cpapp-b.bin` (scratch scripts, not committed) |

## 2. Static decode [I, ghidra-cp read-only + Capstone]

### 2.1 The tick path common to both objects

- `0x666896` (ADF agent start, ran in E9518 `adf_start`): registers (B) the AVIO callback `0x66694D` through the wrapper `0x16EAE20` (`0x6668AE`), then `0x666958` registers (A) the AUDIOIP callback `0x6669C9` (`AUDIOIP(1)` vtable `+0x10` = `0x513468`, `r1/r2` from `0x666A24`, `r3` = callback, stack = queue `0x9058003F`), creates the agent queue, subscribes to SYS_EVENT (`0x669C8C`, below) and finally registers `0x666991` as a kind-4 handler in the ADF handler table `0x10B1470` (`0x669D80`, entry `{4, 0x666991}`).
- `0x669C8C` zeroes the 32-slot table (`{kind 6, handler 0}` per slot) and sends `{1, 0x9058003F, 1, 5}` (16 bytes, op 1 = subscribe, value 1, class 5) to queue `0x928C0786` with `0x678F98` (the send primitive: alloc `0x559190`, copy, `0x558AC4`).
- The SYS_EVENT service: task `0x33` (prio 7, record `0x00E8E8CC`, entry `0x1E3258`), started by `act_tsk(0x33)` at `0x6A7D00` inside `0x6A7CE4`, which is called from boot-list function `0x66D87E` at `0x66D888` [I, heuristic CFG of E9510]. Loop: receive on `0x928C0786` (`0x559334`), dispatch `0x1E3494(msg)`. `0x1E3494` ops: 0 = notify class `[+0xC]` (per class once per message burst; for each subscriber in table `0x16E7294 + class*0x40` build a `0x2C`-byte message with source word `0x928C0786` and send it with `0x558AC4`), 1 = subscribe `{qid [+4], value [+8], class [+0xC]}`, 2 = unsubscribe, 3/4 = state start/stop (`0x01A16D46`). The same `{1, qid, 1, 5}` subscription is made by other CP subsystems (VDF `0x6B1292`, `0x6C51E8`, `0x6C6520`, `0x672E18` with value 2), so class 5 is a shared tick, not an ADF-private one.
- Router: `0x666DC0` kind 2 -> `0x1943F0(0, frame)`: source word `0x928C0786` (`-0x6D73F87A`) -> `0x193494(0x66680E(),0,3)`, `0x193494(...,0,0)`, `0x669D1A()`. `0x669D1A` runs every registered handler of kinds 0..4 once (the kind-4 handler is `0x666990`) and brackets the loop with ADF flags.
- Tick handler `0x666990`: `AUDIOIP(1)` and `AUDIOIP(2)` vtable `+0x1C`, wrapper `0x16EAE20` vtable `+0x18` (`0x702290` -> inner object vtable `+0x18`), `0x53F11C` object vtable `+0x14`.
- Producer of op 0: `0x1E396C(r0 = id)` (id -> class via the 10-entry table `0x00D02B98`; id 5 -> class 5) builds `{op 0, ..., [+0xC] = class}` and sends it to `0x928C0786` (class 7 to `0x928C07D3`). Its callers are the 6-byte stubs `0x6A7894 (0)`, `0x6A789A (1)`, `0x6A78A0 (9)`, `0x6A7A30 (2)`, `0x6A7A36 (3)`, `0x6A7A3C (4)`, `0x6A7A42 (5)`, `0x6A7A48 (6)` and the class-7 path inside `0x6A7A4E`/`0x6A7A9A`. The INTNO table `0x00E8B658` (stride `0x1C`, `{.., INTID, 0, handler, 2, -0x1F, 4, 8}`; E9510) holds these stubs as ISR handlers: INTID `0xF5` (`INT_NO_ZPD_DETECT_END`) -> class 2, `0xF6` (`INT_NO_ZPD_SCC_END`) -> 3, `0xF7` -> 4, **`0xFB` (`INT_NO_ZPD_GENERAL`) -> 5**, `0xFD` -> 6, `0xCA`/`0xCD` -> class-7 path. The ISR stub reads no device register.

### 2.2 AUDIOIP chain (callback `0x6669C9` -> thunk `0x6669C8` -> `0x193A18`, sets `[0x10B05E4+0xC] = 2`)

1. Registration: `AUDIOIP(1)` = `0x19C0A64` (`0x516110(1)` -> `0xB51DC6`), vtable `0x00E6D3A8` (`+0x10` = `0x513468` init, `+0x1C` = `0xB5106B` tick, `+0x20` = `0xB51315`, `+0x24` = `0x513739` exit). `0x513468(obj, r1 = status flag, r2 = mode index, r3 = callback, r4 = 0x9058003F)` is one-shot (guard byte `0x19C13C0`, second call returns `0x1003`). It stores `r1` in `[0x10E5CA4+4]`, sets `[0x10E5CA4+0x64] = 1` (`0xB4F526`), stores the callback in `[0x10E5F14+4]` (`0xB52D78`), stores the queue in `[0x10E5F1C+8]`, clears the handler table `0x10E5E10` (`0xB52C9A`) and registers one handler `{kind 2, 0xB52DA3}` (`0xB52D7E`). `r1` comes from `0x666A24`: `*r1 = (query code 0xB to the AVIO wrapper vtable +0x1C returned 0)`.
2. Invocation: tick `0xB5106A` -> `0xB52CB4(table 0x10E5E10)` (kinds 0..4) -> handler `0xB52DAE(0x10E5F14)`: `if (0x512EE0(0x10E5CA4) == 1 && cb != 0) { cb(0) at 0xB52DCA; cb = 0; unregister }`.
3. `0x512EE0`: `[obj+4] != 0` -> `[obj+0x64] = 2`, return 1 (ready). Otherwise with `[obj+0x64] == 1` it increments the global counter `0x019C0A44` and is ready when `counter * 0x512F6C() >= 0xA0` (`0x512F6C` returns `0x10` or `0x14` from the system parameter read by `0x6A7AE8(5,...)`, so 8..10 ticks) and logs `ABB_SYSND_InitComp`.
4. Dependencies on this chain: **(a)** the tick (INTID `0xFB` via SYS_EVENT class 5) - unsatisfied [O-neg]. Everything else is pure CP memory logic: no MMIO, no Backup item, no AP message is read on this chain [I static, `0x513468` also calls `0xB45860(0xE7/0xE8)` and the property reads `0xB52830(...)` at init, which ran in E9518; their results are not decoded]. Whether `[obj+4]` is 0 or 1 only changes the number of ticks needed (1 vs 8..10) [U].

### 2.3 AVIO chain (callback `0x66694D` -> thunk `0x66694C` -> `0x193B30`, sets `[0x10B05E4+8] = 2` and, when `0x66607C == 1`, calls `0x6669D4`)

1. Wrapper `0x16EAE20` (`0x7022A0`), vtable `0x00D29244`: `+8` = `0x21B164` (select inner object), `+0xC` = `0x21B324` (register callback: forwards to inner vtable `+0xC`), `+0x14`/`+0x18`/`+0x1C` forward to inner `+0x14`/`+0x18`/`+0x1C`.
2. Inner object selection `0x21B164`: Backup read `0xBCCD8A(0x5E028A, &x, 4)` then `x`: `0x20` GLEE, `0x60` GLEE_PIROSHIKI (`0x702240`), `0x202` HIBIKI2_KANADE (`0x708324`), `0x240` (`0x709BF2`), `0x242` (`0x708F8E`), `0x302` (`0x7088D4`), `0x602` (`0x709536`); any other value (including an uninitialised `x` after a failed read) -> `ERROR_GLEE`, which is the same object as `0x20`: `0x6F6946` -> `0x16EABEC`, ctor `0x6F6970`, vtable `0x00D29094`. Legal values per the switch are exactly those seven; which one the ILCE-6700 firmware expects is [U]. The Glee boot init `0x6F739C` (inner vtable `+8`) reads about 300 Backup items `0x5E0157..0x5E0280` plus `0x5E002B/2C` into RAM shadows; with the E9518 overlay those reads are absent [A] and their return codes are not checked there (result [U]).
3. Registration `0x214444(inner, cb)`: `0x2163D4(inner[+4], cb)` enqueues 13 records of 12 bytes (type 0, step 0..0xB, then step 0xC carrying `cb` in word 2) into a 50-slot ring at `[power-obj + 0x28..]` (head `+0x28`, count `+0x2C`); `0x216518` enqueues a second batch; `0x70F21C` only logs.
4. Consumer: `0x21463C` (inner vtable `+0x18`, the "AVIO ProcVsync" tick; messages `[AVIO] GleePower/GleeOutput/GleeInput_ProcVsync`) calls `0x2158D8` (output ring), `0x214A44` (input ring) and `0x216848` (power ring). `0x216848` dequeues exactly one record per call when the ring is non-empty and, if `[obj+0x21] != 0`, when `0x6F7272(obj)` is 1 (`0x6F71A8([obj+8]) == 1 && 0x6F6DFC([obj+4]) != 0`). A type-0 record runs `0x2169DC` -> step function `0x2170B4(step <= 0xC)` and then `cb(status)` if the record carries one: **the AVIO callback fires after 13 ticks of this consumer**, i.e. 13 SYS_EVENT broadcasts, if no step reports an error and the guard passes. The steps `0x2170B4` call `0x6F9288`, `0x6F94A4`, ... which update RAM shadow structures at `0x012584E0..` with dirty bits [I static, first two decoded]; no MMIO access was found in the decoded steps [U for the rest].
5. Dependencies on this chain: **(a)** the tick - unsatisfied [O-neg]. **(b)** possibly the guard `0x6F7272` and the Backup-derived state, not evaluated because the consumer never ran (`glee_pw_proc` 0 hits) [U]. The step functions' hardware dependence is [U] beyond the first two.

## 3. Run [O]

One run, the only emulator run of this task. Reason: the question "does the SYS_EVENT / ADF cycle machinery ever run after the rung" cannot be answered from existing data (E9518 had no gate on `0x1E3494`, `0x1E396C`, `0x669D1A`, `0x666990`, the AUDIOIP tick or the AVIO tick, and its `snd_msg` gate logs only a sample of the sends).

```text
GATES=1 CP_GATES=artifacts/a6700-boot/gates/e9519_cp_gates.txt artifacts/a6700-boot/analysis/notes/e9519/cosim.sh r1 120 --load-pair e9518-e28500 --stop-at-epoch 42000 --pair-save e9519 --snapshot-at-epoch 30000 --pair-save-every 1000 --pair-keep 3
```

| Item | Value |
| --- | --- |
| Start | `2026-12-03T00:26:37+01:00`, ended `00:36:08`, harness verdict `reached (--stop-at-epoch 42000)`, runner exit 0, QMP quit closed on both machines, no QEMU process left (`ps` 0) |
| Rung check (first load) | **Matches E9518 c1 [O]:** `w_src` `r0 = 0x928407B9`, `r4 = 0x9058003F`, frame bytes `f058cf00 .. b9078492 ..` (identical), `w_dispatch` frame `.. b9078492 b9078492 a0a0a0a0 01002400` (identical), `mode_chk r0 = 0` (1 hit), `pend_fwd` frame `b9078492 b9078492 04200403 0c000100` (identical). The AP `uart0.log` of this run is empty: the AP printed nothing after the rung, consistent with the c1 log ending at request #63 (c1 file sha256 `9d38cf90...`, 30,407 bytes) |
| Gates with 0 hits over epochs 28500..42000 | `sys_ev_dispatch 0x1E3494`, `sys_ev_notify 0x1E396C`, `adf_cycle 0x669D1A`, `adf_tick4 0x666990`, `au_tick 0xB5106A`, `au_handler 0xB52DAE`, `au_ready_ret 0xB52DBE`, `au_cb_call 0xB52DCA`, `avio_tick 0x21463C`, `glee_pw_proc 0x216848`, `glee_pw_guard 0x216860`, `glee_pw_step 0x2168C0`, `glee_boot_step 0x2170B4`; also `cb_A_thunk`, `cb_B_thunk`, `bootcomp_A/B`, `ready_chk`, `ready_set2`, `drain_entry`, `w_by_src`, `w_unknown_src`, `w_by_class` (all 0) |
| Other hits | `snd_msg` and `rcv_after` 132 each (sampled logging), the HDMI frame path `w_src/w_kind1/w_dispatch/mode_chk/pend_fwd` 1 each |
| Observer rule E9211 | Plugin gates only, no gdbstub, no single-step. The claim "no tick occurs" is a negative observation in a gated run; E9516 measured gated and ungated runs byte-identical |
| Rungs | `e9519-e40000/e41000/e42000` were written by `--pair-save`; the run did not pass the blocker, so none is a new frontier and all three (about 16 GB) were deleted. The run directory keeps logs only (qcow2 overlays deleted). The frontier rung stays `e9518-e28500` |

**Limit [U]:** the rung is after the registrations. Whether task `0x33` was running and whether ADF's subscription `{1, 0x9058003F, 1, 5}` was accepted before the rung was not observed (no gate existed in c1). The zero hits afterwards show only that nothing triggers a broadcast during 13.5 s; they do not show that the subscriber table is correct.

## 4. Dependency table

| # | Dependency | Chain | Class | Evidence | State |
| --- | --- | --- | --- | --- | --- |
| 1 | CP INTID `0xFB` (`INT_NO_ZPD_GENERAL`, 251) asserted repeatedly, handler stub `0x6A7A43`, enabled by task `0x33` via `0x6A78F0(0xFB)` | AUDIOIP and AVIO | (a) unmodelled IRQ; width/regs: none read by the ISR; period and edge/level [U] | I static + O-neg run; no model in E9510's 34 | **unsatisfied** |
| 2 | SYS_EVENT task `0x33` running and holding the ADF subscription (class 5) | both | (c) CP-internal message `{1, 0x9058003F, 1, 5}` sent by ADF at `0x669C8C` | I static; not observed (before rung) | [U] |
| 3 | ADF cycle `0x669D1A` -> kind-4 handler `0x666990` | both | (d) software | I static | follows from 1, 2 |
| 4 | AUDIOIP: 1 tick (`[obj+4] != 0`) or 8..10 ticks, and `0x66607C` / `0x129` request path inside the callback chain | AUDIOIP | (d) software count | I static | follows from 1 |
| 5 | AVIO: 13 ticks of the power-ring consumer, guard `0x6F7272` when `[obj+0x21] != 0`, step functions `0x2170B4` return 0 | AVIO | (d) software; Glee state may depend on (b) | I static | follows from 1; guard and steps [U] |
| 6 | Backup item `0x5E028A` (legal: `0x20`, `0x60`, `0x202`, `0x240`, `0x242`, `0x302`, `0x602`; anything else, including a failed read, selects the same object as `0x20`), plus about 300 `0x5E01xx..0x5E02xx` items read by `0x6F739C` | AVIO | (b) absent from overlay [A]; use of the values partly decoded | I static | secondary, not shown to block |
| 7 | AP message | neither | (c) none found on either chain | I static | not a dependency |

## 5. Opt-in model or overlay value

- **Evidence-backed contract: none yet.** What is proven [I static]: INTID `0xFB`'s ISR is a stub that calls the SYS_EVENT notify routine and touches no hardware register, so a pure interrupt pulse would exercise the real firmware path completely (broadcast, ADF cycle, AUDIOIP tick, AVIO tick). What is not known: which hardware event raises `INT_NO_ZPD_GENERAL` on a real camera (the name suggests the phase-detect "ZPD" front-end block, which is odd for a display tick and may be a misaligned name [A]), its rate, whether it needs a running sensor pipeline, and its GIC trigger type.
- A fabricated periodic pulse would only be a **labelled PROBE stand-in** (period [A]), opt-in and default off, e.g. a CP property raising INTID `0xFB` every N guest ms after SYS_EVENT enabled it, with no register model. It must be recorded as a stand-in for an unknown source, not as a device model, and it must not claim ADF readiness: the result of such a probe (13 ticks reach the AVIO callback or an error at `0x6F7272` / a step) would be the next evidence. This task does not implement it.
- **No Backup overlay value is justified.** The seven legal `0x5E028A` values select different inner objects; nothing in the static decode says which one the ILCE-6700 uses.

## 6. Failures and limits

- No gate before the rung (registration, subscription, task start were not observed).
- INTNO name alignment (`0x00E8CB98` array vs slots) is [A]; the INTID values and handler stubs are read directly from the table.
- `0x2170B4` steps beyond the first two callees, the AVIO query code `0xB` status (`0x214748`) and the guard `0x6F7272` inner state are not decoded.
- Indirect references are invisible to the xref tools (H24): other producers of class 5 cannot be excluded by the scans alone; the run's 0 hits of `0x1E396C` (any class) over 13.5 s support, but do not prove, that no other producer exists.
- Single run, no repeat (owner rule).

## 7. Next boundary

1. **One decisive evidence step:** find the hardware event behind INTID `0xFB`: decode the ZPD block (what the front-end raises `INT_NO_ZPD_GENERAL` for; look for its status/clear registers: the stub reads none, but the `0xF4xxxxxx` ZPD/ISP pages in E9510's list and the sensor/VD sequence of the AP may name it) and check whether a VPH vsync (`INTID 0xC5/0xC6`, E9481) or sensor VD also feeds SYS_EVENT (INTIDs `0xCA`, `0xCD` go to the class-7 path). If it is tied to the sensor pipeline, the missing prerequisite is the sensor/ISP model, not ADF.
2. If a PROBE is wanted: load `e9518-e28500`, raise `0xFB` periodically, with the gates of this record (they cover the whole path) plus gates on `0x6F7272` return and `0x2170B4` returns; carry rolling pair rungs.
3. Gate the SYS_EVENT subscription (`0x1E3494` op 1) before the rung or from a cold boot to settle section 3's limit.

## 8. Files

`docs/map/sources/qemu-a6700.toml` (records + C8827..C8836; C8824 superseded), `artifacts/a6700-boot/gates/e9519_cp_gates.txt`, `artifacts/a6700-boot/analysis/notes/e9519/{cosim.sh,cp_pc_gates.log,harness.log}` (git-ignored).
