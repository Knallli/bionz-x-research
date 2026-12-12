# E2945 - Verify FlashLib initial-value scans and status propagation

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M1A.

FlashLib IsAllInitialValue compares exactly the requested number of bytes against the low byte of a configuration word. A zero length returns one even with a null pointer. A mismatch within the range returns zero. A mismatch one byte beyond the range leaves the result at one.

The fill-value address is loaded through the literal at 0x34a35c. The byte comparison loop starts at 0x34df6e. IsFlashAllCleared and IsValidCtrlInfoFormation preserve the full inner result word through unlock, including non-Boolean fixture values. Their inner checks enter 0x34a0ec and 0x34a1b8 respectively.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN8FlashLib17IsFlashAllClearedEv` | 0x0034df14 | 22 |
| `_ZN8FlashLib24IsValidCtrlInfoFormationEv` | 0x0034df2a | 22 |
| `_ZN8FlashLib17IsAllInitialValueEPhm` | 0x0034df5c | 40 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 34df14 34df2a 34df5c`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass executes 188 original buffer scans to return, with unchanged input bytes and guard checks at the scan boundary. Twelve status cases clear the two mutex handles and supply a synthetic inner result at 0x34b30c or 0x34b326. The physical flash state and the criteria used inside those two inner checks remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2945.py` and run `python artifacts/analysis/e2945.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

def put(address,value):
    u.mem_write(address,pack("<I",value))
def start(a=0,b=0):
    for reg,v in [(UC_ARM_REG_R0,a),(UC_ARM_REG_R1,b),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,v)
for literal in (0x34b448,0x346344):
    put(word(literal),0)
for entry,target,resume in [(0x34df14,0x34a0ec,0x34b30c),(0x34df2a,0x34a1b8,0x34b326)]:
    for value in (0,1,2,255,0x80000000,0xffffffff):
        start()
        step(entry,target)
        assert u.reg_read(UC_ARM_REG_LR)==resume+1
        u.reg_write(UC_ARM_REG_R0,value)
        step(resume,done)
        assert regs()[0]==value and u.reg_read(UC_ARM_REG_SP)==stack
runs=0
for fill in (0,0xff,0xa5,0xabcd12a5):
    put(word(0x34a35c),fill)
    for size in (0,1,2,7,32):
        for mismatch in range(size+1):
            buf=bytearray([fill&255]*(size+1))
            buf[mismatch]^=1
            u.mem_write(output,bytes(buf))
            start(output if size else 0,size)
            step(0x34df5c,done)
            assert regs()[0]==int(mismatch==size)
            assert u.mem_read(output,len(buf))==buf and u.reg_read(UC_ARM_REG_SP)==stack
            runs+=1
print(runs,"initial-value scans and 12 wrapper results passed")
```
