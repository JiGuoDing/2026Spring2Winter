# DARP: versioned evidence repair along the C2 path

**Decision.** Keep DARP's dependency analysis; leave cross-answer scheduling to
`single_round_fair`. C2 selects a legal path and binds its query contract. DARP
maintains the evidence produced by that path and repairs dependent answer units.
The current C3 main experiment and thesis claims remain unchanged.

## Algorithm

1. Cold bind the query, filters, grouping, units, access scope, source/dimension
   versions and renderer. For each month, retain `(row count, non-null count,
   sum in integer cents)`. For each answer unit, bind its required evidence and
   grouping context, e.g. the identity and total of its predecessor month.
2. Read a complete committed version interval from the cache version. Evaluate
   the filter and grouping separately for each before/after image. Subtract the
   before contribution and add the after contribution. A qualifying row of
   value `x` contributes `(1, x is non-null, cents(x) or 0)`, otherwise zero.
   Delete a group whose row count reaches zero; retain an all-null group's
   membership and output NULL. Date/key movement can affect two groups.
3. Propagate changed values to the answer units. Derive predecessor identity
   from the updated membership. Reuse a unit only if its dependencies and their
   projected values agree. For example, changing March can change April's
   comparison even when April's total is unchanged; deleting March can bind
   April to February. Unbound prose and general ranking are outside this pilot.
4. Publish only against the actual read versions and scope. A version gap,
   contract or dimension change, unsupported values, or inability to validate
   publication requires a legal C2 refresh/rebuild. The offline pilot does not
   implement production commit fencing or durable change delivery.

Correctness follows by partitioning the source into unchanged rows and the
complete changed before/after images. An unchanged row contributes the same
state at both versions; the signed update adds exactly the difference for each
changed row. For this proof, use the same fixed-point contract for a cold build
and a full refresh. The pilot additionally checked agreement with the existing
SQLite gold SQL, which is not a proof about arbitrary floating-point SUM.

## When to use it

Use signed repair only when the source exposes complete, trustworthy changes
and the planned operator supports compact state. Separate two decisions:

- At admission, compare the expected saved refresh work over the entry lifetime
  against the marginal cost of journal production and extra cold state. A log
  already produced for another consumer is not charged twice. If neither a
  complete source nor a supported operator is available, do not provision delta
  state merely because the current result looks easy to patch.
- At maintenance, after a journal already exists, its write cost is sunk.
  Compare remaining log read, delta apply and output closure costs against full
  evidence refresh and conditional answer rebuild. Rebuild via C2 whenever the
  evidence is incomplete or a conservative net benefit cannot be established.

Use the C2 path's refresh cost rather than a universal changed-row cutoff.
The current benchmark does not establish a reliable numeric switching rule.

## Change source and interface

On the current frozen stream, document notifications supply document versions
and chunk IDs, not table mutations. The snapshot builder does mark rows when
it applies updates; the historical marker can locate after images and SQLite
primary keys can recover before images from the previous immutable snapshot.
This adapter is valid only for the audited update-only writer, adjacent
versions, unchanged join metadata, and a retained readable old snapshot. An
empty marker query has no meaning without an explicit complete interval.
Inserts may be supported by a future adapter; deletes require a tombstone or
another complete source and cannot be inferred from rows in the new snapshot.

At the C2/C3 boundary expose either `complete_change_interval` or `unknown`,
bound to source, scope, contract and versions. Treat `unknown` as full refresh;
do not reconstruct completeness with a scan of both snapshots for every
request. Only committed, legal evidence is visible to the foreground; keep
any old repair state separate from serving until version and scope are
revalidated. This state retention is a proposed integration: the current
scheduler purges old-version ACT/response entries on snapshot rotation and
stores ACT membership rather than the aggregate values needed by DARP.

## Evidence

