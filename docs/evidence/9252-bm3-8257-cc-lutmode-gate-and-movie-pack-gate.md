# E9252 — BM-3 offline round: the CC: LutMode gate and builder call graph on 8.2.5.7, and a fail-closed `pack --mode movie`

- **ID:** E9252
- **Date:** 2026-11-29
- **Claim:** Three offline results, each limited to what the disassembly or the code shows:
  1. **BM-3.1 gate and call graph (8.2.5.7).** `FUN_63AD0FC8` reads the CC output record's `LutMode` byte at `[cc_out + 4]`, returns to the bypass path when it is `0xFF`, otherwise dispatches on `(LutMode >> 5) & 3` and runs a three-state machine at `[ctx + 0x27]`: state `0` calls `FUN_63AD0520` (LutMode Change compare/update), state `1` calls `FUN_63AD0930` (Create3DLUT), state `2` calls `0x63D91F12` (publish check). The dispatcher `0x63D8FEC6` runs this as its fourth stage.
  2. **The builder's input and destination.** `FUN_63AD0930` consumes the CC tuning block (`*(param)` bytes `+0x30..+0x36`, per-channel) and the three 5×9×9 plane bytes at `+0`, `+0x195`, `+0x32A`, calls the packer `0x63AD04DC` at `0x63AD0E8E`, and writes through the buffer pointer already loaded from `[cc_out + 0x64]` (`ldr sb,[r3,#0x64]` at `0x63AD0E18`), which `FUN_63AD0FC8` fills from the preset table (`ctx+0x6B8 + 0x654*index`, or `ctx+0x64`).
  3. **Host side.** `bionz-cli pack --mode movie` now exists, refuses when the profile does not record the four movie addresses or the look has no Movie variant, and bakes the verified camera B8 (`stock_a6400_8257::STOCK_B8`) into tables that lack it; the shipped Movie variants still refuse on `cc_out_pa = 0` (E9246/E9249).
