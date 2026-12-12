# E2956 - Trace dubbing callbacks and their four-byte status payload

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M2F.

CallbackEnterDubbing, CallbackExitDubbing and CallbackDubbingStart pass event IDs 1, 2 and 3 to the registered callback. All three supply a four-byte payload at entry SP minus 20 containing the original status. The callback receives object +0xc as its first argument and the word at +8 as its fifth. The function pointer is stored at +4.

Before dispatch, the wrappers route the status to 0x377274 paired with 0x1104, 0x1108 or 0x110c respectively. Returned values from that path do not replace the status payload. Each wrapper returns the registered callback result.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7Dubbing20CallbackEnterDubbingEN3MPR5ErrCdE` | 0x0037a54c | 48 |
| `_ZN7Dubbing19CallbackExitDubbingEN3MPR5ErrCdE` | 0x0037a57c | 48 |
| `_ZN7Dubbing20CallbackDubbingStartEN3MPR5ErrCdE` | 0x0037a5ac | 48 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 37a54c 37a57c 37a5ac`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The fixture skips the initial per-event helper, stops at 0x377274, and supplies its return and the final callback result. The common dispatcher executes as original code. It checks five status values and three callback results per operation. Delivery by a physical camera and clip geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2956.py` and run `python artifacts/analysis/e2956.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
obj,callback=base,base+0x2000
u.mem_write(obj+4,pack("<III",callback|1,0x12345678,0xaabbccdd))
for event,entry in enumerate((0x37a54c,0x37a57c,0x37a5ac),1):
    for status in (0,1,10,0x80000000,0xffffffff):
        for reply in (0,26,0xabcdef01):
            for reg,value in [(UC_ARM_REG_R0,obj),(UC_ARM_REG_R1,status),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
                u.reg_write(reg,value)
            step(entry,entry+18)
            assert regs()[0]==status
            step(entry+22,0x377274)
            assert regs()[:2]==[0x1100+4*event,status]
            u.reg_write(UC_ARM_REG_R0,0xdeadcafe)
            step(entry+28,callback)
            assert regs()==[0xaabbccdd,event,stack-20,4]
            assert word(stack-20)==status and word(u.reg_read(UC_ARM_REG_SP))==0x12345678
            u.reg_write(UC_ARM_REG_R0,reply)
            step(0x374b68,done)
            assert regs()[0]==reply and u.reg_read(UC_ARM_REG_SP)==stack
print("45 dubbing callback cases passed")
```
