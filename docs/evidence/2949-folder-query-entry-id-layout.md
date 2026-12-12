# E2949 - Trace folder entry IDs and return statuses across three queries

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M2A.

GetTotalPbTimeInFolder, GetFolderDate and GetContentsCountInFolder pass a 24-byte EntryId by value. Its first two words arrive in r2 and r3. The wrappers copy the remaining four from entry SP to outgoing SP, 40 bytes below the entry value. The content type stays in r1, and interface +0x2c supplies the manager in r0.

The manager destinations are 0x7812d8, 0x781148 and 0x780fb8 respectively. Before the tail branch to 0x785664 the wrappers restore SP and put their tag in r1, the backend status in r2 and interface +0x28 at SP+8. The three tags are 0x8a, 0x89 and 0x88. The stack word at SP+4 holds 0xf38, 0xf21 or 0xf0a in the same order.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN9AviMMgrIf22GetTotalPbTimeInFolderEN3MPR11ContentTypeEN11pub_EntryId7EntryIdE` | 0x007a5264 | 88 |
| `_ZN9AviMMgrIf13GetFolderDateEN3MPR11ContentTypeEN11pub_EntryId7EntryIdE` | 0x007a52bc | 88 |
| `_ZN9AviMMgrIf24GetContentsCountInFolderEN3MPR11ContentTypeEN11pub_EntryId7EntryIdE` | 0x007a5314 | 88 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7a5264 7a52bc 7a5314`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass checks 60 query paths using four distinct six-word IDs and five supplied backend statuses per wrapper. Original code converts the supplied statuses through return. The replay builds on [E2933](https://github.com/AlphaPrism-dev/prism-research/blob/8ea32539a/docs/evidence/2933-clip-media-status-translation.md). Actual folder enumeration, duration calculation and date retrieval remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2949.py` and run `python artifacts/analysis/e2949.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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



from unicorn import UC_HOOK_CODE
def step(a,b):
    hook=u.hook_add(UC_HOOK_CODE,lambda engine,*args:engine.emu_stop(),begin=b,end=b)
    u.emu_start(a|1,b,count=4000)
    u.hook_del(hook)
    assert u.reg_read(UC_ARM_REG_PC)==b
def regs():
    return [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]

obj,manager=base,base+0x1000
u.mem_write(obj+0x28,pack("<II",0x12345678,manager))
for entry,site,tag,line in [(0x7a5264,0x7a528e,0x8a,0xf38),(0x7a52bc,0x7a52e6,0x89,0xf21),
                            (0x7a5314,0x7a533e,0x88,0xf0a)]:
    for seed in (0,1,17,200):
        fields=unpack("<6I",bytes(range(seed,seed+24)))
        for status,expected in [(0,0),(1,26),(0x31000006,8),(0x3100001c,256),(0xffffffff,26)]:
            tail=pack("<4I",*fields[2:])
            u.mem_write(stack,tail)
            for register,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,
                                       UC_ARM_REG_SP,UC_ARM_REG_LR),(obj,seed,fields[0],fields[1],stack,done|1)):
                u.reg_write(register,value)
            step(entry,site)
            assert regs()==[manager,seed,fields[0],fields[1]]
            assert u.reg_read(UC_ARM_REG_SP)==stack-40 and u.mem_read(stack-40,16)==tail
            u.reg_write(UC_ARM_REG_R0,status)
            step(site+4,0x785664)
            assert regs()[:3]==[2,tag,status] and u.reg_read(UC_ARM_REG_SP)==stack
            assert word(stack+4)==line and word(stack+8)==0x12345678 and word(stack+12)==fields[5]
            step(0x785664,done)
            assert regs()[0]==expected and u.reg_read(UC_ARM_REG_SP)==stack
print("60 folder query cases passed")
```
