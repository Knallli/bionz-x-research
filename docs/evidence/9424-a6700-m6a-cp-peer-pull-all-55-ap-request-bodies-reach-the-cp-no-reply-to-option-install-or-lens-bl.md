# E9424 - ILCE-6700 co-sim M6a: opt-in CP peer pull (`cp-link-peer-pull` on the CP, `cp-link-serve-pull` on the AP, link space `AP_DRAM`); one real-CP co-sim delivers all 55 AP request bodies to the CP (55 READ_REQ, 55 served, 0 bank-B aborts, 0 refusals), but the CP sends no reply to request A (`0x8277096F`) or cmd 4 (`0x811D619D`); the AP still stops after G1

Date: 2026-12-02. Scope: milestone M6, host-only (two QEMU processes, link harness). Implements the E9422 section 4 spec. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Builds on E9422 (spec), E9425 (CP service triage, static, written in parallel), E9412 (recipe `m5e-r2`), E9417 (`cp-link-defer-all`, `pciedma-irq-mask`, `pciedma-strict`), E9421 (`ldec`), E9413 (pair snapshots). Claims C1184-C1187.

## 0. Verdict

| Pass signature (E9422 section 4 / task) | `m6a-r1` | Verdict |
| --- | --- | --- |
| 0 `abort bank B` lines | 0 (`m5e-r2`: 55) | PASS [O] |
| CP READ_REQ count = AP request count | 55 CP `REQUEST`, 55 AP request slots recorded on each side, bridge `peer_pulls` 55/55 | PASS [O] |
| Every response hashed, status 0 | 55 AP `SERVE ... sha256`, 55 CP `DONE ... sha256`, 0 `REFUSE` on either side, 0 bridge refusals, 0 unserved reads | PASS [O] |
| CP reply rows to AP reply queues | **none to `0x8277096F` or `0x811D619D`** (the two reply-required requests, E9425). One new CP message: 56 B to `0x830A097D`, the `src` of the `0x92F00962` request (Adam driver event task) | FAIL for the reply-required rows [O-neg] |
| AP G2+ gates, draws, GPE, LDEC | G1 once (icount 12,177,151,359), G2..G8e, L1..L6, D1..D7 all 0; 0 GPE doorbells, 0 draws, 0 `a6700-ldec` lines | no progress [O] |
| CP Adam gate status | no Adam gate in this run's CP set; CP state as E9398/E9409 [U] | not measured |
| No BUG/Oops; pciedma flags | 0 BUG/Oops/transfer fail (the only `BUG` string is the wlan `DEBUG MODE` line); E9417 opt-ins logged on (`cp-link-defer-all=1 pciedma-irq-mask=1 pciedma-strict=1`); 0 `SPURIOUS`, 17 INTMASK/irq-mask lines | PASS [O] |
| First CP error reply / next stop | no CP error reply; next stop: the CP servers `0x590498` (OptionInstall) and `0x400AA4` (LIF lens-BL) do not reply although both bodies arrived intact (section 4) | stop [O-neg] |

## 1. Contract (default off; flag off byte-identical by construction) [O, source]

