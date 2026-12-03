# CP contract: ADF readiness chain (INTID 0xFB to AUDIOIP and AVIO callbacks)

Status: **static contract, no runtime proof.** Scope: the CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (CP VA = file offset + `0x108000`), mixed ARM/Thumb-2. Labels: **[D]** decoded from disassembly in this pass (`a6700_disasm`, raw blob, Thumb unless noted), **[C]** census value (`cpmap_query` / `cpmap.sqlite`), **[I]** inference, **[E]** inherited from an evidence record and not re-read here, **[U]** unknown. Builds on E9518 (HDMI request parked, ADF mode 0) and E9519 (callbacks wait for SYS_EVENT class 5). No emulator run, no census build, no shard edit for this document.

Owner: research worker r4 (ADF). The P0 override list for `cpmap_reach.py` is derived by the orchestrator from section 6; this file does not change `cpmap_reach.py`.

## 1. Chain summary

```
CP INTID 0xFB (251, name `RECV` = MTG sync channel, E9550 [I]; period guest-programmed in 0xF5410A30)
  -> INTNO slot 7, record 0x00E8B71C, handler 0x006A7A43 (Thumb of 0x6A7A42) [D, C]
     0x6A7A42: movs r0,#5 ; b.w notify 0x1E396C                         [D]
  -> notify 0x1E396C(id 5): id->class table 0x00D02B98 (id 5 -> class 5) [D]
     class-5 path: gate byte 0x01A16D46 selects log events only, not the send (E9550 [D]); message to SYS_EVENT mailbox 0x928C0786 [D]
        word+0 = op (value on this path not resolved, see 4.1), word+0xC = class 5 [D]
  -> SYS_EVENT task 0x33 (entry 0x1E3258, prio 7) receives mailbox 0x928C0786 [D]
     -> dispatcher 0x1E3494(msg)                                        [D]
        op 1 (subscribe): qid [+4], value [+8], class [+0xC] -> table 0x016E7294 + class*0x40 [D]
        op 0 (broadcast class [+0xC] to subscribers)                    [I, partly D]
  -> ADF subscriber (class 5, qid 0x9058003F, value 1) sent at start by 0x669C8C [D]
  -> ADF router 0x1943F0, case source word 0x928C0786                    [D]
     -> 0x669C10 (returns table 0x010B1470) [D], then cycle 0x669D1A      [D]
  -> cycle 0x669D1A: for kinds 0..4 call every registered handler of table 0x010B1470 [D]
     kind 4 handler 0x666991 (= tick 0x666990) [D, registered by 0x666896 via 0x669D80]
  -> tick 0x666990 [D]
     - AUDIOIP(1) and AUDIOIP(2) vtable +0x1C                             [D]
     - AVIO wrapper (0x6F6942) vtable +0x18                               [D]
     - object 0x0053F11C vtable +0x14                                     [D]
  -> AUDIOIP tick (vtable +0x1C of AUDIOIP(1), 0xB5106B [E]) -> handler -> readiness 0x512EE0
     -> callback thunk 0x006669C8 (loads 0x010B05E4) -> 0x193A18           [D for thunk, E for rest]
  -> AVIO ProcVsync tick (inner vtable +0x18, 0x21463C [E]) -> power ring 0x216848
     -> 13 records (13 ticks) -> callback thunk 0x0066694C -> 0x193B30     [D for thunk, E for ring]
  -> both completion flags set -> 0x193AA4 sets ADF mode [0x010B05E8] = 2  [D for check, E9518 for write]
```

Consequence: **without class-5 notifications nothing in either chain advances.** Both readiness callbacks need at least one tick each (AUDIOIP 1 or 8..10 ticks, AVIO 13 ticks) [E9519, counts not re-read].

## 2. Node table