| Variant | Changed-answer evidence |
|---|---|
| `run_01`: reuse rendered rows | 12 -> 6 renders, no net saving; none of four changed pairs matched the independent reference at both ends. |
| `monthly_01`: re-query touched months | 10 -> 4 monthly aggregates, but all seven output rows still needed recomputation. Three scoped changed pairs reduce to two query contracts. Building change evidence from snapshots dominated the measured cost. |
| `journal_01`: capture before images, then re-query | Slower on both changed contracts after charging the writer, even without snapshot-diff extraction. |
| `delta_01` and `delta_02`: capture and apply signed cents | Both changed contracts saved about 24--27% on cold build + write + refresh in both runs. Nine deduplicated contract/transition pairs passed the independent ordered full-result reference before and after. |
| `boundary_01`: initial durable-journal crossover | Learned size cutoff lost 2.6% on held-out cases. Retained as a diagnostic: the baseline built unnecessary auxiliary state and used different write code. |
| `boundary_clean_01` and `_02`: lean refresh and identical write statement | On 1,200-row tables, the delta route was 5.68% and 12.38% slower than no-log refresh; on 12,000-row tables it was 5.16% and 4.78% faster. Against refresh with the same durable log, it was 2.82% and 9.02% slower on small tables and 6.63% and 6.87% faster on large tables. |
| `source_02` and `_03`: audited frozen snapshot marker + batched old-row lookup | Across five C2-style monthly contracts and two adjacent transitions, all ten paired results match the independent ordered reference at both ends. Three answers change. Sum of paired cold-plus-maintenance medians on those three: 1,582.8 -> 1,393.1 us and 1,582.9 -> 1,380.2 us (12.0% and 12.8% lower). |

These exploratory CPU runs use projections from the repository's constructed
SQLite snapshots. The complete mutation batches are reconstructed before timing
and applied through the same in-memory writer for both arms. This models a writer
already receiving mutations; it does not show a gain if the only inputs are two
snapshots. Capturing point-lookups, building cold state and applying the delta are
timed. Durable change logging and delivery, online permission/version enforcement,
queueing, LLM calls and end-to-end stream costs are not timed. Both changed contracts
come from one boundary. The timing repetitions do not provide additional samples.

The separate `boundary_clean` experiment does time local durable logging: a
SQLite trigger records images in the same transaction as the source update,
using a local temporary file with rollback journal and `synchronous=FULL`. The
three modes are no-log full refresh, logged full refresh, and logged patch. All
arms check ordered output against an independent SQL aggregation and window
query. Each run includes 63 calibration and 84 holdout synthetic batches;
40 held-out batches use the small table and 44 the large table. Every batch
changes the answer. Percentages use sums of paired cold + write + refresh wall
times. Re-running the same scenarios checks timing repeatability, not external
validity. Only amount updates under fixed dimension, filter and scope are swept;
the file benchmark is not verification of online publication or exactly-once
delivery. The fitted write/scan cutoff chose different operating points on the
two runs, so it is not a default policy.

The source audit checks all 60 tables on each of the two frozen transitions:
331 and 334 updated rows respectively, with no inserts, deletes, missing tags
or extra tags. All three snapshot hashes match frozen metadata. The timed
consumer pays the new-table marker scan, the old primary-key lookup and the
cold aggregate state. Query plans show table scans for the marker, so the
mechanism avoids full aggregation, not a physical table scan. Offline complete
cross-check and snapshot opening/retention are not timed. The writer marker
already exists in both snapshots with no change to the build or database.
This verifies an offline adapter for these transitions, not that the original
stream emits or retains the certificate required for safe online use. The
contracts were bound from visible request slots in the legacy request corpus
and replayed on the frozen databases, not sampled as independent v1.2 events.

The signed update is a standard incremental-view-maintenance technique. The
thesis-specific question is whether C2's selected path can carry maintainable
evidence through to correct and complete answer units under C3's lifecycle and
budget. The next experiment should vary mutation density and answer closure size,
with independent change batches, the same repair logic on demand, and an observed
cost for the actual change source. Do not alter the main C3 claim until then.

## Reproduce

Run from the project root with new output paths:

```powershell
python -B exp_motivation/darp_pilot/monthly.py --output exp_motivation/darp_pilot/monthly_replay.json
python -B exp_motivation/darp_pilot/journal.py --output exp_motivation/darp_pilot/journal_replay.json
python -B exp_motivation/darp_pilot/delta.py --output exp_motivation/darp_pilot/delta_replay.json
python -B exp_motivation/darp_pilot/boundary_clean.py --output exp_motivation/darp_pilot/boundary_replay.json
python -B exp_motivation/darp_pilot/source_audit.py --output exp_motivation/darp_pilot/source_replay.json
```
