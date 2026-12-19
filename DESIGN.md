# DESIGN - quota-truth

## The problem, restated from the evidence

Three distinct bugs produce the same user-visible outcome: a number that does
not reconcile with reality, and an action that makes it worse.

1. **Unit guessing.** Hermes #58226 scales `utilization <= 1` by 100, so a
   percentage of 1% is displayed as 100%. The bug is invisible on heavy usage,
   which is why it survived.
2. **Unreconciled depletion.** Claude Code #16157 / #38335 and Codex #41220
   report limits being hit or depleted far faster than the work or local token
   evidence predicts, and the records "do not reconcile with the meter".
3. **Retrying exhaustion.** LangChain #42389 treats an exhausted-quota 429 as
   retryable and ignores Retry-After, so the client spends the quota it just
   hit.

## What this repo does

- **`reconcile(events, snapshots, tolerance_pct=2.0)`** compares reported usage
  with local usage per `account`/`window`, up to each snapshot's `as_of`.
  - Events are deduplicated by `event_id`: identical repeats collapse with a
    warning; conflicting repeats are an error and are not summed twice.
  - `input_tokens` and `output_tokens` are required (an explicit `0` is
    allowed) and must be integer-valued; `100` and `100.0` are both accepted.
    An omitted count is an error, not zero.
  - An optional boolean `reset` on an event starts a new ledger segment for its
    account/window. The reset may carry a new limit; the previous segment's
    limit is never inherited. If the reset omits the limit, the new segment's
    limit is used when present, and the limit stays unknown otherwise. Limits
    within a reset-free segment must match; a ledger limit that differs from
    the snapshot limit is an error.
  - The tool requires exactly one usage form per snapshot: `percent`,
    `used` + `limit`, or `utilization` + a mandatory `unit`
    (`"percent"` or `"fraction"`). A missing unit raises `LedgerError`; the
    tool never applies the `<= 1` heuristic.
  - A snapshot's `reset` is a boolean, not a coerced truthy value.
  - A delta beyond tolerance is an error with the sign
    (`reported_exceeds_local` / `local_exceeds_reported`) and the numbers.
  - Any reported decrease without a `reset` on the snapshot or anywhere in the
    ledger between the two snapshots is a `usage_regression` error; there is no
    epsilon to hide a small drop.
  - A snapshot's `used` cannot exceed its `limit`, and all snapshot numbers must
    be finite; NaN and infinity are rejected.
  - Events after the latest snapshot are a `stale_snapshot` warning, not a
    failure: the caller may simply need to refresh.
  - No window limit in either input is a `limit_missing` warning: the tool
    cannot invent one.
  - A missing token count, a non-finite tolerance, a non-boolean `reset` and a
    ledger/snapshot limit mismatch are errors.
  - Quota risk is evaluated from whichever side is available before any
    missing-data branch: a 99% snapshot with no ledger limit, or a 96% ledger
    with no snapshot, exits 3. Usage at or above 95% is a `quota_near_limit`
    risk even when the numbers reconcile.
  - Tolerance must be a finite non-negative number; NaN and infinity are
    rejected so they cannot disable the comparison.
  - Naive timestamps (no UTC offset) are interpreted as UTC, documented rather
    than implicit.

Exit codes: `0` clean (warnings allowed), `2` discrepancy or unreadable input,
`3` quota risk.

## Inputs

Events (list or `{"events": [...]}`): `event_id` (unique), `account`,
`window`, `ts` (ISO-8601; naive is UTC), `input_tokens` and `output_tokens`
(required, non-negative, integer-valued), optional integer-valued `limit` (the
window limit in tokens), optional boolean `reset`.

Snapshots (list or `{"snapshots": [...]}`): `account`, `window`, `as_of`,
exactly one usage form, optional integer-valued `limit` (token limit for the
`percent` form) or `used` + `limit` (token counts, `used` <= `limit`), optional
boolean `reset`. All numbers must be finite.

## Why the fix is honest

- The unit bug is fixed by **removing the guess**, not by adding a better guess:
  `utilization` without `unit` is rejected, so the 1%-versus-100% ambiguity
  cannot be encoded by default. A caller that knows the API's convention states
  it.
- The depletion symptom is fixed by **measurement, not trust**: the tool takes
  both sides (local events and reported snapshots) and reports the delta with
  an explicit tolerance. It does not claim to know which side is wrong; it
  refuses to let a silent gap pass.
- The retry bug is fixed by **precedence**: quota markers win over
  `Retry-After`. A retry is not planned for a quota-exhausted response, so the
  burn cannot happen even if the caller ignores the returned delay.
- Edge cases fail closed: missing counts, ambiguous units, non-finite tolerances
  and mismatched limits are errors instead of defaults that could hide a
  discrepancy.
- Everything is local and offline: no network, no API keys, no paid tier, no
  runtime cost. The tests use synthetic fixtures.

## What it does NOT do

- It does not call any provider API or fetch usage. The caller supplies the
  ledger and snapshots; the tool is a gate, not a collector.
- It does not patch the upstream bug. It detects the symptom and stops the
  unsafe action.
- It does not recover lost usage, infer a missing token count or limit, or decide
  which side of a delta is wrong.
- It does not parse arbitrary provider payloads. It accepts the normalized
  schemas above (plus the `{"key": [...]}` wrapper); a provider with different
  field names needs a mapping, not a guess.
- It does not retry, sleep, or execute anything. It classifies and plans; the
  caller executes.
- It understands JSON only, one process, no daemon, no calendar logic. Windows
  are caller-defined strings.

## Limits, stated up front

- A single snapshot cannot prove a trend; regressions need at least two.
- A warning does not clear an error: exit 2 wins over exit 3.
- A clean report means "the inputs I was given reconcile", not "the provider is
  honest". If the ledger is wrong, the reconciliation inherits that error.
- A ledger reset is only visible when the caller includes a `reset` event; the
  tool cannot infer that a period changed.