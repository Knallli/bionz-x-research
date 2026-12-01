# E9356 - F12 head 28 row `0x92840747 len 8 cmd 0x033f` is `SYS_GET_SYSTEM_SOUND_ADDRESS` (static): the E9354 `adf_get_func` guess is superseded; the CP reply is a runtime resource lookup, so no opt-in

Date: 2026-12-01. Scope: frontier F12 after E9354 (the 0x033f sender and reply were open). This record decodes the identity of cmd 0x033f, its CP class and handler, its reply layout, and what the reply depends on. Static only: no emulator change, no build, no run.

Decision: no reply opt-in. The reply is data-returning from a resource lookup whose value is written at runtime (not a constant in the image), and it passes through a resource-map accessor, not a device register. The sender is not named. The head stays at 28 (E9354 controls stand, no new run).

Labels: **[O]** observed (disassembly, byte scan, data dump, strmap query); **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Inputs and tools

* `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (SHA-256 `61b7fe5c...23559`, E9348) [O, not recomputed]; Ghidra address = file offset + `0x108000` [O, `a6700_strmap` map lines].
* `artifacts/a6700-boot/analysis/usr_full/lib/appFw.so` (SHA-256 `e65fd595...b0ef3`, E9352) [O, not recomputed].
* Tools: `venv/bin/python -m tools.research.a6700_disasm disasm|xrefs` (Capstone, read-only), `venv/bin/python -m tools.research.a6700_strmap search|callers` (strmap), and scratch Python byte scans in the session scratchpad (not committed). No Ghidra MCP, REA, gdb, HMP or QEMU run.

## 2. Identity of cmd 0x033f [I, strongly supported]

* The CP holds a name table of 12-byte entries `{decimal index string, MSG_ID name, builder fn}` from `0xcf6f88`. Its rows follow a debug-console pattern: `help` and `show help` rows at `0xcf7110`, and each builder checks `argc` (`cmp r0,#2`/`#3`) [O].
* Index-to-wire offset 502: index 313 `MSG_ID_INFRABB_ADF_OUT_SET_HDMI_FORMAT` gives 0x032f, index 314 `MSG_ID_INFRABB_ADF_OUT_SET_VOLUME` gives 0x0330 [O]. Cross-check with section 9.1 of `emulators/qemu-a6700/hw/arm/sony-a6700.c` (data-returning list): index 328 `MSG_ID_INFRABB_ADF_PRC_GET_PEAK_DETECT` gives 0x033e ("peak level"), index 336 `MSG_ID_INFRABB_ADF_IN_GET_MIC_DIRECTIVITY` gives 0x0346 ("directivity") [O].
* Index 329 is `MSG_ID_INFRABB_ADF_SYS_GET_SYSTEM_SOUND_ADDRESS` (name `0xf2252c`, entry `0xcf7098`), so wire 0x033f is that message [I].
* Its builder, `0x69626e` (table fn of index 329), writes `0d 20 3f 03 08 00 01 80` (`0x033f200d`, `0x80010008`) and sends it to qid `0x92840747` [O]. It is the console builder, not the handler. Byte-exact to the E9354 row.
* The AP string `adf_sys_get_system_sound_address` is at appFw `0x44598d0` [O].

## 3. CP class and handler [I]

* RTTI `35AdfSystemSoundGetSystemSoundAddress`, descriptor `0xcf3f8c`. The next class is `AdfSystemSoundNotify` (`0xcf3fa4`) [O].
* Accessors of the class block: `0x66a67a` `bx lr`, `0x66a67c` `b.w 0x5a7ec8` (dtor tail), `0x66a680` returns `0x10b15a8` (typeinfo getter) [O].
* Handler `0x66a68a` [I] (the only non-accessor function of the block that reads a table and replies). Steps [O]:
  1. `bl 0x665da8`, then `bl 0x665df6(r1 = 0x00FA01A0, r2 = &ptr)`: lookup of key `0x00FA01A0`.
  2. Success (`r0 == 0`): read 8 bytes at `*ptr` into `(r5, r4)` (little-endian). Status `r6 = 0`.
  3. Failure: `r6 = 0xefff`, `r4 = r5 = 0`.
  4. `bl 0x67acc0` (log, string `0xf13d1e`), then `bl 0x66a70c(reply qid = [msg], status = r6, payload = 8 bytes)`.

