# E2906 - Map five audio decoder request layouts

2026-12-09. ILCE-6400 2.00 updater libmpr.so, M2D.

Five MprLibCore audio decoder wrappers prepare stack records of 64 bytes (open), 32 (start), 28 (change speed), one (stop) and one (close). At dispatch r0 points to the record and r1 holds 0x44 in all five. The wrappers call 0x35ca30, 0x35c930, 0x35c830, 0x35c734 and 0x35c658 respectively.

Open preserves input offsets 0..13 and 16..21 and relocates the two words at +24 and +28 to +44 and +48. Start copies input bytes 0..5 in place and the halfword at +6 to +8. Change speed copies only the first two bytes. Stop and close pass a zero byte even with a null input pointer. All other bytes in each measured record are zero. Each wrapper calls 0x87f264 after dispatch.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN10MprLibCore12AudioDecOpenEPN5MprIf17AudioDecOpenParamE` | 0x0087f318 | 68 |
| `_ZN10MprLibCore13AudioDecStartEPN5MprIf18AudioDecStartParamE` | 0x0087f2e2 | 54 |
| `_ZN10MprLibCore19AudioDecChangeSpeedEPN5MprIf24AudioDecChangeSpeedParamE` | 0x0087f2b6 | 44 |
| `_ZN10MprLibCore12AudioDecStopEPN5MprIf17AudioDecStopParamE` | 0x0087f294 | 34 |
| `_ZN10MprLibCore13AudioDecCloseEPN5MprIf18AudioDecCloseParamE` | 0x0087f272 | 34 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 87f318 87f2e2 87f2b6 87f294 87f272`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay runs from each exported entry through the original zero-fill helper and updater libc memset, stopping immediately before the dispatch call. Three synthetic input patterns and prefilled stack memory distinguish copied fields from cleared bytes. Backend consumption, field units and decoder behavior remain open. This establishes audio-side packet layouts independently of video geometry. The entries remain DECOMPILED.

## Original-code replay

Save the script below as `artifacts/analysis/e2906.py` and run `python artifacts/analysis/e2906.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
put(0xc08de8,0x205fa10)  # memset binding from these two ELF images
base=0x3000000
u.mem_map(base,0x4000)
dest,src,stack,done=base+16,base+64,base+0x3000,base+0x2000
# (entry VA, dispatch call VA, request size, source/destination/length triples)
cases = [
    (0x87f318, 0x87f34c, 64, [(0, 0, 14), (16, 16, 6), (24, 44, 8)]),
    (0x87f2e2, 0x87f308, 32, [(0, 0, 6), (6, 8, 2)]),
    (0x87f2b6, 0x87f2d2, 28, [(0, 0, 2)]),
    (0x87f294, 0x87f2a6, 1, []),
    (0x87f272, 0x87f284, 1, []),
]
for entry, dispatch, size, fields in cases:
    for seed in (1, 85, 193):
        data = bytes((seed + i) % 256 for i in range(32))
        u.mem_write(src, data)
        u.mem_write(stack - 256, bytes([0xa5]) * 256)
        u.reg_write(UC_ARM_REG_R0, src if fields else 0)
        u.reg_write(UC_ARM_REG_SP, stack)
        u.emu_start(entry | 1, dispatch, count=1500)
        assert u.reg_read(UC_ARM_REG_PC) == dispatch
        assert u.reg_read(UC_ARM_REG_R1) == 0x44
        record = u.reg_read(UC_ARM_REG_R0)
        assert stack - 256 <= record <= stack - size
        expected = bytearray(size)
        for source, destination, count in fields:
            expected[destination:destination+count] = data[source:source+count]
        assert bytes(u.mem_read(record, size)) == expected
print("15 audio request layout cases passed")
```