| # | VA | Role | Ids and fields | Gate or condition | Label |
| --- | --- | --- | --- | --- | --- |
| 1 | `0x006A7A42` (handler `0x006A7A43`) | ISR stub for INTID `0xFB` | INTNO table `0x00E8B658`, stride `0x1C`, slot 7 at `0x00E8B71C`; words `{-0x1F, 4, 8, 0xFB, 0, 0x6A7A43, 2}` | none; the stub reads no device register | [D], [C] |
| 2 | `0x001E396C` | notify routine `notify(id)` (the ISR body: reads MTG counter 0xF54115BC, 0xF5410800 bit 28, 0xF5410210/214, 0xF5410024, E9550 section 3) | id table `0x00D02B98` (10 x `{id, class}`); id 5 -> class 5 | none for the send; byte `0x01A16D46` only picks log events | [D] |
| 3 | `0x001E396C` class-5 send | message to SYS_EVENT | mailbox `0x928C0786` (`0x1E3D28`), size `0x10`, `+0xC = class` (`0x1E3D7C`), send `0x558AC4` (`0x1E3D7E`) | alloc `0x559190` non-zero (`0x1E3D46`); every path joins at `0x1E3CE8` (E9550) | [D] |
| 4 | `0x001E3258` | SYS_EVENT task 0x33 | prio 7, record `0x00E8E8CC`, stack `0x02B64000` size `0x2000` [C]; INTID enable calls `0x6A78F0(0xFB)`, `(0xCA)`, `(0xCD)` at `0x1E32DE..0x1E32E8` | task start | [D], [C] |
| 5 | `0x001E3494` | SYS_EVENT dispatcher | op = `[msg+0]`, range check 0..4 (`0x1E349E`); tbb table at `0x1E34A8` | op 0 case at `0x1E34AE`, op 1 case at `0x1E34F0` | [D] |
| 6 | `0x00669C8C` | ADF subscribe | message `{op 1, qid 0x9058003F, value 1, class 5}` to `0x928C0786` (`0x669CD0`) | called from `0x666896` at `0x6668DA` | [D] |
| 7 | `0x00666896` | ADF agent start | registers AVIO callback (`0x66694D`) via `0x6F6942` vtable +0xC (`0x6668A6..0x6668AE`); AUDIOIP init via `0x516110(1)` vtable +0x10 with callback `0x6669C9` and queue `0x9058003F` (`0x66696C..0x66698A`); subscribes (`0x6668DA`); registers kind-4 handler `0x666991` via `0x669D80` (`0x666934..0x666940`) | start context from E9518 | [D] |
| 8 | `0x001943F0` | ADF router | case `0x928C0786` at `0x194446`, then `0x66680E`, `0x193494(...,0,3)`, `0x193494(...,0,0)`, `0x669C10`, `0x669D1A` (`0x194466`) | called from `0x666DC0` at `0x666E9C` (the branch condition on `0x6779B2` result is not decoded) | [D] for case, [I] for caller |
| 9 | `0x00669C10` | getter | returns `0x010B1470` (ADF handler table) | none | [D] |
| 10 | `0x00669D1A` | ADF cycle | loop kinds 0..4 x 32 slots of table `0x010B1470`: `[slot+4] == kind` and `[slot+8] != 0` -> `blx [slot+8]` | none; ADF flags set around the loop (`0x669D24..0x669D3C`, `0x669D5E..0x669D6E`) | [D] |
| 11 | `0x00666990` (kind-4 handler `0x666991`) | ADF tick | calls AUDIOIP(1) vtable +0x1C, AUDIOIP(2) vtable +0x1C (`0x516110` ids 1 and 2), AVIO wrapper `0x6F6942` vtable +0x18, object `0x0053F11C` vtable +0x14 | runs once per cycle | [D] |
| 12 | `0x00669D80` | handler registration | searches slots for duplicate handler, then first free slot, stores kind at +4 and handler at +8 | none | [D] |
| 13 | `0x0066694C` | AVIO callback thunk | `movw/movt r0 = 0x010B05E4`, `b.w 0x193B30` | none | [D] |
| 14 | `0x00193B30` | AVIO completion | `[0x010B05E4+8] = 2` (`0x193B68`); if `0x66607C == 1` then `0x6669D4` (`0x193B5A..0x193B62`) | `0x66607C` [E] | [D] |
| 15 | `0x006669C8` | AUDIOIP callback thunk | `movw/movt r0 = 0x010B05E4` (`0x6669C8..0x6669CC`), then `0x193A18` | none | [D] |
| 16 | `0x00193A18` | AUDIOIP completion | sets `[0x010B05E4+0xC] = 2` [E9519]; calls `0x66607C` (`0x193A46`) | [E] for the store | [D] partial |
| 17 | `0x00193AA4` | ADF "both ready" check | `[obj+8] == 2` and `[obj+0xC] == 2` (`0x193AAC..0x193AB8`), then `0x666FA4`, `0x666FAE` | both completion flags | [D] |
| 18 | `0x00513468` | AUDIOIP init (vtable +0x10 of AUDIOIP(1)) | one-shot guard byte `0x019C13C0`; stores callback and queue; registers handler `{2, 0xB52DA3}` | [E9519] | [E] |
| 19 | `0x00666A24` | AUDIOIP init status | `r1 = (AVIO query 0xB via wrapper vtable +0x1C == 0)` | [E9519] | [E] |
| 20 | `0x0021B164` | AVIO inner-object select | Backup read `0x005E028A` (4 bytes, `0x21B17x`, `0xBCCD8A`); legal values `0x20, 0x60, 0x202, 0x240, 0x242, 0x302, 0x602` (switch seen at `0x21B184..0x21B19A`); any other value selects GLEE | Backup item | [D] partial |
| 21 | `0x006F739C` | Glee boot init | reads Backup items `0x00F900D2`, `0x00F90486`, `0x00F90487` (reader `0xBCCE8C`, `0x6F73A4..0x6F73D4`, new in this pass) and about 52 items `0x005E016A + imm` (reader `0xBCCC92`, base at `0x6F73E0`, decoded span only) | return codes not checked [E9519] | [D] partial |

