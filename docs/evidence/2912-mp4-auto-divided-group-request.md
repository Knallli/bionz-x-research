# E2912 - Map the MP4 auto-divided group conversion request

2026-12-09. ILCE-6400 2.00 updater libmpr.so, M2B.

AviMMgrIf forwards RunConvertMp4AutoDividedGrpToCondition to the AviMMgr instance at this+0x2c. On the path after the manager guard succeeds, AviMMgr submits request 0x23000088 to 0x782806 with a 128-byte payload. Bytes 0..83 carry the by-value ContentCondition, bytes 84..107 the by-value EntryId, and offsets 108, 112 and 116 the next three unsigned-long arguments. Offset 120 carries the MPR::EntryId pointer and offset 124 the final unsigned long. The first 12 bytes originate in r1..r3; the rest originate on the incoming stack.

The MMgrIf implementation at 0x7ae124 returns 0x2c. In the AviMMgrIf wrapper, the instruction after the manager call begins preparing the 0x785664 tail call, passing the manager result in r2 and 0x351 in r1.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7AviMMgr38RunConvertMp4AutoDividedGrpToConditionEN11pub_EntryId16ContentConditionENS0_7EntryIdEmmmPN3MPR7EntryIdEm` | 0x0076ab68 | 316 |
| `_ZN9AviMMgrIf38RunConvertMp4AutoDividedGrpToConditionEN11pub_EntryId16ContentConditionENS0_7EntryIdEmmmPN3MPR7EntryIdEm` | 0x007a6b84 | 140 |
| `_ZN6MMgrIf38RunConvertMp4AutoDividedGrpToConditionEN11pub_EntryId16ContentConditionENS0_7EntryIdEmmmPN3MPR7EntryIdEm` | 0x007ae124 | 26 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 76ab68 7a6b84 7ae124`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay follows the interface entry into the manager and stops at its first helper. It resumes at the guard-success block with the original frame, and checks all 128 bytes immediately before dispatch. It separately replays MMgrIf through return. Argument bytes and the pointer value are synthetic. Backend interpretation, actual clip grouping, and any effect on tkhd or stsd remain open. The two manager exports retain DECOMPILED status and the base export retains SPEC_READY.

## Original-code replay

Save the script below as `artifacts/analysis/e2912.py` and run `python artifacts/analysis/e2912.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

```python
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC

u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
def image(suffix, digest, base):
    path = next(Path("firmware").rglob(suffix))
    assert sha256(path.read_bytes()).hexdigest() == digest
    with path.open("rb") as stream:
        for seg in ELFFile(stream).iter_segments():
            if seg["p_type"] == "PT_LOAD":
                addr = base + seg["p_vaddr"]
                start = addr & ~4095
                end = (addr + seg["p_memsz"] + 4095) & ~4095
                u.mem_map(start, end - start)
                u.mem_write(addr, seg.data())

image("nflasha15_unpacked/lib/libmpr.so", "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12", 0)
image("nflasha7_unpacked/lib/libc-2.11.2.so", "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb", 0x2000000)
def put(addr, value):
    u.mem_write(addr, pack("<I", value))
from unicorn.arm_const import (
    UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R7,
    UC_ARM_REG_R8, UC_ARM_REG_R9,
)
put(0xc08aac, 0x20601c0)  # updater libmpr memcpy GOT and relocated libc export
base = 0x3000000
u.mem_map(base, 0x10000)
interface, manager, stack, done = base, base+0x200, base+0x8000, base+0x9000
put(interface+0x2c,manager)
regs = (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)
def start(raw):
    for reg, value in zip(regs,[interface,*unpack("<III",raw[:12])]):
        u.reg_write(reg,value)
    u.mem_write(stack,raw[12:])
    u.reg_write(UC_ARM_REG_SP,stack)
    u.reg_write(UC_ARM_REG_LR,done|1)

for seed in (1,53,129):
    raw = bytes((seed+i)%256 for i in range(128))
    start(raw)
    u.emu_start(0x7a6b85,0x76ab68,count=1500)
    assert u.reg_read(UC_ARM_REG_PC)==0x76ab68
    assert u.reg_read(regs[0])==manager
    assert pack("<III",*(u.reg_read(r) for r in regs[1:]))==raw[:12]
    assert bytes(u.mem_read(u.reg_read(UC_ARM_REG_SP),116))==raw[12:]
    u.emu_start(0x76ab69,0x76ab88,count=40)
    assert u.reg_read(UC_ARM_REG_PC)==0x76ab88
    u.emu_start(0x76abd5,0x76ac1c,count=1200)
    assert u.reg_read(UC_ARM_REG_PC)==0x76ac1c
    assert [u.reg_read(r) for r in (regs[0],regs[1],regs[3])]==[manager,0x23000088,128]
    assert bytes(u.mem_read(u.reg_read(regs[2]),128))==raw
    start(raw)
    u.emu_start(0x7ae125,done,count=30)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    assert u.reg_read(regs[0])==0x2c
print("3 request layouts and 3 base returns passed")
```
