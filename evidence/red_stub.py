#!/usr/bin/env python3
"""Run the suite against a no-op implementation to prove it is not passable
by a detector that reports clean and always retries.

Vendored so the red control is reproducible from the repo:
    python3 evidence/red_stub.py
It patches the two library entry points, then runs the ledger and retry test
modules (the CLI tests spawn the real CLI in a subprocess and therefore pass
in both runs).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import quota_truth.ledger as ledger
import quota_truth.retry as retry


def _clean_report(*args, **kwargs):
    return ledger.Report()


def _always_retry(headers, body=""):
    return retry.Decision(
        True, 0.0, "rate_limited_no_retry_after", "stub: always retry"
    )


ledger.reconcile = _clean_report
retry.classify_429 = _always_retry

import tests.test_ledger  # noqa: E402
import tests.test_retry  # noqa: E402

loader = unittest.TestLoader()
suite = unittest.TestSuite()
suite.addTests(loader.loadTestsFromModule(tests.test_ledger))
suite.addTests(loader.loadTestsFromModule(tests.test_retry))
result = unittest.TextTestRunner(verbosity=1).run(suite)
sys.exit(0 if result.wasSuccessful() else 1)