# E9660 — The CP boot type is an ADF classification (1=ColdBoot, 4=HotBoot, 8=SnapShotBoot), and the display-task OSD-pin gate opens on HotBoot/SnapShotBoot

Date: 2026-12-09. Program: `cpapp-b.bin` (ILCE-6700 CP firmware). Static, offline only.
Supersedes/relates: refines the E9659 remaining-unknown about the meaning of
`boot_fact_type` values 4 and 8.

## 1. Observation [O]

`FUN_00199154` (size 212, single caller `FUN_00668E06`) receives a message from the
shared queue `0x92A2482F` and classifies its third word as the boot type:

```c
iVar1 = FUN_00559190(0x92a2482f, &local_1c, 0x28, 1);   // receive
...
iVar1 = local_1c[2];                                    // boot type word
FUN_0055928c(0x92a2482f);
if (iVar1 == 8) { FUN_0067acc0("ADF SnapShotBoot %x %x", 2, 8); ... }
if (iVar1 == 4) { FUN_0067acc0("ADF HotBoot %x %x",     1, 4); ... }
if (iVar1 == 1) { FUN_0067acc0("ADF ColdBoot %x %x",    0, 1); ... }
else            { FUN_0067acc0("ADF GetBootType err %x %x", 0, iVar1); }
...
FUN_0066a176(uVar2, 0x2000c000, uVar3, uVar4, iVar1);   // act on the boot type
```

The boot-type values and their names are therefore fixed by the binary:

| value | boot type | log string |
|-------|-----------|------------|
| 1 | ColdBoot | `ADF ColdBoot` (`0x19925C`) |
| 4 | HotBoot | `ADF HotBoot` (`0x199244`) |
| 8 | SnapShotBoot | `ADF SnapShotBoot` (`0x199228`) |

`ADF` is the subsystem prefix used for these boot-type messages (the same `ADF`
prefix appears on the queue-`0x90580465` message in E9658).

## 2. Link to the display-task OSD-pin gate [O]

This is the **same word** the display-task init reads: `FUN_0066EB18` (E9659) receives
from queue `0x92A2482F` and stores `local_28[2]` (word index 2) as `boot_fact_type`
(`+0x1128`, `0x01FEB588`). The OSD-pin sequencer gate (step 5, `0x19C850`) starts when
`ee_play != 0` **OR** `boot_fact_type ∈ {4, 8}`.

Substituting the ADF classification: the gate opens when the boot type is
**HotBoot (4)** or **SnapShotBoot (8)**, and stays closed on **ColdBoot (1)** unless the
`ee_play` config bit (settings/backup blob, E9659) is set.

## 3. Inference [I]

- The OSD-pin sequencer — and therefore the displayed-content chain it feeds
  (hub notifier `0x5686C8` -> `updateFrameBuffer` `0x16A3B8`, E9652) — is only started
  on a **warm** boot path (HotBoot / SnapShotBoot), not on a cold boot. On a cold boot
  the CP deliberately does not replay the OSD-pin/display content unless `ee_play` is set.
- This is consistent with the F31-H8 content stall: a cold-boot co-sim with `ee_play`
  unset would never start the OSD-pin sequence, matching the observed absence of composed
  content. The gate is a boot-mode discriminator, not a transport or rendering fault.

> **Superseded in part (E9661, 2026-12-09).** The co-sim is not a cold boot with `ee_play`
> unset: the coordinator's offline RAM read (rungs `f085-e81501`/`e9590`) shows `ee_play
> 0x01FEB51F = 1` and `boot_fact_type 0x01FEB588 = 8` (SnapShotBoot), with the sequencer
> control word `+0x10F8 = 2` (DONE). The gate is **open** and the OSD-pin sequence ran to
> completion; the "cold-boot co-sim never starts the sequence" reading is refuted for this
> co-sim. The boot-type classification (1/4/8) and the gate mechanism stand. The F31-H8 stall
> is the unmodelled per-frame VDF output-change event (E9661), not the boot-mode gate.

## 4. What is NOT known / next boundary [U]

- The **producer** of the boot-type message on queue `0x92A2482F` (who posts word[2]) is
  not identified; `FUN_00199154` and the display init are both consumers. The boot type
  is presumably set by the boot/factory flow before the display-task init runs.
- What `FUN_0066a176` / `FUN_00669F2E` do with the classified boot type (the post-classify
  action) is not decoded here.
- Confirming the gate behaviour needs a run: a cold-boot vs hot-boot comparison from rung
  `f142-e80000`, reading `+0x10BF`/`+0x1128` and the `0x19C850` state-0 entry.

## 5. Provenance

- Static decode of `FUN_00199154`, `FUN_0066EB18` (E9659), and the queue `0x92A2482F`
  consumers via Ghidra MCP (`a6700-cp`, read-only). No emulator run, no camera access.
- Claim C9316. Frontier F31-H8 owner_note updated.