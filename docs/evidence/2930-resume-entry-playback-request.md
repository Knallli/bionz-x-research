# E2930 - Trace resume entry conversion and playback request layout

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1B.

Both FeaCore GetResumePoint overloads pass the player at core +0x15e4 and the resume pointer to 0x3aafee. Only the overload with an EntryId destination requests a temporary public ID. On simulated success its original converter maps public codes 0, 1, 2 and 4 to internal codes 0, 1, 2 and 3.

The simple overload sets r2 to zero. The other passes entry SP minus 48 in r2. With public +12 cleared, converter 0x8734cc preserves tags 0 and 1 at +0, converts the code at +4 and moves public +16 and +20 to internal +8 and +12. A first test assuming consecutively numbered inputs failed. The branch table at 0x873500 routes code 3 to a diagnostic path, excluded here.

ResumePlayMovie loads the request selector 0x4000001e from 0x52c710. At 0x52c702 it calls through core vtable +0x1c with core in r0, selector in r1, a pointer to word 10 in r2 and length 4 in r3. Varying the supplied arguments did not change this payload.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore14GetResumePointEPN3MPR8RSMPointE` | 0x0052c4a4 | 48 |
| `_ZN7FeaCore14GetResumePointEPN3MPR8RSMPointEPNS0_7EntryIdE` | 0x0052c4d4 | 68 |
| `_ZN7FeaCore15ResumePlayMovieEmPN3MPR8RSMPointEPN5MprIf13PlayMovieCtrlE` | 0x0052c6dc | 56 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 52c4a4 52c4d4 52c6dc`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass covers eight paired-ID fixtures, four simple queries and four playback requests. The query fixtures supply success at 0x52c4ea or 0x52c4b6 in place of player execution. Playback skips the call at 0x52c6f2 and stops before the indirect call. The player result, backend behavior and interpretation of MP4 geometry remain unverified.

## Original-code replay

Save the script below as `artifacts/analysis/e2930.py` and run `python artifacts/analysis/e2930.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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


core,player,rsm,dest,vt=[base+i for i in (0,0x2000,0x2500,0x2600,0x3000)]
def put(a,v):
    u.mem_write(a,pack("<I",v))
put(core+0x15e4,player)
put(core,vt)
put(vt+0x1c,0x4000001)
put(core+8,0x1234)
def start(a,b,c):
    for reg,v in [(UC_ARM_REG_R0,core),(UC_ARM_REG_R1,a),(UC_ARM_REG_R2,b),
                  (UC_ARM_REG_R3,c),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,v)
def step(a,b):
    u.emu_start(a|1,b,count=300)
    assert u.reg_read(UC_ARM_REG_PC)==b
def regs():
    return [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
for tag in (0,1):
    for code in (0,1,2,4):
        start(rsm,dest,0)
        step(0x52c4d4,0x3aafee)
        assert regs()[:3]==[player,rsm,stack-48]
        u.mem_write(stack-48,pack("<6I",tag,code,0x77,0,0x1122,0x3344))
        u.mem_write(dest-1,b"X"*18)
        u.reg_write(UC_ARM_REG_R0,0)
        step(0x52c4ea,done)
        assert regs()[0]==0 and u.reg_read(UC_ARM_REG_SP)==stack
        assert u.mem_read(dest-1,18)==b"X"+pack("<4I",tag,min(code,3),0x1122,0x3344)+b"X"
for v in (0,1,0x100000,0xffffffff):
    start(rsm,v,0)
    step(0x52c4a4,0x3aafee)
    assert regs()[:3]==[player,rsm,0]
    u.reg_write(UC_ARM_REG_R0,0)
    step(0x52c4b6,done)
    assert regs()[0]==0 and u.reg_read(UC_ARM_REG_SP)==stack
    start(v,rsm+v%32,dest+v%32)
    step(0x52c6dc,0x8749d4)
    assert regs()[0]==0x1234 and regs()[2]==10
    step(0x52c6f6,0x52c702)
    assert regs()==[core,word(0x52c710),stack-28,4]
    assert word(stack-28)==10 and u.reg_read(UC_ARM_REG_R4)==0x4000001
print("16 cases passed",hex(word(0x52c710)))
```
