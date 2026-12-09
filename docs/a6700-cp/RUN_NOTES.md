# ILCE-6700 run notes

Run notes are the light record tier for runs that only narrow an open question (architecture
review P2). A run that changes the map (a new or changed claim, a frontier state, a contract or
an opt-in) still needs a full evidence record under [`docs/evidence/`](../evidence/).

Rules (see also [CLAIM_DISCIPLINE.md](../map/CLAIM_DISCIPLINE.md#run-notes)):

- A run note **cannot back a claim**. It has no `E` number, lives outside `docs/evidence/`, and
  `knowledge_map` does not resolve it, so no map claim, frontier item or coverage row can cite
  it. When a run note turns out to matter, write a full record that cites the note's receipt.
- Cite a note by its `RN-...` id from a hypothesis row's prose, NEXT_SESSION or a full record;
  no tool validates this file (`frontier_check` reads only `frontier/*.toml`, `knowledge_map`
  only the map sources), so keep it to this template.
- One entry per run, newest at the top, never edited after the fact except to add a
  `Superseded by:` line.
- The receipts (gate log, `summary.json`, rung manifest) already hold the identities; the note
  names them, it does not copy them.

Template (one paragraph, five fields):

```markdown
### RN-YYYY-MM-DD-<run id>
Question: <the open question and the frontier row, e.g. F29-H3>. Gate file: `<path>`
(sha256 `<first 16 hex>`), rung `<rung>`, binary `<binary id>`. Verdict: <hit / zero hits
[O-neg] in <window> / stopped at ...>; positive control: <fired / not run>. Receipt:
`<artifacts/... path>`. Next: <one sentence, or "none">.
```

## Notes

(none yet)
