# E2917 - Verify EncOpen geometry and final helper return handling

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M2D.

MprLibCore::EncOpen returns 5 for the tested resolution, scan and content-type failures. At 0x87fbb2 it calls 0x35f450. On normal return 0x87fbb6 replaces r0 with the saved zero in r4. This corrects the sixth failure edge in E9570. With the helper's own early-return path selected, its observed return values 7 and 0x12345678 both became zero at the EncOpen caller. A zero EncOpen result alone cannot establish that the encoder started.

At entry to 0x35f450, r0 points to the request. Width and height are halfwords at +0x38 and +0x3a. Bytes +0x48 through +0x4b hold the low byte of input +0x10, converted scan, quality and aspect. With resolution 3 the request contains 3840 by 2160 for aspect IDs 0, 1, 3 and 5. The respective aspect bytes are 2, 3, 0 and 0. Quality 31 reaches the helper as 0xff. Input words +0x28 and +0x38 reach globals addressed by literals 0x87fbc8 and 0x87fbcc even on the tested failures.

GetCodecInfoForCodecDrv writes the codec and format words tabulated in the replay. Rejected inputs clear both words and return zero. EncOpen passes the two words in r1 and r2. ShowEncOpenParam runs before validation at 0x87fabc with the original parameter pointer.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN10MprLibCore7EncOpenEPN5MprIf12EncOpenParamE` | 0x0087fab0 | 288 |
| `_ZN10MprLibCore23GetCodecInfoForCodecDrvEN3MPR11ContentTypeEPN8CodecDrv9CodecTypeEPNS2_10FileFormatE` | 0x0087f474 | 356 |
| `_ZN10MprLibCore16ShowEncOpenParamEPN5MprIf12EncOpenParamE` | 0x0087f8b8 | 504 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 87fab0 87f474 87f8b8`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay runs 326 EncOpen calls through return with zero stubbed calls and checks the codec helper separately. A synthetic logger has its enable byte clear. A nonzero word at the address loaded from 0x35f560 selects the original branch at 0x35f46a to 0x35f552. The hooks only observe registers and memory. The codec and display helpers are SPEC_READY for this configuration. EncOpen remains DECOMPILED because the sending path, device response, and final MP4 display geometry remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2917.py` and run `python artifacts/analysis/e2917.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

assert word(0x87f640) == word(0x87f754)
u.mem_write(word(0x87f640),pack("<I",logger))
u.mem_write(logger+8,bytes(1))
sizes = {
    0:(1280,720), 1:(1440,1080), 2:(1920,1080), 3:(3840,2160),
    5:(720,480), 6:(720,576), 7:(640,480), 8:(800,480),
    9:(640,360), 12:(480,270),
}
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R3
assert word(0x87fa64) == word(0x87f640) == word(0x87f5cc)
param = output
guard = word(0x35f560)
observed = []
def observe(cpu, address, size, user_data):
    if address == 0x35f450:
        packet = cpu.reg_read(UC_ARM_REG_R0)
        observed.append((word(packet+0x38),word(packet+0x48),
                         cpu.reg_read(UC_ARM_REG_R1),cpu.reg_read(UC_ARM_REG_R2),
                         cpu.reg_read(UC_ARM_REG_R3),unpack("<II",cpu.mem_read(cpu.reg_read(UC_ARM_REG_SP),8))))
    else:
        observed.append(cpu.reg_read(UC_ARM_REG_R0))

for pc in (0x35f450,0x87fbb6):
    u.hook_add(UC_HOOK_CODE,observe,begin=pc,end=pc)

def run(entry,arg):
    u.reg_write(UC_ARM_REG_R0,arg)
    u.reg_write(UC_ARM_REG_LR,done|1)
    u.reg_write(UC_ARM_REG_SP,stack)
    u.emu_start(entry|1,done,count=10000)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    return u.reg_read(UC_ARM_REG_R0)

def put(address,value):
    u.mem_write(address,pack("<I",value))

formats = {6:(32,2),8:(32,1),16:(16,3),32:(16,3),64:(48,68),128:(64,4),
           256:(32,5),512:(32,68),1024:(32,9),2048:(32,6),4096:(32,12),
           8192:(32,7),16384:(32,8),32768:(64,11),65536:(32,13),131072:(32,14),
           262144:(32,10),524288:(64,4),1048576:(32,48),2097152:(32,5),4194304:(32,16)}
for content in sorted({x+d for x in formats for d in (-1,0,1)} | {0,0xffffffff}):
    u.mem_write(output,b"X"*8)
    u.reg_write(UC_ARM_REG_R1,output)
    u.reg_write(UC_ARM_REG_R2,output+4)
    assert run(0x87f474,content)==int(content in formats)
    assert unpack("<II",u.mem_read(output,8))==formats.get(content,(0,0))

runs = 0
def check(resolution,scan,aspect,quality,content,guard_value):
    global runs
    observed.clear()
    u.mem_write(param,bytes(0x50))
    for offset,value in [(4,content),(8,resolution),(16,0x1234),(20,scan),(24,aspect),
                         (28,quality),(40,0x12345678),(56,0x56781234)]:
        put(param+offset,value)
    put(guard,guard_value)
    result = run(0x87fab0,param)
    assert word(word(0x87fbc8))==0x12345678 and word(word(0x87fbcc))==0x56781234
    if resolution not in sizes or scan>3 or content not in formats:
        assert result==5 and not observed
    else:
        width,height = sizes[resolution]
        fields = bytes([0x34,[0,1,3,2][scan],{0:2,14:52,31:255}[quality],{0:2,1:3}.get(aspect,0)])
        expected = (width+(height<<16),int.from_bytes(fields,"little"),*formats[content],0,(1,1))
        assert observed==[expected,guard_value], (observed,expected)
        assert result==0
    runs += 1

for res in range(14):
    for aspect in (0,1,3,5):
        for scan in range(5):
            check(res,scan,aspect,0,0x1000,7)
for content in [*formats,0,0xffffffff]:
    for quality in (14,31):
        check(3,2,5,quality,content,0x12345678)
print(runs,"EncOpen cases passed")
```
