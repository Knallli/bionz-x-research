# E9485 - ILCE-6700 co-sim (static): the five "unanswered reply-queue" rows of E9446 need no CP reply for the AP to proceed; `0x928708F7` has a CP receiver (`0xBFDAC4`, corrects E9425); the `0x92F00962` reply needs Adam event `0x13`; the front-key state behind `0x90280132` comes from a sub-micro "vcom" frame; and the `mpr::capidtbl` transfer `0x92850750` (len `0x1000`) is sent in co-sim but refused by the link model's `0xFF8` pull cap (corrects E9453)

Date: 2026-12-02. Scope: static analysis only (Ghidra `a6700-cp` port 8091 read-only, Capstone through `tools.research.a6700_disasm`, three throwaway scanners in the session scratchpad) plus a re-read of existing co-sim receipts `m6i-r1`, `m6k-r1`, `m6l-r1`. No QEMU run, no build, no code change, no commit. Follows E9446 section 3 and NEXT_SESSION ranked step 5. Uses E9425 (CP service triage), E9439 (touch-panel items), E9451 (front-key contract), E9453 (AP stop in `mpr::Init`), E9216 (AP sender decodes).
Labels: **[O]** observed (bytes, disassembly, decompile, receipt), **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 0. Answer

| Row (dst, AP src) | AP sender and what it does with a reply [O unless marked] | CP handler (cpapp-b.bin, VA = file offset + `0x108000`) | Would the real CP answer in the current co-sim? | Class |
| --- | --- | --- | --- | --- |
| `0x9101085C`, src `0x807B002B`, bodies `{1,0,0,0}` len 16 and `{2,0}` len 8 (m6l pulls #24/#25) | libObj `InfraTp::SetResourceTpSettings/Mode/Sensitivity` via appFw `FUN_035A4D24 -> FUN_0365F9BC -> FUN_03660220`: send, then free the scoped queue; no receive (E9425 section 4) | touch task `0x1EA684` (`rcv(0x9101085C,-1)` at `0x1EA6CA`, `tbb` table `0x1EA700`, cmds 1..5 -> `0x6AE71C`..`0x6AEA04`); each cmd calls a per-panel-type op `*(0x010C253C/2540/254C + type*0x2C)` when `type = [0x016E758C] != 0`; init `0x1EA78C` reads item `0x01010002` into `type` (failed read -> type 1) and drains the queue once. With the carried map-B item the type is 6 (E9439). **No reply in any path** [O] | **Already consumed** (delivered in m6l, 0 CP exceptions) [O]; a reply does not exist by contract | no reply exists; touch hardware behind the type-6 ops is only needed for touch input [U] |
| `0x916C0738`, src `0x807C0038`, body `{0x00000101, 0x40100401, 0x807C0038, 0x40100401}` (m6l pull #26) | libObj InfraHotshoe event loop, no wait (E9425 row 7) | **receiver not located** [O-neg]: every `movw #0x738 / movt #0x916C` pair (`0x1A839E`, `0x67D308`, `0x67DE9C`, `0x67E190`, `0x67E4B0`, `0x67E77A`, `0x67EED4`, `0x67FA14`, `0x67FBEE`) is a CP **client** that sends `{cmd, reply_qid}` and blocks in `rcv(reply_qid,-1)` (`0x67D2FA..0x67D32C`); no literal word. Separately the CP hotshoe task `0x330944` ("Mi_ShoeSB") sends `RequireShoeID {1, 8}` to the AP queue **`0x807C0038`** (`0x330A0A`) and polls `0x900E0218` with timeout 0 for `{0x8001, ?, 0, shoe_id}` [O] | unknown whether the CP consumes it; the AP does not wait [O, E9425] | unknown, next probe: CP PC gate on `osal_rcv` (`0x559334`) with `r0 == 0x916C0738` in one co-sim run |
| `0x928708F7`, src `0x82C408AE`, body `{0x0092015A, 1, 1, 0}` (m6l pull #21; src `0x80920021` `{0x0092015A,1,0,0}` pull #3) | av-cam.bin task notify (image file `0x2FB394`, E9216) and `upm.ko` `upm_notify_wrapper_async`; fire-and-forget (E9215 C41) | **receiver `0xBFDAC4`** (corrects E9425 "sender only"): `rcv(0x928708F7,-1)` at `0xBFDAFC`; if `w0 == 0x0092015A`: `w2 == 1` -> `[0x01ACEB20] = w1` (the relay trace flag of `0x5903D4`), `w2 == 0` -> `[0x01ACEB18] = w1` and `0xBFCF62`, which starts a periodic timer (period `0xF4240` [I: 1 s]) whose callback `0xBFD07A` posts to CP queue `0x902808D7`; then free. **No reply** [O] | **Already consumed** [O delivered] | no reply exists. The AP src `0x82C408AE` is also the CP's push target for the key/power-state block (row 6), which needs the sub-micro model |
| `0x92F00962`, src `0x830A097D`, body `{1}` (m6l pull #31) | libAiDictionary, send-only (E9425 row 10, E9453) | Adam driver event task `0x15DE8C`: the reply target `0x830A097D` is a constant (`movw/movt sb` at `0x15DE9E/0x15DEAE`), not the message source. Body 1 -> event `0x14` (`0x15E078`): `[0x01A12485] = 1`; post self-event `0x13` only if `[0x01A12484] == 1`. Event `0x13` (`0x15E048`): `[0x01A12484] = 1`; if config byte `[0x0267475C + 0xA] == 0` and `[0x01A12485] == 1` (`0x15E0F2`) build 56 B (`0x62C9B8` from context `0x011E1C90`) and `osal_snd_msg(0x830A097D)` (`0x15E162`) [O]. Event `0x13` has no direct `bl` producer: `0x62D090` (post-event) is called from `0x15DBD8` (wrapper `0x15DBD4`, no direct callers, [I] reached by pointer), `0x15DE32` (event 2), `0x15E072` (event `0xD`), `0x15E094` (event `0x13` from event `0x14`) and `0x62D07C` (event 9) | **No** in m6i/m6l (no CP message to `0x830A097D` in the ring acks) [O-neg]; **yes** in m6a-r1 (56 B, E9424) [O]. The difference is whether event `0x13` arrived [I] | real CP answers once the Adam driver posts event `0x13` (Adam-side boot state); next probe: CP gates `0x15E048`, `0x15E0F2`, `0x15E162` on the m6l rung |
| `0x90280964` third row, body `01 03 00 00 6F 09 77 82 01 00 00 00 76 36 42 00` (m6l pull #30) | libInfraOptionInstall "set" row; E9453 decodes it as send-only (`w0 = 0x301`) | OptionInstall server `0x590498`: `byte0 == 1 && byte1 == 3` (`0x590538`): if state `[0x01A6981B] == 1` call `0xBFA4BE(w2, w3)` under the lock (`0xBFCB92/0xBFCB98`) and return to the receive loop (`0x590554 -> 0x590650`); else `0x5905AC`. Only `byte0 == 0, byte1 == 1/2` (requests A/B) allocate a 12-B reply at `u32[body+4]` (`0x59057C`, `0x590512`) [O] | consumed; **no reply exists** for this row [O] | no reply exists |
| `0x90280132` (front key, AP->CP sync query, E9451), not on the co-sim link | `input.ko` `FUN_001000e8` `osal_snd_sync_msg`, 24 B, polled only when the key table has type-4 FRONT records (E9451); map A has none, so the co-sim AP never sends it [I; O-neg: absent from m6l ring] | server `FUN_0058B6E4` answers in place from the key/power-state block `FUN_00BFC69E() = 0x010BA3B0` (+0x15, +0x18..+0x27, +0x29.., +0x108, +0x116). **Producer chain [O]:** `FUN_00BFC908` (periodic refresh) -> `FUN_00BFC264` selects the source by `[0x01ACDD9C] & 3`: 1 = `FUN_00BFBE86` parses a 256-B frame (two 0x80 halves, checksums at +0x7E/+0xFE by `0xBFCF10`, header bytes `0x20`/`0x60` or `0x40`/`0x40`) from `0x016B29D0`; 2 = `FUN_00BFC0A4`/`FUN_00BFC1B0` (28 B at `0x01ACEAC8`, 10 B at `0x01ACEBC4`, XOR-checksum `^0xF`); 3 = 256 B from `0x016B28D0`. The 256-B buffers are filled by task `0x58FD94` (`rcv(0x902804B6,-1)`, copy by mode at `0x58FE24..0x58FE54`); `0x902804B6` is fed by `0x73218C`, which copies 256 B from the pointer `[0x016EF8D0]` = end of the **"vcom" shared region id `0x80000001`** minus `0x180` (`FUN_002343E8`, string `set_vcom_ptr`; region lookup `FUN_00730CD2` = sync request `{0xB, 0x15, id}` to `0x008F013A`; commands go out on vcom channel `0x15` via `FUN_0072FCC8`). `FUN_00BFC644` hands `0x010BA3B0` to 64 per-item callbacks and `FUN_00BFD5AC` pushes the whole 0x1B8-B block to AP queue **`0x82C408AE`** (0x1BC-B message) when it changes [O] | the sync query would be served if the co-sim carries mode-1 (sync) requests (CP receive branch `0x55F86E..` undecoded, E9425 [U]); the key words would be whatever the vcom frame holds, i.e. nothing without a sub-micro peer [I] | needs CP hardware model: the sub-micro "vcom" peer (region `0x80000001`, channel `0x15`, 256-B framed state) and co-sim sync-ring support |

**Rows the co-sim should answer once the AP passes `mpr::Init`:** none of the five E9446 rows is a reply the AP waits for (rows 1, 3 and 5 have no reply by CP contract; rows 2 and 4 are AP send-only). The only reply among them is `0x92F00962` -> 56 B to `0x830A097D`, gated by CP Adam event `0x13`. The front-key row needs the sub-micro vcom model before it carries key state.

**What actually blocks `mpr::Init` (out of the five rows, found in the receipts) [O]:** in `m6i-r1`, `m6k-r1` and `m6l-r1` the AP **does** send the `mpr::capidtbl` transfer: CP_RING WRITE #72 at slot `0x3F83860` = `{addr 0x4_081FD380 (m6l) / 0x4_081FD280 (m6i, m6k), len 0x1000, dst 0x92850750, src 0x8285074F}` (`m6l-r1/cp/stderr.log` line 11750). The CP peer-pull model logs `length outside 1..0xff8, not recorded` (line 11749) and then `REFUSE q 0 ... old abort follows`, `cp-dmac: abort bank B q 0 ... no copy performed; status 0x00010000` (lines 11755-11756). So the CP never receives the body and never replies to `0x8285074F`, the fixed reply qid on which `mpr::capidtbl` waits (E9216). This corrects E9453 / C8550 ("no `0x92850750` table transfer is sent"): the row exists but is not printed as an "AP request #" line because the model refused it before recording. The cap is a link-model limit (one READ_RESP frame carries at most `0xFF8` data bytes, `sony-a6700-cp.c` `cp_peer_pull` path), not CP behaviour: the CP allocator accepts `len <= 0x1000` (`0x559190`, E9425 section 2.1). The working tree already carries an uncommitted opt-in split (`cp_link_peer_pull_split`, `cp_link_serve_pull_split`, comments citing "E9465") by another agent; no evidence record E9465 exists yet [O-neg].

## 1. Inputs and identities

| Item | Identity |
| --- | --- |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (E9425), Ghidra `a6700-cp` program `/cpapp-b.bin`, base `0x108000`, revision token `1796142001638:ce62860f:3`, unsaved changes false (read-only use) |
| Receipts | `artifacts/a6700-boot/m6l-r1` (E9453; `cp/stderr.log` `438a0fc3...`), `m6i-r1` (E9446), `m6k-r1` (E9453); only re-read |
| Prior decodes used | E9425 sections 2-3 (delivery, rows), E9439 (touch-panel items, op table rows 3..7), E9451 section 1 (front-key server), E9216 (capidtbl reply qid `0x8285074F`), E9424 (56 B to `0x830A097D` in m6a-r1) |
| Scanners (scratchpad, not committed) | `kscan.py` (Thumb/ARM `movw`/`movt` pairs within 48 bytes and aligned literal words over the whole image), `movt.py` (all `movt` of a high half with the nearest `movw` on the same register within 200 bytes), `bl.py` (Thumb `bl`/`blx` targets); `ring.py` (decode of the 32-byte CP_RING WRITE slots: len `+8`, dst `+0xC`, src `+0x10`) |

## 2. Method

1. `knowledge_map query` for each id (C1174, C1175, C1176, C1177, C1983, C1186, C1993, C1994, C41, C42, C47).
2. Ring census of `m6l-r1` and `m6i-r1` with `ring.py`: all AP requests and all CP-originated message descriptors (receive-acks) by `(dst, len, src)`. No CP message to `0x830A097D`, `0x807B002B`, `0x807C0038`, `0x82C408AE` or a third `0x8277096F` in either run [O-neg]; one `0x92850750` len `0x1000` slot (WRITE #72) in m6i, m6k and m6l [O].
3. Bodies of the rows from the `a6700-cp-peer-pull: DONE` lines of `m6l-r1` (first 16 bytes, SHA-256).
4. Constant scans for each queue id, then decompile (Ghidra) or Capstone disassembly of every hit; for the key-state block: callers of `FUN_00BFC69E`/`FUN_00BFC6FA`, the refresh `FUN_00BFC908`, the sources by mode, and the writers of the receive buffers.

## 3. Details [O unless marked]

### 3.1 `0x928708F7` receiver `0xBFDAC4`

```
0xBFDACE movw r4,#0x8f7 ; 0xBFDAE2 movt r4,#0x9287
0xBFDAD2 movw r8,#0x15a ; 0xBFDAE8 movt r8,#0x92          ; r8 = 0x0092015A
0xBFDAF4..0xBFDAFC  bl 0x559334(0x928708F7, &msg, -1)       ; osal_rcv
0xBFDB16 ldr r0,[msg] ; cmp r0,r8 ; bne free
0xBFDB1C ldr r0,[msg+8] ; cmp #1 -> 0xBFDB32: [0x01ACEB20] = msg[1]
                         ; ==0 -> [0x01ACEB18] = msg[1]; bl 0xBFCF62
0xBFDB3A bl 0x55928c(0x928708F7, msg)                       ; free, loop
```

E9425 classed `0xBFDAC4` as a sender (its pair scan saw the qid but not the receive call); it is the receive loop.

### 3.2 Adam event task reply (`0x92F00962` -> `0x830A097D`)

`0x15DEB2..0x15DEBA`: `rcv(0x92F00962, -1)`; `u32[body]` 1 -> event `0x14`, 3 -> `0xD`, 2 -> `0x62CF62` then `0xC`, otherwise `u32[body+4]`; `tbb` at `0x15DF1E` over `event - 1` (24 entries; entry 18 = `0x15E048`, entry 19 = `0x15E078`). Reply block `0x15E0F2..0x15E162`: `0x559190(0x830A097D, &m, 0x38, 0)`, source stamp `0x92F00962` (`0xBCFBC4`), copy 56 B from the stack block filled by `0x62C9B8(0x011E1C90, ...)`, `osal_snd_msg(0x830A097D, m)`. Event `0x13` with `[0x0267475C+0xA] != 0` instead clears 0x38 B, fills them and posts event `0xD` (`0x15E05A..0x15E072`), without a send.

### 3.3 Key/power-state block (front key, VGRIP, power)

- Read side `0x010BA3B0` (0x1B8 B), write side `0x010B9E88` (`FUN_00BFC6FA`), mirrors `0x010BA040` / `0x010BA1F8` (`FUN_00BFC6AC` copies write->mirror and `0x010BA1F8`->read).
- Front-key words: `+0x18..+0x27` (sub 0/1), flag `+0x15`; `+0x108/+0x116` (sub 2); `+0x29..+0x2C` (sub 3) (`FUN_00BF97C8`, `FUN_00BF65C4`, `FUN_00BF94B8`). The same words feed the CP query service `FUN_0058BD68` case `0x60`.
- Change push: `FUN_00BFD5AC(0, 0x010BA3B0, 0x1B8)` compares selected bytes with the cache `0x016B2B58` and on change sends `{0, block}` (0x1BC B) to AP queue `0x82C408AE` (`0x559190`/`0x558AC4`), log id `0xB5` on failure.
- Source: vcom shared region `0x80000001` (frame pointer `[0x016EF8D0]`, fallback `0x019EA380` when the lookup fails; second region `0x80000002` -> `[0x016EF8C0]`, fallback `0x019EA500`), forwarded once at init (`[0x01A17847] = 1` around the call at `0x23456A`) and by `0x730BBE`/`0x731F6C` [I: per received vcom frame]. The device or core that writes the region is [U]; the mode word `[0x01ACDD9C]` has no direct `movw/movt` reference (base+offset, `0x01ACDD88 + 0x14`) and its writer is [U].

## 4. Unknowns

- The CP receiver of `0x916C0738` (no immediate receive site; a computed or table-built qid is possible, H24).
- The producer of Adam event `0x13` and why m6a-r1 got it and m6i/m6l did not.
- What writes the vcom region and `[0x01ACDD9C]`; whether the real camera's sub-micro is behind channel `0x15`.
- The CP mode-1 (sync) receive branch (`0x55F86E..0x55F8B4`), needed for `0x90280132` in co-sim.
- That the refused `0x92850750` pull is the only blocker of `mpr::Init` is [I]; E9453's other three candidate calls (`FUN_0366F158`, `FUN_036708E8`, `FUN_036708F8`) were not re-checked here.
- AP-side handling of the 56-B `0x830A097D` message and of the `0x82C408AE` block (not decoded here; both AP senders are send-only per E9425/E9216).

## 5. Next boundary

Cheapest: one observer-free co-sim run on the `m6l` pair rung with the (uncommitted, other agent's) peer-pull/serve-pull split opt-in enabled, pass criteria: the `0x92850750` len `0x1000` body is pulled in `0xFF8` chunks, the CP replies to `0x8285074F`, `CB_r_359f884` (return of `mpr::Init`) hits, then G2. Add CP gates `0x15E048`, `0x15E0F2`, `0x15E162` (Adam reply) and an `osal_rcv` gate filtered on `0x916C0738` to the same run. The sub-micro vcom model is a separate, later item (needed for real front keys and the `0x82C408AE` state push).

## 6. Commands

```text
venv\Scripts\python.exe -m tools.research.knowledge_map query 0x9101085C   # also 0x916C0738 0x928708F7 0x92F00962 0x90280964 0x90280132
venv\Scripts\python.exe <scratch>/ring.py m6l-r1 ; ... m6i-r1               # CP_RING WRITE slot census
grep -n "50 07 85 92" artifacts/a6700-boot/m6l-r1/cp/stderr.log ; grep -n "outside\|REFUSE" m6{i,k,l}-r1/cp/stderr.log
venv\Scripts\python.exe <scratch>/kscan.py cpapp-b.bin 108000 0x016B29D0 0x01ACEAC8 0x01ACEBC4 0x016B28D0 0x019D71F0 0x82C408AE 0x928708F7 0x916C0738 0x807C0038 0x9101085C 0x016E758C 0x92F00962 0x830A097D 0x01A12484 0x01A12485 0x902804B6 0x902808D7 0x016EF8D0 0x01A17847
venv\Scripts\python.exe <scratch>/movt.py cpapp-b.bin 0x916c 0x9287 ; <scratch>/bl.py cpapp-b.bin 0x62d090 0x15dbd4 0x73218c
venv\Scripts\python.exe -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch thumb --space vaddr --addr <A>
  # A = 0x15DE8C, 0x15DF22, 0x15DFE2, 0x15E048, 0x15E078, 0x15E0B4, 0x1A8380, 0x67D2F0, 0xBFDAC4, 0xBFD072, 0xBFD0B4, 0x58FD90, 0x58FE00, 0x732150, 0x7321F2, 0x5904A0
ghidra-cp get_functions (decompiled_code, read-only): 0xBFC69E 0xBF97C8 0xBF65C4 0xBF94B8 0xBF1F22 0xBF2066 0xBF21C6 0xBF3AF0 0xBF4998 0xBF4A6A 0xBF5320 0xBF5472 0xBFC6FA 0xBFC908 0xBFB606 0xBF9004 0xBF80A2 0x58BD68 0xBFD5AC 0xBFC264 0xBFAE7C 0xBFD7F2 0xBFC6AC 0xBFBE86 0xBFC0A4 0xBFC1B0 0xBFCEE4 0xBFC644 0xBFD7AA 0xBFD7B8 0xBFD7D6 0xBFBE50 0xBF6820 0xBFCEFA 0xBFC8E0 0xBFCF62 0xBF2288 0x330944 0x2343E8 0x731F68 0x730CD2 0x72FCC8 0x1EA78C
```

Note: `tools.research.a6700_disasm xrefs` on the raw CP blob scanned 0 bytes on this host (`--base 0x108000 --arch thumb --space vaddr`), so the scratch `bl.py` replaced it; the strmap side-car for `a6700-cp` has no call graph on this host.
