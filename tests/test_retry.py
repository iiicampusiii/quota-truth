import unittest

from quota_truth.retry import classify_429, parse_retry_after, plan_retry


class RetryTests(unittest.TestCase):
    def test_quota_exhausted_is_not_retryable_even_with_retry_after(self):
        decision = classify_429(
            {"Retry-After": "7"},
            "You exceeded your current quota, please check your plan and billing details.",
        )
        self.assertFalse(decision.retryable)
        self.assertIsNone(decision.retry_after)
        self.assertEqual(decision.reason, "quota_exhausted")

    def test_insufficient_quota_marker(self):
        decision = classify_429({}, '{"error": "insufficient_quota"}')
        self.assertFalse(decision.retryable)
        self.assertEqual(decision.reason, "quota_exhausted")

    def test_transient_429_honours_retry_after(self):
        decision = classify_429({"Retry-After": "7"}, "slow down")
        self.assertTrue(decision.retryable)
        self.assertEqual(decision.retry_after, 7.0)
        self.assertEqual(decision.reason, "rate_limited_retry_after")

    def test_transient_429_without_header(self):
        decision = classify_429({}, "temporary")
        self.assertTrue(decision.retryable)
        self.assertIsNone(decision.retry_after)
        self.assertEqual(decision.reason, "rate_limited_no_retry_after")

    def test_retry_after_header_lookup_is_case_insensitive(self):
        for headers in (
            {"RETRY-AFTER": "30"},
            {"Retry-after": "30"},
            {"retry-after": "30"},
        ):
            decision = classify_429(headers, "slow down")
            self.assertEqual(decision.retry_after, 30.0)

    def test_plan_retry_validates_attempt_even_when_not_retryable(self):
        decision = classify_429({}, "quota exceeded")
        with self.assertRaises(ValueError):
            plan_retry(decision, 0)

    def test_past_http_date_is_zero(self):
        self.assertEqual(
            parse_retry_after("Wed, 21 Dec 2025 10:00:00 GMT"), 0.0
        )

    def test_plan_retry_uses_server_delay_without_shortening(self):
        decision = classify_429({"Retry-After": "30"}, "x")
        self.assertEqual(plan_retry(decision, 1), 30.0)
        self.assertEqual(plan_retry(decision, 5), 30.0)

    def test_plan_retry_exponential_and_capped(self):
        decision = classify_429({}, "temporary")
        self.assertEqual(plan_retry(decision, 1), 1.0)
        self.assertEqual(plan_retry(decision, 2), 2.0)
        self.assertEqual(plan_retry(decision, 3), 4.0)
        self.assertEqual(plan_retry(decision, 10, cap=60.0), 60.0)

    def test_plan_retry_none_when_not_retryable(self):
        decision = classify_429({}, "quota exceeded")
        self.assertIsNone(plan_retry(decision, 1))

    def test_attempt_must_be_positive(self):
        decision = classify_429({}, "temporary")
        with self.assertRaises(ValueError):
            plan_retry(decision, 0)


if __name__ == "__main__":
    unittest.main()