# E9407 - ILCE-6700 CP: the 0x033f handler needs no device input (dispatch `0x19952c` case `0x20a` -> `0x66a68a`), and the CP model has no CP->AP bell at all (the CP toggles P18.3/P18.2 at `0x55fc52`/`0x560478`, nothing converts it into a BELL frame)

Date: 2026-12-02. Scope: two static questions from E9404 (AP frame loop waits behind the unanswered `0x033f` row) and E9395 (AP receive head stops at 9, CP sends 0 BELL frames). Static only: no QEMU, no build, no emulator edit. Labels: **[O]** observed (disassembly, decompile, source read, receipt read), **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Inputs and tools

* CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (E9348, E9409) [O, not recomputed]; Ghidra (VA) = file offset + `0x108000`. Ghidra `ghidra-cp` MCP (`/cpapp-b.bin`), read-only `get_functions` only. Capstone via `tools.research.a6700_disasm disasm|xrefs` (`--space ghidra --arch thumb`). A scratch BL/B.W scanner (`<session scratchpad>/bl_scan.py`, not committed) found direct call sites.
* Ghidra has **no function** at `0xBD2380`, `0x55FC52`, `0x560478` or `0x1995C8` (they sit in undefined code) [O-neg]; every statement about them comes from Capstone, not the decompiler.
* Receipts read (no new run): `artifacts/a6700-boot/m5-p1` (`harness.log`, `cp/stderr.log`), E9356, E9362, E9376, E9394, E9395, E9398, E9409, E9240.

## 2. Q1: the `0x033f` contract on the real CP

### 2.1 Dispatcher entry and handler [O]

* `0x19952C` (`push {r4,r6,r7,lr}`, `r4 = r1 = message`) reads the u16 at **message `+0x0A`**, computes `id - 0x201`, rejects `> 0xE` (`bhi 0x199596`, returns 0) and jumps through a `tbb` table at `0x199540` (15 bytes `08 0f 16 1d 24 2b 2d 30 38 3f 46 4d 54 5b 62`). Its address (Thumb) is stored once as a pointer at `0xCF3F4C`, in the RTTI class block that also holds `35AdfSystemSoundGetSystemSoundAddress` (`0xCF3F8C`) [O].
* Case index 9 (id `0x20A`, table byte `0x3f`, target `0x199540 + 2*0x3f = 0x1995BE`) is `bl 0x66A680` (class typeinfo getter, returns `0x10B15A8`), `mov r1,r4`, then **`b.w 0x66A68A`** at `0x1995C8`. `0x66A68A` has exactly one direct call site, this one (scan and Ghidra xref agree) [O]. So the handler of E9356 section 3 is confirmed as the case-`0x20A` target of dispatcher `0x19952C`, which closes E9356 section 9 "[A] RTTI slot not confirmed" and E9356 section 6 "CP dispatch not decoded" for the last hop [O].
* The first hops are still open: which queue loop calls `0x19952C` with the wire row, and how wire id `0x033F` becomes message `+0x0A == 0x20A`. The offset `0x033F - 0x20A = 0x135` is the only arithmetic fact [I]; the sibling SYS rows of the name table (`SET_PATH`, `SET_TABLE`, `REQUEST`, `SET_VOLUME`, `GET_SYSTEM_SOUND_ADDRESS`, ...) fit a `0x201..0x20F` group [I, strmap] but the mapping is not decoded [U].

### 2.2 Reply format [O code, I layout]

`FUN_0066A68A` (130 B, Ghidra decompile, read-only) does: `0x665DA8` (static key/value table copy into RAM) -> `0x665DF6(key 0x00FA01A0)` -> on success `status = 0`, payload = 8 bytes at the returned pointer; on failure `status = 0xEFFF`, payload 0 -> log `0x67ACC0` -> `0x66A70C(reply qid = *msg, status, payload)`; it returns the status. `FUN_0066A70C` (150 B) builds, on its stack, a `0x18`-byte object and sends it [O]:

| Reply offset | Value (decompile stack order) | Label |
| --- | --- | --- |
| +0x00 | `0x820A2004` (E9356: `movw/movt` of the same word) | [O] |
| +0x04 | `0x00010018` (length `0x18` in the low half, bit 16 set) | [O] |
| +0x08 | payload low/high word (the 8 bytes read at the lookup pointer) | [I, from stack slot order] |
| +0x10 | status u32 (`0` or `0xEFFF`) | [I, from stack slot order] |
| +0x14 | `0` | [I] |

The object is copied by `0x6778B4(buf, &hdr, 0x18)`, stamped with sender id **`0x9058003F`** (`0x677ADA`), and sent to the request's reply qid (`*param_2`, the request `src`) with the infra call `0x669F38(0x669F2E(), id 0x820A, 0x2004, &hdr)` [O for the calls, I for the roles]. Total wire length `0x18` = 24 bytes including the 8-byte header [I].

