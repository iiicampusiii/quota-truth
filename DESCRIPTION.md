# DESCRIPTION.md

## About text

Reconcile local usage against provider quota snapshots and classify HTTP 429s
so an exhausted quota is never retried. Stdlib-only Python CLI, zero runtime
cost.

## Topics

`usage-limits`, `rate-limits`, `quota`, `token-usage`, `reconciliation`,
`http-429`, `cli`, `python`, `standard-library`, `developer-tools`

## Pain targeted

Usage and quota numbers are not trustworthy: limits are hit far faster than the
work or local evidence predicts, low usage can be rendered as fully used, and
exhausted-quota 429s get retried and burn the allowance. See
evidence/PAIN.md for the public issues and exact quotes.

## Install

Python 3.9+, standard library only.

```bash
python3 -m quota_truth.cli --events events.json --snapshots snapshots.json
python3 -m quota_truth.cli --events events.json --snapshots snapshots.json --json
```

Exit codes: 0 clean, 2 discrepancy or unreadable input, 3 quota risk.

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

43 tests (37 library + 6 CLI); the suite fails 27 of the 37 library tests
against a no-op implementation and passes all 43 on the real one.