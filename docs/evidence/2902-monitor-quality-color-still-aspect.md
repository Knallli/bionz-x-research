# E2902 - Verify monitor lookups for video quality, color and still aspect

2026-12-09. ILCE-6400 2.00 updater libmpr.so, M9R.

The a6400 monitor has 32 distinct display-pointer entries for video quality (selectors 0..31), five for video color format (0..4), and four for still aspect (0..3). Each table contains distinct pointers and excludes the shared out-of-range pointer 0xAD01C4. The unsigned comparison in each method sends larger selectors to that fallback.

The tables begin at 0xB2E0EC, 0xB2E0C8 and 0xB2A854 respectively. Each entry is a four-byte pointer. All three functions returned to the caller with the original SP on all 259 inputs per function. This extends the monitor evidence beyond the video-aspect lookup in E2890. The initial harness omitted the 0xB2E000 table page; the published harness includes it.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZNK10MprMonCtrl19CnvVideoColorFormatEN3MPR11ColorFormatE` | 0x0087538c | 28 |
| `_ZNK10MprMonCtrl15CnvVideoQualityEN3MPR8VQualityE` | 0x008753c4 | 28 |
| `_ZNK10MprMonCtrl14CnvStillAspectEN3MPR7SAspectE` | 0x00875480 | 28 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 87538c 8753c4 875480`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The 777 hook-free calls verify pointer selection. A monitor entry establishes neither encoder support for the corresponding selector nor a 3:2 video mode. Firmware strings are excluded.

## Original-code replay

Save the script below as `artifacts/analysis/e2902.py` and run `python artifacts/analysis/e2902.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

```python
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC

path = next(Path("firmware").rglob("nflasha15_unpacked/lib/libmpr.so"))
assert sha256(path.read_bytes()).hexdigest() == "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12"
u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
with path.open("rb") as file:
    elf = ELFFile(file)
    for page in [0x875000,0xb2a000,0xb2e000]:
        file.seek(next(elf.address_offsets(page)))
        u.mem_map(page, 4096)
        u.mem_write(page, file.read(4096))
scratch = 0x3000000
u.mem_map(scratch, 4096)
out, sp, done = scratch+16, scratch+2048, scratch+3072
for entry,count in [(0x87538c,5),(0x8753c4,32),(0x875480,4)]:
    table,fallback=unpack("<II",u.mem_read(entry+20,8))
    words=unpack("<"+"I"*count,u.mem_read(table,count*4))
    for value in [*range(256),256,0x80000000,0xffffffff]:
        u.reg_write(UC_ARM_REG_R1,value)
        u.reg_write(UC_ARM_REG_SP,sp)
        u.reg_write(UC_ARM_REG_LR,done|1)
        u.emu_start(entry|1,done,count=20)
        assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==sp
        assert u.reg_read(UC_ARM_REG_R0)==(words[value] if value<count else fallback)
    print(hex(table),hex(fallback),len(set(words)),[i for i,v in enumerate(words) if v==fallback])
```
