# 9844 — The H28 vcom receiver 0x730BBA: the E9839 record-table pattern finds no constructor; its vtable has none and its base zero references; the dead-receiver verdict stands

- **Date / round:** 2026-12-11, E9844 (after E9843 `4a0b3074c`).
- **Claim:** C9450. **Frontier:** F31-H28 (CP vcom peer). No run: the discriminator is static
  (`a6700_refs`, a project tool — not a linear capstone sweep, F-214 satisfied). Ghidra-vaddr
  discipline F-238.
- **Question (between-iterations rule):** E9811 called the H28 per-frame vcom receiver `0x730BBA`
  dead ("vtable 0xD324B0 has no constructor, the task table has no vcom entry"), but E9811
  PREDATES E9839's record-table insight (the daemon task `0x58FD94` has no callers yet is created
  through the static task-table record `0xE906CC` in table `0xE9049C`). Does the E9839 creation
  pattern find a constructor for `0x730BBA` that E9811 missed?

## 1. Findings (every item [O] via `a6700_refs`)

1. **`who 0x730BBA --all`:** direct calls 0, b.w 0, movw/movt 0, ldr literal 0, **pointer words
   1** — and that one is the vtable slot itself: `0xD324B4 = 0x730BBB` (vtable 0xD324B0 slot 1,
   +0x4, "no RTTI: may be instruction bytes"). There is NO record-table-class pointer word to
   0x730BBA (contrast the daemon task 0x58FD94, created through the record `0xE906CC = 0x58FD95`
   in the task table `0xE9049C`).
2. **`vtable 0xD324B0`:** 3 slots {[0] 0x73061E, [1] 0x730BBA, [2] 0x73069A};
   **"materialized by (constructors):" is EMPTY** — the vtable has no constructor.
3. **`who 0xD324B0 --all` (the vtable base):** 0 direct calls, 0 b.w, 0 movw/movt, 0 ldr literal,
   **0 pointer words** — "no direct, tail, constant or table reference found" to the interior
   address 0xD324B0. (The base lies inside fn 0xD30950 at +0x1B60; that fn has 1 pointer word
   0xD2FA88, but the vtable interior itself is unreferenced.)
4. **Contrast (the siblings are referenced, the vcom receiver is not):** `who 0x73061E` = 18
   pointer words (e.g. `0xD32210 = 0x73061F`, vtable 0xD32210 slot 0); `who 0x73069A` = 28 pointer
   words (e.g. `0xD32218 = 0x73069B`, code-pointer table 0xD32210 slot 2). The vcom receiver
   0x730BBA is uniquely isolated: its ONLY reference is its own dead vtable slot.

## 2. Verdict: no constructor; the dead-receiver verdict stands

The E9839 record-table pattern — the check that REVIVED the daemon task (no callers, but created
through the static task-table record 0xE906CC in 0xE9049C) — applied to the H28 vcom receiver
0x730BBA finds **no constructor**: the only reference is the vtable slot (0xD324B4), the vtable
0xD324B0 has no constructor, and the vtable base has zero indexed references. This **reinforces
E9811 and E9812/C9422 ("the receiver is dead in this generation")** under the E9839 creation
pattern. The [U] limitation stands (a runtime-built vptr assignment is not indexed), but E9812
already weighed it. **H28's boundary holds; the row stays open** (owner gate: model the vcom peer
in the emulators checkout, default-off, or accept the boundary — E9808/E9810). Per E9837, H28 is
NOT a frame-path blocker anyway (content presentation is independent of the vcom peer /
0x902804B7 chain), so this round does not move the draw count either way — it decisively closes
the last untried static question on the row. No new ledger symbol (0x730BBA was ledger-named by
E9808; the round confirms death, it does not name a new function).

## 3. Reproducibility

Windows, repo root, venv python: `python -m tools.research.a6700_refs who 0x730BBA --all`,
`... vtable 0xD324B0`, `... who 0xD324B0 --all`, `... who 0x73061E`, `... who 0x73069A`. Notes:
`notes/e9844/notes.md` (§0 frame, §1 row choice, §2 items 1-4, §3 verdict).