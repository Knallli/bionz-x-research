# ILCE-6700 CP simulator — next-session handoff (post-registration backlog)

This is a handoff, not a result. The technical contracts are numbered evidence
E9230–E9339 (E9339 is the newest a6700-CP record on disk for F12, dated 2026-12-01, the static decode of the head-27 0x0330 sender; E9338 is the record before it; E9336 is the record before it, dated 2026-12-01; E9333 is before that, dated 2026-12-01; E9332 is before that; E9321 belongs to a
strmap record; E9327 is the static send-sequence record). E9323 adds exact pairs for the head-43 0x4037 and head-44 0x4023 rows. E9326 adds the
third exact 0x4037 pair (head 47). E9328 decodes the pid 0x4084 sender (send-only, AE-lock mode w2) and adds
exact pairs for its rows at head 49 and 50 (default-off `cp-adf-img4084`); the boot now stops at head 51, a
pid 0x40fb row whose w2 caller is not decoded (see E9328 sections 4 and 7). E9332 pins the 0x40fb row at head 51 (default-off `cp-adf-img40fb`, w2 = caller field `*(this+0x1c0)`, observed 0), exact pairs C and D for the 0x4084 rows at heads 52 and 53, and stops at head 54: pid 0x40fb w1 0x8000001a w2 0 (E9332 sections 5 and 7). E9333 acks that row as exact pair E (binary e10f-img40fb54) and stops at head 55: a pid 0x4028 len-16 iris-drive row (w1 0x8000001b), refused and not acked (E9333 sections 5 and 9). E9336 decodes the iris sender as send-only (FUN_035f5f78, NULL reply), acks that row as exact pair B under `cp-adf-img4028` (binary e10g-img4028b), and stops at head 56 on a `0x909A015A` cp-seq row (len 12, w0 0x01272500), refused and not decoded (E9336 sections 3, 6 and 12). The run receipts are E9218–E9229 and the boot lines cited inside E9245–E9322. [`README.md`](README.md) is the
navigation index.

## HANDOFF (E9339): F12 resumes at the second-lap head 27

- **Decoded (E9339).** The `0x0330` `adf_set_volume` sender (ELF `0x34b2604`) is a verified blocking RPC: a non-NULL 12-byte reply buffer, an unbounded wait (`0x176b500`, timeout -1) on the scoped reply qid, and status `u32[+0x08]` mapped by `0x34aada8` with `0` = success. The CP handler for `0x0330` is **not** located in `cpapp-b.bin` (no volume or codec strings, no byte or immediate match), so the reply status is undecided. No ACK was added and no run was made. Do not send a zero reply.
- **Next.** Locate the CP-side `0x0330` handler (Ghidra `a6700-cp` on 8091, or the cmd dispatch of the ADF family) and decide whether its status is a deterministic `0` independent of codec or DSP state. Only then add a default-off exact opt-in. Otherwise stop at head 27. Record: [E9339](evidence/9339-a6700-svc92840747-cmd-0330-set-volume-reply-contract.md).

## Previous handoff (E9338)

- **Done.** The head-56 `0x909A015A` cmd `0x0127` row is send-only (sender `FUN_035b45cc` -> `FUN_035ac8e8`, no wait; thread B takes only cmds 0x8123/0x8124 as completions). It is acked as an ACK-only row behind the default-off `cp-adf-svc909a-0127` (binary `e10h-svc0127`, run r31-on: head 56 -> 57). The same binary with the flag off stops at head 56 (r32-ctl).
- **Stop.** The ring has 62 slots; the run wraps and stops at head 27 (second lap) on a `0x92840747` cmd `0x0330` row (len 10, src `0x81cf61d0`, `adf_set_volume`, WAIT with a 12-byte reply per the decode table). It is refused and **not acked**.
- **Next.** Decode the `0x0330` sender (ELF `0x34b2604`, Ghidra `0x35b2604`) read-only in `a6700-appfw-full` and record its reply contract. Ack only if send-only; otherwise record the reply contract (12 bytes to the request src, status at `+0x08`, CP volume state undecided) and stop. Do not send a zero reply to a reply-required row.
- **Caveat.** The receipt binary `e10h` still carries the E9337 wording in its description string (the ID was renamed to E9338 in source after the run); the logic is unchanged. See E9338 section 3.
- Record: [E9338](evidence/9338-a6700-svc909a-cmd-0127-send-only-ack.md).

## Repository state

| Item | Value |
| --- | --- |
| Branch | `main`. The `feat/a6700-cp-sim-e9245` branch no longer exists, locally or on a remote |
| Commit | the E9245–E9315 records are on `main` (E9297 at `0080016a`, E9315 at `bbba746b`) |
| Map | newest registered record E9316; evidence span E9201-E9202, E9205-E9316 (`docs/map/sources/qemu-a6700.toml`) |
| Full suite | **green.** Newest green receipt: `artifacts/a6700-boot/analysis/full-suite-e9304-dev-rerun.log`, `Ran 4537 tests`, `OK (skipped=500)`. The log does not record its interpreter. The earlier red run `full-suite-e9304-dev.log` (`FAILED (failures=1, skipped=500)`) is kept as history. The E9297 receipt is `full-suite-e9297-green.log` (`Ran 4053 tests`, `OK (skipped=431)`) |
| QEMU snapshots | `artifacts/a6700-boot/qemu-snapshots/`. Each receipt pins its binary hash in its own record |

`artifacts/` is git-ignored. The run directories and snapshots on this host are the
receipts.

## Resolved: stale heartbeat pin

