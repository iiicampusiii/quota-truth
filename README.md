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
| Regression | Any reported drop without a reset (on the snapshot or anywhere in the ledger between the two snapshots) is an error; a reset suppresses it |
| Ledger reset | A `reset` event starts a new ledger segment; it may carry a new limit, and the previous segment's limit is never inherited. Limits must match within a reset-free segment; a ledger/snapshot limit mismatch is an error |
| Stale ledger | Events after the latest snapshot are a warning, not a failure |
| Missing limit | A warning; the tool never invents a window limit |
| Quota risk | Evaluated from whichever side exists (99% snapshot with no limit, or 96% ledger with no snapshot) and exits 3 |
| 429 classification | Quota markers are non-retryable and drop `Retry-After`; transient 429s honour it, in any header case |
| Retry plan | Server-supplied delay returned unchanged; computed backoff is capped |

## Install and use

Python 3.9+ and the standard library. No dependencies, no network, no API keys.

```bash
python3 -m quota_truth.cli --events examples/events.json --snapshots examples/snapshots.json
python3 -m quota_truth.cli --events examples/events.json --snapshots examples/snapshots.json --json
```

`examples/` ships a working pair. The first command must exit `2` with
`reported_exceeds_local` — that is the documented example, not a failure of the
tool. A clean pair exits `0`.

`events.json` is a list or `{"events": [...]}`. Each event needs `event_id`,
`account`, `window`, `ts`, and both `input_tokens` and `output_tokens`
(an explicit `0` is allowed; integer-valued numbers, so `100` and `100.0` are
both valid). `limit` is optional per event. `reset` is an optional boolean:
a reset event starts a new ledger segment for its account/window.

`snapshots.json` is a list or `{"snapshots": [...]}`. Each snapshot needs
`account`, `window`, `as_of` and exactly one usage form:

- `percent`: 0-100.
- `used` + `limit`: token counts, with `used` not greater than `limit`.
- `utilization` + `unit`: `unit` must be `"percent"` (0-100) or `"fraction"`
  (0-1). The unit is mandatory; the tool refuses to guess.

All numbers must be finite; NaN and infinity are rejected. `reset` on a snapshot
is an optional boolean and marks a new billing period.

Exit codes: `0` clean (warnings allowed), `2` discrepancy or unreadable input,
`3` quota risk.

Example:

```console
$ python3 -m quota_truth.cli --events examples/events.json --snapshots examples/snapshots.json
ERROR reported_exceeds_local      acct/5h: reported 50.00% vs local 15.00% (delta +35.00 points, tolerance 2.00)
quota-truth: exit 2
```

## Verify

```bash
python3 -m unittest discover -s tests -t .
```

53 tests (47 library + 6 CLI). Against the vendored no-op stub, which runs the
43 ledger/retry tests, 32 fail and the stub exits 1; the full suite passes
53 of 53 against the real implementation (exit 0). See
[evidence/red-run.txt](evidence/red-run.txt),
[evidence/green-run.txt](evidence/green-run.txt),
[evidence/red_stub.py](evidence/red_stub.py) and
[evidence/tests.txt](evidence/tests.txt). `tests/test_examples.py` pins the
shipped `examples/` fixtures to the exact documented line (account, window,
both numbers, delta) and covers `--json` in both directions. CLI exit codes
0/2/3, unreadable input and non-finite tolerance are covered by the CLI tests;
risk-plus-error precedence is covered by a library test.

## How it decides

- **No unit guessing.** The bug this tool exists for is a percentage misread as
  a fraction (or the reverse). `utilization` without `unit` is rejected, so the
  ambiguous case cannot pass by default.
- **No double counting.** Events are deduplicated by `event_id`; a conflicting
  repeat is an error and is excluded from the total, so one id cannot be spent
  twice.
- **No inferred edges.** Missing token counts, missing units, non-finite
  tolerances or numbers, non-boolean resets, `used` above `limit`, and
  mismatched ledger/snapshot limits are errors, not defaults. Naive timestamps
  are UTC, stated rather than implicit.
- **Measurement, not trust.** Both sides are compared with an explicit tolerance
  (default 2 percentage points). The tool reports the delta and does not claim
  to know which side is wrong.
- **Precedence.** A quota-exhausted body wins over `Retry-After`; a retry is
  never planned for it. A server-supplied wait is never shortened, and header
  names are matched case-insensitively.
- **Local and offline.** No provider calls, no keys, no paid tier, no runtime
  cost. Tests use synthetic fixtures.

## What it does not do

- It does not call any provider API or fetch usage. It is a gate, not a
  collector.
- It does not patch the upstream bug. It detects the symptom and blocks the
  unsafe action.
- It does not recover lost usage, infer a missing token count or limit, or decide
  which side of a delta is wrong.
- It does not parse arbitrary provider payloads; it accepts the normalized
  schemas above (plus the `{"key": [...]}` wrapper).
- It does not retry, sleep or execute anything. It classifies and plans; the
  caller executes.
- JSON only, one process, no daemon, no calendar logic. Windows are
  caller-defined strings.

## License

MIT. See [LICENSE](LICENSE).

iiicamposiii