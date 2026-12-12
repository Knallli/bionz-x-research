# E2941 - Trace mark, protection and rating dispatch arguments

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M1C.

AddHighlightMark and AddMarkForMovie both deliver the resume point pointer at outgoing SP+4. Highlight takes that pointer from entry SP while Movie takes it from entry SP+8. Their receiver vtable offsets are 0x178 and 0x174 respectively.

Protect and ChangeRating use vtable offsets 0x23c and 0x244. Both forward entry r2 and r3 into r1 and r2 and load outgoing r3 from entry SP. Protect forwards the low bytes of two flag words through outgoing SP+8 and SP+12. ChangeRating does the same for its single flag at outgoing SP+8. High bytes in the synthetic flag words were discarded. Sentinel handles and a simulated null receiver returned 0x31000006.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN12FeaMediaAcsr16AddHighlightMarkEmN3MPR8MarkTypeENS0_11TriggerTypeEPNS0_8RSMPointEmm` | 0x00541b4a | 50 |
| `_ZN12FeaMediaAcsr15AddMarkForMovieEmN3MPR11ContentTypeENS0_8MarkTypeENS0_11TriggerTypeEmPNS0_8RSMPointE` | 0x005420f0 | 50 |
| `_ZN12FeaMediaAcsr7ProtectEmN3MPR11ContentTypeEPN11pub_EntryId7EntryIdEmPbmbbPvm` | 0x00541d7e | 76 |
| `_ZN12FeaMediaAcsr12ChangeRatingEmN3MPR11ContentTypeEPN11pub_EntryId7EntryIdEmPambPvmS6_m` | 0x00541dea | 72 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 541b4a 5420f0 541d7e 541dea`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

This extends the [division and registration fixture](https://github.com/AlphaPrism-dev/prism-research/blob/fd597a6f9/docs/evidence/2936-division-registration-arguments.md). Each pass checks 128 paths with guarded scratch data. For a real-shaped handle the fixture supplies the lookup result at 0x7af0aa and resumes at 0x7af0ac. Dispatch stops at the backend call. On-disk marks, protection and rating changes, including their behavior for a 3:2 clip, remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2941.py` and run `python artifacts/analysis/e2941.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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


cases=[(0x541b4a,0x541b72,0x178),(0x5420f0,0x542118,0x174),
       (0x541d7e,0x541dbe,0x23c),(0x541dea,0x541e28,0x244)]
buf=base+0x1300
for entry,site,slot in cases:
    for handle,result in [(0,0),(0xffffffff,0),(media,0),(media,receiver)]:
        for x in (0,1,2,255):
            for y in (0,1):
                a=6
                b=buf if slot in (0x23c,0x244) else 2
                data=[3,buf+32,11,0xabcdef00+x,0x12340000+y,buf+80,9,13]
                if slot==0x178: data[:3]=[buf+32,11,22]
                if slot==0x174: data[:3]=[3,11,buf+32]
                if slot==0x244: data[4:]=[buf+64,7,buf+96,8]
                u.mem_write(buf,b"X"*128)
                start(entry,handle,a)
                u.reg_write(UC_ARM_REG_R3,b)
                u.mem_write(stack,pack("<8I",*data))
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
                assert u.reg_read(UC_ARM_REG_R4)==0x4001001+slot
                assert [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2)]==[receiver,a,b]
                expected={0x178:[11,22,buf+32],0x174:[3,11,buf+32],
                          0x23c:[3,buf+32,11,x,y,buf+80,9],
                          0x244:[3,buf+32,11,x,buf+64,7,buf+96,8]}[slot]
                sp=u.reg_read(UC_ARM_REG_SP)
                assert [u.reg_read(UC_ARM_REG_R3)]+[word(sp+4*j) for j in range(len(expected)-1)]==expected
print("128 clip metadata paths passed")
```
