# E2932 - Verify mixed-target recording settings and error precedence

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1B.

FeaIf recording aspect, definition and video bit depth batches validate the state of each addressed target before its selector. If both are invalid at the same record, state error 10 wins over selector error 5. Successful writes before the first error survive. For repeated target indices the last successful record wins.

The interface loads its core pointer at +4. Each eight-byte record has target at +0 and value at +4. The three wrappers tail-branch to 0x530924, 0x5309b0 and 0x53079c respectively. Relative to core + 0x108 times target they write +0x1664, +0x1668 and +0x16f8. State is at +0x1728. The replay checks the complete four-target region starting at core +0x1650, including untouched neighbors.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN5FeaIf12SetRecAspectEPN5MprIf12VAspectParamEm` | 0x00549fd8 | 172 |
| `_ZN5FeaIf16SetRecDefinitionEPN5MprIf16VResolutionParamEm` | 0x0054a084 | 172 |
| `_ZN5FeaIf19SetRecVideoBitDepthEPN5MprIf14VBitdepthParamEm` | 0x00549dd4 | 172 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 549fd8 54a084 549dd4`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

This extends [E2907](https://github.com/AlphaPrism-dev/prism-research/blob/b2f05303f/docs/evidence/2907-record-aspect-definition-setters.md) and [E2908](https://github.com/AlphaPrism-dev/prism-research/blob/b2f05303f/docs/evidence/2908-record-color-depth-quality.md). Each pass covers 3,645 calls with core state 3, logging disabled, bypass clear and in-range target indices. No calls were stubbed. The logging path remains untested. Acceptance of a definition selector here does not prove encoder support or a matching MP4 display size.

## Original-code replay

Save the script below as `artifacts/analysis/e2932.py` and run `python artifacts/analysis/e2932.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
core, interface, source = base, base+0x3000, base+0x3100
stack, done = base+0x7000, base+0x7200

def word(address):
    return unpack("<I", u.mem_read(address, 4))[0]

def put(address, value):
    u.mem_write(address, pack("<I", value))

put(interface+4, core)

from itertools import product
put(core+0x2bc,3)
runs=0
for entry,offset,log,gate,values in [
    (0x549fd8,0x1664,0x54a070,0x5309ac,[0,1,3,5]),
    (0x54a084,0x1668,0x54a11c,0x530a30,[4,5,10,12]),
    (0x549dd4,0x16f8,0x549e6c,0x53081c,[0,1,2,0])]:
    u.mem_write(word(log),bytes(1))
    u.mem_write(word(gate),bytes(1))
    for order in [(2,0,2,3),(3,1,0,2),(1,1,1,1)]:
        for states in product((0,1,5),repeat=4):
            for bad in range(5):
                expected=bytearray([0xcd]*(4*0x108))
                for i,state in enumerate(states):
                    pos=i*0x108+0xd8
                    expected[pos:pos+4]=pack("<I",state)
                u.mem_write(core+0x1650,bytes(expected))
                result=0
                for j,i in enumerate(order):
                    v=0xffffffff if j==bad else values[j]
                    u.mem_write(source+8*j,pack("<II",i,v))
                    if result: continue
                    if not states[i]: result=10
                    elif j==bad: result=5
                    else:
                        pos=i*0x108+offset-0x1650
                        expected[pos:pos+4]=pack("<I",v)
                for reg,v in [(UC_ARM_REG_R0,interface),(UC_ARM_REG_R1,source),(UC_ARM_REG_R2,4),
                              (UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
                    u.reg_write(reg,v)
                u.emu_start(entry|1,done,count=1200)
                assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
                assert u.reg_read(UC_ARM_REG_R0)==result,(hex(entry),states,order,bad,result,u.reg_read(UC_ARM_REG_R0))
                assert u.mem_read(core+0x1650,len(expected))==expected
                runs+=1
print(runs,"mixed target cases passed")
```
