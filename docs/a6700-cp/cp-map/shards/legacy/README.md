# Legacy E9510 shards (superseded)

These files are the original Phase-0 worker output of the CP census (E9510): seven MMIO
range shards (`M1..M7`), the INTNO table (`B`) and the RTOS task table (`C`), plus their
old `denominators.legacy.json`. They are kept verbatim for provenance and are **superseded**
by the deterministic tool output in the parent directory (`python -m tools.research.cpmap_indexer`).

* `M1..M7` were Haiku worker leads decoded without function extents; the verifier sample
  found 0-88 % precision. They are **not** read by any tool and must not be promoted.
* `B.json` and `C.json` (verified 19/19 and 25/25 on the sample) are read by the indexer only
  to seed items that do not exist yet in the new shards: the evidence ids of an entry become
  DECODED evidence, and the table fields are compared with the values recomputed from the
  image (`verifier` PASS/FAIL with a note). They are never used to overwrite an existing item.