- **Status:** SPEC_READY for the gate and call graph; the runtime tie between the CC tuning word and the `cc_out` record is dynamic and left to BM-3.2. No camera, no QEMU run in this round.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` (8.2.5.7), VA base `0x635C6000`, file offset = VA − base.
  - The captured 8.2.6.0 image (`dd8f8d0c…`) is **absent** from this checkout: `firmware/extracted_a6400/.../av-cam.bin` is the same 8.2.5.7 file, `firmware/extracted_zv1/.../av-cam.bin` is a ZV-1 image (`48db9510…`), and no other candidate exists under `artifacts/dumps` or `firmware/`. Cross-build comparison is therefore not part of this record.
  - Tools: `tools/research/bl_disasm` run as `/tmp/uc-venv/bin/python -m tools.research.bl_disasm` (Capstone 5.0.7; the repository has no venv, so the scratch interpreter `/tmp/uc-venv/bin/python` was used), and `artifacts/analysis/avcam-map/avcam_map.sqlite` (call graph). WSL Ghidra / `rea_wsl_batch` are not available on this host.
- **Source:**
  - Disassembly receipts are reproduced by `python -m tools.research.bl_disasm dis <VA> <len> --image avcam` for `0x63AD0520` (+0x1A0), `0x63AD0930` (+0x600), `0x63AD0FC8` (+0x330) and `0x63D8FEC6` (+0x3E).
  - Map queries used: `python3 -m tools.research.knowledge_map query "CC: LutMode"`, `"63ad0520"`, `"Movie LutMode"` — no address-level entries, so the `imaging-pipeline` area page was read instead (`docs/map/imaging-pipeline.md`, claims C01/C25/C26/C28, all active).
  - Code changed: `apps/isp-studio/crates/bionz-preset/src/lib.rs` (`MovieAddresses`, `movie_addresses`, `movie_header_text`, `emit_movie_header`, `bake_camera_b8`, movie fields on `TargetAddrs`) and `apps/isp-studio/crates/bionz-cli/src/main.rs` (`pack_movie`, `--mode movie` dispatch, seven tests).
- **Method:**
  1. Locate the CC gate via the index: callers of `0x63AD0930` → `0x63AD0FC8` (three call sites); callers of `0x63AD0FC8` → `0x63D8FEC6`.
  2. Disassemble the dispatcher, the gate, the builder and `FUN_63AD0520`, and follow the branch structure by instruction address.
  3. Read the host pack path (`bionz-cli pack`, `emit_film_sim_data`/`emit_live_header`, `TargetAddrs`, the a6400_8257 profile) and add the movie gate plus tests (nine bionz-cli cases, including the variant, address, synthetic-stock, multi-look, bogus-mode and `bake_camera_b8` receipts).
- **Observation:**
  - **Gate (`0x63AD0FC8`).** `ldr.w sb,[r1,#0xc]` then `ldrb.w fp,[sb,#4]` → `LutMode`; `cmp.w fp,#0xff / beq 0x63AD1044` → the bypass branch (`movs r3,#0` = no LUT pointer). Otherwise `asr r3,fp,#5; ands r3,#3` selects a class, and the class-1 path (`0x63AD1028`) bounds `sl ≤ 2` and reads a table entry `[r6+off] + 0xa2*sl`; the result is stored as `str r3,[sb,#0x64]` (LUT address), `strb r2,[sb,#0x68]` (LutMode/type), `strb r0,[sb,#0x69]` (`ConvSD`) — the `+0x64/+0x68/+0x69` fields E9246 lists for `cc_out`.
  - **State machine.** Let *ctx* be the dispatcher's second argument (`r1 = ctx + 0x58` per E9246); the gate keeps it in `r4`. `ldrb r7,[r3,#1]` (a per-call flag) selects the `0x63AD112E` branch when non-zero; otherwise the state byte is the two-level dereference `ldr r3,[r4,#0x10]; ldrb.w sb,[r3,#0x27]` (`0x63AD1076`/`0x63AD1078`), i.e. `*[*ctx+0x10+0x27]`, not `ctx+0x27` of the dispatcher argument: `0` → `bl 0x63AD0520` at `0x63AD1090`, and only if it returns `1` (`cmp r0,#1`) is the state advanced and `[ctx+0xc]+0x1c` set; `1` → `bl 0x63AD0930` at `0x63AD10AA`, then `[ctx+0xc]+0x18 = 1`, `[ctx+0xc]+0x14 = [r3,#0x6B8] + 0x654*r8` (`0x63AD10BC`/`0x63AD10C0`), state → 2; `2` → `bl 0x63D91F12` at `0x63AD10DA`, and on `1` the state advances; the `0x63AD1132` branch calls the same pair (`0520` then `0930`) for the flagged case.
  - **Compare/update (`0x63AD0520`).** Compares the tuning block's contiguous bytes `+0x30..+0x36` (seven bytes, `0x63AD05E8`–`0x63AD0624`) and `+0x37` at `[r1,#6]` (`0x63AD05CE`), with `+0x28`/`+0x29` handled as before, and records changes into per-channel copies. It also **reads the `cc_out` LutMode byte**: `ldr r5,[r4,#0xc]` then `ldrb.w sb,[r5,#4]` (`0x63AD0582`), and `tst.w sb,#0xe0` (`0x63AD05B0`) forces the changed return (`it eq; moveq r6,#1`, `0x63AD05BC`) when the LutMode class bits are zero. The state machine's advance therefore depends on both the tuning bytes and the LutMode class, not on tuning bytes alone.
  - **Builder (`0x63AD0930`).** `ldr r2,[r0]` then `ldrb sb,[r2,#0x30]`, `r8=[r2,#0x31]`, `r0=[r2,#0x32]`, `r1=[r2,#0x33]`, `fp=[r2,#0x34]`, `sl=[r2,#0x35]`, `r2=[r2,#0x36]` with `cmp sb,#1` selecting a negation path (`0x63AD0966`), then the per-channel scaling pairs `0x63D8FA2C`/`0x63D8FA46` and halfword stores at `[r6+0x28..0x34]`; the YCbCr mix uses `0x6EB`, `0xD17`, `0x4000` and `0x3F45`/`0xF8E2` with `asr #0xe`, `movw #0x1555; asr #0xc`, and clamps via `0x63D8DF78` (`0x63AD0CA4`–`0x63AD0D78`). The 5×9×9 packer `0x63AD04DC` is called at `0x63AD0E8E` (three plane bytes read from `[tuning]`, `[tuning+0x195]`, `[tuning+0x32A]` at `0x63AD0E66`–`0x63AD0E88`) and again at `0x63AD0D8E` and `0x63AD0F58` for the 2D 81-byte path E1788 records; the destination pointer is `[cc_out+0x64]` (`0x63AD0E18`). The `bl 0x6393FF0C` calls at `0x63AD0EF0`/`0x63AD0F08` are the printf-style formatter (`0x63ABEA24` with writer `0x6393F794`), i.e. logging, not packer calls.
  - **Host side.** `pack --mode movie` on `a6400_8257` with `classic-chrome.bzlook` refuses at the variant gate ("has no a6400_8257 Movie variant"); on `a6400` it refuses at the address gate naming all four unset fields (`record31_ec_pa`, `color_b8_pa`, `movie_cc_pa`, `cc_out_pa`) and the page-0 hazard; `--mode bogus` is rejected. `bake_camera_b8("a6400_8257", …)` fills `[1181,-188,31,51,1024,-51,118,-356,1263]` into a movie table that lacks B8, and refuses `a6100` ("no verified movie B8"). The emitted header carries the four movie address macros and the Movie EC/B8 arrays only: no legal-range macro is written, because no movie mod consumer defines that range yet (a placeholder was dropped rather than shipped unsupported).
- **Conclusion and its limits:**
  - The builder is reachable only through the state machine, which advances when `FUN_63AD0520` reports a change — a flag that depends on the tuning bytes and on the `cc_out` LutMode class bits (`tst #0xE0`); `LutMode == 0xFF` short-circuits the whole path, which is consistent with E0612's zero `RefAdr` observation in S-Log3.
  - The `LutMode` byte lives in the runtime `cc_out` record (`[ctx+0x58]+0xc` points at it, per E9246's handler chain), **not** directly at the movie `CC_TUNING` word `0x0442D8B8`; the static link between that word and the byte is not established here.
  - BM-3.2 must therefore probe `0x63D8FEC6` with `r1 = ctx + 0x58`, read `*(r1+0xc)+4`, and compare it against the live movie `CC_TUNING` word while toggling `0xFFFF → 0x0000`: only that run can say whether patching the tuning word moves the `LutMode` byte into the builder path.
  - No 8.2.6.0 image is available in this checkout, so no cross-build statement is made.
  - The movie pack cannot succeed for any bundled target yet: no preset carries an `a6400_8257` Movie variant, and `cc_out_pa` stays unset (BM-3.3/3.4). The new path is fail-closed by construction.
- **Next experiment:**
  - BM-3.2 in QEMU with the E9251 `norandmaps` fixed address: probe `0x63D8FEC6` (`deref=r1+12:4`) while writing `0x0000` to the movie `CC_TUNING` word `0x0442D8B8` (a bounded `write` through the guest shell or a mod), and read `[cc_out+4]`/`[cc_out+0x64]` to see whether the builder state machine advances. Host side: add an `a6400_8257` Movie variant to a preset once `cc_out_pa` is verified, then rerun `pack --mode movie`.

## Workstream verification receipts (2026-11-29)

Re-ran both suites for the phase-gate remediation requested after auditor `ses_dd81b3407ffepy9Cc8QGHqZ8ay` returned `verdict: FAIL`. Working directory `/Users/taylptrsn/bionz-x-research`; tools `/tmp/uc-venv/bin/python` (Python 3.11.17) and `~/.cargo/bin/cargo` (cargo 1.100.1, rustc 1.100.1). Raw combined log: `artifacts/tests/audit-remediation-2026-11-29/suites.log`, SHA-256 `a79fb615eac2de06a4177ee992fb3fb985ce8c4bc8564b6c9e61852f02e96e95`.

### (a) Live-Picker Unicorn suite — 2026-11-29T15:25:28Z

```text
$ /tmp/uc-venv/bin/python -m unittest mods.film_sims.live_picker.test_mod_v2_unicorn
..............
----------------------------------------------------------------------
Ran 14 tests in 0.217s

OK
```

Exit status 0.

### (b) Workspace cargo suite — 2026-11-29T15:25:29Z

```text
$ ~/.cargo/bin/cargo test --manifest-path apps/isp-studio/Cargo.toml --workspace -q
warning: unused dependency `image`
  --> crates/bionz-compare/Cargo.toml:10:1
   |
10 | image.workspace = true
   | ^^^^^
   |
   = note: `cargo::unused_dependencies` is set to `warn` by default
help: consider removing the dependency on `image`
warning: unused dependency `serde_json`
  --> crates/bionz-compare/Cargo.toml:12:1
   |
12 | serde_json.workspace = true
   | ^^^^^^^^^^
   |
help: consider removing the dependency on `serde_json`
help: to still use for development builds, move to `dev-dependencies`
warning: unused dependency `thiserror`
  --> crates/bionz-compare/Cargo.toml:14:1
   |
14 | thiserror.workspace = true
   | ^^^^^^^^^
   |
help: consider removing the dependency on `thiserror`
warning: unused dependency `thiserror`
  --> crates/bionz-core/Cargo.toml:12:1
   |
12 | thiserror.workspace = true
   | ^^^^^^^^^
   |
   = note: `cargo::unused_dependencies` is set to `warn` by default
help: consider removing the dependency on `thiserror`
warning: unused dependency `bionz-preset`
  --> crates/bionz-target/Cargo.toml:10:1
   |
10 | bionz-preset = { path = "../bionz-preset" }
   | ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
   |
   = note: `cargo::unused_dependencies` is set to `warn` by default
help: consider removing the dependency on `bionz-preset`
help: to still use for development builds, move to `dev-dependencies`

running 31 tests
...............................
test result: ok. 31 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.98s


running 9 tests
.........
test result: ok. 9 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.01s


running 2 tests
..
test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.01s


running 23 tests
.......................
test result: ok. 23 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.01s


running 9 tests
.........
test result: ok. 9 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 10.77s


running 11 tests
...........
test result: ok. 11 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.14s


running 25 tests
.........................
test result: ok. 25 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.04s


running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s


running 2 tests
..
test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.21s


running 3 tests
...
test result: ok. 3 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s


running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s


running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s


running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s


running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s


running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s


running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s


running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s


running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s


running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

```

Exit status 0. Totals: **115 passed, 0 failed** across the nine non-empty test binaries (31+9+2+23+9+11+25+2+3); the remaining binaries ran 0 tests. The five `unused dependency` warnings are pre-existing workspace lints, not failures.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
