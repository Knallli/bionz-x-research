# E2940 - Verify codec and still image monitor selector tables

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M9R.

MprMonCtrl audio codec, audio type, still quality and still color space accept unsigned monitor indices through 4, 9, 1 and 2 respectively. All four return pointer 0xad01c4 above range. The video codec lookup has a dedicated literal for selector 255 distinct from its general fallback.

Each lookup takes r1 and returns a pointer in r0. The first four tables use four-byte entries at 0xb2e078, 0xb2e098, 0xb2e18c and 0xb2a944. Video codec selectors 0 through 9 load slots 0, 11, 1, 4, 3, 5, 6, 7, 8 and 2 relative to 0x876d64. Selector 255 uses slot 9 and other tested values use slot 10.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZNK10MprMonCtrl13CnvAudioCodecEN3MPR6ACodecE` | 0x00875338 | 28 |
| `_ZNK10MprMonCtrl12CnvAudioTypeEN3MPR9AudioTypeE` | 0x00875354 | 28 |
| `_ZNK10MprMonCtrl15CnvStillQualityEN3MPR8SQualityE` | 0x008753e0 | 28 |
| `_ZNK10MprMonCtrl18CnvStillColorSpaceEN3MPR15StillColorSpaceE` | 0x00875544 | 28 |
| `_ZNK10MprMonCtrl13CnvVideoCodecEN3MPR6VCodecE` | 0x00876cf8 | 156 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 875338 875354 8753e0 875544 876cf8`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass checks 1,295 original-code calls through return without stubs using a null receiver. No monitor text was read into the report. These diagnostic pointer tables cannot determine encoder availability or the MP4 sample-entry FourCC for a 3:2 recording.

## Original-code replay

Save the script below as `artifacts/analysis/e2940.py` and run `python artifacts/analysis/e2940.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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


def lookup(entry,i):
    for reg,value in [(UC_ARM_REG_R0,0),(UC_ARM_REG_R1,i),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)
    u.emu_start(entry|1,done,count=100)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    return u.reg_read(UC_ARM_REG_R0)

tables=[(0x875338,5,0xb2e078),(0x875354,10,0xb2e098),(0x8753e0,2,0xb2e18c),(0x875544,3,0xb2a944)]
slots=[0,11,1,4,3,5,6,7,8,2]
for i in [*range(256),256,0x80000000,0xffffffff]:
    for entry,count,table in tables:
        assert word(entry+20)==table and word(entry+24)==0xad01c4
        assert lookup(entry,i)==(word(table+4*i) if i<count else 0xad01c4)
    slot=slots[i] if i<10 else (9 if i==255 else 10)
    assert lookup(0x876cf8,i)==word(0x876d64+4*slot)
assert word(0x876d88)!=word(0x876d8c)
print("1295 monitor cases passed")
```