Note on E9362: its opt-in sends a 24-byte reply "payload at +0, status at +8" for the AP's `out+0 = status`, `out+8 = payload` layout. With status 0 and payload 0 every byte after the 8-byte header is zero, so the order of payload and status is not observable and the E9362 head-28 -> 29 result is unaffected [I]. The decompile order above would matter only for a non-zero payload [U].

### 2.3 What the handler needs [O, I]

* **CP state:** the handler body references only the static table copy, the lookup, the logger and the reply sender. It never reads the Adam error state `0x010BC9EC`, the backup flag `0x01A12471` or any GPIO/OSPI register [O, from the 130-byte decompile and E9356 section 5]. `0x665DA8` rebuilds the 31-entry table in RAM on every call (E9356 section 5), so the lookup of key `0x00FA01A0` succeeds without any boot stage [O]; the result pointer is `0x01A1463F` [O, E9356].
* **Payload:** 8 bytes at CP RAM `0x01A1463F`, zero in the standalone boot state (E9362 section 2, run `f12-cp-ram2`) [O]. Its writer is unknown (no movw/movt writer, E9356 section 10 (B)) [U]. If nothing writes it, the reply is `status 0, payload 0`, which is what E9362's opt-in already sends.
* **Init stages (ADAM_READY, E9409):** none required by the handler itself [I]. `ADAM_READY` belongs to `Adam::Driver::Initialize` (`0x15401C`) on the Adam driver task and is a different task from the ADF service dispatcher (`0x19952C`) [I, no code path between the two found]. That ADF dispatch is already running is shown only indirectly: the CP processes ring traffic (58 WRITEs, section 3) [I].
* **Hardware inputs:** none in the handler. The inputs the real CP needs are in the **path before the handler**: (a) the AP's request row has to reach the CP's receive thread: the AP WRITEs the slot/tail/flag into the CP ring page, the CP acks, and for the request body the CP has to fetch the AP-side payload (descriptor `+0 payload PA`, E9240 section 5, `READ_REQ` CP -> AP); (b) the infra queue loop must hand the message to `0x19952C` [U for (b)].

### 2.4 Would the real CP in config E answer `0x033f`? [I]

Not in any observed run, and not because of the handler:

1. **Not the Adam gate.** G2 (`BOOT_ERR`, code 5, E9398; E9394 reads `0x010BC9EC = 5` under co-sim) stops `Adam::Driver::Initialize`, not the ADF service; the handler does not read it (section 2.3). Fixing G2 (E9409 gate list) is therefore **not** a precondition for the `0x033f` reply [I].
2. **No observation that the request reaches the CP dispatcher in the co-sim.** The `cp-link` runs (E9376 section 3, E9394, E9395) show CP READ_REQ **0** (no CP fetch of an AP request body) and no CP reply to any AP row. The `0x033f` row was seen only in AP-only runs with the local cp-peer stub (E9362, E9404), where the CP handler never runs (E9356 section 10 (A)). Whether the real CP acks, fetches and dispatches AP rows at all in the co-sim is [U]; the only CP activity shown is CP -> AP ring WRITEs after the AP bell (E9394 section 4.2).
3. **A true statement for the model decision:** with a status of `0` and an all-zero payload the real CP handler would return the very reply of E9362 (`cp-adf-svc033f`), so the opt-in is consistent with the decoded code for the zero payload [I]. A non-zero payload would need a decoded writer of `0x01A1463F` [U].

## 3. Q2: the CP -> AP doorbell

### 3.1 The CP code path [O]

* `0xBD2380(ch)` (`push {r4-r7,lr}`): clamps `ch <= 1` (`cmp r5,#1; ble`), loads `{port, pin}` from table `0xE7CC98 + ch*8` (`{0x00000312, 0x019CA568}` for ch 0: port `0x12`, pin 3; `{0x00000212, 0x019CA56C}` for ch 1: port `0x12`, pin 2), calls `0xBD2E5E(shadow)` (lock-style prologue), reads the line with `0xBDB09A(port,pin)` (input -> pad `+0x10`, output -> latch `+0x40`), then **inverts it**: line 0 -> `0xBDB082` (set), line 1 -> `0xBDB08E` (clear), and releases through `0xBD2E64` [O, disassembly `0xBD2380..0xBD23D6`, matches E9240 section 1.4].
* Direct call sites of `0xBD2380` (BL scan over the whole image): `0x55E8EC` (init, once, ch 0, E9240), **`0x55FC52`** (receive path, after the ack DMA; `r0 = r6 = channel`) and **`0x560478`** (send loop, after each own message: `0xBD2DCA`, `[r4]++` of the ring send count, `0xBD2DF0`, then `ldr r0,[sp,#0x54]` = channel, `bl 0xBD2380`, then `cmp [r4],#0x3d`/`blo 0x5602A4`, i.e. once per message of the batch, bound 61) [O].
* So the CP rings the AP **unconditionally after each completed ack DMA and after each own message published** (E9240 section 5.4 rules 3 and 4); the only gate before it is the send-thread gate `snd_init_done` (`0x019CA570 == 1`, E9240 section 1.5), which is set by the INTID 290 handler or by `P17.2 == 1` (E9240 section 1.5) [O]. That it was open in the co-sim is [I]: the CP published 58 WRITEs to the AP ring after the first AP bell (E9394 section 4.2, `m5-p1`) and 0 without it.

