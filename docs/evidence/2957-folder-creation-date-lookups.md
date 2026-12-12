# E2957 - Verify MP4 XAVC and DCF folder creation date lookups

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M2E.

The MP4 and XAVC creation-date wrappers call 0x848de4 and 0x6c81a8 with entry ID words +4 and +16 and a result record at entry SP minus 44. DCF first selects the entry using 0x464488, with a zero second argument and the same two ID words. After successful selection it calls 0x4695c8 with a result record at entry SP minus 56.

All three clear ten output bytes before the capability check. A successful lookup and a nonzero result validity byte copy nine result bytes starting at +2 into output +0 through +8. Byte +9 remains zero. The three wrappers forward the lookup status under operation tag 0x1a7.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN14MMgrDcfIfoAcsr19GetFolderCreateDateEPN11pub_EntryId7EntryIdEPN3MPR5T_LTME` | 0x007b3bec | 212 |
| `_ZN14MMgrMp4IfoAcsr19GetFolderCreateDateEPN11pub_EntryId7EntryIdEPN3MPR5T_LTME` | 0x007bc28c | 200 |
| `_ZN15MMgrXavcIfoAcsr19GetFolderCreateDateEPN11pub_EntryId7EntryIdEPN3MPR5T_LTME` | 0x007c22d0 | 196 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7b3bec 7bc28c 7c22d0`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each run checks 81 paths across three IDs, three backend statuses and three validity bytes for each format. The fixture supplies an affirmative capability response, successful DCF selection and the date backend result. Original initialization and output writes run with guard bytes. On-disk timestamp encoding and MP4 track dimensions remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2957.py` and run `python artifacts/analysis/e2957.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
put(obj+0x74,0x5678)
for entry,lookup,result,cap in [(0x7b3bec,0x7b3c56,0x7b3c62,0x7b3c22),
                                (0x7bc28c,0x7bc2f6,0x7bc2f6,0x7bc2c2),
                                (0x7c22d0,0x7c2336,0x7c2336,0x7c2300)]:
    dcf=entry==0x7b3bec
    put(obj+12,base+0x1400)
    put(base+0x1400,base+0x1800)
    for seed in (0,10,20):
        identity=bytes(range(seed,seed+24))
        u.mem_write(entry_id,identity)
        for status in (0,5,0xffffffff):
            for valid in (0,1,255):
                u.mem_write(output-1,b"X"*12)
                start(output,0)
                step(entry,cap)
                assert u.mem_read(output-1,12)==b"X"+bytes(10)+b"X"
                u.reg_write(UC_ARM_REG_R0,1)
                step(cap+(4 if entry==0x7c22d0 else 2),lookup)
                keys=[word(entry_id+4),word(entry_id+16)]
                if dcf:
                    assert regs()==[0x5678,0,*keys]
                    u.reg_write(UC_ARM_REG_R0,0)
                    step(lookup+4,result)
                    receiver,record=regs()[:2]
                    assert receiver==0x5678 and record==stack-56
                else:
                    assert regs()[:3]==[0x1234,*keys]
                    record=regs()[3]
                    assert record==stack-44
                payload=bytes(range(seed+1,seed+10))
                u.mem_write(record,bytes([valid,0xff])+payload)
                u.reg_write(UC_ARM_REG_R0,status)
                step(result+4,0x7b7c36)
                assert regs()[:3]==[obj,0x1a7,status]
                expected=payload+bytes(1) if valid and status==0 else bytes(10)
                assert u.mem_read(output-1,12)==b"X"+expected+b"X"
print("81 creation date cases passed")
```
