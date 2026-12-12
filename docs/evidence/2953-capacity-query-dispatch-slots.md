# E2953 - Trace capacity queries to their virtual dispatch slots

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M1B.

GetMovieFaceRemain, GetStillRemain and GetRemain preserve the caller-supplied handle through two preliminary calls. Their tail destinations are 0x543fc6, 0x543ac0 and 0x543730. A null handle returns 5 there. A non-null handle becomes the virtual receiver, with slot offsets +0x19c, +0x170 and +0x160 respectively.

The public wrapper restores its stack before the tail transfer. The inner call returns the virtual result unchanged in the tested cases.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN5MprIf18GetMovieFaceRemainEm` | 0x008a002c | 40 |
| `_ZN5MprIf14GetStillRemainEm` | 0x008a01bc | 40 |
| `_ZN5MprIf9GetRemainEm` | 0x008a01e4 | 40 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8a002c 8a01bc 8a01e4`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay supplies the two preliminary call results and the virtual method result. It checks null and distinct non-null handles, separate vtables and four return values. Calculation of remaining capacity, its units and frame dimensions remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2953.py` and run `python artifacts/analysis/e2953.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
obj=base
u.mem_write(obj,pack("<I",0x98765432))
for entry,inner,slot in [(0x8a002c,0x543fc6,0x19c),(0x8a01bc,0x543ac0,0x170),(0x8a01e4,0x543730,0x160)]:
    for handle in (0,base+0x800,base+0x1800):
        for result in (0,5,0x80000000,0xffffffff):
            if handle:
                vt=handle+0x200
                callback=handle+0x600
                u.mem_write(handle,pack("<I",vt))
                u.mem_write(vt+slot,pack("<I",callback|1))
            for reg,value in [(UC_ARM_REG_R0,obj),(UC_ARM_REG_R1,handle),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
                u.reg_write(reg,value)
            step(entry,0x88281a)
            assert regs()[0]==handle
            u.reg_write(UC_ARM_REG_R0,0x12345678)
            step(entry+14,0x882a48)
            assert regs()[1:3]==[0,0x12345678]
            u.reg_write(UC_ARM_REG_R0,0x87654321)
            step(entry+24,inner)
            assert regs()[:2]==[0x98765432,handle] and u.reg_read(UC_ARM_REG_SP)==stack
            if handle:
                step(inner,callback)
                assert regs()[0]==handle
                u.reg_write(UC_ARM_REG_R0,result)
                step(inner+16,done)
            else:
                step(inner,done)
            assert regs()[0]==(result if handle else 5) and u.reg_read(UC_ARM_REG_SP)==stack
print("36 capacity dispatch cases passed")
```
