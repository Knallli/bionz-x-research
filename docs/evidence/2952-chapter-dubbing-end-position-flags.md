# E2952 - Verify chapter dubbing end-position status flags

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M2E.

DcfChpList, McfChpList and XavcChpList read a pointer at object +0xcc and then read its first word. If either pointer is null, UpdateDubbingEndPosition returns 10. Otherwise the first word becomes the backend receiver. Status zero sets the first flag, status 11 sets the second, and all other tested statuses clear both.

The three backend destinations are 0x466a54, 0x7067fc and 0x93fbf8 respectively. Each receives the flags in r1 and r2 and the unchanged 32-bit end position in r3.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN10DcfChpList24UpdateDubbingEndPositionEN3MPR5ErrCdEm` | 0x004cc170 | 144 |
| `_ZN10McfChpList24UpdateDubbingEndPositionEN3MPR5ErrCdEm` | 0x004d7368 | 144 |
| `_ZN11XavcChpList24UpdateDubbingEndPositionEN3MPR5ErrCdEm` | 0x004d9d50 | 144 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 4cc170 4d7368 4d9d50`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass checks 486 paths across both null guards, the valid receiver, 18 status codes and three positions. The fixture skips the diagnostic and temporary initialization calls, and stops on entry to the backend. The position units, on-disk chapter updates and MP4 geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2952.py` and run `python artifacts/analysis/e2952.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
from unicorn.arm_const import UC_ARM_REG_R2

base = 0x3000000
u.mem_map(base,0x8000)
logger, output, stack, done = [base+i for i in (0,0x400,0x6000,0x7000)]
def word(address):
    return unpack("<I",u.mem_read(address,4))[0]

from unicorn.arm_const import UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5



from unicorn import UC_HOOK_CODE
def step(a,b):
    hook=u.hook_add(UC_HOOK_CODE,lambda engine,*args:engine.emu_stop(),begin=b,end=b)
    u.emu_start(a|1,b,count=4000)
    u.hook_del(hook)
    assert u.reg_read(UC_ARM_REG_PC)==b
def regs():
    return [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
obj, slot, chapter = base, base + 0x1000, base + 0x2000
count = 0
for entry, target in [(0x4cc170,0x466a54),(0x4d7368,0x7067fc),(0x4d9d50,0x93fbf8)]:
    for level in (0,1,2):
        u.mem_write(obj+0xcc,pack("<I",slot if level else 0))
        u.mem_write(slot,pack("<I",chapter if level==2 else 0))
        for status in [*range(16),0x80000000,0xffffffff]:
            for position in (0,0x12345678,0xffffffff):
                for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_SP,UC_ARM_REG_LR),
                                     (obj,status,position,stack,done|1)):
                    u.reg_write(reg,value)
                step(entry,entry+22)
                if level==2:
                    step(entry+26,entry+38)
                    assert regs()[0]==stack-28
                    step(entry+42,target)
                    assert regs()==[chapter,int(status==0),int(status==11),position]
                else:
                    step(entry+26,done)
                    assert regs()[0]==10 and u.reg_read(UC_ARM_REG_SP)==stack
                count+=1
print(count,"chapter end-position paths passed")
```
