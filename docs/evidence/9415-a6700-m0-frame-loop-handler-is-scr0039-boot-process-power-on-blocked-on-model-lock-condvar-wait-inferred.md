# E9415 - ILCE-6700 M0: the frame-loop thread's second `FUN_027cde0c` std::function target is `FUN_029d79cc` (scr0039_boot_controller::process_power_on wrapper, appFw `0x029d79cc`); its blocking primitive is most likely the `model::model_lock` ctor (`FUN_03237990`, `std::condition_variable::wait`) [I]; plugin gained `regs=`/`deref=`/`deref2=`

Date: 2026-12-02. Scope: observer-free plugin-gate runs from the `ap-033f` configuration (E9414 opt-in `cp-adf-svc033f` on), plus static decompiles. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Answer

1. **[O] Second hit of `FUN_027cde0c`** (vCPU 1, relative icount 39,750,758, module base `0x7f6c5a5000`): `x0` (slot) `0x7f75167a08`, `x1` `0x7f6c4859a0`, `x30` `0x7f6ec72f04`. Slot bytes: `+0x00 = 0xefb670` (functor pointer), `+0x10 = 0x7f6e183314` (manager, ELF `0x1bde314`), `+0x18 = 0x7f6e18464c` (invoker, ELF `0x1bdf64c`). [O] The functor `*(0xefb670)` holds `{0x7f6ee7c9cc, 0, 0x7f75159cf0}` = member-function pointer `{fn, adj=0}` plus bound object. [O] The invoker's `br x2` (ELF `0x1bdf66c`, gate `INV_br_1bdf66c`, 1 hit, seq 708 right after the second `X_027cde0c` seq 700) has `x2 = 0x7f6ee7c9cc`, `x0 = x3 = 0x7f75159cf0`: the handler is `0x7f6ee7c9cc - 0x7f6c5a5000 = ELF 0x28d79cc`, Ghidra **`0x029d79cc`** (`FUN_029d79cc`), object (`this`) `0x7f75159cf0`. [I] Invoker `0x1bdf64c` is the libstdc++-style member-function-pointer thunk (`ldr x2,[x0]; ldp x4,x3,[x2,#8]; ldr x2,[x2]; ... br x2`, non-virtual because the adjustment is 0).
2. **[O] First hit** (relative icount 4,539,290, completes: `X_0371abd4` profile END hit 1 at 4,539,321): functor `{0x7f6e7fa320, 0, 0x7f75166b60}`; target ELF `0x2255320`, Ghidra `0x02355320`, which is **not a function in the Ghidra program** (get_functions: not found) [U which module/function; not needed for the block].
3. **[O] Static (decompile, `/appFw.so`, e65fd595):** `FUN_029d79cc(this)` = `FUN_01ad7488(*(this+0x11b30), 0)` (virtual call `vtable+8(obj, 0, 1)`), then `FUN_029d6aa8(this)`, return 1. `FUN_029d6aa8` is **`scr0039_boot_controller::process_power_on()`** (strings `cons/scr0039_boot_controller.cpp`, `[CONTROLLER][SCR0039_BOOT]`, `[scr0039_boot] key:%08x type:%08x eecap:%08x`, line 0x198 assert). It reads the power switch and dial position, then the boot sequence state, repeatedly takes the model lock and, at the end, issues presenter virtual calls on `*(this+0x11b30)` (`FUN_01ace098`, vtable slots `+0x18` with ids `0x2a`, `0x1c2`, `0x1c0`, `0x1c3`, `0xf2`, `0x85`, slot `+0x10` with `0x22`).
4. **[I] Blocking primitive:** `FUN_03237990` is `model::model_lock::model_lock()` (assert strings `model_mutex.cpp:0x36/0x3a/0x3f`) and `FUN_0323759c` is `~model_lock()` (`notify_one`). The lock is a global owner-queue lock: `DAT_139bf6e8` holds the owner thread id; a thread that is not the owner appends itself to a queue (`DAT_139bf698..`) and calls `std::condition_variable::wait` (thunk `0x0186b450`) until the owner field equals its own id; the release path hands the lock to the queue front and `notify_one`s. `process_power_on` calls `FUN_03237990` 9 times directly (plus once inside `FUN_029d6474`/`FUN_029d6498`-pattern helpers). The wait object is therefore the **model-lock owner field `DAT_139bf6e8` + its condition variable**, and the only code path in this handler tree that blocks without a bounded sleep. [I] Not observed: no gate sat on `FUN_03237990` or the `wait` thunk in these runs, so the exact call site and the lock owner are [U].
5. **[I] What would signal it:** the thread that owns `DAT_139bf6e8`, releasing the model lock. The earlier decodes (E9392, E9405, E9414) show `model::sequence_boot::run_i` on another thread making CP-synchronous calls with dynamic reply qids and being stuck on the CP row `0x0142` (ring head 29, E9414). If `run_i` holds the model lock across those calls, the frame-loop handler cannot enter `process_power_on` until the CP replies, which ties the frame-loop stop to the unanswered CP row, not to a separate wait [I, unproven; [U] whether `run_i` holds the lock]. The 0x033f reply did not release it (E9414), consistent with the lock being held across the later `0x0142` wait.