| Side | Change |
| --- | --- |
| CP `sony-a6700-cp.c` | machine property `cp-link-peer-pull` (bool, default off; needs `cp-link` and `cp-dmac-model`, else exit). File-static `CpPeerPull` (64-entry ring of AP request slots, one outstanding pull) so `CpDmac`/`CpLinkChardev` and their E9413 snapshot blobs keep their layout; registered as snap blob `cp-peer-pull` only with `cp-link-snap`. Inbound `CP_RING` WRITE parts of 32 bytes at page offset `0x2020..0x3CDF` (HIGH window) with flag byte `+20 == 1` are recorded `{u64 addr +0, u32 len +8}` (line `a6700-cp-peer-pull: AP request #N recorded ...`). In `cp_dmac_issue`, when the C10/C15 plan refuses a bank-B list and the flag is on: accepted only if entry 0 is kind 9 and `(src, len)` equals a recorded slot exactly, `dst` passes the CP-DRAM and protected-range checks and the link is ready; then `READ_REQ {space AP_DRAM = 3, pa = src, len}` is sent and the done bit / INTID 403 are withheld (`REQUEST` line). `READ_RESP` (only with the flag; otherwise the old fail) must match the outstanding id: status 0 and exact length copy into `dst`, set bit `q` of the bank-B status, raise INTID 403 (`DONE ... sha256 ... first 16 bytes`); anything else sets abort bit `16+q` (`REFUSED ... sha256`). A second bank-B issue while a pull is outstanding is refused. Anything that does not match keeps the old abort (`REFUSE ...; old abort follows`). `cp_link_quiescent` reports an outstanding pull. |
| AP `sony-a6700.c` | machine property `cp-link-serve-pull` (bool, default off; needs `cp-link` with `pcie-ep`/`pciedma`, else exit). File-static 64-entry table, filled in the A4 bank-A link route after a successful flush when the slot lies in a HIGH window, flag `+20 == 1` and `(addr, len)` is in AP DRAM (line `a6700-serve-pull: AP request #N published ...`). A `READ_REQ` with space `AP_DRAM` (well-formed, reserved bytes zero) is answered from AP DRAM only for an exact `(addr, len)` match (`SERVE ... sha256`); otherwise `READ_RESP` status 1, no bytes (`REFUSE`). Every other inbound `READ_REQ` keeps the old link fail. With `cp-link-snap` the table is registered as snap blob `a6700-serve-pull` (added in the follow-up build `m6b`, not in `m6a`). |
| Wire / bridge | `a6700_link.Space.AP_DRAM = 3` (C: `CP_LINK_SPACE_AP_DRAM`, `A6700_LINK_SPACE_AP_DRAM`). `a6700_link_harness.classify_route` forwards a CP `READ_REQ` in `AP_DRAM` to the AP and an AP `READ_RESP` whose id is an outstanding CP read back to the CP; the CP ids have their own table (`pending_cp_reads`) and counter (`peer_pulls`); every other CP `READ_REQ` keeps the E9254 refusal. `a6700_cosim_snapshot.bridge_export` lists outstanding CP pulls (`cp:<id>`) so a save refuses them. `a6700_cp_run --cp-link-peer-pull`. Tests: two new router tests in `tests/test_a6700_link_both.py` (round trip with an id shared with an AP pull; AP-sourced `AP_DRAM` refused; wire round trip of the new space). |

Interpretation note [O]: E9422 calls the request target "CP ring page 1". The slots are at `0x03F82020..` in page 0, i.e. the HIGH window (offset `0x2000 +`). The receive-acks use the LOW window. Both sides key on the HIGH window plus the flag byte, which matched all 55 requests and none of the 47 acks.