Object and queue ids used by the chain: ADF handler table `0x010B1470` (32 slots); ADF state/callback struct `0x010B05E4` (+8 AVIO done flag = `0x010B05EC`, +0xC AUDIOIP done flag = `0x010B05F0`); ADF mode word `0x010B05E8` (written to 2 in `0x193AA4` per E9518); SYS_EVENT mailbox `0x928C0786`; ADF queue / subscriber qid `0x9058003F`; pending queue `0x90580465` (kind-1 HDMI frames while mode != 2, E9518); AVIO wrapper object `0x016EAE20` (E9519); AUDIOIP(1) object `0x019C0A64` (E9519); subscriber table `0x016E7294 + class*0x40` (verified base); class id table `0x00D02B98`; INTNO table `0x00E8B658`.

## 3. Verified corrections and additions to E9519 and E9518

1. **Op word of the class-5 notify is not shown to be 0.** In `notify(5)` the op word stored at `[msg+0]` is `sb`, set at `0x1E3AF8` from the return value of helper `0x00271338` on the class-5 path. That helper is not decoded here. E9519's "op 0" is therefore **[I], not verified**. The op value decides whether the message is a broadcast (op 0) or something else.
2. **INTID name alignment CORRECTED by E9550.** The name array `0x00E8CB98` is INTID-indexed: `name[0xFB]` = `RECV` (MTG sync channel); index 7 = INTID 7 = `INT_NO_ZPD_GENERAL` (INTNO slot 60). The earlier slot-indexed reading (`INT_NO_ZPD_GENERAL` for `0xFB`) was wrong [D, E9550].
3. **Census name pointer disagrees.** The census field `name_ptr` of `intid:0x0fb` is `0x00FD044E` (string `RECV`, `CAM_PERF_SUB0`...), not `0x00FCF349` from the name array [C]. The census field is treated as wrong until resolved; do not use `name_keyword` for this INTID.
4. **0x669C10 is a getter, not the op-2 sender.** `0x00669C10` only returns `0x010B1470`. The function that composes an op-2 message `{qid 0x9058003F, value 1, class 5}` is `0x00669C1A` (its send target and callers are not decoded; not called by the router as far as seen).
5. **0x6F739C reads more Backup items than E9519 lists.** Three reads with reader `0xBCCE8C` (`0x00F900D2`, `0x00F90486`, `0x00F90487`) are new. The `0x005E016A + imm` reads through `0xBCCC92` are confirmed in form; the full count (E9519 "about 300") was not re-counted.
6. **Completion flag offsets.** E9519 writes "[0x010B05E4+8]" and "+0xC". In the code these are `0x010B05EC` and `0x010B05F0`. The "mode word" `0x010B05E8` is the value that E9518 saw as 0 (the 0x193AA4 write is cited from E9518 and was not re-read).
7. **The INTID 0xFB enable effect is not decoded.** `0x006A78F0` only calls ARM helpers `0x00603184` and `0x005D8C0C` and logs error `0xE5` (line `0x16F`) on a non-zero helper result. Whether `0xFB` is enabled in the GIC by that path is **[U]**. E9519's "enables" is [I].

