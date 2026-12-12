# E2929 - Trace timecode and salvage dispatch through media lookup

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1C.

Four FeaMediaAcsr wrappers return 0x31000006 for handles 0 or 0xffffffff and for a null lookup result. RegisterLastTCUBInfo uses vtable offset 0x184. Salvage, Restore and SetSalvageResultInfo use offsets 0x1a8, 0x1ac and 0x1c8 respectively.

All four move entry r2 to outgoing r1. RegisterLastTCUBInfo passes entry r3 in r2, the timecode pointer from entry SP+0 in r3, the low byte at entry SP+4 as the first outgoing stack word and the user bit pointer from entry SP+8 as the second. SetSalvageResultInfo forwards entry r3 in r2. These are metadata and recovery handoffs for recording, with no observed MP4 dimension writes.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN12FeaMediaAcsr20RegisterLastTCUBInfoEmN3MPR11ContentTypeEbPN11PubTimeCode8TimeCodeEbPN10PubUserBit7UserBitE` | 0x0054183e | 52 |
| `_ZN12FeaMediaAcsr7SalvageEmN3MPR11SalvageTypeE` | 0x005419b4 | 36 |
| `_ZN12FeaMediaAcsr7RestoreEmN3MPR11SalvageTypeE` | 0x005419d8 | 36 |
| `_ZN12FeaMediaAcsr20SetSalvageResultInfoEmN3MPR11ContentTypeEb` | 0x00541a60 | 40 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 54183e 5419b4 5419d8 541a60`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

This extends the lookup fixture in [E2920](https://github.com/AlphaPrism-dev/prism-research/blob/e23274f8/docs/evidence/2920-media-status-repair-routing.md). Each pass checks eight sentinel returns, 32 null lookup results and 32 dispatches. The synthetic lookup skips the indirect call at 0x7af0aa and resumes at 0x7af0ac. Dispatch stops before the backend calls at 0x541868, 0x5419ce, 0x5419f2 and 0x541a7e. Actual recovery and persisted clip metadata remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2929.py` and run `python artifacts/analysis/e2929.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

from unicorn.arm_const import UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5

media, parent, vtable, receiver, methods = [base+i for i in (0,256,512,1024,2048)]
def put(address,value):
    u.mem_write(address,pack("<I",value))

put(media+0x24,parent)
put(parent,vtable)
put(vtable+0x18,0x4000001)
put(receiver,methods)
error = word(0x541048)
print(hex(error))
def start(entry,handle,kind):
    u.mem_write(stack,pack("<II",0x1234,0x5678))
    for reg,value in [(UC_ARM_REG_R0,base),(UC_ARM_REG_R1,handle),(UC_ARM_REG_R2,kind),
                      (UC_ARM_REG_R3,1),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)

def window(entry,stop):
    u.emu_start(entry|1,stop,count=150)
    assert u.reg_read(UC_ARM_REG_PC)==stop


assert error==0x31000006
cases=[
 (0x54183e,0x541868,0x184,UC_ARM_REG_R4),
 (0x5419b4,0x5419ce,0x1a8,UC_ARM_REG_R3),
 (0x5419d8,0x5419f2,0x1ac,UC_ARM_REG_R3),
 (0x541a60,0x541a7e,0x1c8,UC_ARM_REG_R5)]
for entry,call,slot,reg in cases:
    for handle in (0,0xffffffff):
        start(entry,handle,6)
        window(entry,done)
        assert u.reg_read(UC_ARM_REG_R0)==error and u.reg_read(UC_ARM_REG_SP)==stack
    for result in (0,receiver):
        for flag in (0,1):
            for kind in (0,6,0x100000,0xffffffff):
                start(entry,media,kind)
                u.reg_write(UC_ARM_REG_R3,flag)
                u.mem_write(stack,pack("<III",base+0x1200,0xabcdef00|(1-flag),base+0x1300))
                window(entry,0x7af0aa)
                assert u.reg_read(UC_ARM_REG_R0)==parent and u.reg_read(UC_ARM_REG_R3)==0x4000001
                put(methods+slot,0x4001001+slot)
                u.reg_write(UC_ARM_REG_R0,result)
                if not result:
                    window(0x7af0ac,done)
                    assert u.reg_read(UC_ARM_REG_R0)==error and u.reg_read(UC_ARM_REG_SP)==stack
                    continue
                window(0x7af0ac,call)
                assert u.reg_read(reg)==0x4001001+slot
                assert u.reg_read(UC_ARM_REG_R0)==receiver and u.reg_read(UC_ARM_REG_R1)==kind
                if slot in (0x184,0x1c8):
                    assert u.reg_read(UC_ARM_REG_R2)==flag
                if slot==0x184:
                    sp=u.reg_read(UC_ARM_REG_SP)
                    assert u.reg_read(UC_ARM_REG_R3)==base+0x1200
                    assert word(sp)==1-flag and word(sp+4)==base+0x1300
print("72 media routing cases passed")
```
