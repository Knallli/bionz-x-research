# E9659 - The display-task init sets the OSD-pin sequencer gate from the ee_play config bit and the boot_fact_type; the sequencer starts on ee_play != 0 or boot_fact_type in {4, 8}

- **Frontier id:** F31, row F31-H8 (the content-stall blocker). Decides the trigger-source question left open by E9653/E9655/E9657. Supersedes the working note `artifacts/a6700-boot/analysis/notes/e9659/finding.md`.
- **Date:** 2026-12-09. **Scope:** static work only (typed Ghidra CP servers 8091/8093, read-only). No simulator run, no camera, USB, SD, `/dev/mem`, firmware write, or tracked-file edit beyond this record, the claim map, the annotation ledger and the frontier table.
- **Labels:** [O] observed; [I] inference; [U] unknown.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`; Ghidra address = file offset + `0x108000`. All addresses Ghidra.

## 1. The display-task control block and its init [O]

The display task entry `FUN_006701B4` drives the dispatcher as `FUN_0066E848(&DAT_01fea460, ...)`, so the task control block is the global at **`0x01FEA460`** (the same object the five sub-state-machines of E9657 index). The task calls the init `FUN_0066EB18` (log string `base Init` at `0x19BE44`) once at start.

`FUN_0066EB18` reads a configuration word and unpacks it into five one-bit fields of the control block [O]:

```
iVar5 = FUN_00bccc92(&DAT_0092001c, &local_5c);   // read a config word
DAT_01feb51e =  local_5c[0] & 1;        // bit 0  -> logged "startupsound"  (+0x10BE)
DAT_01feb51d = (local_5c[0] & 3)  >> 1; // bit 1  -> logged "logodisplay"   (+0x10BD)
DAT_01feb51f = (local_5c[0] & 7)  >> 2; // bit 2  -> logged "ee_play"       (+0x10BF)
DAT_01feb51c = (local_5c[0] & 0xf) >> 3; // bit 3 -> logged "panelout"      (+0x10BC)
DAT_01feb520 = (local_5c[0] & 0x1f) >> 4; // bit 4 -> logged "w_power_mode"  (+0x10C0)
```

Each field is then reported through `FUN_0066E798(&DAT_01fea460, 0, code, value, string)` with the matching log string (`startupsound` `0x19BE5C`, `logodisplay` `0x19BE6C`, `ee_play` `0x19BE78`, `panelout` `0x19BE80`, `w_power_mode` `0x19BE8C`).

The init then reads a second value from dataflow queue **`0x92A2482F`** (the queue E9655 already tied to the LiroSeq/Fast-Wake-Up path): `FUN_00559190(0x92A2482F, &local_28, 0x28, 1)`; on success it copies `local_28[0..9]` into `_DAT_01feb580.._DAT_01feb5A4` and sets **`_DAT_01feb588 = local_28[2]`** (+`0x1128`), logged `boot_fact_type` (string `0x19BEDC`); on the failure path `_DAT_01feb588 = 1`.

## 2. The step-5 gate [O]

Step 5 of the dispatcher, `FUN_0019C850` (`VDFDisp::OsdPinSeqStep`), is a three-state machine on the control word `+0x10F8` (0 = gated start, 1 = running, 2 = done). Its start branch (state 0) fires only when:

```
(*(param_1 + 0x10BF) != 0)                       // ee_play config bit,  0x01FEB51F
  || (*(param_1 + 0x1128) == 8 || *(param_1 + 0x1128) == 4)   // boot_fact_type, 0x01FEB588
```

On a pass it runs the OSD-pin sub-steps (`0x19C9A4`, `0x19CCEC`, `0x19D37C`, `0x19D8C4`, `0x19DA4C`) and sets `+0x10F8 = 1`; otherwise it no-ops (`uVar1 = 0x56`). So the OSD-pin sequencer is **not** woken by a queue-message sentinel (E9657's steps 1-4 are sentinel-filtered; step 5 is not) — it is gated by these two internal control words.

## 3. Consequence for F31-H8 [I]

The OSD-pin sequencer — and therefore the chain OSD-pin handshake `0x19D37C` -> queue `0x9080003B` -> hub notifier `0x5686C8` -> `updateFrameBuffer` `0x16A3B8` -> displayed content (E9652) — starts **only when the `ee_play` config bit is set or `boot_fact_type` is 4 or 8**. In the co-sim, if neither condition holds at the display-task init, the OSD-pin sequence never starts and no content is composed: this is a concrete CP-internal gate for the F31-H8 content stall, distinct from the transport and osdTrans paths already cleared (F31-H1/H2).

> **Superseded in part (E9661, 2026-12-09).** The conditional "if neither condition holds" did not occur in this co-sim: the coordinator's offline RAM read (rungs `f085-e81501`/`e9590`) shows `ee_play 0x01FEB51F = 1` and `boot_fact_type 0x01FEB588 = 8` (SnapShotBoot), and the sequencer control word `+0x10F8 = 2` (DONE) — the gate is **open** and the sequence **completed** before epoch 32900. The gate mechanism decoded here stands; only the "gate stays closed on a cold-boot co-sim" consequence is refuted. The F31-H8 stall is the unmodelled per-frame VDF output-change event (E9661), not this startup gate.

## 4. Remaining unknowns [U]

- The config source of the `ee_play` bit is a **persistent settings/backup blob**, not a runtime value: `FUN_00bccc92` -> `FUN_00bcccd0` reads it via `FUN_00bcd466` (a two-level settings index: group = key bits 16+, entry = low bits, 6-byte entries; group `0x92` for key `0x0092001C`, descriptor tables `_DAT_019ca360`/`_DAT_019ca364`), `FUN_00bcd4fc` (size), `FUN_00bcd530` (data), guarded by a `backup_size_err` string. The exact settings-entry layout and runtime value stay [U].
- Whether `+0x10BF` / `+0x1128` are rewritten after init (the init is the identified source; runtime modification is not traced).
- The meaning of `boot_fact_type` values 4 and 8 was [U] here; E9660 establishes them via the ADF boot-type classifier `FUN_00199154`: 1=ColdBoot, 4=HotBoot, 8=SnapShotBoot. So the gate opens on a warm boot (HotBoot/SnapShotBoot), not on ColdBoot.

## 5. Next boundary (static, no run)

The settings/backup-blob source is decoded (group `0x92`, 6-byte entries). The remaining static steps are the exact settings-entry layout and enumerating any post-init writers of `+0x10BF` (`0x01FEB51F`) and `+0x1128` (`0x01FEB588`) via xrefs to `DAT_01fea460`. A confirming run (needs go-ahead) would gate `0x19C850` state-0 entry and the `+0x10BF`/`+0x1128` reads from rung `f142-e80000`.