## 2. Identities and method

| Item | Value |
| --- | --- |
| QEMU | `~/qemu-a6700-build/bins/snap-4c61eada/qemu-system-aarch64`, SHA-256 `4c61eada25d3b5e1c3233a67982aaf285ed3270f293f05e2a3d8d266ee95b02a` (not rebuilt) |
| Plugin source | `emulators/qemu-a6700/tools/pc_gate_trace.c` (new `regs=`, `deref=`, `deref2=` gate suffixes, `QEMU_PLUGIN_CB_R_REGS` only on gates that use them; gates without a suffix: same output lines) |
| Plugin built (only the plugin, against `~/qemu-a6700-build/snap/qemu-10.0.0/include/qemu`, build_qemu.sh flags) | `artifacts/a6700-boot/plugins/snap-4c61eada/libpc_gate_trace.dylib` SHA-256 `6b7681a2fd21a332116da2f2ac3f06c8280d8c3f3e6f8a98d7be8b7986039057` (was `0cec30cb...`, the earlier copy). Both runs recorded this SHA in `summary.json pc_gates.plugin_sha256`. |
| Runner fix | `a6700_runctl_run.build_id_of`: `~/qemu-a6700-build/bins/<id>/qemu-system-aarch64` now gives build id `<id>`, so `find_gate_plugin` returns `plugins/<id>/`; a bins copy never falls back to the flat plugin (the missing per-id path is returned and named in the "plugin missing" message). Test: `tests.test_a6700_runctl_run` (`test_build_id_and_plugin_lookup`). Focused modules `test_a6700_runctl_run` + `test_a6700_run`: 60 tests OK. |
| Ladder | **The `ap-033f` rungs bind the plugin SHA** (`compare_identity`, `plugin_strict`); the tooling has no override. The appfw-G1 rung is bound the same way, so no fallback existed. A new ladder `ap-033f-rg` (`artifacts/a6700-boot/ladder-033f-rg.toml`, SHA-256 `2e76ebf5...`; same options and gates as `ap-033f`, only directories renamed) was built cold with the new plugin: `boot-uart` (guest 0.596 s), `appfw-G1` (guest 23.32 s), `first-screen-G7b`. The first build attempt failed on a relative `A6700_EMMC` path (`qemu-img` backing path); receipt `ladder-033f-rg-build-fail1.log`; second attempt with an absolute path succeeded (`ladder-033f-rg-build.log`). Rung G7b load point equals E9414's (guest 27,362,240,030 ns). |
| Machine options | `artifacts/a6700-boot/h28-033f-opts.txt` (`cp-adf-svc033f=on` included) |
| Gate files | `gates/e9415_gates.txt` (SHA `dda8052e...`): `e9414_gates.txt` with `X_027cde0c ... regs=x0,x1,x30 deref=x0+0x0:48`; `gates/e9415b_gates.txt` (SHA `babb9881...`): `X_027cde0c ... regs=x0,x1,x30 deref=x0+0x0:8 deref2=+0x0:24` plus `INV_br_1bdf66c rel 1bdf66c 40001fd6020040f9448c40a9420040f9 regs=x0,x2,x3,x30` |
| appFw | `artifacts/firmware/a6700-2.00/rootfs15/lib/appFw.so` SHA-256 `e65fd595...`; ELF VA + `0x100000` = Ghidra |

