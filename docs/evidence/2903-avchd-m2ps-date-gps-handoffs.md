# E2903 - Trace AVCHD and M2PS folder-date and GPS metadata handoffs

2026-12-09. ILCE-6400 2.00 updater libmpr.so, M2C.

The AVCHD and M2PS GPS getters pass a 24-byte stack copy of the entry ID and forward both caller output pointers. AVCHD reads the backend object at this+0x3C and calls 0x68300C. M2PS reads it at this+0x44 and calls 0x6ED0D0. Their folder-date getters likewise use different backends but the same conditional nine-byte copy into the date output.

The date wrappers first invoke a helper with length 10. After the backend call, a zero status and a nonzero byte at frame+4 enable copying two halfwords from frame+6/+8 and five bytes from frame+0xA through +0xE. For both formats, flags 1 and 255 copied the same nine bytes. A zero flag or nonzero status skipped this copy. The three trailing fixture bytes survived in all eight date windows.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN16MMgrAvcHdIfoAcsr15GetGpsBasicInfoERKN11pub_EntryId7EntryIdEPbPN3MPR12GpsBasicInfoE` | 0x007af408 | 80 |
| `_ZN15MMgrM2psIfoAcsr15GetGpsBasicInfoERKN11pub_EntryId7EntryIdEPbPN3MPR12GpsBasicInfoE` | 0x007b995c | 80 |
| `_ZN16MMgrAvcHdIfoAcsr13GetFolderDateERKN11pub_EntryId7EntryIdEPN3MPR5T_LTME` | 0x007af63c | 104 |
| `_ZN15MMgrM2psIfoAcsr13GetFolderDateERKN11pub_EntryId7EntryIdEPN3MPR5T_LTME` | 0x007b9bbc | 104 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7af408 7b995c 7af63c 7b9bbc`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The two GPS runs stop on backend entry. The eight date runs start after backend return with a staged output buffer; their sentinels describe writes in that window only. Actual GPS values, filesystem dates and clip geometry remain untested.

## Original-code replay

Save the script below as `artifacts/analysis/e2903.py` and run `python artifacts/analysis/e2903.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
    for page in [0x7af000,0x7b9000]:
        file.seek(next(elf.address_offsets(page)))
        u.mem_map(page, 4096)
        u.mem_write(page, file.read(4096))
scratch = 0x3000000
u.mem_map(scratch, 4096)
out, sp, done = scratch+16, scratch+2048, scratch+3072
from unicorn.arm_const import UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R7
obj,src,flag,gps,frame=scratch+100,scratch+300,scratch+400,scratch+500,scratch+600
def run(entry,stop,regs):
    for reg,value in regs:
        u.reg_write(reg,value)
    u.emu_start(entry|1,stop,count=60)
    assert u.reg_read(UC_ARM_REG_PC)==stop

for entry,stop,offset in [(0x7af408,0x68300c,0x3c),(0x7b995c,0x6ed0d0,0x44)]:
    data=bytes(range(24))
    u.mem_write(src,data)
    u.mem_write(obj+offset,pack("<I",0xabcdef01))
    run(entry,stop,[(UC_ARM_REG_SP,sp),(UC_ARM_REG_R0,obj),(UC_ARM_REG_R1,src),
                    (UC_ARM_REG_R2,flag),(UC_ARM_REG_R3,gps)])
    copy=u.reg_read(UC_ARM_REG_R1)
    assert copy!=src and bytes(u.mem_read(copy,24))==data
    assert [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R2,UC_ARM_REG_R3)]==[0xabcdef01,flag,gps]
for entry,stop in [(0x7af65c,0x7af680),(0x7b9bdc,0x7b9c00)]:
    for status,present in [(0,1),(0,255),(0,0),(5,1)]:
        u.mem_write(out,b"X"*12)
        u.mem_write(frame+4,bytes([present,0])+bytes(range(1,10)))
        run(entry,stop,[(UC_ARM_REG_R0,status),(UC_ARM_REG_R4,out),(UC_ARM_REG_R7,frame)])
        expected=bytes(range(1,10))+b"XXX" if status==0 and present else b"X"*12
        assert bytes(u.mem_read(out,12))==expected
print("10 cases passed")
```
