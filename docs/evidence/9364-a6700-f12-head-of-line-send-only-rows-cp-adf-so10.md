# E9364 - ILCE-6700 F12: the row behind head 29 is cmd 0x0142, not the 1504-byte stream; 0x558AC4 is `osal_snd_msg`; opt-in `cp-adf-so10` acks the send-only rows 0x0142, 0x015a and 0x0145 (head 29 -> 32)

Date: 2026-12-02. Scope: F12 after E9362. Static decode of `0x558AC4` and the `0x92B4086F` stream, a re-read of the E9362 flag-on log, and one new default-off opt-in with flag-off and flag-on runs on the single-machine AP+peer-stub setup. The strategy then moved to the real two-machine co-sim (E9365); this record stops there on purpose.

Labels: **[O]** observed; **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Inputs

- Firmware: `cpapp-b.bin` (Ghidra `a6700-cp`, base `0x108000`, file offset = VA - `0x108000`) and `appFw.so` (Ghidra `a6700-appfw-full`, VA = ELF + `0x100000`). Read-only Ghidra queries; the shared bridge switched programs between calls, so every call named the program.
- Emulator: working-tree `sony-a6700.c` (this change) with the HEAD `sony-a6700-cp.c`, built in `~/qemu-a6700-build/f12`. Run binaries `qemu-system-aarch64-f12-so10` (SHA-256 prefix not recorded), `-f12-so10b` (`aa86f714...` is the first build; `so10b` has the 5-cmd table). The committed code is a subset of those tables (section 5).

## 2. Decode: `0x558AC4` and the stream [O]

- `0x558AC4` (CP) is `osal_snd_msg(qid, msg)` (its own `BUG_ON` strings name `osal_snd_msg`): `qid & 0x7fff == 0` is an error, a qid with bit 31 set and `(qid & 0x70000000) != 0x10000000` goes through a remote hook (`_DAT_019ca468`), otherwise it looks up the queue (`0xBCF53A`), inserts the message by priority and wakes a waiter. It is a local enqueue with no wait. It does not forward to the AP. `0x92B4086F` has `0x10000000` in that field, so it is a local queue.
- `0xBE534C` (file `0xADD34C`) is not a consumer loop. It drains queue `0x92B40870` (`stat_msgq` `0x5597A8` and `rcv_msg_tmo` `0x559334`), allocates a `0x5D8`-byte message from queue `0x92B4086F` (`osal_valloc_msg_wait` `0x559190`), writes tag `0x238F`, calls the field setter `0xBCFBC4` and then `osal_snd_msg(0x92B4086F, record)`. Its only direct caller is one Thumb `bl` at `0x19B5B6`; whether that is real code or a data match is [U]. The init at `0xBE5296` registers callback `0xBE52AF` on queue `0x92B40870` (`osal_reg_sync_msg_queue_cb` `0x558884`). The consumer task of `0x92B4086F` is [U]. This corrects the F12 partial note of 2026-12-02 (loop, forward) [I].
- Flow control: the AP rows to `0x92B4086F` are fire-and-forget; the only AP-visible condition is a free ring slot [I].

## 3. The real block at head 29 [O]

The E9362 flag-on log (`f12-e9362-on`, `model.log`) shows the stream rows only as pending slots behind the head. At head 29 the refused row is `dst 0x92840747 len 10 src 0x81cf6194`, w0 `0x0142200d` (cmd `0x0142`, arg 1), tripwired by the SEQ matcher ("send-only and other cmds are not modelled"). The rows pending behind it, in ring order: `0x015a` (len 10), `0x0145` (len 24), `0x9059000e` len 40 (cmd `0x020b`), `0x011b` (len 10, arg `03 08`), `0x0160` (len 10), `0x0165` (len 10), `0x0329` (len 40), then the stream rows and `0x912503d0`. The E9362 text that the stream follows head 29 as the blocker is superseded for the head; the stream is behind the blocker.

Senders (appFw, all [O], Ghidra decompile):

