# E9631 — P2B YC_PIN handoff slice: state-step handler, ApiYcPin replay, VDF classification

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin` from `Update_ILCE6400V200.exe` (installer identity 00016147), unpacked locally with `tools.research.unpack_firmware` + the fwtool checkout; 16,674,456 B at `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` (matches the pinned identity). Flat `ORIL` v4 at base `0x635c6000`.
- **Method:** indexes built into `artifacts/` only (`avcam_indexer index`, then `spica_indexer build` with `--map-out artifacts/analysis/spica-map/tmp_shards`; `docs/spica-map/shards/` not overwritten). Capstone 5.0.7 Thumb-2 disassembly of the three P2B anchors and their callers/thunk; index queries (`call_edge`, `string_ref`, `literal_ref`, `mmio_ref`) on `artifacts/analysis/avcam-map/avcam_map.sqlite`; Unicorn 2.1.4 replay of the ApiYcPin wrapper slice with mocked callees (below). `knowledge_map query YC_PIN / ENC_WAIT_ENCODE / CdYCPinSender` run before reading evidence. Read-only; no camera contact, no firmware writes.
- **Labels:** [C] read from bytes, index rows, disassembly, or replay output. [I] inference.

## Question

P2B frontier F03: what produces/consumes the YC_PIN handoff, which producer chain carries it, and what exact trigger advances `ENC_WAIT_ENCODE` out of "state yc pin waiting"? This record covers one slice: the three P2B anchors (`yc-pin` 0x6369ffcc, `yc-pin.api-wrapper` 0x636a9900, `yc-pin.vdf-update` 0x6371483c).

## Observed

### `0x6369ffcc` is the sfmc_enc_timing state-step handler, not a wait loop [C]

- Entry saves r4/r5 (args), logs thirteen diagnostic blocks (field IDs `0x419..0x423`, `0x439`, `0x440`) through logger `0x63d5ad58` (context from `0x639d3d68`, state byte via `0x63c15e4a` on `[[r4+4]]`), dumping parameter-struct fields from r5 at offsets `+0x00/+0x04` (ldrd), `+0x08`, `+0x0c`, `+0x10` (byte), `+0x14`, `+0x1c`, `+0x20` (byte), `+0x24`. Source string `enc/sfmc_enc_timing.cpp` (0x63eb94a3).
- Conditional start actions when byte `[r5+0x10] != 0`: `0x6367900c(r0=[r4+0x10], r1=[r5+0x1c], r2=1, r3=byte[r5+0x20])`, then `0x63c57f40(r4, 1)`, then `0x6369f5a4(r4, [r5+0x14], prev_result)`.
- Then a mode-selected start call: if byte `[r4+0x35a] == 0x0f` → `0x63678e50([r4+0x10], ldrd[r5+0])`, else `0x63678dd8(...)` with the same arguments.
- Unconditional tail call `0x6369f788(r4, [r5+8], [r5+0xc])`.
- **State advance (the trigger surface):** field `[r4+0x24c]` is a state enum. If byte `[r4+0x36a] == 1`, the handler logs the current state name (field `0x439` switch, below) and writes `[r4+0x24c] = 8`. Else if byte `[r4+0x35a] == 0x0f`, it logs via the second name switch (field `0x440`) and writes `[r4+0x24c] = 9`. Otherwise it returns without writing the field.
- Name switches (string literals resolved from the pool; compiler paired even/odd cases onto shared loads, odd-case loads confirmed by pairing): switch 1 (field 0x439): 0/1=`STATE_STEADY`, 2/3=`STATE_YC_PIN_WAITING_ON_HS`, 4/5=`STATE_READY`, 6/7=`STATE_ACTIVE`, 8/9=`STATE_HS_STOPPING`, 10/default=`(Undefined)`. Switch 2 (field 0x440): 0/1=`STATE_YC_PIN_WAITING` (0x63eb9557), 2/3=`STATE_YC_PIN_WAITING_ON_HS_RECEIVED_START_COMP`, 4/5=`STATE_READY_ON_HS`, 6/7=`STATE_SYNC`, 8/9=`STATE_SAKUHINKA_CANCEL_STOPPING`, 10=`STATE_AUTO_EDIT_STOPPING`.
- Callers (index `call_edge` sites): `0x636a04c4` at site `0x636a05f4` — preceded by `0x63c57654(r0=[r4+0x248], r1=sp+0xf0 out, r2=sp+0x130 params, r3=old_r2+4)` and gated on the returned byte `[sp+0xf0] == 0`, followed by a re-check of `[r4+0x36a]==1`; and `0x636a1224` at site `0x636a1280` — one of several mode-selected step helpers (`0x63c57f3c` / `0x6369fc0c` / `0x6369ffcc`) called with `(ctx, sp+0x18 params)`.
- No MMIO references in this function (index `mmio_ref`: none). The state it advances is a software field (`[ctx+0x24c]`), written by this handler; who writes the gating bytes `[ctx+0x36a]` / `[ctx+0x35a]` is outside this slice.

### ApiYcPin wrapper `0x636a9900` — send/reply/commit contract, replayed [C]

- Protocol: `ctx_open` (`0x636c8fec`) on a stack context at `sp+0x54`; zero a 0x44-byte reply buffer at `sp+0x10`; `send` (`0x63c71c9e`) with `(ctx, msg=r1, reply_buf)`; if send returns 0, read reply byte `[sp+0x10]`: `== 1` → `commit` (`0x636c9234(ctx, msg, reply_buf)`) and return its result; otherwise log (ids `0x167/0x168` on send failure, `0x16f/0x170/0x171` on bad reply) and return 0. Context cleanup (`0x636c8fd4`) runs on both paths.
- Thunk `0x63c656d6` (82 B) packs the caller message: `[sp+0x14]=r1` (u32), `[sp+0x18]=strh r2` (u16 — the field the wrapper's error log reads at `[msg+4]`), `[sp+0x1c]=r3` (u32); passes `sp+0x14` as the wrapper's r1. Its seven indexed callers are listed in E0845.
- **Unicorn replay (original code, mocked callees):** image mapped at `0x635c6000`, stack/heap dummies, callees stubbed (`ctx_open`→0, memset implemented, `send` writes configured reply byte and returns configured status, `commit`→`0x1234`, logs→0, cleanup→0). Results: reply=1 + send-ok ⇒ return `0x1234`, calls `[ctx_open, memset, send, commit, ctx_close]`; reply=2 ⇒ return 0, error-log path, no commit; send-fail ⇒ return 0, error-log path, no commit. The acceptance condition is exactly reply byte `== 1`.
- Assumptions: callee stubs stand in for the peer task/session object behind `0x636c8fec`/`0x63c71c9e`/`0x636c9234`; the unidentified peer is whoever writes reply byte 1 on that context. No MMIO in this function either.

### VDF display path `0x6371483c` — classification [C]

- Entry `0x6371483c` (1,334 B) as decoded in E0869 (prm_gen `0x63714040`, validation via `0x63713aa8` + `[r3+0x118] <= 8`, dispatches). Sampled dispatch targets `0x63709498` and `0x63c9de82` are accessor stubs at their entries (return a pc-relative global pointer / constant 1 respectively) with no strings and no MMIO in the index. No YC_PIN payload, register, or encoder-state field was observed in the sampled VDF dispatch entries; consistent with E0863 (fires every frame in live view while the encoder-side wait function stays idle), the VDF cluster is treated as a display-side homonym, not the encoder handoff. This does not prove the full VDF chain never touches encoder state — only that the sampled dispatch surface carries no pin.

### ENC_* strings [C]

`ENC_WAIT_ENCODE` (0x63eb581f), `ENC_WAIT_THM`, `ENC_WAIT_THM_SEND_PIN`, `ENC_WAIT_STOP` exist in the image but have **no `string_ref` rows** — no indexed function loads them via a statically encoded literal. They name QEMU-model states (cf. OBJECTIVES/SPICA map §6); the firmware-side advance surface found here is the `[ctx+0x24c]` field write in `0x6369ffcc`, gated by `[ctx+0x36a]==1` (→8) or `[ctx+0x35a]==0x0f` (→9).

## Still open

- Writers of the gating bytes `[ctx+0x36a]` and `[ctx+0x35a]` (producer ISR chain writing the pin condition) — not traced in this slice.
- Identity of the peer behind the ApiYcPin context (who replies byte 1) and the message semantics of the packed `{u32, u16, u32}` thunk struct beyond the `[msg+4]` error-log field.
- Whether state writes 8/9 in `0x6369ffcc` correspond to the QEMU `ENC_WAIT_ENCODE` exit in the full-system model (needs paired QEMU run; out of this slice).
- Full VDF chain beyond sampled dispatch stubs.

## Shard update

P2B items: `yc-pin.api-wrapper` → `SPEC_READY` (Unicorn replay above); `yc-pin` and `yc-pin.vdf-update` remain `DECOMPILED` (contract narrowed, producer/peer still open); E9631 added to all three items' evidence.
