# E9376 - ILCE-6700 F17: opt-in cp-link-bell wires the AP pcie-if GPIO doorbell to the link; 36 doorbells, 36 CP INTID 290 bells, 35 WRITEs

Date: 2026-12-02/03. Scope: why the AP never rang the CP bell (E9361). Commit `0af515a1`. Labels: **[O]** observed; **[I]** inference; **[A]** assumption; **[U]** unknown. Handoff: `artifacts/a6700-boot/analysis/notes/f17/2026-12-02_handoff.md`.

## 1. Correction of E9361 [O]
"The AP never rings the bell" was an emulator gap: the AP model never connected the GPIO out lines to the link (`ops->bell` had no caller), and P18 direction stayed 0 so RDATA read the external input (0) and the driver always issued SET, never a toggle. The firmware (pcie-if.ko `pcieif_send_thread`, then `pcieif_set_interrupt` at `0x3e20`: read P18.9 (ch0) / P18.8 (ch1), write the inverse via SET `+0x44` / CLR `+0x48`) gates the toggle on nothing but the send thread running.

## 2. Change [A]/[I]
Opt-in `cp-link-bell=on` (needs `cp-link`): every P18.9/P18.8 level change sends one BELL (ch0/ch1); frames are dropped and counted while the peer is not ready. [A] P18.8/9 RDATA returns the latch (the driver is a toggle protocol only if so). [I] The pin-to-INTID 290/289 wire is not declared by any image. Log-only: first 24 P18.8/9 latch writes.

## 3. Run `c9376f` (private binary, host timebase, timing [U]) [O]
`a6700_link_harness artifacts/a6700-boot/c9376f --side both --peer protocol --qemu-timeout 420 --machine-opts "<AP opts>,cp-link-bell=on" --cp-extra "--mmio-stop off --cp-ospi-model --cp-ospi-flash <abs nor_flash.bin> --cp-dram-window --stall-after 240 --max-wall 400"`. Result: 36 AP doorbells, 36 BELL frames, CP log 36 x "BELL ch 0 -> INTID 290", 35 WRITEs applied, harness 12/12. Rowcheck identities are n/o (`ap-send-trace` needs cp-peer, incompatible with cp-link); CP READ_REQ 0, replies 0, no handler samples (no pc-sample). Earlier runs: `c9376b` (gate too short, 0 WRITEs), `c9376c` (1 bell, SET-only), `c9376e` (latch trace proves repeated SET 0x200).

## 4. Limits
No flag-off control on the final binary (the E9361 run is the behavioural control, 0 BELL). INTID 290 acknowledgement and the handler entry are unverified. M1 lockstep not used.

## 5. Next
Rerun the c9376f recipe with complete CP inputs (overlay backup and `idt_cam.bin` preload, see E9372), `--timebase lockstep`, `--cp-pc-sample`; check the INTID 290 handler `0xBD2330` and READ_REQ; flag-off control.
