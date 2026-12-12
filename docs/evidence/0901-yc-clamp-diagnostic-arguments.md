# E0901 — YC clamp diagnostic arguments

2026-12-12. Verified offline on the ILCE-6400 2.00 updater. This corrects
the logger attribution in E0869 (SPICA) and E0880. Both original Thumb
diagnostics load the logged values from the following addresses.

| Label | Left | Right |
| --- | --- | --- |
| ARC clamp | `0xf301118c..0xf3011198` | `0xf311118c..0xf3111198` |
| ARC offset | `0xf3000880` | `0xf3100880` |
| NR_STL clamp | `0xf3014a00..0xf3014a0c` | `0xf3114a00..0xf3114a0c` |
| NR_STL offset | `0xf3000684` | `0xf3100684` |

## Reproduce

Set `IMAGE` to the unpacked `nflasha3_unpacked/av-cam.bin`. The check uses
Python 3.15, Capstone 5 and Unicorn 2.1.4. Each synthetic MMIO word contains
its own address. Start a fresh fixture for each argument setup and stop
before the call to `0x6393ff0c`. Reject any unexpected call or early stop.

```sh
python3 -c '
import hashlib, struct, sys
from pathlib import Path
import capstone as c
import unicorn as u
from unicorn import arm_const as a
image = Path(sys.argv[1]).read_bytes()
assert hashlib.sha256(image).hexdigest() == "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
base = 0x635c6000
thumb = c.Cs(c.CS_ARCH_ARM, c.CS_MODE_THUMB)
for start in (0x63951510, 0x63951628):
    begin = start
    for pc, size, op, args in thumb.disasm_lite(image[start-base:start-base+180], start):
        if op != "bl":
            continue
        assert args == "#0x6393ff0c"
        vm = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_THUMB)
        code = start & ~4095
        vm.mem_map(code, 4096, u.UC_PROT_READ | u.UC_PROT_EXEC)
        vm.mem_write(code, image[code-base:code-base+4096])
        for channel in (0xf3000000, 0xf3100000):
            for offset in (0, 0x11000, 0x14000):
                page = channel + offset
                vm.mem_map(page, 4096, u.UC_PROT_READ)
                vm.mem_write(page, struct.pack("<1024I", *range(page, page+4096, 4)))
        vm.mem_map(0x1000000, 4096, u.UC_PROT_READ | u.UC_PROT_WRITE)
        vm.reg_write(a.UC_ARM_REG_SP, 0x1000800)
        vm.emu_start(begin | 1, pc, count=40, timeout=50000)
        assert vm.reg_read(a.UC_ARM_REG_PC) == pc
        fmt = vm.reg_read(a.UC_ARM_REG_R0) - base
        label = image[fmt:fmt+96].split(b"\0")[0].decode()
        values = [vm.reg_read(r) for r in (a.UC_ARM_REG_R1, a.UC_ARM_REG_R2, a.UC_ARM_REG_R3)]
        values.append(struct.unpack("<I", vm.mem_read(vm.reg_read(a.UC_ARM_REG_SP), 4))[0])
        print(hex(pc), label.split("%")[0].strip(), list(map(hex, values[:label.count("%")])))
        begin = pc + size
' "$IMAGE"
```

The first ARC call sites were `0x63951528` and `0x63951640`. The first
NR_STL calls were `0x63951574` and `0x6395168c`. Each clamp call used four
consecutive words. Pairing a nearby label with a load sequence had assigned
the ARC words to NR_STL. Only the argument sources and labels are established.
In a control with each word XORed with `0x55555555`, all 42 arguments
changed accordingly across 18 stops. The logger itself did not run. Pixel effects, real register values and
the stripe handoff remain unverified. No device was accessed.
