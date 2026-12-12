# E0900 — Live-view dispatcher table correction

Date: 2026-12-12. Verified offline on the ILCE-6400 2.00 updater.
This corrects the indexing in [E0268](0268-dispatcher-event-table-liveview-17.md)
and the references to event 17 in E0270 and E0273.

## Input and check

The unpacked `nflasha15_unpacked/lib/libInfraRemote.so` has SHA-256
`5e4685fb86497a25eaa13e4427a81a1de6c2bd4c5c3088c33166db641ff1662b`.
With Python 3.15, pyelftools and Capstone 5, set `LIB` to that file and run
from the repository root.

```sh
python3 -c '
import hashlib, struct, sys
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from elftools.elf.elffile import ELFFile
from tools.research.arm_plt import resolve_arm_plt
p = Path(sys.argv[1])
assert hashlib.sha256(p.read_bytes()).hexdigest() == "5e4685fb86497a25eaa13e4427a81a1de6c2bd4c5c3088c33166db641ff1662b"
with p.open("rb") as stream:
    elf = ELFFile(stream)
    text = elf.get_section_by_name(".text")
    data, base = text.data(), text["sh_addr"]
    plt = resolve_arm_plt(elf)
table = 0xa8b6
offsets = struct.unpack_from("<25H", data, table - base)
for i in (17, 20, 21, 22, 23, 24):
    print(i, hex(offsets[i]), hex(table + 2 * offsets[i]))
thumb = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
for start, end in [(0x9d74, 0x9d84), (0xa8ae, table), (0xa9ee, 0xaa0a)]:
    for pc, _, op, args in thumb.disasm_lite(data[start-base:end-base], start):
        if op == "blx":
            print(hex(pc), plt[int(args[1:], 0)]["name"])
        elif pc in (0x9d74, 0xa8ae, 0xa8b2):
            print(hex(pc), op, args)
' "$LIB"
```

## Result and limits

The branch at `0xa8ae` exits at `0xaa4e`. The table branch at `0xa8b2`
uses 25 consecutive halfwords starting at `0xa8b6`. The five handlers
listed as 13–17 in E0268 occupy slots 20–24, including all default entries
when counting from zero.

| Slot | Halfword | Destination |
| ---: | ---: | ---: |
| 17 | `0xcc` | `0xaa4e` |
| 20 | `0x36` | `0xa922` |
| 21 | `0x42` | `0xa93a` |
| 22 | `0x1d` | `0xa8f0` |
| 23 | `0xbb` | `0xaa2c` |
| 24 | `0x9c` | `0xa9ee` |

Slot 17 reaches the default exit. Slot 24 reaches the handler identified
in E0267 and calls `InfraRemoteUsb::GetLiveViewStatus` at `0xaa06` via
the PLT. An independent read of the load segment gave the same targets.
The registration call in E0265 is at `0x9d80`. The cited `0x9d74` is a
literal load.

This static check used no camera or USB and executed no guest instructions.
Which input selects slot 24 remains open. A trace of the event conversion
would be needed to establish that link.
