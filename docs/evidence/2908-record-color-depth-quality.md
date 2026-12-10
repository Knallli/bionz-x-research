# E2908 - Verify recording color, bit depth and quality selectors

2026-12-09. ILCE-6400 2.00 updater libmpr.so, M1B.

FeaCore accepts unsigned recording selectors 0..4 for color format, 0..2 for video bit depth and 0..31 for quality. Each eight-byte input record contains a target index followed by its selector. For target i, the respective four-byte destinations relative to the core object are 0x16fc + i*0x108, 0x16f8 + i*0x108 and 0x165c + i*0x108.

With core state 3 or 4 and the bypass byte clear, each setter checks for a non-null record pointer, a count from 1 to 4 and target state 1 or 5. Bad pointer/count or selector returns 5; an incompatible core or target state returns 10. A nonzero bypass byte in a valid core state returns zero without updating the target. Earlier records stay applied if a later selector fails.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore17SetRecColorFormatEPN5MprIf17VColorformatParamEm` | 0x00530718 | 132 |
| `_ZN7FeaCore19SetRecVideoBitDepthEPN5MprIf14VBitdepthParamEm` | 0x0053079c | 132 |
| `_ZN7FeaCore13SetRecQualityEPN5MprIf13VQualityParamEm` | 0x00530820 | 132 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 530718 53079c 530820`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay exercised the three exported entries through their original returns with zero stubbed calls. It used synthetic object state and in-range target indices. The helper at 0x537bd0 reads the target state word at core + 0x1728 + i*0x108. These selectors constrain the recording settings that can accompany an aspect and resolution selection. Their meanings in codec parameters, bitrate, and MP4 sample descriptions remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2908.py` and run `python artifacts/analysis/e2908.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
u.mem_map(base, 0x8000)
core, source = base, base+0x3100
stack, done = base+0x7000, base+0x7200

def word(address):
    return unpack("<I", u.mem_read(address, 4))[0]

def put(address, value):
    u.mem_write(address, pack("<I", value))

runs = 0
for entry, offset, allowed, gate_literal in [
    (0x530718, 0x16fc, set(range(5)), 0x530798),
    (0x53079c, 0x16f8, set(range(3)), 0x53081c),
    (0x530820, 0x165c, set(range(32)), 0x5308a0),
]:
    gate = word(gate_literal)
    def check(records, state=3, target_state=1, bypass=0, null=False):
        global runs
        put(core+0x2bc, state)
        u.mem_write(gate, bytes([bypass]))
        size = 0x108 * 4
        expected = bytearray([0xcd] * size)
        for index in range(4):
            pos = 0x1728 - 0x1650 + index*0x108
            expected[pos:pos+4] = pack("<I", target_state)
        u.mem_write(core+0x1650, bytes(expected))
        for i, (index, value) in enumerate(records):
            u.mem_write(source+8*i, pack("<II", index, value))
        result = 0
        if state not in (3,4):
            result = 10
        elif not bypass:
            if null or not 1 <= len(records) <= 4:
                result = 5
            elif target_state not in (1,5):
                result = 10
            else:
                for index, value in records:
                    if value not in allowed:
                        result = 5
                        break
                    pos = offset-0x1650 + index*0x108
                    expected[pos:pos+4] = pack("<I", value)
        for reg, value in [(UC_ARM_REG_R0,core),(UC_ARM_REG_R1,0 if null else source),
                           (UC_ARM_REG_R2,len(records)),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
            u.reg_write(reg, value)
        u.emu_start(entry|1, done, count=1000)
        assert u.reg_read(UC_ARM_REG_PC) == done and u.reg_read(UC_ARM_REG_SP) == stack
        assert u.reg_read(UC_ARM_REG_R0) == result
        assert bytes(u.mem_read(core+0x1650, size)) == expected
        runs += 1

    for value in [*range(34), 0xffffffff]:
        for state, target in [(3,1),(4,5)]:
            check([(2,value)],state,target)
    check([(0,1),(3,2),(1,0),(2,1)])
    check([(1,1),(2,0xffffffff)])
    check([(2,0)],target_state=0)
    check([(2,0)],state=2)
    check([(2,0)],state=5,bypass=1)
    check([],bypass=1,null=True)
    check([(0,1)],null=True)
    check([])
    check([(0,0)]*5)
print(runs, "recording setter cases passed")
```
