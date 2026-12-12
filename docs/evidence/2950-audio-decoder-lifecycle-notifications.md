# E2950 - Trace FeaCore audio decoder lifecycle error notifications

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M1B.

AudioDecOpen, AudioDecStart, AudioDecStop and AudioDecClose forward the supplied parameter pointer to 0x8803cc, 0x8803d8, 0x8803f0 and 0x8803fc respectively. A null parameter produces status 5. A zero backend status returns zero directly.

On failure, each wrapper calls the diagnostic routine at 0x8749d4 and dispatches a four-byte status through receiver vtable offset +0x1c. The event codes are 0x4000008b through 0x4000008e in lifecycle order. The wrapper returns the dispatch result.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore12AudioDecOpenEPN5MprIf17AudioDecOpenParamE` | 0x0052ca70 | 72 |
| `_ZN7FeaCore13AudioDecStartEPN5MprIf18AudioDecStartParamE` | 0x0052cab8 | 72 |
| `_ZN7FeaCore12AudioDecStopEPN5MprIf17AudioDecStopParamE` | 0x0052cb00 | 72 |
| `_ZN7FeaCore13AudioDecCloseEPN5MprIf18AudioDecCloseParamE` | 0x0052cb48 | 72 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 52ca70 52cab8 52cb00 52cb48`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each run checks 60 combinations across four operations, including null parameters, four backend statuses and three dispatch responses. The fixture supplies backend and dispatch results and skips diagnostics. Decoder internals, audio track contents and MP4 video geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2950.py` and run `python artifacts/analysis/e2950.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
core,vt,param=base,base+0x2000,base+0x3000
for addr,value in [(core,vt),(core+8,0x12345678),(vt+0x1c,0x4000001)]:
    u.mem_write(addr,pack("<I",value))
for i,target in enumerate([0x8803cc,0x8803d8,0x8803f0,0x8803fc]):
    entry=0x52ca70+i*72
    for status in [None,0,5,0x31000006,0xffffffff]:
        for response in (0,10,0x123456):
            for reg,v in [(UC_ARM_REG_R0,core),(UC_ARM_REG_R1,0 if status is None else param),
                          (UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
                u.reg_write(reg,v)
            if status is None:
                step(entry,entry+38)
                value=5
            else:
                step(entry,target)
                assert regs()[0]==param and u.reg_read(UC_ARM_REG_LR)==entry+27
                u.reg_write(UC_ARM_REG_R0,status)
                step(entry+26,entry+38 if status else done)
                value=status
            if value:
                assert regs()[0]==0x12345678 and regs()[2]==value
                step(entry+42,entry+54)
                assert regs()==[core,0x4000008b+i,stack-20,4]
                assert word(stack-20)==value and u.reg_read(UC_ARM_REG_R4)==0x4000001
                u.reg_write(UC_ARM_REG_R0,response)
                step(entry+56,done)
            assert regs()[0]==(response if value else 0) and u.reg_read(UC_ARM_REG_SP)==stack
print("60 audio decoder lifecycle cases passed")
```
