# E9320 - the `0x90030001` pid `0x4023` len-12 sender is not located, no row is added, and the control walk order is deterministic (the E9317 discrepancy is a head-index offset)

Date: 2026-12-01. Scope: the frontier F12 step after E9317 (the `cp-adf-img4022` ACK-only row
consumes head 40 -> 41 and freezes on pid `0x4023`, len 12). Read-only Ghidra calls on the
`appFw.so` program already open in the MCP bridge (AARCH64:LE:64:v8A, image base `0x00100000`;
variant reported as a guess between `v8A` and `AppleSilicon`, see section 4), two repeat
observer-free control runs of the E9317 binary, and no change to code. No camera, USB, SD,
`/dev/mem`, service mode, firmware write, or Ghidra write call. Not pushed.

Labels: **[O]** observed (a Ghidra return, a model.log line, a hash, a command); **[I]**
inference from [O]; **[A]** assumption; **[U]** unknown.

## 1. Question

1. Which function sends the `0x90030001` pid `0x4023` len-12 row (type 5, body
   `05 00 23 40 0d 00 00 80 03 00 00 00`), and is it send-only (NULL reply buffer) or does it
   expect a reply?
2. If send-only, can `cp-adf-img4023` be added as a further ACK-only opt-in row?
3. Is the `0x403d`/`0x4037` walk order between the E9314 and the E9316/E9317 controls
   deterministic?

## 2. Ghidra (read-only, [O])

Program `appFw.so` (the `a6700-appfw-full` import; the MCP bridge reports one open program).

* `read_memory 0x01995c88` (48 bytes) returns AArch64 `movz` instructions, not a data table:
  `52880441` = `movz w1,#0x4022`, and at `+0x18` `52880461` = `movz w1,#0x4023`. The id table is
  therefore code inside `_INIT_259` (entry `0x0199400c`, size 15120, 39 callees, no callers).
  The brief's "ELF VA `0x1995c88`" is confirmed as the same address in this image.
* `FUN_035fd808` (size 220, one caller `FUN_0359a944`) is the **0x4022 sender**: it writes the
  header `CONCAT44(*param_1, 0x40220005)`, calls the AF writer `FUN_035e6840`, calls
  `FUN_0371766c(…, 0x18)`, sends `FUN_035f2360(0x90030001, &buf, 0x20, 0, 0, 0)`, and writes
  `*param_2 = 0`. This matches the len-32 row observed at head 40.
* `FUN_0359a944` (size 64, three callers `FUN_035191ec`, `FUN_0354887c`, `FUN_0358f498`) brackets
  `FUN_035fd808` with `FUN_03718384(10,0x84)` / `FUN_03718444(10,0x84)`.
* `FUN_0354887c` and `FUN_0358f498` (size 176 each, no callers) copy a 0x9f8-byte aggregate
  field-by-field and call `FUN_0359a944`. Neither emits a `0x40230005` header.
* `FUN_035f2360` (the generic send wrapper, size 676) has **261 callers**; a call-site walk over
  them was not performed in this round.
* `FUN_035191ec` (size 4148, 61 callees, no callers) is the largest caller of `FUN_0359a944`;
  its body was not decompiled.

Result: **the `0x4023` len-12 sender is not located** [O]. The candidates checked (the
`0x4022` sender, its two sibling wrappers, the 0x9f8 aggregate path) do not emit that header.
Whether the row is send-only is therefore **[U]**. No `cp-adf-img4023` row was added (the brief
allows a row only when send-only and consistent).

Ghidra variant: `FUN_035fd808` and `FUN_0359a944` report `variant_ambiguous: true` (the loader
chose `v8A`; `AppleSilicon` is the other candidate). The decompiled C above was read under `v8A`
and is therefore a guess until the variant is checked. [U] whether the decode differs.

## 3. Control runs (flag off, E9317 binary, [O])

