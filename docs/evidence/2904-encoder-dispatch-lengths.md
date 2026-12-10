# E2904 - Verify encoder command selectors and payload lengths

2026-12-09. ILCE-6400 2.00 updater libmpr.so, M2D.

The lower EncStart, EncStop and EncClose routines pass operation values 1, 3 and 4 to 0x35AED4. For the one-record, mode-zero calls made by the three MprLibCore wrappers, each selects command 0x210. The subsequent memcpy lengths are 128, 16 and 16 bytes respectively. Close passes zero as the first stack word to 0x35AED4 even though it subsequently copies 16 bytes.

In these windows, mode zero selects command 0x1610 for counts above one and 0x210 otherwise. Nonzero mode selects 0x1520. Start shifts the count left seven bits and stop and close shift it left four bits. Start and stop pass the computed byte count on the stack; close computes it for the copy only. This locates the transfer containing the geometry fields described by E2896.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN10MprLibCore8EncStartEPN5MprIf13EncStartParamE` | 0x0087fcf0 | 180 |
| `_ZN10MprLibCore7EncStopEPN5MprIf12EncStopParamE` | 0x0087f35c | 64 |
| `_ZN10MprLibCore8EncCloseEPN5MprIf13EncCloseParamE` | 0x0087f39c | 76 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 87fcf0 87f35c 87f39c`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Twenty-four bounded cases staged the selection registers and then the helper return at the next instruction. They stop before both the helper call and the actual memcpy. Counts 0, 2 and 3 and nonzero mode are synthetic comparisons. Delivery, response status and recorded geometry remain unverified.

## Original-code replay

Save the script below as `artifacts/analysis/e2904.py` and run `python artifacts/analysis/e2904.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
    for page in [0x35e000,0x35f000]:
        file.seek(next(elf.address_offsets(page)))
        u.mem_map(page, 4096)
        u.mem_write(page, file.read(4096))
scratch = 0x3000000
u.mem_map(scratch, 4096)
out, sp, done = scratch+16, scratch+2048, scratch+3072
from unicorn.arm_const import (UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_R9, UC_ARM_REG_R10)
from struct import unpack
frame = sp + 24
for entry, call_site, copy_site, op in [(0x35f068,0x35f09a,0x35f0a4,1),
                                        (0x35ed44,0x35ed76,0x35ed80,3),
                                        (0x35eb36,0x35eb66,0x35eb70,4)]:
    for count in (0,1,2,3):
        for mode in (0,1):
            close = op == 4
            u.reg_write(UC_ARM_REG_SP,sp)
            u.reg_write(UC_ARM_REG_R7,frame)
            u.reg_write(UC_ARM_REG_R6 if close else UC_ARM_REG_R5,mode)
            u.reg_write(UC_ARM_REG_R10 if close else UC_ARM_REG_R9,count)
            u.mem_write(sp,b"X"*20)
            u.emu_start(entry|1,call_site,count=50)
            assert u.reg_read(UC_ARM_REG_PC)==call_site
            assert u.reg_read(UC_ARM_REG_R0)==(0x1520 if mode else (0x210 if count<=1 else 0x1610))
            assert u.reg_read(UC_ARM_REG_R1)==op
            length=count*(128 if op==1 else 16)
            assert unpack("<I",u.mem_read(sp,4))[0]==(0 if close else length)
            u.reg_write(UC_ARM_REG_R0,scratch+400)
            u.emu_start((call_site+4)|1,copy_site,count=12)
            assert u.reg_read(UC_ARM_REG_PC)==copy_site
            assert u.reg_read(UC_ARM_REG_R2)==length
print("24 dispatch and copy cases passed")
```
