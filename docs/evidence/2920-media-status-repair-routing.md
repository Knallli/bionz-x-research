# E2920 - Verify movie status and repair dispatch on media lookup failure

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1C.

FeaMediaAcsr returns different values when the media handle is zero or 0xffffffff, or the lookup yields a null receiver. GetPlayMovieStatus returns zero, GetRecMovieStatus returns one, and GetLastContentInfo plus the four repair calls return 0x31000006. GetRecMovieStatus also returns one for content type 0x100000 before accessing the handle. That result alone cannot confirm that the media was queried.

The common lookup at 0x54101c calls 0x7af0a0, which loads the object at handle +0x24 and uses vtable byte offset 0x18. The resulting receiver supplies slots 0x64, 0x6c and 0x180 for playback, recording and last-content information. BeginRepair, GetRepairTime, Repair and EndRepair use offsets 0x250, 0x254, 0x258 and 0x264. GetRepairTime passes its three output pointers in r2, r3 and the first stack word.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN12FeaMediaAcsr18GetPlayMovieStatusEmN3MPR11ContentTypeE` | 0x00541314 | 38 |
| `_ZN12FeaMediaAcsr17GetRecMovieStatusEmN3MPR11ContentTypeEb` | 0x0054135c | 48 |
| `_ZN12FeaMediaAcsr18GetLastContentInfoEmN3MPR11ContentTypeE` | 0x0054181a | 36 |
| `_ZN12FeaMediaAcsr11BeginRepairEmN3MPR10RepairTypeEPvm` | 0x00541f48 | 42 |
| `_ZN12FeaMediaAcsr13GetRepairTimeEmN3MPR10RepairTypeEPmS2_S2_` | 0x00541f72 | 46 |
| `_ZN12FeaMediaAcsr6RepairEmN3MPR10RepairTypeEbPh` | 0x00541fa0 | 42 |
| `_ZN12FeaMediaAcsr9EndRepairEmN3MPR10RepairTypeE` | 0x00541fea | 36 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 541314 54135c 54181a 541f48 541f72 541fa0 541fea`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The sentinel and special content paths run through return. For a synthetic non-null handle the replay stops at 0x7af0aa, supplies a null or synthetic lookup result and resumes at 0x7af0ac. It checks either the fallback or the next virtual call arguments. The seven exports remain DECOMPILED. Backend status semantics, repair effects and actual MP4 contents remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2920.py` and run `python artifacts/analysis/e2920.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

media, parent, vtable, receiver, methods = [base+i for i in (0,256,512,1024,2048)]
def put(address,value):
    u.mem_write(address,pack("<I",value))

put(media+0x24,parent)
put(parent,vtable)
put(vtable+0x18,0x4000001)
put(receiver,methods)
error = word(0x541048)
print(hex(error))
def start(entry,handle,kind):
    u.mem_write(stack,pack("<II",0x1234,0x5678))
    for reg,value in [(UC_ARM_REG_R0,base),(UC_ARM_REG_R1,handle),(UC_ARM_REG_R2,kind),
                      (UC_ARM_REG_R3,1),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)

def window(entry,stop):
    u.emu_start(entry|1,stop,count=150)
    assert u.reg_read(UC_ARM_REG_PC)==stop

cases = [
    (0x541314,0x54132c,0x64,UC_ARM_REG_R3,0),
    (0x54135c,0x54137e,0x6c,UC_ARM_REG_R5,1),
    (0x54181a,0x541834,0x180,UC_ARM_REG_R3,error),
    (0x541f48,0x541f68,0x250,UC_ARM_REG_R4,error),
    (0x541f72,0x541f96,0x254,UC_ARM_REG_R4,error),
    (0x541fa0,0x541fc0,0x258,UC_ARM_REG_R4,error),
    (0x541fea,0x542004,0x264,UC_ARM_REG_R3,error),
]
for entry,call,slot,reg,fallback in cases:
    for handle in (0,0xffffffff):
        start(entry,handle,6)
        window(entry,done)
        assert u.reg_read(UC_ARM_REG_R0)==fallback and u.reg_read(UC_ARM_REG_SP)==stack
    for result in (0,receiver):
        start(entry,media,6)
        window(entry,0x7af0aa)
        assert u.reg_read(UC_ARM_REG_R0)==parent and u.reg_read(UC_ARM_REG_R3)==0x4000001
        put(methods+slot,0x4001001+slot)
        u.reg_write(UC_ARM_REG_R0,result)
        if not result:
            window(0x7af0ac,done)
            assert u.reg_read(UC_ARM_REG_R0)==fallback
            continue
        window(0x7af0ac,call)
        assert u.reg_read(reg)==0x4001001+slot
        assert u.reg_read(UC_ARM_REG_R0)==receiver and u.reg_read(UC_ARM_REG_R1)==6
        if slot in (0x6c,0x250,0x254,0x258):
            assert u.reg_read(UC_ARM_REG_R2)==1
        if reg==UC_ARM_REG_R4:
            assert u.reg_read(UC_ARM_REG_R3)==0x1234
        if slot==0x254:
            assert word(u.reg_read(UC_ARM_REG_SP))==0x5678
start(0x54135c,0x5000000,0x100000)
window(0x54135c,done)
assert u.reg_read(UC_ARM_REG_R0)==1
print("29 media dispatch cases passed")
```