Binary `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e9316-img4022` (sha256
`ea89493e44595f6ba8726458afbaee3c211b92e4c6cb4f46240a66497bc585dc`, unchanged). Options: the
E9316/E9317 `ON` set (`run_e9316.sh` in the scratchpad, `ON` string without `cp-adf-img4022`),
emmc `artifacts/a6700-boot/emmc-full-live2.img`, `tools.research.a6700_run --keep-big-logs
--timeout 420`, the generic head-freeze watcher (`freeze 45 s`, `silence 60 s`, `min_head 20`).
Commands: `sh <scratchpad>/run_e9317_rep.sh` (the two `run` lines
`r9317-ctl-rep1` and `r9317-ctl-rep2`, both `$ON`, timeout 420).

| run | result | model.log sha256 (prefix) | watch.log sha256 (prefix) |
|---|---|---|---|
| `r9316-ctl` (E9317 control, reference) | refusal at head 40, `0x4022` row; STOP head-freeze at 138 s | `b5f82bdd...` | (E9317: `263795de...`) |
| `r9317-ctl-rep1` | refusal at head 40, same row; STOP head-freeze `head=40 unchanged 45.2 s (wall 145.0 s)` | `1498f799...` | `15158d2f...` |
| `r9317-ctl-rep2` | refusal at head 40, same row; STOP head-freeze `head=40 unchanged 45.2 s (wall 130.0 s)` | `59ea7147...` | `d0ab0286...` |

Full sha256 values: `shasum -a 256 <file>` on `artifacts/a6700-boot/<run>/model.log` and
`watch.log`. The E9317 record gives the earlier `watch.log`/`model.log` hashes for `r9316-ctl`.

## 4. Walk order (observed, [O])

The `0x90030001` / `0x40xx` row sequence in the three controls is **identical**: the
`0x403d` (w1 `0x80000002`) row first, then `0x403d` (w1 `0x80000009`) at head 37 -> 38, then the
`0x4037` set_still_unlock row (w1 `0x8000000a`, send-only, ACK-only) at 38 -> 39, then the third
`0x403d` (w1 `0x8000000b`), then the `0x4022` refusal at head 40. The full `model.log` of the
two reruns differs from the reference by about 10 lines after normalizing timestamps; the rows
do not differ.

E9314 (`artifacts/a6700-boot/analysis/run-9314-on-b`, and `run-9314-on`) shows the same pid
order: `0x403d` (w1 `0x80000002`) 29 -> 30 (run-9314-on-b; 22 -> 23 in run-9314-on), `0x403d`
(w1 `0x80000009`) 36 -> 37, `0x4037` 37 -> 38, `0x403d` (w1 `0x8000000b`) 38 -> 39.

[I] The E9317 "unexplained order change" is a **head-index offset of +1** between the E9314
run (`0x403d` at head 29 -> 30 and 36 -> 37) and the E9316/E9317 control (`0x403d` at 30 -> 31
and 37 -> 38). The pid sequence is the same in all runs. The E9314 offset itself varies between
two E9314 runs (22 vs 29 for the first `0x403d`), so the absolute head is run-dependent and must
not be compared across runs. The E9317 record's statement that the walk order differs is
**withdrawn**.

## 5. Limits

* No row was added and no binary was built, so there is no flag-on arm for `0x4023`. The next
  stop is still the E9317 observation: pid `0x4023` len 12 at head 41.
* The `0x4023` sender is unlocated [U]. The search was not exhausted: `FUN_035f2360` has 261
  callers, and a call-site walk (grep-style, read-only) is the next step.
* `v8A` vs `AppleSilicon` variant not checked [U].
* Repeat-run hashes differ (timestamps and interleaving); the row sequence is what is compared.

## 6. Next boundary

Locate the `0x90030001` pid `0x4023` len-12 sender. Method: walk the callers of `FUN_035f2360`
(read-only, `get_functions` with `fields=callers`) and find the one that stores `0x40230005` and a
length of 12 (`0xc`) before the send, or find the function that writes the `0x4023` id-table
entry at `0x01995ca0` and its handler. Then decide send-only (NULL reply) versus reply. Only a
send-only, NULL-reply sender justifies an opt-in ACK-only row `cp-adf-img4023`; otherwise the
boundary is a row that needs a real reply.
