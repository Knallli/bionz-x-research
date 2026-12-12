# E2939 - Verify capture gamma and color primaries across all 16-bit inputs

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1A.

PubUtil preserves 20 capture gamma codes and eight color primaries codes in both directions across the complete 16-bit input domain. Both accept 0xffff and reject 0xffffffff. Zero is valid only for primaries. Rejected selectors return 1 and leave the destination word untouched.

The selector enters in r0 and the output pointer in r1. Accepted values return zero and write the unchanged selector as a 32-bit word. Gamma accepts 1 through 4, 33, 36, 40, 48, 53, 73, 81 through 86, 88, 97, 98 and 65535. Primaries accepts 0, 49 through 53, 63 and 65535. The gamma stores are at 0x723d76 and 0x723de6. The primaries paths include the separate zero checks at 0x723e9c and 0x723edc.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7PubUtil31ConvCaptureGammaEquationPub2MprEN7pub_Ifo20CaptureGammaEquationEPN3MPR20CaptureGammaEquationE` | 0x00723d10 | 112 |
| `_ZN7PubUtil31ConvCaptureGammaEquationMpr2PubEN3MPR20CaptureGammaEquationEPN7pub_Ifo20CaptureGammaEquationE` | 0x00723d80 | 112 |
| `_ZN7PubUtil25ConvColorPrimariesPub2MprEN7pub_Ifo14ColorPrimariesEPN3MPR14ColorPrimariesE` | 0x00723e8c | 64 |
| `_ZN7PubUtil25ConvColorPrimariesMpr2PubEN3MPR14ColorPrimariesEPN7pub_Ifo14ColorPrimariesE` | 0x00723ecc | 64 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 723d10 723d80 723e8c 723ecc`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass executes 262,156 original calls through return with no stubs, covering 65,536 unsigned 16-bit inputs plus 0x10000, 0x80000000 and 0xffffffff per export. Both adjacent guard bytes and the final stack pointer are checked. These metadata conversions do not establish sensor color response, MP4 colr box emission or a supported Open Gate mode.

## Original-code replay

Save the script below as `artifacts/analysis/e2939.py` and run `python artifacts/analysis/e2939.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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



def convert(entry,i):
    u.mem_write(output-1,b"X"*6)
    for reg,value in [(UC_ARM_REG_R0,i),(UC_ARM_REG_R1,output),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)
    u.emu_start(entry|1,done,count=100)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    assert u.mem_read(output-1,1)==u.mem_read(output+4,1)==b"X"
    return u.reg_read(UC_ARM_REG_R0),word(output)
gamma={1,2,3,4,33,36,40,48,53,73,81,82,83,84,85,86,88,97,98,65535}
primaries={0,49,50,51,52,53,63,65535}
for a,b,valid in [(0x723d10,0x723d80,gamma),(0x723e8c,0x723ecc,primaries)]:
    for i in [*range(65536),65536,0x80000000,0xffffffff]:
        expected=(0,i) if i in valid else (1,0x58585858)
        assert convert(a,i)==expected and convert(b,i)==expected,(a,i)
print("262156 color metadata calls passed")
```
