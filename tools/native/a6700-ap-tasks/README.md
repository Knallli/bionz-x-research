# a6700-ap-tasks

Offline process / thread / VMA walker for the AP half (Linux 4.9, arm64, 39-bit VA) of a co-sim
pair rung (F-171). Read-only; no machine runs. Fails closed: any failed check prints
`a6700-ap-tasks: <check>` and exits 2, with no partial listing.

## Inputs and setup

- Build (once per host, on the side that runs it): `cargo build --release --manifest-path tools/native/a6700-ap-tasks/Cargo.toml`
- Kernel symbols: `artifacts/a6700-boot/analysis/vmlinux-kallsyms.txt` (nm format, from
  `vmlinux-kallsyms.elf`, `docs/A6700_SESSION_SETUP.md` section 2.6) or `--kallsyms FILE`.
  Needs `init_task`, `_end`; uses `swapper_pg_dir` and `kimage_voffset` when present.
- Memory, either: `--rung NAME [--store DIR]` (run from the repository root, in WSL; spawns
  `python3 -m tools.research.a6700_ram --ap --serve`, the existing qcow2/vmstate reader, so no
  second snapshot reader exists), or `--raw FILE [--raw-base PA]` (flat RAM image, default base 0x400000000).

```
a6700-ap-tasks --rung f085-e81501 --store ~/a6700-store [--pid N] [--threads] [--show-offsets] [--json]
```

Output: per task pid (tgid), tid, comm, state, a wait hint and the saved kernel PC with the first
kernel frames. `--pid N` lists that process's threads and its VMA table (start, end, perm, flags, file).

## How each offset was derived (GPL tree `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel`)

Config facts from its `.config`: `ARM64_4K_PAGES`, `ARM64_VA_BITS=39`, `THREAD_INFO_IN_TASK=y`,
`VMAP_STACK=y` (kernel stacks are vmalloc addresses, so reads walk `swapper_pg_dir`; THREAD_SIZE
is 0x4000 per `asm/memory.h`), `NR_CPUS=4`, `SCHED_INFO` off, `KASAN` off, no KASLR.

- `task_struct` fields (`state stack tasks pid tgid thread_group comm mm cpu_ctx_pc`) depend on
  config, so they are **located in the snapshot** from anchors, each an [O] check with its candidate
  count (`--show-offsets`): `comm` = the one `swapper` string in `init_task` (checked `swapper/0`);
  `tasks` = lowest `list_head` whose cycle has printable comm everywhere (back links checked);
  `stack` = slot holding an image VA in `init_task` and a page-aligned kernel VA in every other task,
  `state` the member before it (4.9 `sched.h`); `mm` = 0 in `init_task`, equal to `active_mm`
  in user tasks; `pid`/`tgid` = unique pair, 0 for `init_task`, 1 for the next task, `tgid` next word;
  `thread_group` = first list whose members share tgid; `cpu_context.pc` = the slot where most tasks save a pc in
  `__switch_to` (order x19..x28, fp, sp, pc; fp is `pc-16`).
- `mm_struct.mmap`=0, `vm_area_struct` start 0, end 8, next 16, `vm_mm` 64, `vm_flags` 80, `vm_file` 160,
  `file.f_path.dentry` 24, dentry `d_parent` 24, `d_name.name` 40, `d_iname` 56: computed from the 4.9
  struct definitions; confirmed on walked data (page-aligned ascending VMAs, `vm_mm` equals the mm,
  readable dentry names). `--offsets FILE` (lines `name = number`) overrides when a check fails.
- `pt_regs` (syscall hint): `task_pt_regs(p) = stack + THREAD_SIZE - sizeof(pt_regs)` (`processor.h`),
  `sizeof = 0x140` (regs, sp, pc, pstate, orig_x0, syscallno, orig_addr_limit, unused, stackframe[2]),
  `syscallno` at +0x118, x8 at +0x40. [O] on a rung: pstate 0x60000000 at regs+0x108, syscallno equals x8.
- Address translation: `_text`..`_end` by `kimage_voffset` (checked against `--text-pa`, default RAM base + 0x80000);
  other kernel VAs by a 3-level 4 KiB walk; linear map = `VA - PAGE_OFFSET + 0x400000000`. Absent pages are errors.
- Wait hint: syscall name and first args from the saved `pt_regs` (futex: uaddr, op, val), plus a
  frame-pointer unwind from the saved fp. [I] only: it describes the last syscall entry, not a guarantee the
  task still sleeps there.

## Kernel modules (F-203)

`--modules` lists the loaded modules from the kernel `modules` list (symbol `modules` in the kallsyms file):
name, core base and size. `struct module` fields used: `list` at +8 and `name` at +24 (4.9 layout); the
`core_layout` {base, size} offset is located as the first 8-aligned offset where every module has a
page-aligned base and a size that contains the `struct module` itself, and the tool stops when none or
several offsets fit. `--gate FILE.ko SYMBOL[+OFF]` recomputes the module's core section layout
(`layout_sections`), requires it to round to the loaded size, and prints `LABEL abs 0xADDR`.
`--write-maps FILE [--avcam av-cam.bin]` writes `/proc/<pid>/maps` style lines (modules and `av-cam.bin` at
`0xffffffc001000000`) for `a6700_gate_hits --maps`. Tested on constructed memory and a constructed `.ko`; a
real-rung run is still open.
