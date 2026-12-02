# E9410 - ILCE-6700 co-sim M5c: opt-in `cp-link-bell-out` turns the CP P18.3/P18.2 doorbell latch into link BELL frames; 33 BELLs reach the AP, the AP receive head moves 9 -> 12 (was stuck at 9), the next stop is the AP doorbell hold ("AP flags still set; dropped") with 6 entries unconsumed

Date: 2026-12-02. Scope: close the model gap named in E9407 Q2 (the CP sent 58 WRITEs and 0 BELLs in E9395). Host-only (two QEMU processes). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Builds on E9407 (static trigger), E9395 (recipe, flag-off CP BELL count 0, control `m5-c1`), E9376 (AP-side mirror). Owner orders in force: incremental build in `rc4` only, runs reduced to the minimum.

## 1. Contract change (default off)

* **CP machine property `cp-link-bell-out`** (bool, default off, `sony-a6700-cp.c`; needs `cp-link`, otherwise a note is printed and no BELL leaves). When on, the CP's `a6700-gpio` instance gets the out lines of port 18 pin 3 (channel 0) and pin 2 (channel 1) wired to `cp_link_bell_out_wire`. Every level change of the pin sends one link BELL frame `{ch, kind 1, level 1}` (same wire body as the AP's E9376 wire). A change while the link is not open is counted and dropped, never queued. The first 24 P18 latch writes are logged with the direction word, and every BELL sent is logged (`a6700-cp-link: CP doorbell P18.x -> n: BELL ch c -> peer (sent k)`).
* **GPIO device (`sony-a6700.c`, `a6700-gpio`)**: two new device properties, `p18-bell-mask` (default `0x300` = the previous hard-coded P18.9/P18.8) and `p18-latch-rdata` (default false). The AP's RDATA-latch and trace code now use the mask field instead of the literal `BIT(8)|BIT(9)`. The CP sets mask `0xC` and latch-RDATA true **only** when the flag is on.
* **[A] latch-RDATA on the CP**: the CP reads the line by `0xBDB09A` (input: pad `+0x10`, output: latch `+0x40`, E9407 3.1). Whether it takes the pad or the latch path depends on the direction bit, so the model reads RDATA back as the driven level for P18.3/2 under the flag (same assumption as the AP, E9376).
* **AP side: no change.** [O] The AP already handles an inbound BELL (`sony-a6700.c` link frame handler, BELL case): log `a6700-cp-link: BELL ch c kind k level l -> P17.4 (bell n)`, then `a6700_cp_peer_bell_raise(stub, now, true)`, which raises P17.4 (INTID 92, E9241 4.3 / E9376) unless the line is already high. [I] the channel byte is not used on the AP: ch 0 and ch 1 both raise P17.4.
* **Flag off = byte-identical [I]**: the CP creates the GPIO device with the property defaults (mask `0x300`, latch off), wires nothing and prints nothing new; the AP gpio uses the same mask value as before. Not shown by a run in this record (owner run-minimisation order); the existing flag-off receipt for the CP BELL count is E9395 `m5-c1` (0 BELLs).
* Runner: `a6700_cp_run --cp-link-bell-out` passes `cp-link-bell-out=on` (the harness forwards it through `--cp-extra`). `tests.test_a6700_cp_run`: OK (36 tests, 4 skipped). No new unit test: the rule is C-only (`emulators/qemu-a6700/AGENTS.md` section 6).

