# E9322 - the `0x90030001` pid `0x4023` len-12 sender is FUN_03600608 (send-only, NULL reply); the opt-in `cp-adf-img4023` consumes that row, and the boot freezes at the next row (a `0x90040193` pid `0x4037` row)

Date: 2026-12-01. Scope: frontier F12 after E9320 and E9317. Read-only Ghidra calls on the
`appFw.so` program already open in the MCP bridge (`AARCH64:LE:64:v8A`, image base `0x00100000`,
`variant_ambiguous` reported for the decodes, see section 6), one read-only byte scan of the
`appFw.so` file on disk, a source change to `sony-a6700.c` (default off), a new QEMU binary, and
three observer-free `tools.research.a6700_run` runs (one control, two flag-on). No camera, USB,
SD, `/dev/mem`, service mode, firmware write, or Ghidra write call. Not pushed.

Labels: **[O]** observed (a Ghidra return, a scan hit, a model.log line, a hash); **[I]** inference
from [O]; **[A]** assumption; **[U]** unknown. The E-ID of this record is E9322: E9321 is already
on disk as the strmap agent's record, so the file names `e9321-*` and `r9321-*` used during the
work keep the old run label and are not a second E-ID.

## 1. Question

1. Which function sends the `0x90030001` pid `0x4023` len-12 row (E9320 section 6)? Send-only
   (NULL reply buffer) or reply?
2. If send-only and consistent with the wire shape, does an ACK-only opt-in row consume it, and
   what is the next honest boundary?

## 2. Sender (read-only Ghidra, [O])

* The E9320 scan targets are unchanged; a byte scan of the on-disk `appFw.so`
  (`artifacts/a6700-boot/analysis/usr_full/lib/appFw.so`, 89,027,992 B, VA = file offset + 0x100000)
  found the `movz w,#0x4023` immediate (`0x52880460 | rd`) at five sites: `0x01995ca0` (the id
  table, E9320), `0x01eea220`, `0x0207936c`, `0x035f2e18` (E9320: in the aggregate builder
  `FUN_035f2680`) and `0x03600630`. The 0x40230005 header is not stored as a literal word and no
  `movk ... lsl #16` form exists (scan script `artifacts/a6700-boot/analysis/e9321-4023-sender/scan_imm.py`,
  `scan_hw1.py`; the directory name keeps the run label). Hence the header is composed at run time.
* `0x03600630` is inside **`FUN_03600608`** (size 132, one caller `FUN_035995c4`, size 64, four
  callers `FUN_033226ac`, `FUN_03322728`, `FUN_03548c08`, `FUN_0356b744`). Its decompile [O]:
  ```
  auStack_8[0] = 0;
  _local_10 = CONCAT44(*param_1, 0x40230005);
  FUN_035d8600(param_1[1], param_1[2], param_1[3], param_1[4], &local_10);
  FUN_0371766c(local_10._2_2_, auStack_8, 4);      // = 0x4023, 4-byte record
  FUN_035f2360(0x90030001, &local_10, 0xc, 0, 0, 0); // send, len 12, NULL reply
  *param_2 = 0;
  ```
* `FUN_035d8600` [O] is the `set_af_mode_i` body builder: the focus-mode `switch` stores mode
  `3` at `body+8` for `param_1 == 2` and `param_3 == 0`, and `body+10` is the flag from `param_2`.
  This gives `w2 = 0x00000003` (mode 3 in the low byte). The `w1 = 0x8000000d` word is the hi word of
  `CONCAT44`, i.e. `*param_1`, supplied by the caller [O]. [I] `param_1[1..4]` are the mode
  arguments; their values are not pinned.
* `FUN_0371766c` [O] calls `FUN_037175d4(0x2a, id, buf, len)`, which builds a trace record
  (type `0x2a`, id, up to 0xa00 bytes of payload) and hands it to `FUN_03714f68` [I] a trace sink.
  It has no reply and no wait [I].
