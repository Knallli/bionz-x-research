# E2944 - Trace chapter recovery callbacks and child recording parameters

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M2E.

BaseChpList Init copies the three callback words to object offsets +0x80 through +0x88 and the loader pointer to +0x8c after validation. EventRecoveryComplete uses those same words as receiver, callback address and context. CompositChpList forwards the same recording parameter pointer and word to each child in order and returns the last child's result.

Init checks the callback pointer, loader pointer and callback words +4 and +8. The fifteen missing-input combinations in the fixture returned 5. With a zero table entry for object index zero, +0x9c became zero and Init called vtable +0xb0. Recovery passes event 1 in r1, a pointer to the supplied status in r2, size 4 in r3 and context at outgoing SP. Composite recording dispatch reads child pointers from +0x6c in four-byte steps and the child count at +0x80. Each child receives the call through its vtable +0x2c. A zero count returns zero.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN11BaseChpList4InitEPNS_12CallbackInfoEP10DubLoadLibN3MPR11DubbingTypeE` | 0x004c92fc | 116 |
| `_ZN11BaseChpList21EventRecoveryCompleteEN3MPR5ErrCdE` | 0x004c94d8 | 42 |
| `_ZN15CompositChpList25SetChpListDownConRecParamEPN3MPR15DownConRecParamEm` | 0x004ca02e | 48 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 4c92fc 4c94d8 4ca02e`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass checks 16 initialization fixtures, four recovery callbacks and child counts zero through five. The replay skips validation diagnostics, supplies the initialization and child virtual returns and stops before invoking the recovery callback. The nonzero initialization table path, backend chapter writes and resulting MP4 metadata remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2944.py` and run `python artifacts/analysis/e2944.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

obj,callback,vt,loader,params=[base+i for i in (0,0x300,0x500,0x900,0xb00)]
def put(address,value):
    u.mem_write(address,pack("<I",value))
def start(a,b,c,d=0):
    for reg,v in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,
                      UC_ARM_REG_SP,UC_ARM_REG_LR),(a,b,c,d,stack,done|1)):
        u.reg_write(reg,v)
put(obj,vt)
put(obj+12,0)
put(vt+0xb0,0x401001)
table=word(0x4c936c)
put(table,0)
for mask in range(16):
    put(callback,0x11111111)
    put(callback+4,0x402001 if mask&4 else 0)
    put(callback+8,0x33333333 if mask&8 else 0)
    u.mem_write(obj+0x80,b"X"*32)
    start(obj,callback if mask&1 else 0,loader if mask&2 else 0,3)
    if mask!=15:
        step(0x4c92fc,0x4c9322)
        assert regs()[2:]==[5,0xa0 if mask&3!=3 else 0xa5]
        step(0x4c9326,done)
        assert regs()[0]==5 and u.mem_read(obj+0x80,32)==b"X"*32
    else:
        step(0x4c92fc,0x4c935c)
        assert regs()==[obj,0,0,0x401001]
        assert u.mem_read(obj+0x80,12)==u.mem_read(callback,12)
        assert word(obj+0x8c)==loader and word(obj+0x9c)==0
        u.reg_write(UC_ARM_REG_R0,99)
        step(0x4c935e,done)
        assert regs()[0]==0
    assert u.reg_read(UC_ARM_REG_SP)==stack
for status in (0,5,26,0xffffffff):
    start(obj,status,0)
    step(0x4c94d8,0x4c94f8)
    assert regs()==[word(callback),1,stack-20,4]
    assert word(stack-20)==status and word(stack-32)==word(callback+8)
    assert u.reg_read(UC_ARM_REG_R4)==word(callback+4)
for count in range(6):
    put(obj+0x80,count)
    for i in range(count):
        child=base+0x1200+i*16
        put(obj+0x6c+4*i,child)
        put(child,vt)
    put(vt+0x2c,0x403001)
    start(obj,params,0x8899)
    pos=0x4ca02e
    for i in range(count):
        step(pos,0x4ca04e)
        assert regs()==[base+0x1200+i*16,params,0x8899,0x403001]
        u.reg_write(UC_ARM_REG_R0,i+60)
        pos=0x4ca050
    step(pos,done)
    assert regs()[0]==(count+59 if count else 0) and u.reg_read(UC_ARM_REG_SP)==stack
print("26 chapter setup, recovery and child dispatch cases passed")
```
