# E2934 - Trace playback speed selection across clip and take metadata

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M2F.

PlaybackManager openClip selects metadata words +0x1c and +0x20 for stored speed IDs 6, 7, 8, 9, 12, 13, 15, 17 and 18. Other tested IDs select +0x10 and +0x14. The speed comes from manager +0x1e12bc. Varying entry r2 between 0 and 6 left the pair unchanged with diagnostics skipped.

In openClip, the pointer at manager +0x1e15ec leads to the receiver for the lookup using public EntryId +0x14. The record starts at frame +4. At 0x5c2c44 r2 and r3 hold the selected pair for 0x5c28fc. The original speed predicate at 0x5be2dc indexes a byte table at 0xa55b48 through ID 22 and returns zero above it.

getLastClipInTake uses that predicate on entry r2 to choose the call at 0x5c0268 for the listed IDs or 0x5c0272 otherwise. For a simulated 33 to 47 to zero chain, it stores 47 through entry r3. Given a successful metadata lookup and clear entry r2, isTakeContent returns whether +0x14 and +0x20 differ, independent of the tested speed IDs.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN15PlaybackManager17getLastClipInTakeEmmN3MPR9PlaySpeedEPm` | 0x005c022c | 128 |
| `_ZN15PlaybackManager13isTakeContentEmN3MPR9PlaySpeedEb` | 0x005c1ccc | 112 |
| `_ZN15PlaybackManager8openClipERKN11pub_EntryId7EntryIdEN3MPR9PlaySpeedE` | 0x005c2be0 | 132 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 5c022c 5c1ccc 5c2be0`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass checks 26 traversal paths, 52 clip selections and 104 take comparisons. The script skips diagnostic calls and supplies the lookup and iteration outputs. It stops before the final clip call and traversal diagnostic. The selected words have no proven width or height interpretation. Actual playback, MP4 parsing and 3:2 compatibility remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2934.py` and run `python artifacts/analysis/e2934.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

u.mem_map(base+0x1e1000,0x1000)
def put(a,v):
    u.mem_write(a,pack("<I",v))
put(base+0x1e15ec,manager)
put(manager,0x123400)
entry,out=base+0x3000,base+0x3400
put(entry+0x14,0x789)
def begin(a,b,c,d):
    for reg,v in [(UC_ARM_REG_R0,a),(UC_ARM_REG_R1,b),(UC_ARM_REG_R2,c),(UC_ARM_REG_R3,d),
                  (UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,v)
def supply(result):
    u.reg_write(UC_ARM_REG_R0,result)
for speed in [*range(24),255,0xffffffff]:
    alt=speed in (6,7,8,9,12,13,15,17,18)
    begin(manager,33,speed,out)
    step(0x5c022c,0x5c0268 if alt else 0x5c0272)
    assert regs()[:2]==[manager,stack-36] and word(stack-36)==33
    put(stack-36,47)
    resume=0x5c026c if alt else 0x5c0276
    step(resume,0x5c0268 if alt else 0x5c0272)
    assert word(stack-36)==47
    put(stack-36,0)
    step(resume,0x5c028e)
    assert word(out)==47
    for arg in (0,6):
        put(base+0x1e12bc,speed)
        begin(base,entry,arg,0)
        step(0x5c2be0,0x5c2bf4)
        assert regs()[3]==0x789
        step(0x5c2bf8,0x5c2c0a)
        assert regs()[:3]==[0x123400,0x789,stack-28]
        put(stack-28,0x2468)
        step(0x5c2c0e,0x5c2c12)
        assert regs()[:2]==[0x2468,stack-68]
        info=regs()[1]
        for off in (16,20,28,32): put(info+off,100+off)
        supply(0)
        step(0x5c2c16,0x5c2c38)
        step(0x5c2c3c,0x5c2c44)
        assert regs()==[base,entry]+([128,132] if alt else [116,120])
    for left,right in [(7,7),(0,1),(1,0),(0xffffffff,0)]:
        begin(manager,speed,0,0)
        step(0x5c1ccc,0x5c1cf8)
        info=regs()[1]
        put(info+20,left)
        put(info+32,right)
        supply(0)
        step(0x5c1cfc,0x5c1d1c)
        assert regs()[2]==int(left!=right)
        step(0x5c1d20,done)
        assert regs()[0]==int(left!=right) and u.reg_read(UC_ARM_REG_SP)==stack
print("182 playback cases passed")
```
