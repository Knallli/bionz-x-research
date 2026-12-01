# F12 static send sequence (ILCE-6700 AP to CP, after the head-49 hold)

Status: **STATIC PREDICTION, NOT VALIDATED BY A RUN.** Source: E9327 (`docs/evidence/9327-a6700-f12-static-send-sequence-after-0x4084.md`),
read-only decompiles of `appFw.so` (sha256 `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3`,
Ghidra `a6700-appfw-full` `/appFw.so`, v8A variant guess). Observed rows: `artifacts/a6700-boot/r24-on/model.log`
(E9326). All senders use `FUN_035f2360(queue, body, len, NULL, 0, 0)`, so every row below is **send-only**.

## Rows after the hold

| order | pid | queue | len | sender chain | reply | blocks | w1 | w2 | risk | evidence | observed (r24-on) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 0x4084 | 0x90030001 | 12 | FUN_036015a4 <- FUN_03599144 <- FUN_03548814 (aelock run) | NULL | unknown | 0x80000015 | 0 (sel 0 or assert) | ACK-only plausible | decompile + observed | head 49, refused |
| 2 | 0x4084 | 0x90030001 | 12 | same | NULL | unknown | +1 | 0 | ACK-only plausible | inferred | idx 50, 0x80000016 |
| 3 | 0x40fb | 0x90030001 | 12 | FUN_0360151c <- FUN_03599184 (not decoded) | NULL | unknown | +1 | 0 or 1 | ACK-only plausible | decompile + observed | idx 51, 0x80000017 |
| 4 | 0x4084 | 0x90030001 | 12 | same as 1 | NULL | unknown | +1 | 0 | ACK-only plausible | inferred | idx 52, 0x80000018 |
| 5 | 0x4084 | 0x90030001 | 12 | same as 1 | NULL | unknown | +1 | 0 | ACK-only plausible | inferred | idx 53, 0x80000019 |
| 6+ | unknown | - | - | FUN_03548814 returns after row 1; its caller is a virtual run() not found | - | - | - | - | unknown | - | not decoded |

## Candidate sends not observed in this run

If the touch-AE state-1 routine (FUN_0358f30c, `this+0x1d8 == 1`) runs, it sends in this order, all send-only on 0x90030001:
0x4048 (FUN_035ff79c, w2 from FUN_035d9540), 0x402e (FUN_035ffde8, w2 from FUN_035d9020), then 0x4084 (FUN_0358f2e8 path, only if `this+0x1e8 == 0`).
The state-0 path sends 0x4168 (FUN_035f2604) then 0x402e. **None of 0x4048, 0x402e or 0x4168 appears in the run**, so the
routine did not run, or its path differs (open, E9327 M1).

## Mismatches to resolve

* M1: static touch-AE order (0x4048, 0x402e, 0x4084) vs observed (0x403d, then 0x4084). The head-49 0x4084 is explained by FUN_03548814 (no 0x4048/0x402e).
* M3: w2 for 0x4084 is 0 for selector 0 and for the assert branch of FUN_035e0e3c; the judge value is not in the log.
* M4: the third body word of 12-byte rows is undefined in the decompiles; observed 0.
* 0x403d senders (heads 44, 46, 48) not decoded.

## Guidance for the emulator work

* Pin rows by exact pair (header, w1, w2, len, src, queue), as in E9323/E9326. Do not generalise w1: it is one global counter (`FUN_035ed634`), contiguous across queues in the observed series.
* A rule for 0x4084 must cite the sender (E9327 section 4) and the w2 judge; do not accept 0x4084 without it.
* The 0x40fb row's w2 comes from its caller's `param_1[1]` (0 or 1); its caller is not decoded.
* The AP-internal message `FUN_0371766c` (subsystem 0x2a) is sent before each row; it is not a CP row.
