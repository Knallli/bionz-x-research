# E2911 - Verify still playback geometry and size-list layouts

2026-12-09. ILCE-6400 2.00 updater libmpr.so, M2F.

Both PlayStill::InitIdle overloads write the same playback state when enabled. Relative to this, +0x5198 holds the four-byte execution result, +0x519c the 24-byte entry ID, +0x51b4 the eight-byte MPR rectangle, +0x51bc the three-byte color-difference signal, +0x51c0 the eight-byte zoom/shift record and +0x51c8 the eight-byte baseband rectangle. Byte +0x51bf retains its previous value. With the flag clear both overloads return without updating the object.

SetStillSizeList uses 12-byte records. The copy loop preserves both leading words and maps input selector 0, 1, 2 or 3 to the identical word at +8. Static inspection shows the count at this+0x560c and list pointer at this+0x5608. For larger unsigned selectors the loop calls 0x3c87e0 and writes zero if that call returns.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN9PlayStill8InitIdleEbNS_29PLAY_STILL_SINGLE_EXEC_RESULTEN11pub_EntryId7EntryIdEN3MPR10RectLayoutEN9PlayerDef15ColorDiffSignalEN11PubBaseband16ZoomAndShiftInfoENS7_10RectLayoutE` | 0x003c7cac | 106 |
| `_ZN9PlayStill8InitIdleEbPNS_29PLAY_STILL_SINGLE_EXEC_RESULTEPN11pub_EntryId7EntryIdEPN3MPR10RectLayoutEPN9PlayerDef15ColorDiffSignalEPN11PubBaseband16ZoomAndShiftInfoEPNSB_10RectLayoutE` | 0x003c7d16 | 88 |
| `_ZN9PlayStill16SetStillSizeListEPN3MPR9StillSizeEm` | 0x003c8bdc | 144 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 3c7cac 3c7d16 3c8bdc`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Both InitIdle overloads ran from entry to return with zero stubbed calls, including original updater libc memcpy for pointer arguments. The size-list replay covers the successful copy loop with synthetic buffers and selectors 0..3. Allocation, diagnostics and downstream rendering remain open for that export. This is still playback geometry; the 3:2 recording path remains open.

## Original-code replay

Save the script below as `artifacts/analysis/e2911.py` and run `python artifacts/analysis/e2911.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
base = 0x3000000
u.mem_map(base, 0x10000)
obj, source, stack, done = base, base+0x7000, base+0xc000, base+0xe000
runs = 0
for entry in (0x3c7cac, 0x3c7d16):
    for enabled in (0,1):
        for seed in (0,71,155):
            data = bytes((seed+i)%256 for i in range(56))
            initial = bytes([0xd3])*0x5800
            expected = bytearray(initial)
            if enabled:
                expected[0x5198:0x51d0] = data
                expected[0x51bf] = 0xd3
            u.mem_write(obj,initial)
            u.mem_write(source,data)
            if entry == 0x3c7cac:
                arg2,arg3 = unpack("<II",data[:8])
                u.mem_write(stack,data[8:])
            else:
                arg2,arg3 = source,source+4
                for index,offset in enumerate([28,36,40,48]):
                    put(stack+index*4,source+offset)
            for reg,value in [(UC_ARM_REG_R0,obj),(UC_ARM_REG_R1,enabled),
                              (UC_ARM_REG_R2,arg2),(UC_ARM_REG_R3,arg3),
                              (UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
                u.reg_write(reg,value)
            u.emu_start(entry|1,done,count=2000)
            assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
            assert bytes(u.mem_read(obj,len(initial)))==expected
            runs += 1

from unicorn.arm_const import UC_ARM_REG_R5, UC_ARM_REG_R6
dest = source+256
for selectors in ([0],[1],[2],[3],[3,0,2,1]):
    data = b"".join(pack("<III",101+i,207+i,selector) for i,selector in enumerate(selectors))
    u.mem_write(source,data)
    u.mem_write(dest-1,b"X"*(len(data)+2))
    put(obj+0x5608,dest)
    for reg,value in [(UC_ARM_REG_R4,obj),(UC_ARM_REG_R5,source),(UC_ARM_REG_R6,0),
                      (UC_ARM_REG_R8,0),(UC_ARM_REG_R9,len(selectors))]:
        u.reg_write(reg,value)
    u.emu_start(0x3c8c53,0x3c8c56,count=180)
    assert u.reg_read(UC_ARM_REG_PC)==0x3c8c56
    assert bytes(u.mem_read(dest-1,len(data)+2))==b"X"+data+b"X"
    runs += 1
print(runs, "still playback cases passed")
```
