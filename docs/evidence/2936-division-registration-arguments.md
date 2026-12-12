# E2936 - Trace clip division and registration argument ordering

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1C.

FeaMediaAcsr Divide and PostDivide dispatch through receiver vtable offsets 0x22c and 0x230. GetNeedRegisterCount at slot 0x260 reverses the incoming count pointer and repair type argument order. GetNextRegisterContent at slot 0x268 moves its first flag pointer into r3 and the second to outgoing SP.

Divide forwards content type and category from r2 and r3 to r1 and r2 and loads the resume pointer from entry SP into r3. PostDivide forwards only the content type after the receiver. GetNeedRegisterCount places repair type in r1 and count pointer in r2. GetNextRegisterContent passes content type and entry pointer in r1 and r2. Neither sentinel handles nor a simulated null lookup changed the supplied 128-byte scratch region. All failed lookups returned 0x31000006.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN12FeaMediaAcsr6DivideEmN3MPR11ContentTypeEN11pub_EntryId8CategoryEPNS0_8RSMPointE` | 0x00541ce4 | 42 |
| `_ZN12FeaMediaAcsr10PostDivideEmN3MPR11ContentTypeE` | 0x00542064 | 36 |
| `_ZN12FeaMediaAcsr20GetNeedRegisterCountEmPmN3MPR10RepairTypeE` | 0x0054200e | 40 |
| `_ZN12FeaMediaAcsr22GetNextRegisterContentEmN3MPR11ContentTypeEPN11pub_EntryId7EntryIdEPbS4_` | 0x00542036 | 46 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 541ce4 542064 54200e 542036`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay adapts the [E2929 lookup fixture](https://github.com/AlphaPrism-dev/prism-research/blob/1858cb7e4/docs/evidence/2929-media-timecode-salvage-dispatch.md). Each pass exercises 32 sentinel returns, 16 synthetic null results and 16 dispatches. For non-sentinel handles it supplies r0 at 0x7af0aa and resumes at 0x7af0ac. Dispatch stops before each backend call. No clip was divided or registered. Whether division preserves MP4 geometry and aspect metadata remains open.

## Original-code replay

Save the script below as `artifacts/analysis/e2936.py` and run `python artifacts/analysis/e2936.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
 (0x541ce4,0x541d04,0x22c,UC_ARM_REG_R4),
 (0x542064,0x54207e,0x230,UC_ARM_REG_R3),
 (0x54200e,0x54202c,0x260,UC_ARM_REG_R5),
 (0x542036,0x54205a,0x268,UC_ARM_REG_R4)]
buf=base+0x1300
for entry,site,slot,reg in cases:
    for handle,result in [(0,0),(0xffffffff,0),(media,0),(media,receiver)]:
        for value in (0,6,0x100000,0xffffffff):
            a=buf if slot==0x260 else value
            b=buf+16 if slot==0x268 else value^3
            u.mem_write(buf,b"X"*128)
            start(entry,handle,a)
            u.reg_write(UC_ARM_REG_R3,b)
            u.mem_write(stack,pack("<II",buf+48,buf+112))
            if handle==media:
                window(entry,0x7af0aa)
                assert u.reg_read(UC_ARM_REG_R0)==parent and u.reg_read(UC_ARM_REG_R3)==0x4000001
                put(methods+slot,0x4001001+slot)
                u.reg_write(UC_ARM_REG_R0,result)
            window(0x7af0ac if handle==media else entry,site if result else done)
            assert u.mem_read(buf,128)==b"X"*128
            if not result:
                assert u.reg_read(UC_ARM_REG_R0)==error and u.reg_read(UC_ARM_REG_SP)==stack
                continue
            assert u.reg_read(reg)==0x4001001+slot and u.reg_read(UC_ARM_REG_R0)==receiver
            assert u.reg_read(UC_ARM_REG_R1)==(b if slot==0x260 else a)
            if slot!=0x230:
                assert u.reg_read(UC_ARM_REG_R2)==(a if slot==0x260 else b)
            if slot in (0x22c,0x268):
                assert u.reg_read(UC_ARM_REG_R3)==buf+48
            if slot==0x268:
                assert word(u.reg_read(UC_ARM_REG_SP))==buf+112
print("64 division and registration cases passed")
```