### 3.2 Why no bell reaches the AP in E9395 [O, I]

* **The CP model has no outbound bell.** In `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` the BELL frame type appears only as the constant, a name in the frame log, the **inbound** case (`CP_LINK_F_BELL` at the receive switch, raising INTID 290/289) and the header comment "no GPIO pin is derived from a frame"; there is no call that *sends* a BELL frame, and the CP's `a6700-gpio` instance (created at `0xF101D000`, comment "none is driven") has no hook on port 18 [O, source read; `rg` over `sony-a6700-cp.c` for `F_BELL`, `bell`, `P18` finds only the inbound path]. The AP machine needed exactly this wiring for its own side in E9376 (`cp-link-bell`, P18.9/P18.8 -> BELL) [O].
* **Receipt:** `m5-p1` has 58 CP -> AP WRITE frames (`cp/stderr.log`, `harness.log` "bridge cp->ap: WRITE" x58) and 0 CP -> AP BELL frames (`harness.json` bells empty, `a6700-cp-link: BELL ch` count 0 on the AP, E9395 section 3.2) [O]. The CP therefore ran the code path of section 3.1 (it published messages), toggled P18.3 in its local GPIO model, and the toggle had no consumer [I].
* **Likely second problem (same as E9376):** the toggle reads the line by `0xBDB09A` (input -> pad, output -> latch). If the CP firmware does not set the P18.3/P18.2 direction bit, the read returns the external pad level (0, model input) every time, so the driver always issues SET and there is a single 0 -> 1 level change, not a toggle (E9376 section 1 on the AP side) [I]. Whether the CP firmware writes the direction of port 18 pins 3/2 was **not** decoded [U].
* **AP side expectation [O]:** an inbound BELL raises P17.4 / INTID 92 (`sony-a6700.c` BELL case, E9241 section 4.3, `a6700_cp_peer_bell_raise`). The AP's pcie-if receive waits for it [I, E9395].

### 3.3 Specific missing input / precondition [I]

The precondition is **not a CP-side one**: the CP already executes the ring-back after its publishes. The missing piece is the model: an opt-in CP -> AP bell (CP P18.3 level change = ch 0, P18.2 = ch 1 -> link BELL frame -> AP P17.4 / P17.3), with the P18 latch/direction handling checked on the CP GPIO instance.

## 4. Failures, limits, repeatability

* Static only; nothing was run. Statements about what the co-sim does come from E9376/E9394/E9395 receipts and the source read.
* [U] the id mapping `0x033F` -> `0x20A`; the infra loop that calls `0x19952C`; the direction bits of CP P18.3/P18.2; the reply field order for a non-zero payload; whether the real CP ever fetches the AP request body (CP -> AP READ_REQ never observed).
* Ghidra has no function at the ring-back routine and its callers, so no function was renamed or tagged (read-only).
* Repeatability: `venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --space ghidra --arch thumb --addr 0x19952c --count 28` (and `0xBD2380`, `0x55FC10`, `0x560420`); `ghidra-cp get_functions 0x66a68a,0x66a70c fields=decompiled_code,callers,xrefs`; `rg -n 'F_BELL|bell' emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`.

## 5. Next experiments

1. **CP->AP bell (Q2):** in the CP machine (`sony-a6700-cp.c`, owner: the cp-link worker), add an opt-in `cp-link-bell` that watches P18.3 / P18.2 level changes on the CP GPIO instance, sends one link BELL (ch 0 / ch 1) per change, and logs the first 24 latch writes with the direction word (copy of E9376's AP recipe). Control: flag off on the same binary. Run the E9395 `m5-p1` recipe (lockstep) and record: CP BELL count (expect one per CP publish batch, 58 WRITEs), AP `BELL ch ... -> P17.4` lines, AP receive head beyond 9, and whether the 12 unconsumed entries drain. First check the direction bit by the log-only trace.
2. **0x033f (Q1):** do not add a CP-peer reply for the co-sim; instead, once the AP sends the row, check with the CP `--cp-pc-sample` window whether `0x19952C` / `0x66A68A` run and what `0x01A1463F` reads, and log CP -> AP READ_REQ for the request body (expected the first ones). The `cp-adf-svc033f` opt-in stays valid only for AP-only runs.
