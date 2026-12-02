# E9414 - ILCE-6700 M0 PROBE (opt-in contract E9362, not a fidelity claim): with the `cp-adf-svc033f` zero reply on, the 0x033f row is answered and consumed by the AP, but the frame-loop thread stays blocked in the same `std::function` handler; the CP ring head stops at 29 on the unanswered row `0x92840747 cmd 0x0142`

Date: 2026-12-02. Scope: one labelled PROBE. Question: with the E9362 opt-in answering `0x033f` (reply 24 bytes, zero payload, status 0), does `model::sequence_boot::run_i` continue, and does the frame loop leave the handler it blocked in (E9404, E9405) and reach iteration-4 L5/L6, a second redraw `FUN_01a0bb94` and more scanout draws? The reply is a zero-payload stand-in under the E9362 contract (E9407 Q1: the real CP reply payload is the 8 bytes at CP RAM `0x01a1463f`, status 0 or `0xefff`); it is not a verified firmware reply. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Answer

1. **[O] The `0x033f` row is answered and the AP consumes the reply.** `peer ack ... dst=0x92840747 len=8 src=0x81cf61d1 w0=0x033f200d` (ring head 28 -> 29), `replied svc 0x92840747 cmd 0x033f ... 24 bytes {payload +0..7 zero, status +8=0}`, then `absorbed AP receive-ack ... msg buffer 2 dst=0x81cf61d1 delivery status 0, payload pulled=1; retired` (model.log lines 375-382).
2. **[O] The AP sends more rows after it** (ring idx 29..39): `0x92840747` cmds `0x0142` (src `0x81cf6194`), `0x015a` (src `0x81cf6194`), `0x0145` (len 24, src `0x81cf61cd`), `0x011b` (src `0x81cf61cd`), `0x0160` (src `0x81cf6194`), `0x0165` (src `0x81cf61cd`), `0x0329` (len 40, src `0x81cf61d0`), `0x9059000e` len 40 (src `0x81cf61cd`), `0x912503d0` len 8 (src `0x811d61cf`), and the `0x92b4086f` len 1504 stream (src `0x00a1e057`). [I] The AP progressed past the 0x033f wait; which thread sent them is not decoded [U] (three different reply qids, so more than one sender is possible).
3. **[O] Ring head stops at 29** (heartbeats t=30 s..85 s: `shadow head=29`, `acks 153`, `msgs 35`, `refused 4 -> 54`, rising only with the tail). First refused head row: `cp-seq TRIPWIRE ... head=29 dst=0x92840747 len=10 src=0x81cf6194 w0=0x0142200d w1=0x8001000a` (payload byte 8 = `01`), reason: not the modelled `adf_set_hdmi_format 0x032f` row. [U] Whether `0x0142` is reply-required (the sender is not decoded; `src` is a dynamic reply qid like the E9362 neighbours, which proves nothing).
4. **[O-neg] The frame loop does NOT leave the handler.** In the loaded run (relative plugin icounts) the last gate hit of the loop thread is `X_027cde0c` (second `std::function` call) at 39,750,758; `X_0371abd4` (profile END) has 1 hit against 2 `X_0371a9d4`, `X_03718078` 2; no gate on the path fires again until the budget end at relative icount about 1.73 G (about 33 s guest later). Same stop as E9405. L5 3 hits (last 39,639,670), L6 3, L3 3, D1 3, D2 2: no iteration-4 L5/L6 reached beyond what E9405 saw, no second redraw (`G8_redraw` 1 hit).
5. **[O] Scanout: 1 draw, clear, all-zero.** `summary.json scanout`: `draws_logged 1`, `clear_draws 1`, `non_clear_draws 0`, `content_frame_reached false`; draw #1 `fill16 op=0xe1 640x480 dst=0x38fb4100`, sha256 `34c69899...`, `nonzero_pixels 0`, at guest 27,421,521,774 ns. The frame PNG/raw in `scanout/` is that all-zero frame (no content to dump; no extra tool run).
6. **[I] Consequence:** the `0x033f` reply is not (or not the only) wait of the frame-loop handler; E9405's reading that the two stops are separate is supported. The frame-loop handler's wait object remains [U]. The CP-side stop moved from head 28 to head 29 (`0x0142`).

## 2. Identities and method

