# E0898: ILCE-7RM4A 1.13 first-install gate chain — `/tmp/jmode` enables Jiritsu `dlopen`, and the trust boundary is level-based Senser auth, not a payload signature

- **Date:** 2026-12-11
- **Status:** static disassembly / string analysis of 1.13 `libJiritsu.so` and `libsencore.so` only.
  **Not run in QEMU, not run on a camera.** Firmware is never committed.
- **Firmware:** `libJiritsu.so` (SHA-256 `6c7ae7e7055e50ae862a2cffaff04cdebee81d0d9cb140b1ee1b51adf1685aaf`,
  166,664 B — same binary as [E0895](0895-ilce-7rm4a-113-jiritsu-set-file2-first-install-route-candidate.md)/[E0897](0897-ilce-7rm4a-113-jiritsu-command-code-map.md))
  and `libsencore.so`, both from `0700_part_image/.../nflasha15_unpacked/lib/`.
- **Motive:** [E0897](0897-ilce-7rm4a-113-jiritsu-command-code-map.md) confirmed the command codes
  and `cmd_mask` but left "service-mode entry and auth on 1.13" open. The install route's real risk
  lives in that step (brick-adjacent, hardware-only). This record derives, statically, **what
  authorizes `SET_FILE2`→`dlopen` on 1.13** — the one remaining protocol gate.

Tags: [S] static disassembly; [I] inference. No [C]: nothing was executed.

## 1. The `/tmp/jmode` enable gate [S]

`CImJiritsu::jit_thread` (0x7418) receives a service message, reads its `type` word, and for a
**type-1** message runs an enable check *before* the command dispatch of [E0897](0897-ilce-7rm4a-113-jiritsu-command-code-map.md):

```
74ae: ldr   r0, [pc,#796]      ; r0 -> "/tmp/jmode"  (0x905f)
74b6: add   r0, pc
74b8: bl    0x902c             ; -> __xstat(3, "/tmp/jmode", &st)   (NOT MD5; see section 2)
74bc: cbz   r0, 0x74c6         ; stat == 0 (marker exists) -> proceed
74be: ...   -> 0x7528          ; stat != 0 (absent)        -> log "not jmode", bail
...
74d8: ldr   r3, [cmd]          ; (on the proceed path)
74e0: and.w r3, r3, #0xf000
74e4: cmp.w r3, #0x4000        ; the E0897 cmd_mask gate
74e8: beq.w <dispatch>
```

So a Jiritsu command — including `SET_FILE2` `0x10` → `adj_cmd_set_file2` → `dlopen` — is honored
**only when the marker file `/tmp/jmode` exists**. Confirming strings in `libJiritsu.so`: `"/tmp/jmode"`,
`"not jmode"`, `"have jmode"`, and `"cmd_format: delete jmode=%d"`. The staging directory for the
uploaded payload is `/tmp/jiritsu` (`0x93ca`), created by `cmd_mount`'s `sys_dir_create` call (0x6462).

## 2. The gate is a file-existence check, not a signature [S]

The helper at `0x902c` that objdump labels `libCommuMD5+0xc` is **not** MD5. It tail-calls `__xstat`:

```
902c: mov r3,r0 ; mov r2,r1 ; movs r0,#3 ; mov r1,r3 ; b.w __xstat@plt   ; = stat("/tmp/jmode")
```

(The real MD5 wrapper is the separate stub at `0x9020` → `b MD5@plt`; the two are adjacent, which is
why the nearest-symbol label bled across.) **There is no per-payload MD5 or signature anywhere on the
`SET_FILE2`→`dlopen` path.** Once `/tmp/jmode` is present, `dlopen` loads whatever bytes were uploaded
to `/tmp/jiritsu/libJit.so` and runs its `DT_INIT` constructor as uid 0 — exactly as on the proven
7M3 route ([E0811](0811-ilce-7m3-jiritsu-ram-route-and-read-only-partition-capture-on-the-camera.md)).

## 3. The real trust boundary: level-based Senser authentication [S][I]

[S] The enable marker is produced by entering Sony's Senser *jiritsu mode*. The token `@JIRITSU_MODE`
appears in `adjstctl.elf`, `libInfraMediaCommon.so` and `libsencore.so`. `libsencore.so` (the Senser
core) exposes the authentication machinery that actually guards service commands:

- `WorkerThreadManager::start_authentication`
- `adjCodeLevel`, `pFunc_level_A`, `pFunc_level_B`, `pFunc_level_C`
- `Command::Execute(SenserPacket*)`, `Parse(SenserPacket*)`, `SenserThread`

[I] This is a **level-gated** service protocol: a Senser session authenticates (`start_authentication`)
to a level (A/B/C), and `adjCodeLevel` decides which adjust codes — `@JIRITSU_MODE` among them — are
permitted. So the security of the first-install does **not** rest on the payload (unsigned, §2) but on
**passing Senser authentication to reach the level that can enter jiritsu mode**. The exact level
required for `@JIRITSU_MODE`, and the `start_authentication` challenge itself, are not pinned here.

## 4. The install gate chain, and what it means for risk

Full first-install ordering on 1.13 (codes from E0897):

1. Senser service connect → `start_authentication` → auth level (A/B/C). **[the gate]**
2. `@JIRITSU_MODE` adjust command (permitted at that level) → enter jiritsu mode.
3. `MOUNT` (`0x4000|0x02`) → `cmd_mount`: `sys_dir_create("/tmp/jiritsu")` + create `/tmp/jmode`. [I]
4. `SET_FILE_PATH` (`0x0F`) → sets `/tmp/jiritsu/libJit.so`.
5. `SET_FILE2` (`0x10`) → `adj_cmd_set_file2` → **`dlopen`** (gated on `/tmp/jmode`, §1; unsigned, §2).
6. Optionally `GET_FILE2`/`FILE_DELETE2`; `cmd_format` deletes `/tmp/jmode`.

- **What this de-risks:** the payload path carries no crypto check, so the route is mechanically the
  same as the camera-proven 7M3 route — there is no 1.13-specific signature wall to defeat.
- **What this does *not* de-risk (and cannot, statically or in QEMU):** step 1. Entering a Senser
  service level on a real 7RM4A is the untested, hardware-only step, and it is the step with
  bricking potential — a service session can touch calibration/NVRAM, and `start_authentication` has
  never been exercised on 1.13 (the 7M3 hit auth error 128 on a later `readFile`, E0811). QEMU has no
  Senser device, so none of step 1 is reachable in the emulator ([E0896](0896-ilce-7rm4a-113-volatile-ram-route-in-qemu.md)
  used an `LD_PRELOAD` stand-in precisely to skip it).

**Net:** the remaining unknown for a real 7RM4A install is now narrowed to a single, well-named gate —
Senser `start_authentication` / `adjCodeLevel` level for `@JIRITSU_MODE` — not the Jiritsu command
layer. That gate is only testable on hardware, and it is the sole brick-adjacent step.

## 5. Scope / non-claims

- Nothing was executed: no Senser session, no `@JIRITSU_MODE`, no `MOUNT`/`SET_FILE2`/`dlopen`, no
  QEMU run, no camera.
- The `/tmp/jmode` creation instruction (step 3) is attributed to the `cmd_mount` path by the adjacent
  `sys_dir_create` + "delete jmode" lifecycle strings; the exact `open(..., O_CREAT)` site was not
  isolated. The **gate** (§1, the `stat` in `jit_thread`) is directly confirmed; the **creator** is [I].
- The required auth level and the `start_authentication` handshake are named, not reverse-engineered.