* `FUN_035f2360` [O] (size 676, 261 callers): always builds a future and enqueues through
  `osal_snd_msg(0x90030001, msg)`. The reply path (`pending` tree insert, `FUN_035bc0cc` copy,
  `osal_free_msg`) runs only when `param_5 != NULL`. The call passes `0`, so the row is **send-only**
  [O]. The message source is `FUN_03660190(..., 0x80020002)`, matching the observed src [O].

Decision: send-only, NULL reply, no wait [I]. This is the E9320 open question; section 4 shows the
device accepts it as an ACK.

Ghidra variant: the decodes report `variant_ambiguous` (`v8A` chosen by the loader, `AppleSilicon`
the other candidate). [U] whether `AppleSilicon` decodes the same instructions.

## 3. Change (code, default off)

* `emulators/qemu-a6700/hw/arm/sony-a6700.c` (additions only, plus the registration): property
  `cp-adf-img4023` (default off), machine-state `cp_adf_img4023`, cp-state `adf_img4023`,
  `seen_img4023`, `img4023_acks`, act `A6700_CP_ACT_IMG_4023` (LOW ack only, absent from
  `need_msg`), matcher `a6700_cp_img4023_is_request()`: dst `0x90030001`, len exact 12, rawlen >= 12,
  src `0x80020002`, raw `05 00 23 40`, w1 `0x8000000d`, w2 `0x00000003`. Bound 8 acks [A].
  Gates: requires `cp-adf-status-reply=on` and `cp-img-set-ack=on` (startup `error_report`), stage 3
  (warning). The dispatch sits after the 0x4022 branch and before the queue classifier; a wrong
  shape on the pid is a named tripwire with no ack, and with the property off the row reaches the
  unchanged queue refusal.
* `tests/test_a6700_cp_adf_img4023.py` (new): matcher transcription (live body matches; wrong
  length, dst, src, pid, type and w1/w2 refused) and source checks (sender decode text present,
  ack-only, ordering after 0x4022 and before the queue classifier, default-off registration, gates).
  `./venv/bin/python -m unittest tests.test_a6700_cp_adf_img4023 tests.test_a6700_cp_adf_img4022 -q`:
  27 tests OK.
* Build: `sh emulators/qemu-a6700/install_machine.sh ~/qemu-a6700-build/qemu-10.0.0` then
  `ninja -C ~/qemu-a6700-build/qemu-10.0.0/build qemu-system-aarch64`; exit 0, log
  `artifacts/a6700-boot/run-e9321-build.log`. `-machine sony-a6700,help` lists `cp-adf-img4023=<bool>`.
* New binary `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e9321-img4023`, sha256
  `415dbad768ebd75e209616377740473271c9d0d4a4621a6619fc2bda321def29`. The pinned
  `qemu-system-aarch64-e9316-img4022` is unchanged (`ea89493e44595f6ba8726458afbaee3c211b92e4c6cb4f46240a66497bc585dc`).

## 4. Runs [O]

Script: `run_e9321.sh` in the session scratchpad (copy of `run_e9316.sh` with the new `QBIN`). Options:
`ON` = E9316 set (`BASE` + `SET` + the six img rows + `cp-adf-svc9004-4037=on`), with
`cp-adf-img4022=on` in every arm (the E9317 flag-on configuration). Emmc
`artifacts/a6700-boot/emmc-full-live2.img`, `--keep-big-logs`, head-freeze watcher `freeze 45 s`,
`silence 60 s`, `min_head 20`.

