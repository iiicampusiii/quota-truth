# quota-truth

![quota-truth cover](cover.png)

Usage and quota numbers should reconcile with what you actually consumed, and an
exhausted quota should never be retried into a dead allowance.
`quota-truth` is an offline, standard-library-only gate that compares a local
usage ledger with provider quota snapshots and classifies HTTP 429 responses so
the exhausted case cannot be retried.

## Problem

Users cannot trust their usage numbers. A limit can be hit "after 2 hours" after
three days of no use; consumption can be "depleted materially faster than the
user's prior baseline or local/token evidence would predict"; low usage can be
rendered as "100% used / 0% remaining"; and an exhausted-quota 429 can be
"retried", burning the allowance it is reporting.

Public evidence: [evidence/PAIN.md](evidence/PAIN.md) (five issues, four
repositories, with dates, comment counts and exact quotes).

## What it does

| Capability | Behaviour |
|---|---|
| Reconcile | Reported vs local usage per account/window, up to each snapshot's `as_of` |
| Duplicate events | Identical repeats collapse with a warning; conflicting repeats are an error and are not summed twice |
| Units | `utilization` requires an explicit `unit` (`percent` or `fraction`); a missing unit raises an error instead of guessing |
| Delta | Beyond tolerance: error with the sign, both numbers and the tolerance |
| Regression | A reported drop without `reset` is an error; `reset` suppresses it |
| Stale ledger | Events after the latest snapshot are a warning, not a failure |
| Missing limit | A warning; the tool never invents a window limit |
| Quota risk | Usage at or above 95% is a risk and exits 3, even when the numbers reconcile |
| 429 classification | Quota markers are non-retryable and drop `Retry-After`; transient 429s honour it |
| Retry plan | Server-supplied delay returned unchanged; computed backoff is capped |

## Install and use

Python 3.9+ and the standard library. No dependencies, no network, no API keys.

```bash
python3 -m quota_truth.cli --events events.json --snapshots snapshots.json
python3 -m quota_truth.cli --events events.json --snapshots snapshots.json --json
```

`events.json` is a list or `{"events": [...]}`. Each event needs `event_id`,
`account`, `window`, `ts` and non-negative `input_tokens` / `output_tokens`;
`limit` is optional per event.

`snapshots.json` is a list or `{"snapshots": [...]}`. Each snapshot needs
`account`, `window`, `as_of` and exactly one usage form:

- `percent`: 0-100.
- `used` + `limit`: token counts.
- `utilization` + `unit`: `unit` must be `"percent"` (0-100) or `"fraction"`
  (0-1). The unit is mandatory; the tool refuses to guess.

Exit codes: `0` clean (warnings allowed), `2` discrepancy or unreadable input,
`3` quota risk.

Example:

```console
$ python3 -m quota_truth.cli --events events.json --snapshots snapshots.json
ERROR reported_exceeds_local      acct/5h: reported 50.00% vs local 15.00% (delta +35.00 points, tolerance 2.00)
quota-truth: exit 2
```

## Verify

```bash
python3 -m unittest discover -s tests -t .
```

27 tests. The suite fails 20 of them against a no-op implementation (exit 1)
and passes all 27 against the real one (exit 0). See
[evidence/red-run.txt](evidence/red-run.txt),
[evidence/green-run.txt](evidence/green-run.txt) and
[evidence/tests.txt](evidence/tests.txt). CLI exit codes 0/2/3 are checked in
the same ledger.

## How it decides

- **No unit guessing.** The bug this tool exists for is a percentage misread as
  a fraction (or the reverse). `utilization` without `unit` is rejected, so the
  ambiguous case cannot pass by default.
- **No double counting.** Events are deduplicated by `event_id`; a conflicting
  repeat is an error and is excluded from the total, so one id cannot be spent
  twice.
- **Measurement, not trust.** Both sides are compared with an explicit tolerance
  (default 2 percentage points). The tool reports the delta and does not claim
  to know which side is wrong.
- **Precedence.** A quota-exhausted body wins over `Retry-After`; a retry is
  never planned for it. A server-supplied wait is never shortened.
- **Local and offline.** No provider calls, no keys, no paid tier, no runtime
  cost. Tests use synthetic fixtures.

## What it does not do

- It does not call any provider API or fetch usage. It is a gate, not a
  collector.
- It does not patch the upstream bug. It detects the symptom and blocks the
  unsafe action.
- It does not recover lost usage, infer a missing limit, or decide which side of
  a delta is wrong.
- It does not parse arbitrary provider payloads; it accepts the normalized
  schemas above (plus the `{"key": [...]}` wrapper).
- It does not retry, sleep or execute anything. It classifies and plans; the
  caller executes.
- JSON only, one process, no daemon, no calendar logic. Windows are
  caller-defined strings.

## License

MIT. See [LICENSE](LICENSE).

iiicamposiii