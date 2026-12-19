import unittest
from typing import Optional

from quota_truth.ledger import LedgerError, reconcile


def event(event_id, ts, *, account="acct", window="5h", inp: float = 100,
          out: float = 50, limit: Optional[int] = 1000, reset: object = False):
    return {
        "event_id": event_id,
        "ts": ts,
        "account": account,
        "window": window,
        "input_tokens": inp,
        "output_tokens": out,
        "limit": limit,
        "reset": reset,
    }


def snapshot(percent, ts, *, account="acct", window="5h", **extra):
    data = {
        "account": account,
        "window": window,
        "as_of": ts,
        "percent": percent,
    }
    data.update(extra)
    return data


class LedgerTests(unittest.TestCase):
    def test_clean_report_exits_zero(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00Z", inp=100, out=50)],
            [snapshot(15.0, "2026-12-01T11:00:00Z")],
        )
        self.assertEqual(report.exit_code(), 0)
        self.assertEqual(report.errors, [])

    def test_reported_exceeds_local_is_error(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00Z")],
            [snapshot(50.0, "2026-12-01T11:00:00Z")],
        )
        self.assertEqual(report.exit_code(), 2)
        self.assertEqual([i.code for i in report.errors], ["reported_exceeds_local"])

    def test_local_exceeds_reported_is_error(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00Z")],
            [snapshot(10.0, "2026-12-01T11:00:00Z")],
        )
        self.assertEqual(report.exit_code(), 2)
        self.assertEqual([i.code for i in report.errors], ["local_exceeds_reported"])

    def test_tolerance_accepts_small_delta_and_rejects_large(self):
        loose = reconcile(
            [event("e1", "2026-12-01T10:00:00Z")],
            [snapshot(16.5, "2026-12-01T11:00:00Z")],
            tolerance_pct=2.0,
        )
        self.assertEqual(loose.exit_code(), 0)
        strict = reconcile(
            [event("e1", "2026-12-01T10:00:00Z")],
            [snapshot(17.5, "2026-12-01T11:00:00Z")],
            tolerance_pct=1.0,
        )
        self.assertEqual(strict.exit_code(), 2)

    def test_tolerance_must_be_finite(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(LedgerError):
                reconcile(
                    [event("e1", "2026-12-01T10:00:00Z")],
                    [snapshot(50.0, "2026-12-01T11:00:00Z")],
                    tolerance_pct=bad,
                )

    def test_identical_duplicate_event_is_counted_once(self):
        events = [
            event("e1", "2026-12-01T10:00:00Z"),
            event("e1", "2026-12-01T10:00:00Z"),
        ]
        report = reconcile(events, [snapshot(15.0, "2026-12-01T11:00:00Z")])
        self.assertEqual(report.exit_code(), 0)
        self.assertEqual([i.code for i in report.issues], ["duplicate_event_id"])

    def test_conflicting_duplicate_event_is_error(self):
        first = event("e1", "2026-12-01T10:00:00Z", inp=100)
        second = event("e1", "2026-12-01T10:00:00Z", inp=200)
        report = reconcile(
            [first, second], [snapshot(15.0, "2026-12-01T11:00:00Z")]
        )
        self.assertEqual(report.exit_code(), 2)
        self.assertIn(
            "duplicate_event_id_conflict", [i.code for i in report.errors]
        )

    def test_missing_token_keys_are_required(self):
        with self.assertRaises(LedgerError):
            reconcile(
                [
                    {
                        "event_id": "e1",
                        "ts": "2026-12-01T10:00:00Z",
                        "account": "acct",
                        "window": "5h",
                        "input_tokens": 100,
                    }
                ],
                [snapshot(1.0, "2026-12-01T11:00:00Z")],
            )

    def test_integral_float_tokens_are_accepted(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00Z", inp=100.0, out=50.0)],
            [snapshot(15.0, "2026-12-01T11:00:00Z")],
        )
        self.assertEqual(report.exit_code(), 0)

    def test_utilization_requires_explicit_unit(self):
        with self.assertRaises(LedgerError):
            reconcile(
                [event("e1", "2026-12-01T10:00:00Z")],
                [
                    {
                        "account": "acct",
                        "window": "5h",
                        "as_of": "2026-12-01T11:00:00Z",
                        "utilization": 1.0,
                    }
                ],
            )

    def test_fraction_unit_is_converted(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00Z", inp=10, out=0)],
            [
                {
                    "account": "acct",
                    "window": "5h",
                    "as_of": "2026-12-01T11:00:00Z",
                    "utilization": 0.01,
                    "unit": "fraction",
                }
            ],
        )
        self.assertEqual(report.exit_code(), 0)

    def test_percent_unit_is_not_scaled(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00Z", inp=10, out=0)],
            [
                {
                    "account": "acct",
                    "window": "5h",
                    "as_of": "2026-12-01T11:00:00Z",
                    "utilization": 1.0,
                    "unit": "percent",
                }
            ],
        )
        self.assertEqual(report.exit_code(), 0)

    def test_used_and_limit_tokens(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00Z")],
            [
                {
                    "account": "acct",
                    "window": "5h",
                    "as_of": "2026-12-01T11:00:00Z",
                    "used": 150,
                    "limit": 1000,
                }
            ],
        )
        self.assertEqual(report.exit_code(), 0)

    def test_usage_regression_is_error(self):
        events = [event("e1", "2026-12-01T10:00:00Z", inp=500, out=0)]
        snapshots = [
            snapshot(50.0, "2026-12-01T11:00:00Z"),
            snapshot(40.0, "2026-12-01T12:00:00Z"),
        ]
        report = reconcile(events, snapshots)
        self.assertIn("usage_regression", [i.code for i in report.errors])
        self.assertEqual(report.exit_code(), 2)

    def test_any_drop_without_reset_is_regression(self):
        events = [event("e1", "2026-12-01T10:00:00Z", inp=500, out=0)]
        snapshots = [
            snapshot(50.0, "2026-12-01T11:00:00Z"),
            snapshot(49.9, "2026-12-01T12:00:00Z"),
        ]
        report = reconcile(events, snapshots)
        self.assertIn("usage_regression", [i.code for i in report.errors])

    def test_reset_suppresses_regression_and_resets_ledger(self):
        events = [
            event("e1", "2026-12-01T10:00:00Z", inp=500, out=0),
            event("e2", "2026-12-01T11:00:00Z", inp=0, out=0, reset=True),
            event("e3", "2026-12-01T12:00:00Z", inp=50, out=0),
        ]
        snapshots = [
            snapshot(50.0, "2026-12-01T10:30:00Z"),
            snapshot(5.0, "2026-12-01T12:30:00Z", reset=True),
        ]
        report = reconcile(events, snapshots)
        self.assertEqual(report.exit_code(), 0)
        self.assertNotIn("usage_regression", [i.code for i in report.errors])

    def test_reset_must_be_boolean(self):
        with self.assertRaises(LedgerError):
            reconcile(
                [event("e1", "2026-12-01T10:00:00Z", reset="false")],
                [snapshot(15.0, "2026-12-01T11:00:00Z")],
            )

    def test_stale_snapshot_is_warning_not_error(self):
        events = [event("e1", "2026-12-01T12:00:00Z")]
        snapshots = [snapshot(0.0, "2026-12-01T11:00:00Z")]
        report = reconcile(events, snapshots)
        self.assertEqual(report.exit_code(), 0)
        self.assertIn("stale_snapshot", [i.code for i in report.issues])

    def test_limit_conflict_in_ledger_is_error(self):
        events = [
            event("e1", "2026-12-01T10:00:00Z", limit=1000),
            event("e2", "2026-12-01T10:01:00Z", limit=2000),
        ]
        report = reconcile(events, [snapshot(30.0, "2026-12-01T11:00:00Z")])
        self.assertEqual(report.exit_code(), 2)
        self.assertEqual([i.code for i in report.errors], ["limit_conflict"])

    def test_used_cannot_exceed_limit(self):
        with self.assertRaises(LedgerError):
            reconcile(
                [event("e1", "2026-12-01T10:00:00Z")],
                [
                    {
                        "account": "acct",
                        "window": "5h",
                        "as_of": "2026-12-01T11:00:00Z",
                        "used": 1500,
                        "limit": 1000,
                    }
                ],
            )

    def test_nan_percent_is_rejected(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(LedgerError):
                reconcile(
                    [event("e1", "2026-12-01T10:00:00Z")],
                    [snapshot(bad, "2026-12-01T11:00:00Z")],
                )

    def test_nan_used_is_rejected(self):
        with self.assertRaises(LedgerError):
            reconcile(
                [event("e1", "2026-12-01T10:00:00Z")],
                [
                    {
                        "account": "acct",
                        "window": "5h",
                        "as_of": "2026-12-01T11:00:00Z",
                        "used": float("nan"),
                        "limit": 1000,
                    }
                ],
            )

    def test_risk_plus_error_exits_two(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00Z", inp=150, out=0, limit=1000)],
            [snapshot(99.0, "2026-12-01T11:00:00Z")],
        )
        self.assertEqual(report.exit_code(), 2)
        self.assertIn("quota_near_limit", [i.code for i in report.risks])
        self.assertIn("reported_exceeds_local", [i.code for i in report.errors])

    def test_reset_without_limit_uses_new_limit(self):
        events = [
            event("e1", "2026-12-01T10:00:00Z", inp=500, out=0, limit=1000),
            event("e2", "2026-12-01T11:00:00Z", inp=0, out=0, limit=None, reset=True),
            event("e3", "2026-12-01T12:00:00Z", inp=475, out=0, limit=500),
        ]
        snapshots = [
            snapshot(50.0, "2026-12-01T10:30:00Z"),
            snapshot(47.5, "2026-12-01T12:30:00Z", reset=True),
        ]
        report = reconcile(events, snapshots)
        self.assertEqual(report.exit_code(), 2)
        self.assertIn("local_exceeds_reported", [i.code for i in report.errors])

    def test_ledger_reset_suppresses_regression_without_snapshot_reset(self):
        events = [
            event("e1", "2026-12-01T10:00:00Z", inp=500, out=0, limit=1000),
            event("e2", "2026-12-01T11:00:00Z", inp=0, out=0, limit=1000, reset=True),
            event("e3", "2026-12-01T12:00:00Z", inp=25, out=0, limit=1000),
        ]
        snapshots = [
            snapshot(50.0, "2026-12-01T10:30:00Z"),
            snapshot(2.5, "2026-12-01T12:30:00Z"),
        ]
        report = reconcile(events, snapshots)
        self.assertNotIn("usage_regression", [i.code for i in report.errors])
        self.assertEqual(report.exit_code(), 0)

    def test_ledger_and_snapshot_limit_conflict_is_error(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00Z", inp=150, out=0, limit=1000)],
            [
                {
                    "account": "acct",
                    "window": "5h",
                    "as_of": "2026-12-01T11:00:00Z",
                    "used": 150,
                    "limit": 2000,
                }
            ],
        )
        self.assertEqual(report.exit_code(), 2)
        self.assertIn("limit_conflict", [i.code for i in report.errors])

    def test_missing_limit_warns_but_does_not_fail(self):
        events = [event("e1", "2026-12-01T10:00:00Z", limit=None)]
        report = reconcile(events, [snapshot(15.0, "2026-12-01T11:00:00Z")])
        self.assertEqual(report.exit_code(), 0)
        self.assertIn("limit_missing", [i.code for i in report.issues])

    def test_risk_with_snapshot_but_no_limit_exits_three(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00Z", limit=None)],
            [snapshot(99.0, "2026-12-01T11:00:00Z")],
        )
        self.assertEqual(report.exit_code(), 3)
        self.assertIn("quota_near_limit", [i.code for i in report.risks])

    def test_risk_with_ledger_but_no_snapshot_exits_three(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00Z", inp=960, out=0, limit=1000)],
            [],
        )
        self.assertEqual(report.exit_code(), 3)
        self.assertIn("quota_near_limit", [i.code for i in report.risks])

    def test_malformed_snapshot_raises(self):
        with self.assertRaises(LedgerError):
            reconcile([event("e1", "2026-12-01T10:00:00Z")], [{"account": "acct"}])

    def test_naive_timestamps_are_utc(self):
        report = reconcile(
            [event("e1", "2026-12-01T10:00:00", inp=10, out=0)],
            [snapshot(1.0, "2026-12-01T11:00:00+00:00")],
        )
        self.assertEqual(report.exit_code(), 0)

    def test_missing_ledger_warns(self):
        report = reconcile([], [snapshot(10.0, "2026-12-01T11:00:00Z")])
        self.assertEqual(report.exit_code(), 0)
        self.assertIn("ledger_missing", [i.code for i in report.issues])


if __name__ == "__main__":
    unittest.main()