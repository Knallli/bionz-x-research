# E9362 - F12 head 28 row `0x92840747 len 8 cmd 0x033f` (SYS_GET_SYSTEM_SOUND_ADDRESS): opt-in `cp-adf-svc033f` acks and answers it with a 24-byte reply; the flag-on AP run advances the ring head 28 -> 29, the flag-off control stays at 28

Date: 2026-12-02. Scope: F12 after E9356 (row identity), E9360 (standalone injection) and the boot-state observation of the sound entry (zero). This record adds one default-off opt-in for the row, and runs the flag-off control and the flag-on arm on the AP machine. Observer-free `tools.research.a6700_run`, gates `--stall-after 60 --max-wall 200`.

Decision: the opt-in is built and works on the AP machine. The reply status and payload come from the decoded handler `0x66A68A` and the boot-state observation (labels below). The next stalled data row is a stream of 1504-byte rows to `0x92B4086F`, not a reply-required row; the run stops on UART after the same stall as the control.

Labels: **[O]** observed; **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Inputs and identities

* AP image `artifacts/a6700-boot/emmc-full-live2.img` (E9349 identity) [O, not recomputed].
* Binary `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e9362-svc033f`, SHA-256 `f0039efd61c86dc4e314...` [O], built in `~/qemu-a6700-build/f12/qemu-10.0.0/build` from the working-tree `emulators/qemu-a6700/hw/arm/sony-a6700.c` and the HEAD `sony-a6700-cp.c` (`git show HEAD:`). `strings` finds `cp-adf-svc033f` (2 hits) [O].
* CP image `cp-fw/cpapp-b.bin` (SHA-256 `61b7fe5c...23559`, E9348) [O].
* Base option set: `artifacts/a6700-boot/h28-base-opts.txt` (the E9352 set, which already includes `cp-adf-status-reply=on`, `cp-adf-svc0330=on`, `cp-vdf-timecode=on`, `pcie-rtsta-w1c=on`, `pcie-link-gen3=on`) [O].

## 2. Row contract (decoded, static) [O/I]

* Request: `dst 0x92840747`, `len 8`, bytes `0d 20 3f 03 08 00 01 80` = `{u16 0x200d, u16 0x033f, u16 0x0008, u16 0x8001}` (E9356 section 2 and the AP wrapper `0x035B3B88`) [O].
* CP handler `0x66A68A` (E9356 section 3): key `0x00FA01A0` -> index `0x12` -> pointer `0x01A1463F`; status `r6 = 0` on success. The reply builder `0x66A70C` sends a 32-byte message: header `0x820A2004`, length `0x18`, then a 24-byte body `{u64 payload @+0, u32 status @+8, zeros @+12..+23}` (E9362 decode, section 2 of the notes) [O].
* AP consumer `regist_beep_signals_i` (`0x0332C68C`, appFw): status word at `out+0` must be 0; the 8-byte payload at `out+8` is the uint64 beep-signal address (`regist_beep_signals(id, addr)` at `0x0332B710`). Non-zero status leaves the register path [O].
* Reply payload value: the lookup at `0x01A1463F` reads 8 bytes. A boot-state observer read of the standalone CP (run `f12-cp-ram2`, `--dump-klog --dump-after 60`, one HMP `pmemsave`) finds `00 00 00 00 00 00 00 00` at `0x01A1463F` [O]. The reply payload is therefore 8 zero bytes in the standalone boot state [I]. Boot-state independence is an assumption [A]: the AP's sound-data load could change the entry, and the run does not test that.

## 3. Change: `cp-adf-svc033f` (default off, fail-closed)

* Machine property `cp-adf-svc033f` (default off), requires `cp-adf-status-reply=on`, stage 3 only.
* Matcher `a6700_cp_svc033f_is_request`: `len == 8`, `rawlen >= 8`, `w[0] == 0x033F200D`, `w[1] == 0x80010008`. Any other row on `0x92840747` whose cmd field is `0x033f` is refused (`why` string names the decoded row). Bound 8 acks [A].
* Reply `a6700_cp_svc033f_build_reply`: 24 bytes, zero, status `u32 0` at `+8` (`stl_le_p`). Reply `len 24` (`0x18`, the builder header length) [O]. The reply qid is the request `src` (scoped one-shot qid, as the `0x0330` opt-in) [I].
* Ack and publish branches `A6700_CP_ACT_SVC033F` mirror `A6700_CP_ACT_SVC0330` (ack log, replied log with the status at `+8`).
* Nothing else changed. Flag off: the row keeps the generic refusal (the same code path as before the change).

## 4. Runs [O]

| run dir (`artifacts/a6700-boot/`) | machine options | verdict | ring at end (shadow head / tail) | 0x033f row |
| --- | --- | --- | --- | --- |
| `f12-e9362-off` (control) | `h28-base-opts.txt` | stall at 148.9 s wall, no UART for 60 s | head 28, tail 27 | refused (generic), same as E9354/E9360 |
| `f12-e9362-on` | base + `cp-adf-svc033f=on` | stall at 149.3 s wall, no UART for 60 s | head 29, tail 28 | acked (acks 1/8), replied once: `message 24 bytes {payload +0..7 zero, status +8=0} to qid 0x81CF61CD` |

Findings:

1. [O] The flag-on arm acks the 0x033f row and publishes the 24-byte reply; the shadow head moves 28 -> 29 (`ring tail 35, msgs 35`). The control stays at 28. The head gain is the one observed effect.
2. [O] The rows that follow in both arms: `0x92B4086F len 1504` (src `0x00A1E057`, ch 0 mode 0 at indices 25..27 in the control, 26..27 in flag-on). These are data stream rows to a non-reply queue. Their consumer is not decoded [U]. This is the open CP-side data path noted in E9352 section 10.2.
3. [O] Both arms stop on the same UART gate (no UART byte for 60 s after about 149 s wall, guest time 168.44 s). This is a gate, not a boot milestone [O-neg] (E9343).
4. [O] Earlier rows (0x909C015B cmd 0x0101, 0x909A015A cmd 0x0109, 0x92840747 cmd 0x0161, 0x90040193 cmd `imaging completion`) are answered by the existing opt-ins in both arms, as in E9348/E9352 (identical reply lines in both control and flag-on logs).

## 5. Limits

* [A] Boot-state independence of the payload (the entry is zero in the standalone run; the AP run did not dump RAM, so the payload actually used by the AP run is not observed).
* [I] Reply length 24 and the status at `+8` follow from the builder header and the AP consumer's `out+8` layout. The AP-side length check inside the receive primitive is not decoded [U].
* [U] The consumer of the `0x92B4086F` stream (1504-byte rows, src `0x00A1E057`): its CP queue and the display/GPS sink are not decoded. The row is not reply-required in the arrivals list.
* Repeatability: one control and one flag-on run, the same binary, the same options except the one property.

## 6. Next boundary

1. Decode the `0x92B4086F` 1504-byte stream: the CP queue, the consumer task, and whether a reply is required (the display ring or GPS sink). Use the existing log-only `ap-send-trace-dst` on that destination.
2. Only then the next reply-required row, using the same method (CP handler, AP consumer, boot-state or image bytes, exact-match opt-in).

## Commands

```text
QBIN=artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e9362-svc033f A6700_EMMC=artifacts/a6700-boot/emmc-full-live2.img venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/f12-e9362-off --machine-opts "<h28-base-opts.txt>" --stall-after 60 --max-wall 200 --keep-big-logs
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/f12-e9362-on --machine-opts "<h28-base-opts.txt>,cp-adf-svc033f=on" --stall-after 60 --max-wall 200 --keep-big-logs
```
