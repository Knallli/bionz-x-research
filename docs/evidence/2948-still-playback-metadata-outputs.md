# E2948 - Verify still playback file type, image count and color outputs

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M2F.

On successful metadata lookup, PlayStill preserves file type codes 0, 1 and 2 and maps other tested values to 255. GetColorInfo produces 1 only for backend code 2. GetImageCountInfo copies both 32-bit results into output offsets +0 and +4 in backend argument order.

The three queries load the receiver from player +0x5d10. The file type and color paths pass a temporary output at entry SP minus 28. For image count the second temporary is at entry SP minus 32. All successful calls return zero. Failure paths preserve the caller's output through error notification and pass the backend error in r1 to the method at vtable +0xe8.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN9PlayStill16GetStillFileTypeEPN3MPR13StillFileTypeE` | 0x003c9e88 | 88 |
| `_ZN9PlayStill17GetImageCountInfoEPN3MPR14ImageCountInfoE` | 0x003c9ee0 | 80 |
| `_ZN9PlayStill12GetColorInfoEPN3MPR15StillColorSpaceE` | 0x003c9f30 | 84 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 3c9e88 3c9ee0 3c9f30`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass covers 259 successful values and three backend errors for each accessor. The fixture supplies metadata and status at the backend calls, skips diagnostic routines and stops before error notification. The file type conversion at 0x723cf6 runs as original code. These contracts concern still playback. Physical media parsing and MP4 geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2948.py` and run `python artifacts/analysis/e2948.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

player=base
vt=base+0x2200
def put(address,value):
    u.mem_write(address,pack("<I",value))
put(player,vt)
put(vt+0xe8,0x401001)
put(player+0x5d10,0x1234)
def skip(engine,address,size,data):
    engine.reg_write(UC_ARM_REG_PC,engine.reg_read(UC_ARM_REG_LR))
for address in (0x3c8244,0x3c87e0,0x3c7f90,0x3a0db8):
    u.hook_add(UC_HOOK_CODE,skip,begin=address,end=address)
for entry,call,notify in [(0x3c9e88,0x3c9ea0,0x3c9ec2),(0x3c9ee0,0x3c9ef4,0x3c9f16),(0x3c9f30,0x3c9f42,0x3c9f64)]:
    for value,status in [(i,0) for i in [*range(256),256,0x80000000,0xffffffff]]+[(0,e) for e in (1,5,0x31000006)]:
        u.mem_write(output-1,b"X"*10)
        for reg,v in [(UC_ARM_REG_R0,player),(UC_ARM_REG_R1,output),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
            u.reg_write(reg,v)
        step(entry,call)
        assert regs()[:2]==[0x1234,stack-28]
        put(regs()[1],value)
        if entry==0x3c9ee0:
            assert regs()[2]==stack-32
            put(regs()[2],value^0xa5a5a5a5)
        u.reg_write(UC_ARM_REG_R0,status)
        step(call+4,notify if status else done)
        if status:
            assert regs()[:2]==[player,status] and regs()[3]==0x401001
            assert u.mem_read(output-1,10)==b"X"*10
        else:
            if entry==0x3c9ee0: expected=pack("<II",value,value^0xa5a5a5a5)
            elif entry==0x3c9e88: expected=pack("<I",value if value<=2 else 255)+b"XXXX"
            else: expected=pack("<I",int(value==2))+b"XXXX"
            assert u.mem_read(output-1,10)==b"X"+expected+b"X"
            assert regs()[0]==0 and u.reg_read(UC_ARM_REG_SP)==stack
print("786 still metadata cases passed")
```