## 4. Reply layout [O code, U length]

* Status: u32 = `r6` (0 on success, `0xefff` on lookup failure) [O].
* Payload: 8 bytes = the memory at the pointer returned by the lookup [O].
* Header: after its prologue (`sub sp,#0x1b0`), `0x66a70c` builds `movw r0,#0x2004; movt r0,#0x820a` and stores it at `sp+0x198` (w0 = `0x820a2004`) [O]. The length word and body offsets are not decoded [U].
* Reply target: `[msg]`, the request reply qid [I, same wiring as E9347 and E9352].

## 5. What the reply depends on: a runtime resource lookup [O, I]

* `0x665df6` searches a 31-entry key table at RAM `0x16e548c` for the key `0x00FA01A0`, and returns the value at RAM `0x16e550c[idx]`. A zero value gives error `0xe002` [O]. Both tables lie outside the 17,892,024-byte image, so they are runtime-populated [O].
* `0x665da8` builds `{0x16e548c, 0x16e550c, id 0x1A1462D, static 0xCF2BFC, count 31}` and calls `0x665e60`, which copies the static pairs into RAM. An entry whose id equals `0x010E0000` is valued by `0xbccc92(0x010E0000)` [O].
* `0xbccc92` selects an ops entry from `0x11a6cf0` by bits 23..16 of its address (here `0x01`), makes an indirect call, then runs `0xbcccd0` (lookups `0xbcd466`, `0xbcd4fc`) [O]. It is a resource-map accessor, not a device register read [I].
* Correction after a second read: the static table at `0xcf2bfc` (31 entries) is `(value, index, count)` triplets. The copy loop of `0x665e60` stores `keys[i] = value` and `vals[i] = index + 0x01A1462D` [O, loop at `0x665e84..0x665eb8`]. The `0x010E0000` branch is one special entry (index 0x01), not the general case.
* The key `0x00FA01A0` is the value of index `0x12`, count 8 (`0xcf2c80`) [O]. Its RAM value is therefore `0x01A1462D + 0x12 = 0x01A1463F`, a constant from the image [O].
* The bytes at image address `0x00FA01A0` are ASCII debug text (`") -> m_ref_in_p..."`), so the key is a string pointer, not sound data [O].
* The 8 payload bytes are read at `0x01A1463F`. That is outside the 17,892,024-byte image (file offset `0x190C63F` beyond EOF) and has no literal in the image [O]. Its content is therefore runtime memory. Its writer is not decoded [U].

## 6. Sender and dispatch [U]

* The sender is not named. The full-image xref scan of appFw (`a6700_disasm xrefs ... --max-bytes 100000000`, 32 MB scanned, ADRP+ADD and BL/B forms) found no reference to `0x44598d0`. The strmap also reports no referencing function [O-neg]. Literal-pool and register-indirect references are invisible to that scan (AGENTS section 4, H24).
* A run would not name it. E9352 finding 1 shows that A1 sends are issued by the kernel thread `pcieif_snd`, so a send-time dump shows whichever thread runs at the DMA. The E9354 dump at the 0x033f send is that case [O, E9352, E9354].
* The CP dispatch from qid `0x92840747` to this class is not decoded [U].

## 7. Correction of E9354

* E9354 section 4 wrote that the AP symbol `model::sequence_boot::adf_get_func_i` "fits" the 0x033f row [I]. That is superseded in place: the row is `SYS_GET_SYSTEM_SOUND_ADDRESS` (section 2). The `PRC_GET_FUNC` message is index 306, wire 0x0328, and its CP handler `ProcMsgGetFunc` (`0xcf0acc`, Execute `0x177fc0`) is a separate row [O].