Observer-free: plugin only, no gdbstub, no stepping, no HMP. Runs start from the G7b rung and run a 35 s guest budget.

Commands:

```text
export QBIN=~/qemu-a6700-build/bins/snap-4c61eada/qemu-system-aarch64 A6700_EMMC=$PWD/artifacts/a6700-boot/emmc-full-live2.img
venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-033f-rg.toml build
venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/e9415-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-033f-rg \
  --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/h28-033f-opts.txt)" --gates artifacts/a6700-boot/gates/e9415_gates.txt \
  --budget 35 --log-level summary --max-wall 3600
# r2: same with --gates artifacts/a6700-boot/gates/e9415b_gates.txt, run dir e9415-r2
```

## 3. Hit log (r1: `e9415-r1/pc_gates.log`, r2: `e9415-r2/pc_gates.log`; identical icounts in both runs)

```text
HIT  X_027cde0c hits=1 vcpu=1 pc=0x7f6ec72e0c base=0x7f6c5a5000 icount=4539290
REGS X_027cde0c hit=1 x0=0x7f751684c8 x1=0x7f6c4859a0 x30=0x7f6ec72f04
DEREF  hit=1 addr=0x7f751684c8 len=48 data=f0c9ef0000000000 0000000000000000 ec447f6e7f000000 685a7f6e7f000000 20caef0000000000 0000000000000000   (r1)
DEREF2 hit=1 addr=0xefc9f0 len=24 data=20a37f6e7f000000 0000000000000000 606b16757f000000                                                       (r2)
HIT  X_027cde0c hits=2 vcpu=1 pc=0x7f6ec72e0c base=0x7f6c5a5000 icount=39750758
REGS X_027cde0c hit=2 x0=0x7f75167a08 x1=0x7f6c4859a0 x30=0x7f6ec72f04
DEREF  hit=2 addr=0x7f75167a08 len=48 data=70b6ef0000000000 0000000000000000 1433186e7f000000 4c46186e7f000000 00baef0000000000 0000000000000000   (r1)
DEREF2 hit=2 addr=0xefb670 len=24 data=ccc9e76e7f000000 0000000000000000 f09c15757f000000                                                        (r2)
HIT  INV_br_1bdf66c hits=1 vcpu=1 pc=0x7f6e18466c icount=44254133
REGS INV_br_1bdf66c hit=1 x0=0x7f75159cf0 x2=0x7f6ee7c9cc x3=0x7f75159cf0 x30=0x7f6ec72f04                                                       (r2)
```

Both runs: verdict `budget`, base `0x7f6c5a5000`, `sig_miss=0`, `base_changes=0`. [O] Gate hit counts and icounts of the shared gates equal E9414 (second `X_027cde0c` at 39,750,758).

## 4. Limits

- [U] The blocking call site inside `process_power_on` and the lock owner: no gate on `FUN_03237990` / `wait` thunk `0x0186b450` / `DAT_139bf6e8` yet. The model-lock attribution is [I] from the decompile (the only unbounded wait in the handler tree).
- [U] `FUN_01ad7488` and the presenter virtual calls were not decoded below the first call; any of them could also block.
- [A] Ghidra decompile under `v8A`; `variant_ambiguous` is flagged by the tool.
- Not repeated (owner run-minimization order): one ladder rebuild (needed because the plugin identity changed), one run (`r1`), one extra run (`r2`) for the deeper register dump (reason: the invoker is a member-function-pointer thunk and the target needed the heap functor). No control re-run, no second seed.
- No QEMU of this agent left running (see the ps check in the report).

## 5. Next boundary

One run from `ap-033f-rg` with gates (module-relative, signatures from appFw `e65fd595`) on `FUN_03237990` (`ELF 0x3137990`), the `wait` thunk (ELF `0x176b450`) with `regs=x0,x30`, and a `deref` of `DAT_139bf6e8` (Ghidra `0x139bf6e8`, ELF `0x138bf6e8`; needs an absolute-address read, i.e. a plugin option for `base+ELFVA` deref) to read the owner thread id at the stop; and the same on `~model_lock` `FUN_0323759c` to see who last released it. Static: decode `model::sequence_boot::run_i` for whether it holds the model lock across the CP-synchronous calls.
