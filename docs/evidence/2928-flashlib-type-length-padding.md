# E2928 - Verify FlashLib file length limits and padding writes

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1A.

FlashLib reads 38 distinct file type records at 0xc1c3f8 with stride 16. Unknown IDs return flag 1 and both lengths 0x1f800. SetPaddingData always writes a two-byte header, even for requested lengths 0 and 1.

Each record has a 32-bit ID at +0, check flag at +4, base length at +8 and maximum at +12. The scan tests the 0xffffffff terminator before matching r0. Type 16 gives flag 1, base 645120 and maximum 903168. Six distinct result tuples occur. The padding routine writes 0xf0 to [r0] and the low byte of unsigned (r1 - 2) shifted right once to [r0+1]. Lengths over 2 zero exactly r1 - 2 trailing bytes. The count byte wraps at length 514.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN8FlashLib14GetIdCheckFlagEm` | 0x0034b38c | 40 |
| `_ZN8FlashLib20GetFileTypeMaxLengthEm` | 0x0034b3b4 | 44 |
| `_ZN8FlashLib21GetFileTypeBaseLengthEm` | 0x0034b3e0 | 44 |
| `_ZN8FlashLib14SetPaddingDataEPhm` | 0x0034b40c | 30 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 34b38c 34b3b4 34b3e0 34b40c`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 777 lookup calls and 521 padding calls per pass ran to return without stubs. The fixture provides space for both header bytes even for short inputs. The original updater libc memset is bound through the GOT. These FlashLib limits cannot be applied to MP4 sample sizes or SD clip limits without a caller trace.

## Original-code replay

Save the script below as `artifacts/analysis/e2928.py` and run `python artifacts/analysis/e2928.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
put(0xc08de8,0x205fa10)

base=0x3000000
u.mem_map(base,0x8000)
stack,done=base+0x6000,base+0x7000
def call(entry,a,b=0):
    for reg,value in [(UC_ARM_REG_R0,a),(UC_ARM_REG_R1,b),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)
    u.emu_start(entry|1,done,count=50000)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    return u.reg_read(UC_ARM_REG_R0)
table=0xc1c3f8
for literal in [0x34b3b0,0x34b3dc,0x34b408]:
    assert unpack("<I",u.mem_read(literal,4))[0]==table
rows={}
for i in range(4096):
    key,flag,low,high=unpack("<4I",u.mem_read(table+16*i,16))
    if key==0xffffffff:
        break
    rows.setdefault(key,(flag,low,high))
else:
    raise AssertionError("missing terminator")
keys=set(range(256))|set(rows)|{256,0x80000000,0xffffffff}
for k in keys:
    assert tuple(call(a,k) for a in (0x34b38c,0x34b3e0,0x34b3b4))==rows.get(k,(1,0x1f800,0x1f800))
for n in range(521):
    p=base+16
    u.mem_write(p-1,b"X"*524)
    assert call(0x34b40c,p,n)==0
    expected=bytes([240,((n-2)>>1)&255])+bytes(max(0,n-2))
    assert u.mem_read(p-1,len(expected)+2)==b"X"+expected+b"X"
print(i,len(rows),len(keys),len(set(rows.values())),rows[16])
```
