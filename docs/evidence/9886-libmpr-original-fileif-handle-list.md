# E9886 - Original FileIf handle lookup and unlink

2026-12-11. The original ILCE-6400 v2.00 updater `libmpr.so` is SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`, 12,740,352 bytes. Two M1C exports and their exact indexed function bodies reach SPEC_READY in 30 guarded cases per linked layout. Each case uses the ordinary in-memory FileIf list and original linked allocator.

| Original ELF VA | Contract |
| --- | --- |
| `0x8809b8`, `Sub_RemoveHandleCell` | On a valid owned node, unlink exactly that node, update the affected head, tail or bidirectional links, and return zero. The short original release route at `0x2cd1b2` executes once. Single-node, head, middle and tail cases preserve adjoining storage. |
| `0x8809fc`, `Sub_SearchHandleCell` | Walk forward from the by-value list head and return 1 with the first matching node pointer. Empty list and missing key return zero and write a zero pointer. Duplicate keys exercise first-match ordering. The caller's list bytes and neighboring output bytes remain intact. |

E9852 establishes the original FileIf guard and registered receiver fixtures. This independent replay constructs every nonempty list through the original append at `0x880948`. It checks whole owning function coverage across 26 unlink and 29 search instruction starts, native release and traversal, and both branch outcomes for the original diagnostic selector at `0xcef344`. The monitor context uses the original disabled text sink. Separate successful stock file operations remain documented by E9852. These two list primitives make no file or storage requests in the replay.

```sh
python -m tools.research.knowledge_map query libmpr.wfs-fileif
python -m tools.research.libmpr_fileif_handle_list verify
python -m tools.research.libmpr_fileif_handle_list verify --reverse
```

The [pinned ledger](../libmpr-map/fileif-handle-list-contracts.jsonl) is SHA-256 `cb19211c7b605863d996144359e1d97fb242dbacce5fb596a75092249e62c4a8`. Both traversal orders reproduce the same guarded results at `0x02000000` and `0x06000000`, with zero substituted calls.
