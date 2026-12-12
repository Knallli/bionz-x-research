# E2955 - Verify the dual-record cache and six remaining-capacity slots

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M9R.

MprCore stores a still-record type and copies 84 bytes of dual-record information. A nonzero gate byte makes initialization return 10 before the null check. With the gate clear, a null input returns 5. The getter requires both output pointers and returns 5 without writing either output if one is null.

HddDcfRemcap searches 20-byte table rows by type and retains the last match. For each accepted input triple it writes the matched row pointer, index, normalized Boolean and trailing word. Input offsets 0, 12, 24, 36, 48 and 60 map to receiver offsets 0x520, 0x510, 0x500, 0x530, 0x540 and 0x550. A slot is preserved when its unsigned index reaches or exceeds the row limit at +12. With receiver mode 0 or 10 the final 16-byte copy to +0x4f0 comes from +0x520.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7MprCore16Init_DualRecInfoEN3MPR12StillRecTypeEPNS0_11DualRecInfoE` | 0x008743c4 | 52 |
| `_ZN7MprCore14GetDualRecInfoEPN3MPR12StillRecTypeEPNS0_11DualRecInfoE` | 0x00874460 | 44 |
| `_ZN12HddDcfRemcap14SetDualRecInfoEN3MPR12StillRecTypeEPNS0_11DualRecInfoE` | 0x008d22cc | 280 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8743c4 874460 8d22cc`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

All three exports run from entry through return with zero stubbed calls, including the updater libc memcpy. Four distinct 84-byte records, both null-output guards, duplicate and missing table keys, six index values and two receiver modes were exercised. This establishes the in-memory recording metadata layout. Capacity units and MP4 dimensions remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2955.py` and run `python artifacts/analysis/e2955.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
image("nflasha7_unpacked/lib/libc-2.11.2.so", "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb", 0x2000000)
def put(addr, value):
    u.mem_write(addr, pack("<I", value))
from unicorn.arm_const import (
    UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R7,
    UC_ARM_REG_R8, UC_ARM_REG_R9,
)
put(0xc08aac, 0x20601c0)  # updater libmpr memcpy GOT and relocated libc export
put(0xc08de8,0x205fa10)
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
def call(entry,*args):
    for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2),args):
        u.reg_write(reg,value)
    u.reg_write(UC_ARM_REG_SP,stack)
    u.reg_write(UC_ARM_REG_LR,done|1)
    step(entry,done)
    assert u.reg_read(UC_ARM_REG_SP)==stack
    return regs()[0]

gate,kind,cache=[word(a) for a in (0x549a7c,0x8743f0,0x8743f4)]
obj,table,src,out=base,base+0x1000,base+0x2000,base+0x3000
for seed in (0,1,17,99):
    data=bytes(range(seed,seed+84))
    u.mem_write(src,data)
    u.mem_write(gate,b"\x00")
    assert call(0x8743c4,seed,src)==0
    for blocked in (0,1,255):
        u.mem_write(gate,bytes([blocked]))
        assert call(0x8743c4,seed+1,0)==(10 if blocked else 5)
        if blocked:
            assert call(0x8743c4,seed+1,out)==10
        assert word(kind)==seed and bytes(u.mem_read(cache,84))==data
    for dst_type,dst_record in ((0,0),(out,0),(0,out+16),(out,out+16)):
        u.mem_write(out-1,b"X"*102)
        expected=bytearray(b"X"*102)
        if dst_type and dst_record:
            expected[1:5]=pack("<I",seed)
            expected[17:101]=data
        assert call(0x874460,dst_type,dst_record)==(0 if dst_type and dst_record else 5)
        assert u.mem_read(out-1,102)==expected

slots=(0x520,0x510,0x500,0x530,0x540,0x550)
put(obj+0x4e0,table)
put(obj+0x4e8,3)
for i,key in enumerate((9,7,9)):
    put(table+20*i,key)
    put(table+20*i+12,(1,3,5)[i])
for key in (9,7,42):
    for index in (0,2,3,4,5,0xffffffff):
        for mode in (0,10):
            put(obj+0x404,mode)
            u.mem_write(obj+0x4f0,b"X"*112)
            for i,offset in enumerate(slots):
                u.mem_write(src+i*12,pack("<III",index,i%3,0x120+i))
            call(0x8d22cc,obj,key,src)
            for i,offset in enumerate(slots):
                row={9:2,7:1}.get(key)
                expected=b"X"*16
                if row is not None and index<(1,3,5)[row]:
                    expected=pack("<IIII",table+20*row,index,int(bool(i%3)),0x120+i)
                assert bytes(u.mem_read(obj+offset,16))==expected
            assert u.mem_read(obj+0x4f0,16)==u.mem_read(obj+0x520,16)
            snapshot=bytes(u.mem_read(obj,0x560))
            call(0x8d22cc,obj,key,0)
            assert u.mem_read(obj,0x560)==snapshot
print("Dual-record cache round trips, null guards and six capacity slots passed")
```
