# E2909 - Map movie recording inhibition and remaining-capacity requests

2026-12-09. ILCE-6400 2.00 updater libmpr.so, M2A.

Three AviMMgrIf recording queries load the manager from interface +0x2c. GetMovieInhInfoWithParam enters 0x76bbcc and prepares request 0x23000020 with 68 copied input bytes. GetMovieInhInfo enters 0x76badc and prepares 0x2300001f with two 32-bit words, content type at +0 and video codec at +4. GetMovieRemainWithParam enters 0x76b654 and prepares 0x23000097 with 68 copied input bytes. At the call to 0x782806, r0 is the manager, r1 the request ID, r2 the stack payload pointer and r3 its byte count.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN9AviMMgrIf24GetMovieInhInfoWithParamEPN5MprIf16GetMovieInhParamE` | 0x007a6e14 | 56 |
| `_ZN9AviMMgrIf15GetMovieInhInfoEN3MPR11ContentTypeENS0_6VCodecE` | 0x007a6e4c | 56 |
| `_ZN9AviMMgrIf23GetMovieRemainWithParamEPN5MprIf19GetMovieRemainParamE` | 0x007a6fac | 56 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7a6e14 7a6e4c 7a6fac`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay verifies the interface-to-manager branches and separately executes each payload-building block through the instruction before dispatch. For the two record copies it binds the updater libc memcpy through its ELF relocation. Synthetic inputs model the path after the earlier guard returns zero. The three exports retain DECOMPILED status. These request IDs distinguish recording eligibility and remaining-capacity queries; reply interpretation, individual fields of the 68-byte records and any dependence on 3:2 geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2909.py` and run `python artifacts/analysis/e2909.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
u.mem_map(base, 0x8000)
interface, manager, source = base, base+0x100, base+0x400
frame, stack = base+0x4000, base+0x7000
put(interface+0x2c, manager)
for entry, backend, block, dispatch, request, length in [
    (0x7a6e14, 0x76bbcc, 0x76bc2a, 0x76bc3c, 0x23000020, 68),
    (0x7a6e4c, 0x76badc, 0x76bb3c, 0x76bb4c, 0x2300001f, 8),
    (0x7a6fac, 0x76b654, 0x76b6b2, 0x76b6c4, 0x23000097, 68),
]:
    for seed in (1, 71, 133):
        first = source if length == 68 else seed
        second = seed+1
        for reg, value in [(UC_ARM_REG_R0, interface),(UC_ARM_REG_R1, first),
                           (UC_ARM_REG_R2, second),(UC_ARM_REG_SP, stack)]:
            u.reg_write(reg, value)
        u.emu_start(entry|1, backend, count=20)
        assert u.reg_read(UC_ARM_REG_PC) == backend
        assert [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2)] == [manager,first,second]

        data = bytes((seed+i)%256 for i in range(68))
        u.mem_write(source, data)
        u.mem_write(frame-4, bytes([0xee])*80)
        u.reg_write(UC_ARM_REG_R4, manager)
        u.reg_write(UC_ARM_REG_R7, frame)
        u.reg_write(UC_ARM_REG_R8, first if length == 68 else second)
        u.reg_write(UC_ARM_REG_R9, first)
        u.emu_start(block|1, dispatch, count=500)
        assert u.reg_read(UC_ARM_REG_PC) == dispatch
        payload = frame+4 if length == 68 else frame
        regs = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
        assert [u.reg_read(r) for r in regs] == [manager,request,payload,length]
        expected = data if length == 68 else pack("<II",first,second)
        assert bytes(u.mem_read(payload-1,length+2)) == b"\xee"+expected+b"\xee"
print("9 interface and payload cases passed")
```
