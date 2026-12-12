# E2933 - Verify status translation across four clip and media queries

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M2A.

AviMMgrIf GetLastClipInfo, GetMovieMediaInfo, GetNumberingMode and GetRatingInfo translate the same 32 supplied backend statuses identically. Zero remains zero, 0x31000006 becomes 8, 0x3100001b becomes 0x102 and 0x3100001c becomes 0x100. Both 1 and 0xffffffff become 26.

The manager at interface +0x2c receives the request. The first two calls target 0x76f29c and 0x76be7c. Numbering uses manager vtable +0x48. Rating forwards both incoming stack words at outgoing SP and SP+4 to 0x777b98. The wrappers pass 2, a per-query tag and the backend result in r0, r1 and r2 to 0x785664. The tags are 0x371, 0x78, 0x306 and 0x3b4 in table order. The word from interface +0x28 reaches outgoing SP+8. The common helper moves r2 into r0 and tail-branches to 0x785338.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN9AviMMgrIf15GetLastClipInfoEN3MPR11ContentTypeE` | 0x007a510c | 60 |
| `_ZN9AviMMgrIf17GetMovieMediaInfoEN3MPR11ContentTypeEm` | 0x007a6d6c | 56 |
| `_ZN9AviMMgrIf16GetNumberingModeEPN3MPR9NumberingE` | 0x007a37e0 | 60 |
| `_ZN9AviMMgrIf13GetRatingInfoEN3MPR11ContentTypeEPNS0_11EntryNumberEmPNS0_29GetRatingInfoParamEntryNumberEm` | 0x007a3aa0 | 68 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7a510c 7a6d6c 7a37e0 7a3aa0`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass tests 128 paths. The fixture skips only the manager call at the listed site in each case and injects the status in r0. Original code then converts it and returns. A preliminary replay overran a repeated stop address, so explicit Unicorn stop hooks enforce each boundary. The replay does not query real clip metadata, establish which errors occur in practice or verify any MP4 dimensions.

## Original-code replay

Save the script below as `artifacts/analysis/e2933.py` and run `python artifacts/analysis/e2933.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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



obj,manager,vt=base,base+0x1000,base+0x2000
for a,v in [(obj+0x2c,manager),(manager,vt),(vt+0x48,0x4000001),(obj+0x28,0x98765432)]:
    u.mem_write(a,pack("<I",v))
from unicorn import UC_HOOK_CODE
def step(a,b):
    hook=u.hook_add(UC_HOOK_CODE,lambda engine,*args:engine.emu_stop(),begin=b,end=b)
    u.emu_start(a|1,b,count=4000)
    u.hook_del(hook)
    assert u.reg_read(UC_ARM_REG_PC)==b
def regs():
    return [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
cases=[
 (0x7a510c,0x7a5116,0x371,0xfaf),
 (0x7a6d6c,0x7a6d76,0x78,0x983),
 (0x7a37e0,0x7a37ee,0x306,0x590),
 (0x7a3aa0,0x7a3ab2,0x3b4,0x1571)]
def check(entry,site,tag,line,status):
    u.mem_write(stack,pack("<II",base+0x3200,5))
    for reg,v in [(UC_ARM_REG_R0,obj),(UC_ARM_REG_R1,base+0x3000 if tag==0x306 else 0x100000),
                  (UC_ARM_REG_R2,base+0x3100),(UC_ARM_REG_R3,3),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,v)
    step(entry,site)
    assert regs()[0]==manager
    if tag==0x306:
        assert regs()[1]==base+0x3000 and regs()[3]==0x4000001
    else:
        assert regs()[1:]==[0x100000,base+0x3100,3]
    if tag==0x3b4:
        assert u.mem_read(stack-32,8)==u.mem_read(stack,8)
    u.reg_write(UC_ARM_REG_R0,status)
    step(site+(2 if tag==0x306 else 4),0x785664)
    assert regs()[:3]==[2,tag,status]
    assert word(stack-28)==line and word(stack-24)==0x98765432
    step(0x785664,0x785338)
    assert regs()[0]==status
    step(0x785338,done)
    assert u.reg_read(UC_ARM_REG_SP)==stack
    return regs()[0]

results=[26,5,26,44,26,9,8,10,11,42,28,29,31,50,49,54,55,53,39,40,27,60,63,46,26,26,26,258,256]
matrix={0:0,1:26,0xffffffff:26}
matrix.update({0x31000000+i:v for i,v in enumerate(results)})
for case in cases:
    for code,expected in matrix.items():
        assert check(*case,code)==expected,(case,code)
print("128 media manager status cases passed")
```