- `tests/test_a6700_cp_dmatx.py:339` (`test_heartbeat_suffix_is_flag_gated`) asserted
  the heartbeat format ends `imgset, dmatx);`, which predated E9275's `adfstatus`
  field in `emulators/qemu-a6700/hw/arm/sony-a6700.c:7282`. The pin now reads
  `imgset, adfstatus, dmatx);`. The green run above includes it.

## Ranked next steps (E9316 frontier)

Since the E9297 handoff: F24 is closed (ST5–ST7, E9298). F23 advanced (the
`cp-rdcl0-groups=N` family is measured, E9299). F12 advanced (the ADF rows through
`0x90040193` pid `0x4037`, E9304–E9314). F25 advanced (the preload run, E9315; its
observer-free run to 20 s and 90 s, E9316; to 180 s and 300 s, E9342). The ranking below is the handoff order.

1. **F25 next boundary after E9342.** E9342 runs the same configuration observer-free to 180 s
   and 300 s: gate `0x17AF0D8` = 1, no `CAM_INIT` marker, no boot-time line after the
   `ADAM_BOOT` end line, the same 64 UNMAPPED lines as E9316. The blocker after `ADAM_BOOT` end is
   not located (no PC sampler; an observer run needs its own go-ahead). Earlier text, kept for
   reference: the E9315 configuration run observer-free keeps gate
   `0x17AF0D8` = 1 through 90 s and reaches the `ADAM_BOOT` end line, but no `CAM_INIT`
   marker appears (absence through 90 s is not proof it never completes). Next: a longer
   bound (180–300 s) or a guest-owned end condition (a data abort after the `0x7B` check, or The E9315 configuration run observer-free keeps gate
   `0x17AF0D8` = 1 through 90 s and reaches the `ADAM_BOOT` end line, but no `CAM_INIT`
   marker appears (absence through 90 s is not proof it never completes). Next: a longer
   bound (180–300 s) or a guest-owned end condition (a data abort after the `0x7B` check, or
   the first post-check `IdtTopSetStateCommand` that reads gate `0x17AF0D8`). The dump-then-quit
   window is not an execution stop. The E9315 control (no preload) stays gate 0 with a zero page.
2. **F12 decode and framebuffer tap.** Decode `0x90030001` pid `0x4022` (len 32,
   w2 `0x01400000`), the len-12 pid `0x4023` behind it, and the meaning of the third
   `0x403d` value `0x0b`; the head freezes at 39 in `run-9314-on-b`. Then add the F20
   framebuffer tap (designed in E9253, not implemented) and run its A2 control: the tap
   hash is compared with an independent same-run `pmemsave`, which settles E9216
   section 7. Stop on the generic head-freeze watcher, never on a blanket timeout (H21).
3. **F28 control run first.** Run a PC known to execute at boot to show that `-dfilter`
   emits Trace lines before any reading of the OSD completion path (R2/R3). No completion
   contract until the done source of the port GO bit is decoded; the `a6700-f2`
   catch-all stays the default. The VFX control run needs a go-ahead.
4. **F17 two-side link run.** A real `--side both` run on a host with at least 8 GiB
   free, or with reduced machine RAM: the E9255 refusal was 6.02 GiB of guest RAM against
   5.59 GiB reclaimable. Keep the CP guest alive past the first AP bank-A publish, then
   record the relocated WRITE, the CP `READ_RESP` and the lockstep ack.

Still open, not ranked here: F26 DWC3 M2 needs a diagnostic go-ahead (`-d unimp` plus a
read trace changes the observer); F27 needs the `Backup_read_multi` decode and the
root-`0x20` stand-in record; F23 continues the W1–W25 windows from the `0xF3820000`
census. Do not start M2 before the go-ahead.

## Known limits to keep visible

- The map's `deep_reviewed` list (`docs/map/sources/qemu-a6700.toml`) covers E9205–E9244,
  E9259, E9290–E9304 and E9308–E9316. E9245–E9258, E9260–E9289 and E9305–E9307 were
  registered from their opening, result and correction passages only. An earlier revision
  of the map comment claimed full reads for E9245–E9260; that claim is withdrawn.
- The E9295 WRITE frames show that the link received them. They do not show AP
  acceptance or ordering (H20).
- The E9293 bit-5 set and clear writes are not logged, so bit 5 latching is `[U]`.
- The eMMC CID value and the rm2 root binding are simulator stand-ins `[A]`, not
  hardware evidence.
- The VFX completion source has no receipt; the earlier 'blocked on VFX' claim
  (E9286) is not backed by a run (E9290 section 3.3).
- The `sabin/idt_cam.bin` preload is loaded from the pinned `/system` file, not a CP
  store. It is an AP/loader input and the E9315 result holds only for that input.

## Reproduce the current CP state

Use a fresh run directory. Exact flags and hashes are in each record: E9315 (the preload
run and its no-preload control), E9295 (the link bell run with `--cp-link`), E9291 (the
RdcL0 census order), E9297 (the CAM_INIT static check). The expected fail-closed stop with
the E9281 flag set and no `cp-rdcl0-groups` is `0xF3410158` at PC `0x0076CA86` (the RdcL0
group, not an AIF block).

## Session hygiene

- One QEMU-owning agent per gdb port; the CP runner uses no gdbstub.
- Read `docs/A6700_SESSION_SETUP.md` §2.7/§3 before Ghidra or QEMU work, and
  `docs/A6700_ADDRESS_MAP.md` for address conversions.
- Ghidra: shared `/cp/cpapp-b.bin` on 8089 (`ARM:LE:32:v7`, base `0x108000`);
  AArch64 loaders on 8092; the appFw bridge on 8090; the av-cam v2 program has its own
  read-only bridge.
- Preserve failed receipts. No camera, USB, SD or host `/dev/mem` access in ordinary
  simulator work.
