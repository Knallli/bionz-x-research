# E2935 - Verify recording monitor bounds and special selector 255

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M9R.

MprMonCtrl handles 255 separately from the default case in the TV system and simultaneous recording internal stop lookups. The recording date code, recording source, loop mode and support definition lookups instead use unsigned upper bounds 4, 1, 2 and 1 respectively.

The selector arrives in r1 and the pointer returns in r0. Four-byte pointer tables begin at 0xb2a878, 0xb2a8a0, 0xb2a994 and 0xb2a920 in that order. TV selectors 0, 1, 2, 3 and 255 use literal slots 0x875430, 0x875444, 0x875434, 0x875438 and 0x87543c, with default 0x875440. Simultaneous stop selectors 0, 1 and 255 use 0x876c30, 0x876c38 and 0x876c34, with default 0x876c2c.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZNK10MprMonCtrl11CnvTvSystemEN3MPR8TvSystemE` | 0x008753fc | 76 |
| `_ZNK10MprMonCtrl14CnvRecDateCodeEN3MPR8DateCodeE` | 0x0087549c | 28 |
| `_ZNK10MprMonCtrl12CnvRecSourceEN3MPR9RecSourceE` | 0x008754b8 | 28 |
| `_ZNK10MprMonCtrl14CnvLoopRecModeEN3MPR11LoopRecModeE` | 0x00876bf0 | 28 |
| `_ZNK10MprMonCtrl28CnvSimultRecInternalStopModeEN3MPR25SimultRecInternalStopModeE` | 0x00876c0c | 48 |
| `_ZNK10MprMonCtrl20CnvSupportDefinitionEN3MPR17SupportDefinitionE` | 0x00875528 | 28 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8753fc 87549c 8754b8 876bf0 876c0c 875528`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass executes 1,554 original-code calls through return without stubs and compares pointer identities only. The fixture uses a null receiver because these paths do not dereference it. Monitor lookup bounds cannot establish recording acceptance, resolution or MP4 sample-entry values.

## Original-code replay

Save the script below as `artifacts/analysis/e2935.py` and run `python artifacts/analysis/e2935.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
tables=[(0x87549c,5,0xb2a878),(0x8754b8,2,0xb2a8a0),(0x876bf0,3,0xb2a994),(0x875528,2,0xb2a920)]
tv={0:0x875430,1:0x875444,2:0x875434,3:0x875438,255:0x87543c}
stop={0:0x876c30,1:0x876c38,255:0x876c34}
for i in [*range(256),256,0x80000000,0xffffffff]:
    for entry,count,table in tables:
        assert word(entry+20)==table
        assert lookup(entry,i)==(word(table+4*i) if i<count else word(entry+24))
    assert lookup(0x8753fc,i)==word(tv.get(i,0x875440))
    assert lookup(0x876c0c,i)==word(stop.get(i,0x876c2c))
assert word(tv[255])!=word(0x875440) and word(stop[255])!=word(0x876c2c)
print("1554 monitor lookups passed")
```