| run | extra option | result |
|---|---|---|
| `artifacts/a6700-boot/r9321-ctl` (control) | none | refusal at **head 41**, pid `0x4023` len 12 (`w0=0x40230005 w1=0x8000000d w2=0x00000003`), trips 2..8 logged; STOP head-freeze `head=41 unchanged 45.2 s (wall 289.7 s)` |
| `artifacts/a6700-boot/r9321-on` (flag on) | `cp-adf-img4023=on` | `img-4023 ack` once (`head 41->42`, acks 1/8); head 42 is the already-modelled `0x403d` imaging-completion row on `0x90040193` (svc reply published); refusal at **head 43**, pid `0x4037` len 16 on `0x90040193`, `w0=0x40370005 w1=0x8000000f`, not the decoded w1 `0x80000012` row; STOP head-freeze `head=43 unchanged 45.2 s (wall 183.3 s)` |
| `artifacts/a6700-boot/r9321-on-rep1` (repeat of flag on) | `cp-adf-img4023=on` | identical: one `img-4023 ack`, same head-43 refusal, `head=43 unchanged 45.2 s` |

Full hashes (`shasum -a 256`):
* `r9321-ctl/model.log` `827653d200f4b8e2b7cbf16323085524599ba01d4fed239e5206a1e4a1c2526d`;
  `r9321-ctl/watch.log` `4d23de64c26baf43cb82f17383be7e20c083970a438cf36b5c7a1f26103ff04a`
* `r9321-on/model.log` `d9654073a0d0b25fc7811c0e9a29f610962aff5221da345da30e51983dd28015`;
  `r9321-on/watch.log` `88dd65b6a56ff07f676643379996e697ac3620da4de5d1fc3b81daa714dbfba2`
* `r9321-on-rep1/model.log` `6e69c9a3d2350e2ae8da56d2d8f35b6706931a665c9f0f56f22681dda8f8a481`;
  `r9321-on-rep1/watch.log` `ead032fac22a7788ed9bae6ab120c5717c5be31a63010a29b04e7b09fcf27dc3`

Failures and kept receipts: none in the QEMU arms (no tripwire from a wrong shape, no crash). The
`QBIN` of the run script was checked with `grep -n QBIN` before the first run and points at the
E9321 binary above.

## 5. Observations and inference

* **[O]** The control refuses the 0x4023 row at head 41 with the byte-identical text family; the
  flag-on arm acks it (`peer ack ... head 41->42`) and publishes no completion.
* **[O]** The walk order is the same as in E9320: the `0x4022` ack, the `0x4023` ack and the
  `0x403d` completion row follow each other in every run.
* **[I]** The 0x4023 row is send-only and consistent with the wire shape (sender, NULL reply,
  src, len and body match). The ACK-only treatment is therefore sound for this row; no reply is
  invented.
* **[O]** The next row is pid `0x4037` (len 16, dst `0x90040193`, src `0x80020002`, `w1=0x8000000f`,
  payload `05 00 37 40 0f 00 00 80 04 00 00 00 ff ff ff ff`). It differs from the row the existing
  `cp-adf-svc9004-4037` opt-in accepts (w1 `0x80000012`, payload `05 00 37 40 0a 00 00 80 12 00 00 00
  ff ff ff ff`), so the opt-in correctly refuses it.

## 6. Limits

* The `FUN_03600608` decode is under `v8A` (`variant_ambiguous`); the `AppleSilicon` decode is not
  compared [U]. The send-only conclusion rests on `FUN_035f2360`'s `param_5 == NULL` branch.
* `FUN_03714f68` (the trace sink behind `FUN_037175d4`) is not decoded [U]; it is treated as a
  non-waiting trace record [I].
* `param_1[1..4]` (the mode arguments of the caller) and the caller contexts of `FUN_035995c4`
  (four callers) are not decoded; the body values are observed, not derived [U].
* The 0x4023 handler is ACK-only: the CP-side store is not modelled; the AF-mode state is not
  visible in any published evidence [U].
* No row was added for `0x4037` (w1 `0x8000000f`): its sender is not decoded.

## 7. Next boundary

Decode the `0x90040193` pid `0x4037` len-16 row with w1 `0x8000000f` (the row at head 43): locate its
sender (immediates `0x4037` in `appFw.so`, the `0x90040193` queue, the `FUN_035f2360` callers that
pass `0x90040193`), decide send-only vs reply. Only a send-only, NULL-reply sender with an exact
shape justifies a new opt-in row. Otherwise the boundary is a row that needs a real reply.
