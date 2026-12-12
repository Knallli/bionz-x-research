# E2925 - Verify content aspect conversion and clip metadata round trips

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M9R.

MprCnv converts SAspect IDs 0, 1, 2 and 3 to ContentAspect 0, 2, 1 and 4. Unsigned inputs above 3 also yield 2, so ContentAspect 2 alone cannot distinguish ID 1 from an out-of-range input.

The aspect routine takes its selector by value in r1. The other four read a word at [r1]. All write a word at [r0]. Both directions preserve essence mark IDs 0 through 11 and clip status IDs 0 through 3. Above those ranges the disassembly shows stores of 11 and 0 respectively before a diagnostic tail branch to 0x1938ba.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN6MprCnv29ConvertMprSAspectToContAspectEPN3MPR13ContentAspectENS0_7SAspectE` | 0x008738cc | 34 |
| `_ZN6MprCnv30ConvertMprToPubEssenceMarkTypeEPN11pub_EntryId15EssenceMarkTypeEPKN3MPR15EssenceMarkTypeE` | 0x008738f0 | 96 |
| `_ZN6MprCnv29ConvertMprToPubClipStatusTypeEPN11pub_EntryId14ClipStatusTypeEPKN3MPR14ClipStatusTypeE` | 0x00873950 | 56 |
| `_ZN6MprCnv30ConvertPubToMprEssenceMarkTypeEPN3MPR15EssenceMarkTypeEPKN11pub_EntryId15EssenceMarkTypeE` | 0x00873b90 | 96 |
| `_ZN6MprCnv29ConvertPubToMprClipStatusTypeEPN3MPR14ClipStatusTypeEPKN11pub_EntryId14ClipStatusTypeE` | 0x00873bf0 | 56 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8738cc 8738f0 873950 873b90 873bf0`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

All 291 calls completed without stubs. The 32 metadata calls cover the in-range round trips only. Diagnostic tails remain untested. No aspect ratio label, encoder mode or MP4 field placement follows from these numeric codes alone.

## Original-code replay

Save the script below as `artifacts/analysis/e2925.py` and run `python artifacts/analysis/e2925.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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


source = base + 0x800
def invoke(entry, value):
    u.mem_write(source, pack("<I",value))
    u.mem_write(output-1,b"X"*6)
    arg = value if entry==0x8738cc else source
    for reg,v in [(UC_ARM_REG_R0,output),(UC_ARM_REG_R1,arg),
                  (UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,v)
    u.emu_start(entry|1,done,count=100)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    assert word(source)==value and u.mem_read(output-1,1)==u.mem_read(output+4,1)==b"X"
    return word(output)
for i in [*range(256),256,0x80000000,0xffffffff]:
    assert invoke(0x8738cc,i)==([0,2,1,4][i] if i<4 else 2)
for forward,reverse,count in [(0x8738f0,0x873b90,12),(0x873950,0x873bf0,4)]:
    for i in range(count):
        public=invoke(forward,i)
        assert public==i and invoke(reverse,public)==i
print("259 aspect checks and 16 metadata round trips passed")
```