| Item | Value |
| --- | --- |
| QEMU | `~/qemu-a6700-build/bins/snap-4c61eada/qemu-system-aarch64` (copy of the private `snap` build, E9396), SHA-256 `4c61eada25d3b5e1c3233a67982aaf285ed3270f293f05e2a3d8d266ee95b02a`; `cp-adf-svc033f` present in the binary (`strings`) |
| Plugin | **Deviation:** the runner resolved the flat `artifacts/a6700-boot/plugins/libpc_gate_trace.dylib`, SHA-256 `d7704c8230007654f97a63213a90d50044104bcfaa5cc6678c19d00448533914` (summary `pc_gates.plugin_sha256`), NOT the snap-build plugin `plugins/snap/libpc_gate_trace.dylib` `0cec30cb...`: `build_id_of` returns `shared` for `~/qemu-a6700-build/bins/<id>/qemu-system-aarch64` paths, so the copy I placed in `plugins/snap-4c61eada/` was never looked up. The three ladder rungs and the probe all used the same flat plugin (the manifests record it, identity matched on load), so the run chain is self-consistent. It loaded and produced gate hits equal in pattern to E9405, but it is not the plugin built with `4c61eada` [U for any effect on TB slicing under icount]. Not rerun (run-minimization order); a rerun needs `--pc-gate-plugin plugins/snap-4c61eada/libpc_gate_trace.dylib` on a rebuilt ladder. |
| Machine options | `artifacts/a6700-boot/h28-033f-opts.txt` (SHA-256 `42531269...`) = `h28-base-opts.txt` + `,cp-adf-svc033f=on` |
| Gate file | `artifacts/a6700-boot/gates/e9414_gates.txt` (SHA-256 `b7096ecd...`): union of `m0_g8`, `m0_g8b`, `m0_g8c`, `m0_g9b` (56 unique names, first wins); the rung was built with `e9401_appfw_gates.txt` (`63261a57...`); the manifest does not compare gate files [A: no guest effect] |
| appFw / eMMC | appFw `e65fd595...` (ILCE-6700 2.00); `emmc-full-live2.img`, fresh qcow2 clone per run |
| Snapshot used | NEW ladder `ap-033f` (`artifacts/a6700-boot/ladder-033f.toml` `3cb4f4ae...`, `snapshots/ap-033f/`), rung `first-screen-G7b`, identity sha256 `54da5e4c...`; the existing `ap-boot` rungs were not touched. Reason for a new ladder: the identity compares machine options strictly and the cp-stub flag lives in the saved device struct, so the opt-in cannot be set after load. Built cold from `boot-uart` through `appfw-G1` to `first-screen-G7b` (one build run chain, log `artifacts/a6700-boot/ladder-033f-build.log`). |
| Probe run | `artifacts/a6700-boot/e9414-r1`, loaded at guest 27,362,240,030 ns / icount 13,522,034,173, runctl budget 60 s counted from the load (end guest 87,362,240,030 ns, verdict `budget`, wall 34.6 s) |

Observer-free: plugin gates only, no gdbstub, no single-stepping, no HMP.

Command:

```text
QBIN=~/qemu-a6700-build/bins/snap-4c61eada/qemu-system-aarch64 A6700_EMMC=artifacts/a6700-boot/emmc-full-live2.img \
  venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-033f.toml build
venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/e9414-r1 --runctl \
  --snapshot-dir artifacts/a6700-boot/snapshots/ap-033f --load-snapshot first-screen-G7b \
  --machine-opts "$(cat artifacts/a6700-boot/h28-033f-opts.txt)" --gates artifacts/a6700-boot/gates/e9414_gates.txt \
  --scanout --scanout-png --budget 60 --log-level summary --max-wall 3600
```

## 3. Gate table versus E9404/E9405 (loaded run: hits count from the load point only)

| Gate | E9405 (cold, whole run) | E9414 (from G7b load) | Note |
| --- | --- | --- | --- |
| D2 `027d20b0` | 2 | 2 | equal |
| D1 `027d1584` | 3 | 3 | equal |
| `X_027cde28` / `X_0371a9d4` / `X_027cde0c` | 2 / 2 / 2 | 2 / 2 / 2 | equal; last gate of the thread `X_027cde0c` |
| `X_0371abd4` (profile END) | 1 | 1 | second call never completes (unchanged) |
| `X_03718078` | 2 | 2 | equal |
| L3 `01a0c6e0` | 4 | 3 | cold count includes one pre-G7b hit [I] |
| L5 / L6 | not tabled in E9405 | 3 / 3 | last 39.64 M relative |
| `G8_redraw` | 1 | 1 | no second redraw |
| `G1`, `G3`..`G7b` | all hit cold | 0 | all before the load point, as expected |
| GPE | one clear draw | `CMF doorbell <- 0x1` x2, `draw #1 fill16 op=0xe1 640x480 dst=0x38fb4100` | model.log lines 6-10 |

## 4. Limits

- [A] The zero payload is a stand-in (E9362 contract; E9407: the real payload is CP RAM `0x01a1463f`, 8 bytes, status 0/`0xefff`). The AP consumer `regist_beep_signals_i` accepted it (no refusal observed); what it did with address 0 is not decoded [U].
- [U] Order of the 0x033f reply against the frame-loop block in time: model.log has no timestamps. The reply is published by the 30 s heartbeat (2.6 s after load) and stays pending-free until the end; the loop stays blocked for about 33 s guest after it, so the reply did not release it [O-neg].
- [U] `event_detail.guest_ns` of the new rung's G7b manifest (22.44 s) differs from the stop time (27.36 s, equal to the `ap-boot` rung); cause not analysed. It does not change the load point used.
- Not repeated (owner run-minimization order): one probe run, no control re-run, no second seed. The flag-off control is E9404/E9405 (blocked at the same gates).
- Plugin deviation: section 2. No tooling failure, no rerun. QEMU of this agent: none left (ps check in the final report).

## 5. Next boundary

1. CP side: decode the sender and reply contract of the `0x0142` row (`0x92840747`, src `0x81cf6194`, `w1=0x8001000a`, payload `01`) in `run_i`; then `0x015a`, `0x0145`, `0x011b`, `0x0160`, `0x0165`, `0x0329`. No opt-in may answer these until the CP handler status is decided (AGENTS section 3).
2. Frame loop: the handler wait object is still [U]; it needs the observer read of `*(x0+0x18)` at the second `FUN_027cde0c` hit (E9405 next step), from this `ap-033f` rung so the opt-in history matches.
