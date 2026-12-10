# DARP paired mechanism pilot

Question: with the same complete versioned SQL evidence, can dependency-closed
patching reduce construction work and net cost versus whole-answer equivalence
checking, in particular when the independent reference result changed?

## Protocol fixed before replay

- Event cohort: manifest all 40 repair pairs. Match historical C2 `slot_bind`
  SQL by request, task and old snapshot; require a forward transition and
  non-negative permission. Admit only `data_row_change` for the fixed-query
  probe. A document, schema, lineage or metric update is not permission to
  reuse an old plan. The transition targets `v(new_ver - 1)` as specified in
  `dataset/events/build.py`; valid only as an offline replay.
- Coverage cohort: all `slot_bind` candidate SQLs at v0 or v1 with non-negative
  permission, replayed to the immediately following snapshot under a fixed
  contract. These are two snapshot boundaries, not independent events per
  request. Never pool the cohorts or filter on observed query quality/change.
- A renders the whole answer; B keeps the old answer on exact complete ordered
  equality and otherwise renders all rows; C applies B's equality check then
  reuses rendered blocks by typed row content, rebuilding global order and
  membership from the complete new result. Invalid evidence fails closed.
  Same read and renderer in all arms; no claim of fewer SQL evaluations.
- Test exact A/B/C output agreement and independently parse the final text to
  compare it against the full candidate result. Separately evaluate both
  snapshots against offline `gold_sql`; no gold enters a repair arm. Report
  exact columns and a positional values-only diagnostic, respecting top-level
  gold order. Primary C vs B: independent reference-changed pairs; also report
  all pairs and the changed subset where candidate matches gold at both ends.
- Count cold artifact cost, extra binding cost, complete old/new SQL reads,
  new rendered rows, failed attempts and fallback. Report paired median
  maintenance wall time over rotating arm order and paired one-update cost;
  do not infer significance, LLM token savings or end-to-end stream speedup.
- Fixtures (not added to the measured cohort): identical truncated prefix,
  changed membership and order, duplicates, missing binding, changed scope,
  and a newer version at commit. The commit fixture does not exercise online
  atomic publication. This pilot does not check open-ended prose or certify
  dynamic read sets, access control, or query validity in production.

Run from the project root: `python -B exp_motivation/darp_pilot/run.py --output <new-dir>`.
Outputs use a new directory and do not overwrite past runs.
