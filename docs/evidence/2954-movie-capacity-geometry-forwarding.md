# E2954 - Trace movie capacity geometry arguments and still mode selection

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M2A.

GetMovieRemain forwards content type, first picture size and first codec in r1 through r3. Second picture size, second codec and both quality selectors occupy four consecutive stack words copied to entry SP minus 32 for the call to 0x76b550. GetMovieRemainWithParam passes the parameter pointer unchanged to 0x76b654. Both use manager +0x2c relative to the interface object and conversion tag 0x71.

GetStillContentsRemain selects 0x7a1258 with the interface receiver for mode 2. Other tested modes dispatch through the manager vtable at +0xdc. Both paths retain the three input arguments and use conversion tag 0x323.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN9AviMMgrIf22GetStillContentsRemainEN3MPR12StillRecTypeEmNS0_14RemainCalcModeE` | 0x007a6ef8 | 68 |
| `_ZN9AviMMgrIf23GetMovieRemainWithParamEPN5MprIf19GetMovieRemainParamE` | 0x007a6fac | 56 |
| `_ZN9AviMMgrIf14GetMovieRemainEN3MPR11ContentTypeENS0_9VPictSizeENS0_6VCodecES1_S2_NS0_8VQualityES3_` | 0x007a6fe4 | 76 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7a6ef8 7a6fac 7a6fe4`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass exercises 75 combinations across three entry points, five modes or argument values and five supplied statuses. The firmware status converter runs through return. The backend capacity formula and accepted picture-size values for physical 3:2 recording remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2954.py` and run `python artifacts/analysis/e2954.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

obj,manager=base,base+0x1000
u.mem_write(obj+0x28,pack("<II",0x12345678,manager))
vt,callback=base+0x2000,base+0x3000
u.mem_write(manager,pack("<I",vt))
u.mem_write(vt+0xdc,pack("<I",callback|1))
for mode in (0,1,2,3,0xffffffff):
    for status,expected in [(0,0),(1,26),(0x31000006,8),(0x3100001c,256),(0xffffffff,26)]:
        for entry in (0x7a6ef8,0x7a6fac,0x7a6fe4):
            fields=[0x36,0x18,mode,0x29,0x33,0x44,0x55]
            tail=pack("<4I",*fields[3:])
            u.mem_write(stack,tail)
            for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR),
                                 (obj,*fields[:3],stack,done|1)):
                u.reg_write(reg,value)
            if entry==0x7a6ef8:
                step(entry,0x7a1258 if mode==2 else callback)
                assert regs()==[obj if mode==2 else manager,*fields[:3]]
                resume=0x7a6f08 if mode==2 else 0x7a6f14
                tag=0x323
            elif entry==0x7a6fac:
                step(entry,0x76b654)
                assert regs()[:2]==[manager,fields[0]]
                resume,tag=0x7a6fba,0x71
            else:
                step(entry,0x76b550)
                assert regs()==[manager,*fields[:3]]
                assert u.reg_read(UC_ARM_REG_SP)==stack-32 and u.mem_read(stack-32,16)==tail
                resume,tag=0x7a7002,0x71
            u.reg_write(UC_ARM_REG_R0,status)
            step(resume,0x785664)
            assert regs()[:3]==[2,tag,status]
            step(0x785664,done)
            assert regs()[0]==expected and u.reg_read(UC_ARM_REG_SP)==stack
print("75 capacity routing cases passed")
```