| row | sender | send primitive | waits |
| --- | --- | --- | --- |
| `0x0142` | `FUN_035b111c` | `FUN_035acb20` = `send_no_wait_with_main_thread_i` | no, `*out = 0` |
| `0x015a` | `FUN_035b117c` | same | no |
| `0x0160` | `FUN_035b13bc` | same | no |
| `0x0145` len 24 | `FUN_035b11dc`, `FUN_035b124c` | `FUN_035ade48` = `send_no_wait_i` | no |
| `0x011b` | `FUN_035b12cc` | `FUN_035ade48` | no |
| `0x9059000e` cmd `0x020b` | `FUN_035b141c` | `FUN_035ce2bc` (`SendAsync`), no `ReceiveASync` | no |
| `0x0165`, `0x0329` | not decoded | | [U] |

Each wrapper prints its own function name in the assert strings (`send_no_wait_i`, `send_no_wait_with_main_thread_i`), which is the evidence that these are send-only.

## 4. Opt-in `cp-adf-so10` [O for the receipts, A for the CP side]

- Property `cp-adf-so10` (default off, needs `cp-adf-status-reply=on`, stage 3). Exact matcher on dst `0x92840747`: len 10, w0 `(cmd << 16) | 0x200d`, w1 `0x8001000a`, `raw[8] in {0,1}`, `raw[9] == 0` for cmd `0x0142` and `0x015a`; len 24, w1 `0x80010018`, `raw[8..15]` one of the two constants the wrappers build for cmd `0x0145` (`raw[16..23]` is the sender id, not constrained [A]). Any other shape of these cmds is refused with a reason. Bound 8 acks per cmd [A]. ACK only, no reply, no `need_msg`. The CP-side effect is not modelled [A]; the message is dropped after the ack.
- Fail-closed, default off: with the property off the code path is the E9362 path unchanged.

## 5. Runs [O]

| run dir (`artifacts/a6700-boot/`) | options | verdict | head at the end |
| --- | --- | --- | --- |
| `f12-e9362-on` (control, E9362) | base + `cp-adf-svc033f` | stall 149.3 s wall | head 29 (tail 28), row `0x0142` refused |
| `f12-so10-on` | base + `cp-adf-svc033f` + `cp-adf-so10` (table 0x0142, 0x015a, 0x0160) | stall 183.2 s wall, last UART 168.44 s guest | head 31: `0x0142` and `0x015a` acked (1/8 each), then `0x0145` len 24 refused |
| `f12-so10b-on` | same, table extended with 0x0145 and 0x011b | max-wall 220 s (host load average above 200, guest at about 45 s virtual) | head 32: `0x0142`, `0x015a`, `0x0145` acked; next refused row `0x9059000e` len 40 (cmd `0x020b`) |

All runs: `tools.research.a6700_run`, no gdbstub or HMP, `--stall-after 60 --max-wall 220` (the first with the default 220), machine options `h28-base-opts.txt`. Heads are the shadow head lines of `model.log`. A third run (`f12-so10c-on`, with an additional `0x020b` matcher) was killed by the orchestrator on host overload and records nothing.

## 6. Limits

- The committed table is cmd `0x0142`, `0x015a` (len 10) and `0x0145` (len 24). `0x0160`, `0x011b` and the `0x020b` VDF row are decoded send-only but no run reached or tested them, so they are not in the code (notes only). The final build (`qemu-system-aarch64-f12-so10d`) compiles; the observed heads come from the two earlier builds whose tables are supersets and behave identically on the rows seen [I].
- `so10b-on` ended on the wall gate, so the head 32 is the last logged head, not a stall verdict [O-neg for a stall claim].
- Whether the real CP needs these settings before it answers later rows is unknown; the co-sim (E9365) is the intended check.

## 7. Next boundary

The per-row AP ring blocks are now owned by the two-machine co-sim (E9361, E9363, E9368). The expected CP behaviour per decoded row and the per-row checker are in E9365.
