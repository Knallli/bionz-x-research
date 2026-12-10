# E2905 - Trace planning metadata dispatch arguments

2026-12-09. ILCE-6400 2.00 updater libmpr.so, M2E.

AviMMgrIf loads its planning-metadata receiver from this+0x2c. SetPlanningMeta, GetPlanningMeta and GetPlanningMetaFileInfoList select byte offsets 0x294, 0x290 and 0x28c in that receiver's vtable. All three preserve incoming r1 through r3 for the indirect call. GetPlanningMeta also forwards the caller's first stack word (the final unsigned-long argument) to the new stack top. After dispatch each wrapper passes the callee result in r2 to 0x785664 with r0=2 and r1=0x3a9, 0x3a8 or 0x3a7 respectively.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN9AviMMgrIf15SetPlanningMetaEN3MPR20PlanningMetaLoadTypeEPcm` | 0x007a3394 | 60 |
| `_ZN9AviMMgrIf15GetPlanningMetaEN3MPR19PlanningMetaSrcTypeEPcPNS0_25PlanningEssenceMarkAssignEm` | 0x007a33d0 | 68 |
| `_ZN9AviMMgrIf27GetPlanningMetaFileInfoListEmPN3MPR20PlanningMetaFileInfoEm` | 0x007a3414 | 60 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7a3394 7a33d0 7a3414`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

```python
from pathlib import Path
import sys, sqlite3
from elftools.elf.elffile import ELFFile
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from hashlib import sha256
db=sqlite3.connect('file:artifacts/analysis/libmpr-map/libmpr_map.sqlite?mode=ro',uri=True)
path=next(Path('firmware').rglob('0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so'))
assert sha256(path.read_bytes()).hexdigest()=='40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12'
with path.open('rb') as f:
 e=ELFFile(f)
 for arg in sys.argv[1:]:
  a=int(arg,16)
  sym,n=db.execute('select symbol,size from exports where vaddr=?',(a,)).fetchone()
  print(hex(a),n,sym)
  f.seek(next(e.address_offsets(a)))
  for i in Cs(CS_ARCH_ARM,CS_MODE_THUMB).disasm(f.read(n),a): print(hex(i.address),i.mnemonic,i.op_str)
```

The offline replay uses synthetic receiver and argument values and ends immediately before BLX. The post-call observations come from disassembly. Concrete receiver implementations, serialized planning metadata, CLIP/MEDIAPRO.XML contents and recorded dimensions remain open. The three existing export entries retain DECOMPILED status.

## Original-code replay

Save the script below as `artifacts/analysis/e2905.py` and run `python artifacts/analysis/e2905.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

```python
from hashlib import sha256
from pathlib import Path
from struct import pack
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R5,
    UC_ARM_REG_SP, UC_ARM_REG_PC,
)

image = next(Path("firmware").rglob("0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so"))
assert sha256(image.read_bytes()).hexdigest() == "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12"
with image.open("rb") as stream:
    elf = ELFFile(stream)
    stream.seek(next(elf.address_offsets(0x7a3000)))
    code = stream.read(4096)

for entry, call, slot in [(0x7a3394,0x7a33a4,0x294), (0x7a33d0,0x7a33e4,0x290),
                          (0x7a3414,0x7a3424,0x28c)]:
    for seed in [0, 0x1234, 0xffff0000]:
        cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        cpu.mem_map(0x7a3000, 4096)
        cpu.mem_write(0x7a3000, code)
        obj, receiver, table, stack = 0x3000000, 0x3000100, 0x3000200, 0x3000e00
        cpu.mem_map(obj, 4096)
        target = 0x4000001 + 2 * slot
        for address, value in [(obj+0x2c, receiver), (receiver, table),
                               (table+slot, target), (stack, seed+4)]:
            cpu.mem_write(address, pack("<I", value))
        args = [UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
        for index, reg in enumerate(args, 1):
            cpu.reg_write(reg, seed+index)
        cpu.reg_write(UC_ARM_REG_R0, obj)
        cpu.reg_write(UC_ARM_REG_SP, stack)
        cpu.emu_start(entry | 1, call, count=20)
        assert cpu.reg_read(UC_ARM_REG_PC) == call
        assert cpu.reg_read(UC_ARM_REG_R0) == receiver
        assert cpu.reg_read(UC_ARM_REG_R5) == target
        assert [cpu.reg_read(reg) for reg in args] == [seed+1,seed+2,seed+3]
        if slot == 0x290:
            assert cpu.mem_read(cpu.reg_read(UC_ARM_REG_SP), 4) == pack("<I", seed+4)
print("9 planning-metadata dispatch cases passed")
```
