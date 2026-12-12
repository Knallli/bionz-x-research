# E2937 - Verify MXF action round trips and essence mark copy length

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M2E.

MXF essence mark selectors 0 through 11 map to action codes 8, 5, 6, 13, 14, 15, 16, 17, 18, 19, 20 and 9 respectively. The reverse mapping restores all twelve selectors. The separate essence mark buffer conversion copies 66 bytes from r1 to r2 before diagnostics.

The action converters take the input in r1 and a word destination in r2. Valid cases return zero. The reverse path subtracts 5 before its unsigned bound check and table branch at 0x8b73a8. Codes 7, 10, 11 and 12 enter the error path even though they are within 5 through 20. The mark copy loads length 0x42 at 0x8b7f16 and calls the updater libc memcpy through 0x193d88. Adjacent bytes and the source remained intact in all sixteen buffer tests.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN21mxfIfo_CommonSequence20CnvActionTypeMPRtoMBEN11pub_EntryId15EssenceMarkTypeEP27MEDIAEXPANDLISTACTIONTYPE_t` | 0x008b7324 | 120 |
| `_ZN21mxfIfo_CommonSequence20CnvActionTypeMBtoMPRE27MEDIAEXPANDLISTACTIONTYPE_tPN11pub_EntryId15EssenceMarkTypeE` | 0x008b739c | 128 |
| `_ZN21mxfIfo_CommonSequence21CnvEssenceMarkMBtoMPREPtS0_` | 0x008b7f0c | 108 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8b7324 8b739c 8b7f0c`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass covers 24 returning conversions, 494 invalid cases stopped before calls at 0x8b737a or 0x8b73fa, and 16 copies stopped at 0x8b7f26. An initial attempt to execute the unsupported diagnostic path raised an invalid-instruction error. The bounded replay checks unchanged output before that path without claiming a final error return. No firmware text is recorded. Persisted chapter offsets, MP4 box layout and 3:2 playback remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2937.py` and run `python artifacts/analysis/e2937.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

base=0x3000000
u.mem_map(base,0x8000)
logger,source,dest,stack,done=[base+i for i in (0,0x400,0x800,0x6000,0x7000)]
def word(a):
    return unpack("<I",u.mem_read(a,4))[0]
put(word(0x8ae50c),logger)
u.mem_write(logger+8,bytes(1))
from unicorn import UC_HOOK_CODE
def run(entry,value,stop=done):
    u.mem_write(dest-1,b"X"*68)
    for reg,v in [(UC_ARM_REG_R0,base+100),(UC_ARM_REG_R1,value),(UC_ARM_REG_R2,dest),
                  (UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,v)
    hook=u.hook_add(UC_HOOK_CODE,lambda engine,*args:engine.emu_stop(),begin=stop,end=stop)
    u.emu_start(entry|1,stop,count=10000)
    u.hook_del(hook)
    assert u.reg_read(UC_ARM_REG_PC)==stop
    if stop==done:
        assert u.reg_read(UC_ARM_REG_SP)==stack
    return u.reg_read(UC_ARM_REG_R0)
codes=[8,5,6,13,14,15,16,17,18,19,20,9]
for i in [*range(256),256,0x80000000,0xffffffff]:
    for entry,expected,error in [(0x8b7324,codes[i] if i<12 else None,0x8b737a),
                                 (0x8b739c,codes.index(i) if i in codes else None,0x8b73fa)]:
        if expected is None:
            run(entry,i,error)
            assert u.mem_read(dest-1,68)==b"X"*68
        else:
            assert run(entry,i)==0
            assert u.mem_read(dest-1,68)==b"X"+pack("<I",expected)+b"X"*63
print("518 action paths passed")
for shift in range(16):
    payload=bytes((i+shift*17)%256 for i in range(68))
    u.mem_write(source,payload)
    run(0x8b7f0c,source,0x8b7f26)
    assert u.mem_read(dest-1,68)==b"X"+payload[:66]+b"X"
    assert u.mem_read(source,68)==payload
print("16 essence mark copies passed")
```