## 4. Gates, environment needs

| Need | Status | Source |
| --- | --- | --- |
| SYS_EVENT task 0x33 running and receiving on `0x928C0786` | [I] code present; running state at the rung not observed | E9519 section 3 limit |
| ADF subscription accepted (`{1, 0x9058003F, 1, 5}`) | [U] sent at start (`0x669C8C`); table write not observed | E9519 |
| INTID 0xFB asserted, with a source that the model does not provide | **unsatisfied**; source, period and trigger type [U] | E9519, E9510 |
| Notify class-5 gate byte `0x01A16D46` | gates log events only, not the send (E9550) | `0x1E3C50..0x1E3CE8` [D] |
| ADF mode not blocking the HDMI frame (mode 2 after both flags) | depends on the two completions | E9518 |
| Backup `0x005E028A` value (4 bytes) | [U]; 7 legal values, ILCE-6700 value unknown; no overlay value justified | E9519 |
| Backup items used by `0x006F739C` and `0x0021B164` | [U] return codes and values | E9519 |
| Guard `0x006F7272` (AVIO power ring, only if `[obj+0x21] != 0`) | [U] | E9519 |
| AVIO query code 0xB (`0x00214748`) for AUDIOIP init status | [U] | E9519 |

## 5. Expected sequence if the source existed (for probe design only)

1. Subscribe: `0x669C8C` sends op 1 to `0x928C0786`; dispatcher op 1 inserts `(qid 0x9058003F, value 1)` into `0x016E7294 + 5*0x40` [I: table base verified at `0x1E3510`, insertion code not decoded, subscriber row not observed].
2. Each class-5 notify: `0x1E396C` gate, op word, message to `0x928C0786`, dispatcher op 0 broadcast to subscriber qid `0x9058003F` [I].
3. Each broadcast causes one cycle `0x669D1A` and one tick `0x666990` (through the router, `0x1943F0`).
4. Per tick: AUDIOIP tick and AVIO ProcVsync tick run once each [I].
5. AUDIOIP callback after 1 tick (if `[obj+4] != 0`) or 8..10 ticks [E9519, `0x512EE0`, `0x512F6C` not re-read].
6. AVIO callback after 13 power-ring dequeues, if guard and steps pass [E9519].
7. Both completion flags set: `0x193AA4` sets the ADF mode to 2 [E9518], and the pending HDMI frame can then leave the queue [E9518].

## 6. Probe specs (needs-runtime; no run performed here)

Each spec is for the supervisor to batch. None is a model contract. A PROBE stand-in for INTID `0xFB` is allowed only as an opt-in, default-off label that says the source is unknown.