## 2. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| Build | incremental in `~/qemu-a6700-build/rc2` (`sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc2`), 0 warnings; `strings` shows `cp-link-peer-pull`, `cp-link-serve-pull`, `ldec`, `cp-link-defer-all`, `pciedma-irq-mask`, `pciedma-strict` |
| QEMU (frozen) | `~/qemu-a6700-build/bins/m6a-20f96890/qemu-system-aarch64` SHA-256 `20f96890cc42e7cb08a55109f28186796d3491924ee5465569943af42f1099c4` (AP and CP) |
| Plugins | `artifacts/a6700-boot/plugins/m6a-20f96890/`: `libpc_gate_trace.dylib` `0cb1809a...c909`, `libcp_log_trace.dylib` `60c278d0...83d3` |
| Sources at build time | `sony-a6700.c` `b044ba93...68eb`, `sony-a6700-cp.c` `54652faa...4207` (working tree incl. other agents' hunks) |
| Gates | AP `gates/m5e_ap_gates.txt` `4328b3a8...4c76` (E9412); CP `gates/m6a_cp_gates.txt` `fa4d78a8...7d52` (E9412 pair + `cp_rx_after_pull abs 55f77e`) |
| Firmware | as E9412 (`vmlinux.bin`, `av-cam.bin`, `cpapp-b.bin` `61b7fe5c...`) |
| Tests (focused only) | `test_a6700_link_both`, `test_a6700_link_harness`, `test_a6700_cp_link_transport`, `test_a6700_link_backend`, `test_a6700_cp_run`, `test_a6700_run`: 158 OK, 4 skipped |
| Receipts | `artifacts/a6700-boot/m6a-r1/`: `harness.json` `2012c9a2...cb63`, `ap/model.log` `794e0eb1...5f27`, `cp/stderr.log` `2f744411...ed5b`; launch and PID watch in `m6a-r1.launch/` |

## 3. Run [O]

One cold co-sim (reason: the run must cross the first AP request at guest ~5.05 s, E9422 section 4; no pair rung with these options existed; the harness logged "cold co-sim boot (cosnap1: other identity)"). Recipe = E9412 `m5e-r2` plus AP `cp-link-defer-all=on,pciedma-irq-mask=on,pciedma-strict=on,cp-link-serve-pull=on,ldec=on` and CP `--cp-link-peer-pull`; lockstep 1000 us, `--budget 40 --idle 0`, `--log-level summary`, max wall 7200 s. Started detached (`start_new_session`), PIDs harness 18333, AP runner 18365 / QEMU 18387, CP runner 18366 / QEMU 18385, watched every 60 s: all five alive until the harness ended them at the budget (no external kill). Verdict `budget` at guest 40.000 s (AP icount 19,892,400,329; CP 442,358,485), wall 2,568 s. Harness `verdict: fail` only from the content check `ap-first-publish` (same as `m5e-r1/r2`, `m5c-b1`; [U], E9412 section 5). Bridge: 307 frames each way, writes 102/102, AP pulls 47/47, CP peer pulls 55/55, bells 103/103, 0 refusals, 0 unserved.

Expected next row before the run (E9422 section 2) and receipt: first AP request = inbound WRITE #10, `0x3f82020`, addr `0x4081ff5c0`, len `0x60`, dst `0x92a208fc` -> **matched**: `REQUEST id 1 ... AP DRAM 0x4081ff5c0 len 0x60 -> CP 0x1e1f480 (AP request #0 from WRITE #10 slot 0x03f82020)`, `DONE #1 ... sha256 88c568f7...a5b0 first 16 bytes 00 00 00 00 03 00 00 00 0d 00 00 00 ...`.

## 4. Questions of E9425 (from this run's logs only) [O unless marked]

| Question | Answer |
| --- | --- |
| Did the CP receive request A and cmd 4 intact? | Yes. A = AP request #27, inbound WRITE #48 (bridge epoch ~13,000, guest ~13 s), pull id 28: 16 B `00 01 00 00 6f 09 77 82 00 00 00 00 00 00 00 00` (byte 1 = 1 = request A, `+4` = reply qid `0x8277096F`), sha256 `9e432c5a...fd59`. cmd 4 = request #39, WRITE #73 (epoch ~25,000), pull id 40: 8 B `04 00 00 00 00 00 00 00`, src `0x811d619d`, sha256 `f0a0278e...ac5d`. |
| Did the CP send the two replies? | **No [O-neg].** The CP published 47 messages of its own (47 AP pulls, 47 receive-acks decoded from the inbound `CP_RING` WRITEs): the 46 of `m5e-r2` (`0x80920871` x34, `0x807A0020` x3, `0x811006E9` x3, `0x809208FD` x2, `0x82CD08E0` x2, `0x80830450`, `0x807D07ED`) plus one 56-B message to `0x830A097D` (descriptor `addr 0x1e1e880 len 0x38 dst 0x830a097d src 0x92f00962`). None to `0x8277096F` or `0x811D619D`, so neither the 12-B reply nor its `+4` word exists in the run. |
| Did the AP consume them? | Not applicable (none sent). The AP pulled all 47 CP messages (47 `a6700-pull: DONE`, 0 refused). |
| Does the AP send request B / `is_empty` / more cmd-4 rows? | **No [O-neg]:** exactly one `0x90280964` row (A) and one `0x912503D0` row in the 55, as in `m5e-r2`. Both AP threads stay blocked [I, E9425 section 4]. |
| The `0x92F00962` request | answered: its sender queue `0x830A097D` received a 56-B CP message (new compared with `m5e-r2`, which had no body). E9425 row 10 ("reply: none") is contradicted for this event value [O]; the content was not decoded. This is the first CP reply produced from a pulled AP body, so pull -> delivery -> service -> remote send works end to end for at least one service [O]. |

Static follow-up [O, Capstone]: the OptionInstall server would reply. `0x590680..0x590694` dispatches on body byte 1; byte 1 = 1 goes to `0x590526`, byte 0 = 0 to `0x590564`, then `0xBFAE3C`, `0x559190(u32[body+4], &m, 0xC, wait 1)` at `0x59057C`, fill `{b0, b1, 0, w0, w1}` at `0x590610..0x590626` and `osal_snd_msg(u32[body+4], m)` at `0x59062C`. The task has a static task-table entry (`0xE9076C`: entry `0x590499`, prio `0x9E`, stack `0x2000`). The LIF server `0x400AA4` has no static entry. Its task descriptor (name `0x7303B5`, entry `0x400AA5`, prio `0x6D`) is built in RAM at `0x0194FEFC` by `0xA7ACC0..0xA7AD2C`, so it runs only if something creates that task [I, creator not decoded]. `0x559190` retries with wait after a first non-waiting attempt that returns `-0x3FF` (pool empty), via `0x557A30(qid)`, so a blocked allocation is a candidate stop [I].

## 5. Limits

- One run; no flag-off control on this binary (flag-off is by construction: the new branches test `cp_peer_pull.on` / `a6700_serve_pull.on`, which stay false). No repeat.
- The CP gate set had no server gates, so where the OptionInstall and LIF tasks stand is [U]. The CP PC-sample window was the E9412 one (guest 4.3-6.5 s), before request A.
- The payload bytes of CP->AP messages are not logged (only the AP's SHA-256); the 56-B `0x830A097D` message is hashed in `ap/model.log`, not decoded.
- `ap-first-publish` harness check failure: unchanged, [U].

## 6. Next boundary

Find why `0x590498` and `0x400AA4` do not reply: one co-sim with CP gates at the server entries, receive returns, allocation return, `osal_snd_msg` entry (`0x558AC4`) and the alloc slow path (`0x557A30`), and a CP PC-sample window across request A (guest 12.5-14.5 s), from a build that also puts the AP serve-pull table into the pair snapshot (follow-up record).

## 7. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc2
mkdir -p ~/qemu-a6700-build/bins/m6a-20f96890 && cp ~/qemu-a6700-build/rc2/qemu-10.0.0/build/qemu-system-aarch64 ~/qemu-a6700-build/bins/m6a-20f96890/
mkdir -p artifacts/a6700-boot/plugins/m6a-20f96890 && cp artifacts/a6700-boot/plugins/rc2/lib*.dylib artifacts/a6700-boot/plugins/m6a-20f96890/
venv/bin/python -m unittest tests.test_a6700_link_both tests.test_a6700_link_harness tests.test_a6700_cp_link_transport tests.test_a6700_link_backend tests.test_a6700_cp_run tests.test_a6700_run -q
# detached (python Popen start_new_session), QBIN=~/qemu-a6700-build/bins/m6a-20f96890/qemu-system-aarch64, B=artifacts/a6700-boot
venv/bin/python -m tools.research.a6700_link_harness $B/m6a-r1 --side both --peer protocol --timebase lockstep --quantum-us 1000 \
  --machine-opts "gpe-execute=on,gpe-draw=on,hwtimer-irq=on,sfifo-complete=on,sysv-clock=on,adc-complete=on,gpio-model=on,cp-stub=on,pcie-ep=on,pciedma=on,crypt-window-wait=on,cp-link-bell=on,cp-link-pull=on,cp-link-pull-defer=on,cp-link-bell-latch=on,cp-link-defer-all=on,pciedma-irq-mask=on,pciedma-strict=on,cp-link-serve-pull=on,ldec=on" \
  --qemu-timeout 7200 \
  --cp-extra "--backup $B/analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin --mmio-stop off --cp-camtdl-ports 5 --cp-tdlaif-ports 3 --cp-ospi-model --cp-ospi-flash artifacts/tests/a6700-nor-image/nor_flash.bin --cp-dram-window --preload 0x9139000=$B/analysis/idt-cam-preload-9315/idt_cam.bin --cp-pc-sample --cp-pc-sample-window 4300000000:6500000000 --max-wall 7200 --cp-link-bell-out --cp-link-peer-pull --gates $B/gates/m6a_cp_gates.txt --pc-gate-plugin $B/plugins/m6a-20f96890/libpc_gate_trace.dylib" \
  --ap-extra "--max-wall 7200 --log-level summary --scanout --gates $B/gates/m5e_ap_gates.txt --pc-gate-plugin $B/plugins/m6a-20f96890/libpc_gate_trace.dylib" --budget 40 --idle 0
grep -c "peer-pull: REQUEST\|peer-pull: DONE\|abort bank B" $B/m6a-r1/cp/stderr.log ; grep -c "serve-pull: SERVE\|serve-pull: REFUSE" $B/m6a-r1/ap/model.log
python3 (inline): decode the 102 inbound CP_RING WRITEs of cp/stderr.log (first 32 bytes) into 55 requests (flag 1) and 47 receive-acks by (dst, len)
venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch thumb --space vaddr --addr 0x590498 --count 150   # also 0x590610, 0x400AA4, 0xA7ACC0, 0x559190
ps -axo pid,command | grep m6a-    # none after the run
```