## 8. Decision and gap

* No opt-in. The reply value is set at runtime by the lookup table (section 5), so an exact-match reply cannot be derived from the image. A register-level model would need the resource map and its writers, which are not device registers in the decoded path (AGENTS section 9 does not apply).
* Single most specific missing fact: (a) the 8 bytes of CP RAM at `0x01A1463F` (the sound-id `0x12` entry, base `0x01A1462D`) and the code that writes them. Cheapest way: a static writer search for `0x01A1462D`/`0x01A14xxx` in the CP image (movw/movt pairs), then, if none, a log-only CP probe of those 8 bytes at the `0x66a68a` handler (needs a CP-side opt-in in `sony-a6700-cp.c`, owned by the F25 worker); (b) the reply length word and body offsets of `0x66a70c`; (c) the AP sender (caller of the string at `0x44598d0`) and how it parses status at +8 and the 8-byte payload; (d) the CP dispatch from qid `0x92840747` to `0x66a68a`.
* Next static step: decode `0x66a70c` (length word and body) and `0xbccc92`'s ops entry `0x11a6cf0[1]`, then the AP caller by a literal-pool search of `0x44598d0`.

## 9. Failures, limits, repeatability

* [O] No emulator change, no build, no run in this record. The head stays at 28 and the controls of E9354 stand.
* [A] The handler is `0x66a68a` by position in the class block; the RTTI vtable slot is not confirmed.
* [U] The status and payload parse on the AP side; whether the AP uses the 8 bytes as an address or as a value.
* Repeatability: static only. Commands: `venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --space ghidra --arch thumb --addr <A> --count N` for `0x69626e`, `0x66a68a`, `0x665da8`, `0x665df6`, `0x665e60`, `0xbccc92`, `0x66a70c`; `venv/bin/python -m tools.research.a6700_strmap search 'SYSTEM_SOUND' --compact`.

## 10. Follow-up: AP sender named; CP RAM value still missing (static, no run)

Three approaches, each with its result:

* **(C) AP sender [O].** The AP wrapper is at appFw (Ghidra) `0x035b3b88`. It builds the 8-byte row `{u16 0x200d, u16 0x033f, u16 8, u16 0x8001}` with a 0x18 DataflowInfra header (`mov w4,#0x18`), sends it to qid `0x92840747` (`0x35ad058`), then waits (`0x35aada8`). It stores the u32 status at `out+0` and the 8-byte payload at `out+8`. The public method is `0x03595344` (log IDs `0x5f`/`0x5e`), called at `0x0332c68c` (caller not yet named). The row is the one E9354 saw: a reply-required wait with the 8-byte payload read by the caller.
* **(B) Writer of CP RAM 0x01A1463F [O, negative].** No `movw`/`movt` pair in the CP image builds `0x01A1463F` or `0x01A14630..0x01A14650` (pair scan over 5,821 `movt 0x1a1` sites; the only `movw 0x462d` in the lookup path is `0x665da8`). The address is computed as index + `0x01A1462D` at run time. Writers of nearby RAM are one-byte flags at `0x01A1466A/466B` (get/set pairs at `0x66b38e..0x66bae4`), a different structure.
* **(A) Observer read of the RAM value [blocked].** The AP-side runs use a local `cp-peer` stub, so the CP handler `0x66a68a` never executes in them. It runs only in the standalone CP machine. That machine stalls earlier in its own boot (E9351-E9355, OSPI/CAM_INIT), so no CP run has reached its ADF dispatch, and a dump at "row pending" has no CP state to read. The two-side link (E9255) was refused for guest memory.

**Single missing fact:** the 8 bytes of CP RAM at `0x01A1463F` at the time `0x66a68a` runs. Cheapest route: a standalone CP run that gets past its current boot stall to the ADF service, then the 0x033f row injected through `tools.research.a6700_link_harness --side cp` (in-process reference endpoint), with an observer `xp 0x01A1463F 8` at the handler. No opt-in is added until that value is observed or derived.
