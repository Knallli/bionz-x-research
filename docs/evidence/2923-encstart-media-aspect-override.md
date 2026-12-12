# E2923 - Trace the media-dependent aspect override in FeaCore EncStart

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1B.

FeaCore::EncStart can replace the stored recording aspect while building its local record. Helper 0x537be4 reads the word at core + target*0x108 + 0x1664. It uses a replacement only when outputs from 0x541144 and 0x54116a equal 1 and 2 respectively, and the output from 0x5417a6 is 0 or 1. Then the third output becomes the aspect. Other tested combinations preserve the stored selector.

At 0x532c0a EncStart stores the chosen aspect at frame +0x1c. At 0x532bfc it copies the resolution from target +0x1668 to frame +0x20 independently. The original target values survive. Resolution 4 reaches this local record even though the separate MprLibCore size helper rejects it. The three queries receive the same handle from target +0x1650. The helper compares output words without checking the query return codes.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore12SetRecAspectEPN5MprIf12VAspectParamEm` | 0x00530924 | 140 |
| `_ZN7FeaCore16SetRecDefinitionEPN5MprIf16VResolutionParamEm` | 0x005309b0 | 132 |
| `_ZN7FeaCore8EncStartEPN5MprIf14RecTargetParamEm` | 0x00532b10 | 1004 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 530924 5309b0 532b10`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Both setters run through return. The replay then stages registers at 0x532bc2, supplies synthetic output words and zero status at the three media call sites reached, and stops at 0x532c0c. This isolates selection logic. Actual media identities, failed-query output contents and transmission to MprLibCore remain open. The setter evidence supplements E2907. EncStart remains DECOMPILED.

## Original-code replay

Save the script below as `artifacts/analysis/e2923.py` and run `python artifacts/analysis/e2923.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
u.mem_map(base, 0x8000)
core, source = base, base+0x3100
stack, done = base+0x7000, base+0x7200

def word(address):
    return unpack("<I", u.mem_read(address, 4))[0]

def put(address, value):
    u.mem_write(address, pack("<I", value))

from unicorn.arm_const import UC_ARM_REG_R4, UC_ARM_REG_R7, UC_ARM_REG_R9
put(core+0x2bc,3)
u.mem_write(word(0x5309ac),bytes(1))
def window(entry,stop):
    u.emu_start(entry|1,stop,count=300)
    assert u.reg_read(UC_ARM_REG_PC)==stop

def set_field(entry,target,value):
    u.mem_write(source,pack("<II",target,value))
    for reg,arg in [(UC_ARM_REG_R0,core),(UC_ARM_REG_R1,source),(UC_ARM_REG_R2,1),
                    (UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,arg)
    window(entry,done)
    assert u.reg_read(UC_ARM_REG_R0)==0 and u.reg_read(UC_ARM_REG_SP)==stack

runs = 0
for target in (0,2):
    obj = core+0x108*target
    put(obj+0x1728,1)
    put(obj+0x1650,0x12345678)
    for aspect in (0,1,3,5):
        for resolution in (3,4,5,12):
            set_field(0x530924,target,aspect)
            set_field(0x5309b0,target,resolution)
            for first,second,third in [(0,2,0),(1,0,1),(1,2,0),(1,2,1),(1,2,2),(1,2,255)]:
                u.mem_write(stack,bytes([0xcc])*64)
                for reg,arg in [(UC_ARM_REG_R4,core),(UC_ARM_REG_R7,stack),
                                (UC_ARM_REG_SP,stack),(UC_ARM_REG_R9,target)]:
                    u.reg_write(reg,arg)
                window(0x532bc2,0x537c06)
                for site,value,required in [(0x537c06,first,1),(0x537c1a,second,2),(0x537c2c,third,None)]:
                    assert u.reg_read(UC_ARM_REG_PC)==site
                    assert u.reg_read(UC_ARM_REG_R1)==0x12345678
                    put(u.reg_read(UC_ARM_REG_R2),value)
                    u.reg_write(UC_ARM_REG_R0,0)
                    if value!=required:
                        window(site+4,0x532c0c)
                        break
                    window(site+4,0x537c1a if site==0x537c06 else 0x537c2c)
                override = first==1 and second==2 and third in (0,1)
                assert word(stack+0x1c)==(third if override else aspect)
                assert word(stack+0x20)==resolution
                assert word(obj+0x1664)==aspect and word(obj+0x1668)==resolution
                runs += 1
print(runs,"aspect selection cases passed")
```
