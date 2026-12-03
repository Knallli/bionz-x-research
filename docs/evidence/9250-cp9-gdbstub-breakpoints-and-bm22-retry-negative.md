# E9250 — CP-9: the gdbstub breakpoint instrument cannot resume the guest, so the BM-2.2 power-off event ids and flush ordering stay unobserved

- **ID:** E9250
- **Date:** 2026-11-29
- **Claim:** The BM-2.2 retry could not obtain an `EventManager::push` event-id stream or any backup-flush observation. Two instruments were attempted and both failed closed:
- **Status:** E9251 shows `lldb` resumes this stub (VPH 6→7, PC `0x6011A33C`); the failure was the `tools/research/gdb_rsp.py` client, not the stub.
  1. **QEMU gdbstub breakpoints (preferred).** The stub on this build answers `qSupported`, `?` (`T05core:01;`) and register reads (`pc` `0x6011A3FC` while stopped), and accepts runtime breakpoints (`Z0` → `OK`) at a dynamic libObj VA (`base+0x842598`, computed per boot from the guest shell) and at the three fixed av-cam flush sites. But the guest does not resume after `c` or `vCont;c`: a 2 s `\x03` probe returns no stop packet, and the boot log stops at its first VPH lines, with and without `-icount`. No breakpoint ever stopped the guest, including at av-cam function entries that E9247's ring shows executing (`0x635DEA78`, `0x635E0B40`).
  2. **TCG-plugin retry-until-match (fallback).** Not viable: the six observed libObj bases are six distinct values (`0x0596F000`, `0x05A4D000`, `0x05947000`, `0x059B3000`, `0x059CC000`, and the members3 base), so an 8-attempt budget cannot be expected to match a fixed probe address.
  No power-off run was performed with an unproven instrument, so no event ids are reported and nothing is said about the strict-before-flush ordering.
- **Status:** Negative for the instrument, with BM-2.2 still open. No camera, USB or SD access; nothing written inside `emulators/qemu-a6400/data/`. Emulator only.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, PA `0x035C6000` (flat VA base `0x635C6000`).
  - `qemu-system-arm` SHA-256 `d581a30579409f1b6853ee5f18e08788dce2cacfa331a110b1f99678612ba71c` (`QEMU emulator version 11.1.3 (v11.1.3-dirty)`), launched through `emulators/qemu-a6400/run.sh` with `machine: sony-a6400,submicro-synthetic=on` (+ `rear-controls=on,pmic-reset=on` in the main run) and `QEMU_EXTRA="-icount shift=0,sleep=on -qmp unix:… -gdb tcp:127.0.0.1:<ephemeral>"`.
  - `tools/research/gdb_rsp.py` (unchanged) is the RSP client; `libObj` base and PID come from the packaged boot's serial shell (E9248 method).
- **Source:**
  - [driver.py](../../artifacts/tests/qemu-cp9/driver.py) SHA-256 `a1ca453aa7922d901da840238861fb96beffa3a8b9bc3a9ef2351c08b08276b1`: shell base discovery, RSP arming, background stop consumer, menu liveness gate, power-lever hook (not reached).
  - [validate_bp.py](../../artifacts/tests/qemu-cp9/validate_bp.py) SHA-256 `a9654482363a10a8c1cb3b73a4e84a8f524ba66d5e8c3d239221c7d71e952c58`: arms known-executing av-cam PCs and probes resume.
  - Receipts (git-ignored `artifacts/tests/qemu-cp9/`): `run-a/` (main attempt: `events.txt` `5c4f30e7…90a7`, `hits.jsonl` empty, `qmp_transcript.txt`, `serial.raw`, `driver.log`), `bp-check*/summary.json` (`310d5bba…`, `c7bd9540…` ×2, `1e3e47b7…`), each with `driver.log`, `serial.raw` and the QEMU `machine:` line.
