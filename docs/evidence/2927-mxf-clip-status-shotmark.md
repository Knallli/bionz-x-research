# E2927 - Verify MXF clip status round trips and shotmark fallback

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M2E.

The MXF clip status converters preserve codes 0 through 3 in both directions and replace larger unsigned inputs with zero. The shotmark converter maps only selector 2 to 2. All other inputs give 1, including zero.

The input is a word in r1 and the destination is a word at [r2]. The unsigned branches at 0x8b745c and 0x8b7f80 select the zero cases. At 0x8b742a selectors 1 and 2 pass through, while 0x8b7430 writes the default 1.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN21mxfIfo_CommonSequence23CnvClipStatusTypMPRtoMBEN11pub_EntryId14ClipStatusTypeEP14SCCLIPSTATUS_t` | 0x008b7454 | 68 |
| `_ZN21mxfIfo_CommonSequence24CnvClipStatusTypeMBtoMPRE18MBP_SCCLIPSTATUS_tPN11pub_EntryId14ClipStatusTypeE` | 0x008b7f78 | 68 |
| `_ZN21mxfIfo_CommonSequence21CnvShotmarkTypMPRtoMBEN11pub_EntryId15EssenceMarkTypeEP19MEDIASHOTMARKTYPE_t` | 0x008b741c | 56 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8b7454 8b7f78 8b741c`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay checks both directions independently and composes them. All 1,036 calls completed with no stubbed calls and with the logger disabled. The separate action-list helpers are outside this result. These metadata defaults do not establish frame dimensions, MP4 box layout or a 3:2 capture mode.

## Original-code replay

Save the script below as `artifacts/analysis/e2927.py` and run `python artifacts/analysis/e2927.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

u.mem_write(word(0x8ae50c),pack("<I",logger))
u.mem_write(logger+8,bytes(1))
def convert(entry,selector):
    u.mem_write(output-1,b"X"*6)
    for reg,value in [(UC_ARM_REG_R0,base+100),(UC_ARM_REG_R1,selector),(UC_ARM_REG_R2,output),
                      (UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)
    u.emu_start(entry|1,done,count=3000)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    assert u.mem_read(output-1,1)==u.mem_read(output+4,1)==b"X"
    return word(output)

for i in [*range(256),256,0x80000000,0xffffffff]:
    expected=i if i<=3 else 0
    status=convert(0x8b7454,i)
    assert status==expected
    assert convert(0x8b7f78,i)==expected
    assert convert(0x8b7f78,status)==expected
    assert convert(0x8b741c,i)==(2 if i==2 else 1)
print("1036 clip metadata calls passed")
```