## 2. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| Build | incremental in `~/qemu-a6700-build/rc4` (`build_qemu.sh ... rc4`; no fresh tree), ninja 9 steps, working tree on HEAD `834d4ec2` plus uncommitted edits of several agents |
| QEMU (AP and CP machines, one binary) | immutable copy `~/qemu-a6700-build/bins/m5c-5e3ecc38/qemu-system-aarch64`, SHA-256 `5e3ecc384d7ae022e7349fbd1fb0d5a7ed122c7d3963bb6e899e781ac8c8a1da`; `strings` shows `cp-link-bell-out` and `p18-bell-mask` |
| Sources at build | `sony-a6700-cp.c` `d77f421bc79f048e236c...`, `sony-a6700.c` `f3ba5d18bc23a66b2c73...`, `a6700_cp_run.py` `cf8b4d42deca227d3049...` (SHA-256 prefixes, tree of 2026-12-02) |
| CP image | `cpapp-b.bin` `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (`cp/summary.json` `image_sha256`) |
| Recipe | E9395 `m5-p1` verbatim (config E via `--cp-extra`, lockstep 1000 us, `cp-link-bell=on,cp-link-pull=on`, runctl `--budget 16 --idle 0`, `--max-wall 900`) plus `--cp-link-bell-out` |
| Receipt (git-ignored) | `artifacts/a6700-boot/m5c-b1` (`harness.json`, `harness.log`, `ap/model.log`, `ap/uart0.log`, `cp/stderr.log`, `timebase-samples.jsonl`) |

## 3. Run `m5c-b1` (flag on) [O]

Verdict **guard**, not budget: the recipe's `--max-wall 900` ended the run at **guest 12.661 s** (12,661 epochs, AP icount 6,222,900,329, CP 242,855,921; CP `summary.json` "guard at 900.3 s wall: host guard ... not a guest result"). Skew 0 at every boundary, timebase `errors []`. The flag-on run needs more wall time per guest second than E9395 (more cross-machine events); a longer wall cap was not tried (owner order, section 6). Harness checks failed: `no-dma-fail` (5 `PCIeDMAC transfer fail`, section 3.3) and `ap-first-publish` (the bank-A geometry refusal of the existing `(CP, LOW)` descriptor check, a harness check unrelated to this change, not examined further here).

### 3.1 CP BELL count and AP delivery

| Item | Value |
| --- | --- |
| CP P18.3 latch writes (log, first 24) | all `val 0x8`, **`dir 0x0`**, alternating SET (`+0x44`, out 0 -> 8) and CLR (`+0x48`, 8 -> 0) |
| CP BELL frames sent (`CP doorbell P18.3`) | **33** (17 level-1, 16 level-0 changes), 0 dropped, ch 1 (P18.2) 0 |
| AP inbound `BELL ch 0 kind 1 level 1 -> P17.4` | **33** (equals sent) |
| AP stub `doorbell P17.4 raised` | **7** (bells 1-7); 6 `held 200 ms with AP flags still set; dropped` |
| Harness bridge `DOORBELL` lines | 60 total (CP -> AP and AP -> CP) |

* [O] The direction word is **0** at every one of the first 24 latch writes: the CP firmware never sets the P18.3 direction bit in this window. That answers E9407's [U]: the read-invert toggle takes the pad path (`0xBDB09A` input branch). [I] With a plain GPIO model RDATA would return the external pad level (0) and the driver would only ever SET (one 0 -> 1 change, one BELL). With `p18-latch-rdata` the model returns the driven level, giving the SET/CLR alternation seen here. The BELL count therefore depends on assumption [A] of section 1; real-hardware pad read-back of an undriven line is [U].
* [O] All 33 BELLs are channel 0; no P18.2 write was seen in the first 24 writes and no ch-1 BELL was sent.
* [O] 33 BELLs arrived but only 7 raised P17.4: the AP stub holds the line until the AP clears its flags and coalesces BELLs that arrive while it is high. That P17.4 maps to INTID 92 is [O] from E9241/E9376, the GIC delivery of INTID 92 itself was not measured in this run [U].
* [I] 33 toggles for 58 CP WRITEs: not one BELL per WRITE. The CP calls `0xBD2380` per ack DMA and per own message (E9407 3.1); the WRITE and toggle ordering was not matched one to one [U].

### 3.2 AP receive head (tracker lines in `ap/model.log`)

| Guest time (approx.) | head / tail |
| --- | --- |
| ~5.05 s | 0 -> 9 (pulls 1-5 `DONE`, E9395 behaviour) |
| later | head 9 -> 10 -> 11 -> **12** at tail 11/12 |
| to the end (12.66 s) | **head 12, tail 12 -> 18**, 6 entries unconsumed |

* [O] **The AP receive head passes 9** (flag-off E9395: stuck at 9 with tail 21). [I] The CP BELL is what lets the AP continue, since the only change vs `m5-p1` is the flag. Head does not move in the last stretch: BELLs 29-33 only raised stub bell 7, and the last stub lines are `ch 0 mode 0 ... flag=1 head=12 tail=18` with `held 200 ms ... dropped`.
* **Pulls:** 7 `a6700-pull: DONE` (E9395: 5), all `exact`-validated; 5 refusals "B2: a bank-B pull is already outstanding" (the paired-pull refusal of E9395 section 3.2, slot 1 is fixing it); `PCIeDMAC transfer fail` at 5.051, 5.053, 5.054, 5.055 and 6.001 s (5 lines, E9395: 4). AP `unmodelled request` lines also appear for `dst 0x809208fd len 40` and `0x807a0020 len 20` (refused 8 by the end).
* **Drain of the 12 unconsumed entries:** 12 at 9 -> partly drained: 3 entries (9, 10, 11) are consumed; at the end the backlog is 6 entries (tail grows 11 -> 18 while head stays at 12) [O]. A full drain is [O-neg].

### 3.3 Determinism

Not repeated (owner run-minimisation order). One run, one `timebase-samples.jsonl` (12,661 rows, SHA-256 `592a89cc...` prefix of `harness.json`, uart `621a32d2...` prefixes), no `trace_sha256` in `harness.json` because the run ended on the host guard. Skew 0 at all epochs shows the lockstep determinism of the time base only; run-to-run equality of this flag-on result is [U].

## 4. Findings

1. [O] The model gap of E9407 Q2 is closed behind `cp-link-bell-out`: the CP's `0xBD2380` toggles become 33 AP-visible BELLs, 0 dropped.
2. [O] The CP never sets the P18.3 direction bit (dir `0x0` x24). The BELL stream exists only because the model reads the latch back (assumption [A]).
3. [O] The AP receive head moves past 9 (to 12 at 12.66 s) once the CP bell is wired. [I] the CP doorbell is a necessary input of the second batch.
4. [O] The AP stub's doorbell coalesces: 33 BELLs, 7 P17.4 raises.

## 5. Limits

* One flag-on run, ended by the 900 s host wall guard at guest 12.66 s instead of the 16 s budget (so the 16 s end state of this recipe was not measured). No second flag-on run and no flag-off control (E9395 `m5-c1` stands for the flag-off CP BELL count 0). Repeatability: not repeated (owner run-minimisation order).
* The binary comes from the shared `rc4` tree with other agents' uncommitted edits in the same working tree (pull queue and vmstate work was in flight); the immutable copy and the SHAs above identify what ran.
* GPIO device changes touch the AP's RDATA/trace code path through the new mask field (value unchanged at default).

## 6. Next boundary

* **AP stop point:** the AP's pcie-if/stub stalls at `head=12 tail=18` with `doorbell P17.4 held 200 ms with AP flags still set; dropped`. Decode which AP flag stays set after the batch and what the AP expects from the CP (an AP -> CP ack row, or a different CP -> AP doorbell channel, ch 1 / P18.2, which never toggled in this run) before changing the model [U].
* The paired-pull refusal (5 now) remains the first fail-closed stop on the pull path; the 5 `PCIeDMAC transfer fail` lines are its guest-visible result.
* Run the same recipe with a `--max-wall` above 900 s only if the 16 s end state is needed for a claim, with the reason recorded (not started here).

## 7. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc4
mkdir -p ~/qemu-a6700-build/bins/m5c-5e3ecc38 && cp ~/qemu-a6700-build/rc4/qemu-10.0.0/build/qemu-system-aarch64 ~/qemu-a6700-build/bins/m5c-5e3ecc38/
# E9395 m5-p1 recipe with QBIN=~/qemu-a6700-build/bins/m5c-5e3ecc38/qemu-system-aarch64, rundir artifacts/a6700-boot/m5c-b1,
# machine opts "...,cp-link-bell=on,cp-link-pull=on", and --cp-extra beginning with "--cp-link-bell-out ..."
venv/bin/python -m unittest tests.test_a6700_cp_run -q
```

Processes: one co-sim (slot 5), started and ended through the harness (the runners ended QEMU at the host guard). `ps` afterwards showed no process containing `m5c`.