- **Method:**
  1. Boot with `SERIAL=unix:…/serial.sock,server=on,wait=off`, `QMP`, and `-gdb tcp:127.0.0.1:<port>`; wait for the BusyBox banner (E9248 shell), find the PID mapping `libObj.so`, read the `r-xp` base, compute `push_va = base + 0x842598`.
  2. RSP: `qSupported`, `?`, `\x03`, `Z0` at `push_va` plus `0x638FFBFC`, `0x639004F4`, `0x638FF564`, then `c` / `vCont;c`; a background thread consumes stop replies and re-resumes.
  3. Liveness gate as specified (menu keys before the power lever); report instead of concluding when it fails.
  4. Instrument validation runs (`bp-check`…`bp-check5`): arm `0x635DEB36` (first attempt), then the function entries `0x635DEA78` and `0x635E0B40` from `avcam_map.sqlite`, with and without `-icount`, and probe the resume.
- **Observation:**
  - Main attempt (`run-a`): `pid 140 base 0x059B3000 push_va 0x61F5598`; all four breakpoints armed (`armed {... True}` in `events.txt`); the first menu key's QMP `input-send-event` never received a reply (120 s timeout on the pre-gdbstub client) while a second, fresh QMP client answered `query-status`, `send-key` and `input-send-event` immediately; `hits.jsonl` stayed empty; `push` and `flush` hit counts are `0`.
  - gdbstub diagnostics (`bp-check4`): `qSupported` → `PacketSize=20020;qXfer:features:read+;vContSupported+;multiprocess+`; `?` → `T05core:01;`; `\x03` → no packet; `pc` → `0x6011A3FC`; `Z0` → `OK`; after `c`, a 2 s `\x03` → no stop (`resume_probe_stop: null`), and the boot log stops at `[VPH] ch51 …` — the guest is frozen while attached.
  - Validation with `-icount` omitted (`bp-check3`) behaves identically, so `-icount` is not the cause.
  - ASLR entropy across the CP-8/CP-9 boots: `0x0596F000`, `0x05A4D000`, `0x05947000`, `0x059B3000`, `0x059CC000` — five distinct bases in five recorded boots.
- **Conclusion and its limits:**
  - The breakpoint mechanism itself is not disproved: the stub accepts `Z0` and reports a stopped CPU; what is missing is a working **resume** from this client, so a breakpoint can never be reached.
  - Because the instrument never demonstrated liveness, no event ids are attributed and no ordering claim is made (per the E9247 lesson).
  - The fallback instrument is ruled out on observed entropy, not on a failed retry loop: an 8-attempt budget against a base that changed in every boot cannot be expected to match.
- **Failures and corrections:**
  - The first QMP client (opened after the gdbstub attached) never received a reply to `input-send-event`; a second client on the same QEMU answered immediately. The driver now opens QMP before arming and uses `send-key`, but with the guest frozen under the stub this no longer matters.
  - The first breakpoint test used `0x635DEB36`, which `avcam_map.sqlite` places inside the function at `0x635DEA78+296`; it is not a dispatch PC, so that test alone could not have hit. The follow-up used the two function entries and still recorded `0` stops, which is explained by the frozen guest, not by the address.
  - The breakpoint robot was not run to completion once the resume failure was established; the power lever was never moved in any run whose instrument was unproven.
- **Next experiment:**
  - Two concrete options before BM-2.2 is retried. (a) ~~Make the gdbstub resumable~~ — done by E9251: stock `lldb` resumes this `-gdb tcp:` stub (`process continue`, VPH 6→7, `/proc/uptime` advancing), so only the shared RSP client needed fixing; a future BM-2.2 attempt can drive breakpoints with `lldb`. (b) Remove guest ASLR so a fixed probe is valid again: add `norandmaps` to the guest command line (`EXTRA=norandmaps`), verify the base via the shell, and re-run the E9247 TCG-plugin probe at `base+0x842598` with the menu liveness gate. Both keep the same fixed flush sites and the same power-lever sequence.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
