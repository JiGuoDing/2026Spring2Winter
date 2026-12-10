# C2-bound monthly evidence repair

Follow-up to run_01, exploratory. Bind all supported monthly LAG requests from
visible text and C2 slots. Use a five-table and four-metric whitelist derived
from the visible request families and catalog. Deduplicate by the bound contract
and old version. Execute on every adjacent forward snapshot, retaining both
changed and unchanged reference results. Independent task SQL is read only by the
evaluator and is not used to bind the contract or produce old/new answers.

- A refreshes all monthly totals and computes every output row. B refreshes the
  same totals but skips all output computation when they are exactly equal.
- C uses an exhaustive before/after input projection diff to mark months, reads
  those months only, and computes answer rows whose current or predecessor
  evidence changed. Membership is rebuilt from complete old totals plus changed
  months, not from the old answer preview. A changed date dimension, absent
  certificate, incompatible scope/contract or failed partial read causes fallback.
- Measure paired wall clock with rotated arm order. Charge the cold dependency
  binding and versioned change read, with certificate production both charged
  from snapshots and reported as a separate conditional case. Count logical
  number of month results recomputed, not SQLite pages or physical scans.
- Equality to A is a mechanism check; compare all outputs, including A, to
  independent reference results at both snapshots, respecting order and columns.
  Report changed pairs separately, deduplicate variants, and show number of
  snapshot boundaries. Repeated timings do not raise the sample size. Do not
  pool with run_01, claim significance, or extrapolate to LLM/stream performance.
- Fixtures, not in the paired sample: group removal/insertion, date movement,
  stale or missing certificate, changed dimension and exact answer equivalence.
