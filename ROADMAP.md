# ROADMAP

## Shipped

- Reconciliation of a local ledger against quota snapshots per account/window.
- Deduplication by `event_id` with conflict detection.
- Mandatory explicit units for `utilization`; no `<= 1` heuristic.
- Tolerance-aware deltas with signed error codes.
- Regression detection with explicit `reset` suppression.
- Stale-snapshot and missing-limit warnings.
- Quota risk at 95% with exit 3.
- 429 classification with quota-exhausted precedence over `Retry-After`.
- Retry planning that never shortens a server-supplied delay.
- 53 tests, red/green ledger, CLI exit codes.

## Next

- Map common provider payloads to the normalized schemas (opt-in adapters, no
  guesses).
- Optional aggregate reporting across accounts, still with per-window detail.
- A strict mode that treats warnings as failures for CI gates.
- A JSON Schema for the input documents, so callers get validation errors
  before the first run.

## Explicitly not planned

- A network collector or a provider API client.
- Automatic retries or scheduling. This tool decides; the caller acts.
- Recovery of usage that was never recorded.
- A general-purpose diff or merge engine.