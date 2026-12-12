# E2946 - Verify MP4 and XAVC GPS requests and folder date validity

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M2E.

The MP4 and XAVC IFO accessors copy the full 24-byte entry ID for GPS lookup. Folder date lookup uses only words +4 and +16 from that ID. Each date accessor clears ten destination bytes first, then copies nine bytes only for a successful lookup with a nonzero validity byte.

GPS dispatch at 0x7bb7fc and 0x7c126c uses the receiver at object +0x48, a private copy at entry SP minus 48, and the original two output pointers. Date dispatch at 0x7bb9f0 and 0x7c13e4 places a result record at entry SP minus 36. On success it takes result bytes +2 through +10 into output bytes +0 through +8. Output byte +9 remains zero. Both GPS wrappers pass tag 0x7b to 0x7b7c36 and both date wrappers pass 0x89.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN14MMgrMp4IfoAcsr15GetGpsBasicInfoERKN11pub_EntryId7EntryIdEPbPN3MPR12GpsBasicInfoE` | 0x007bb7d8 | 80 |
| `_ZN14MMgrMp4IfoAcsr13GetFolderDateERKN11pub_EntryId7EntryIdEPN3MPR5T_LTME` | 0x007bb9d4 | 104 |
| `_ZN15MMgrXavcIfoAcsr15GetGpsBasicInfoERKN11pub_EntryId7EntryIdEPbPN3MPR12GpsBasicInfoE` | 0x007c1248 | 80 |
| `_ZN15MMgrXavcIfoAcsr13GetFolderDateERKN11pub_EntryId7EntryIdEPN3MPR5T_LTME` | 0x007c13c8 | 104 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7bb7d8 7bb9d4 7c1248 7c13c8`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each replay checks eight GPS paths and 72 date paths with four distinct entry IDs, three backend statuses and validity bytes 0, 1 and 255. The fixture supplies backend results and stops before 0x7b7c36. Initialization runs the original firmware memset. The guards verify the exact write extent. Calendar interpretation, GPS data on disk and dimensions of physical recordings remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2946.py` and run `python artifacts/analysis/e2946.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
obj,entry_id,flag,output=base,base+0x400,base+0x800,base+0x1000
put(obj+0x48,0x1234)
def start(r2,r3):
    for reg,v in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR),
                     (obj,entry_id,r2,r3,stack,done|1)):
        u.reg_write(reg,v)
for gps,date in [(0x7bb7d8,0x7bb9d4),(0x7c1248,0x7c13c8)]:
    for seed in range(4):
        identity=bytes(range(seed,seed+24))
        u.mem_write(entry_id,identity)
        u.mem_write(flag,b"XYZ")
        u.mem_write(output,b"Y"*12)
        start(flag,output)
        step(gps,gps+36)
        assert regs()==[0x1234,stack-48,flag,output]
        assert u.mem_read(stack-48,24)==identity
        u.mem_write(stack-48,b"X"*24)
        assert u.mem_read(entry_id,24)==identity
        u.reg_write(UC_ARM_REG_R0,seed)
        step(gps+40,gps+58)
        assert regs()[:3]==[obj,0x7b,seed]
        assert u.mem_read(flag,3)==b"XYZ" and u.mem_read(output,12)==b"Y"*12
        for status in (0,5,0x31000006):
            for valid in (0,1,255):
                u.mem_write(output-1,b"X"*12)
                start(output,0)
                step(date,date+28)
                assert regs()==[0x1234,word(entry_id+4),word(entry_id+16),stack-36]
                assert u.mem_read(output-1,12)==b"X"+bytes(10)+b"X"
                payload=bytes(range(seed+1,seed+10))
                u.mem_write(stack-36,bytes([valid,0xfe])+payload)
                u.reg_write(UC_ARM_REG_R0,status)
                step(date+32,date+84)
                assert regs()[:3]==[obj,0x89,status]
                expected=payload+bytes(1) if valid and not status else bytes(10)
                assert u.mem_read(output-1,12)==b"X"+expected+b"X"
print("8 GPS requests and 72 date cases passed")
```