- **P-ADF-1 (tick source).** Superseded by E9550: source = MTG RECV period register `0xF5410A30` (enable bit 31, period `((reg & 0x3FFFFF)+1)` clocks at 27 MHz [A]), counter `0xF54115BC`; an implementation agent (E9551) builds the opt-in tick model. Gates: `0x1E396C` entry (class 5), `0x1E3494` op value, `0x669D1A`, `0x666990`. CP code: `0x006A7A42`.
- **P-ADF-2 (class-5 op value).** Gate the send word at `0x1E3D78` and the return of `0x00271338` at `0x1E3AF8`. Expected: op word value known before any pulse is trusted. CP code: `0x001E3AF8`, `0x001E3D78`.
- **P-ADF-3 (gate byte).** Gate read of `0x01A16D46` at `0x1E3C50` and the branch at `0x1E3C54`. Expected: value at the rung; decides whether class 5 reaches the mailbox at all. CP code: `0x001E3C48..0x001E3C66`.
- **P-ADF-4 (AUDIOIP count).** Gate `0x00512EE0` return and `[0x010E5CA4+0x64]` after a tick. Expected: ready on first tick if `[obj+4] != 0`, else after 8..10 ticks. CP code: `0x00512EE0`, `0x00512F6C`.
- **P-ADF-5 (AVIO count and guard).** Gate `0x00216848` (power ring dequeue count), `0x006F7272` return, and step `0x002170B4` return. Expected: callback `0x00193B30` on the 13th dequeue. CP code: `0x00216848`, `0x006F7272`, `0x002170B4`.
- **P-ADF-6 (Backup 0x5E028A).** Gate the `0x0021B164` switch result and the return value of `0x00BCCD8A`. Expected: one of the seven legal values or the error path. CP code: `0x0021B17C..0x0021B19A`. Overlay value: none justified.
- **P-ADF-7 (Glee init Backup reads).** Gate return codes of `0x00BCCC92` and `0x00BCCE8C` in `0x006F739C`. Expected: values for `0x5E016A + imm` and `0xF900D2`, `0xF90486`, `0xF90487`. CP code: `0x006F73A4..0x006F7410`.
- **P-ADF-8 (ADF mode write).** Gate `0x00193AA4` after both flags and the store to `0x010B05E8`. Expected: value 2 after two completions. CP code: `0x00193AAC..0x00193AB8`.

## 7. Unknowns

- Boot mode row of the RECV period and whether the simulated boot programs `0xF5410A30` (E9550 section 4); GIC trigger type of INTID `0xFB` ([A] edge).
- Op value of the class-5 notify on its path (section 3.1).
- Helper `0x00271338` (op word source); the gate byte `0x01A16D46` is irrelevant for the send (E9550).
- Effect of `0x006A78F0` (is the INTID enabled in the GIC?).
- `0x00669C1A` (op 2 sender): caller and meaning.
- Caller of `0x00666896` (the ADF start) and of `0x00666DC0` kind-2 condition.
- Helpers `0x0066607C` (mode query), `0x00666FA4`, `0x00666FAE`, `0x0066A0DA`, and the AVIO steps beyond `0x2170B4`.
- Census: function items of this chain are absent (the functions metric lists only device-touching functions); the census name pointer of `intid:0x0fb` disagrees with the name array.

## 8. Files and identities

- Image: `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, VA = offset + `0x108000`. Disassembly: `tools.research.a6700_disasm disasm --base 0x108000 --space vaddr --arch thumb`.
- Census: `artifacts/analysis/cpmap/cpmap.sqlite` (read-only queries; `intid:0x0fb` LOCATED/PASS, `task:0x33` LOCATED/PASS; functions absent).
- Worker file: `artifacts/analysis/cpmap/workers/r4/adf.json` (cpmap-worker-v1, 2 updates, 9 skipped).
- Evidence: E9518, E9519 (inherited items marked [E]); scratch dumps under `artifacts/analysis/cpmap/r4scratch/`.
- Not modified: `cpmap_reach.py`, shards, census, emulator tree, git index.
