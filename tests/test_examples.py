import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(ROOT, "examples")


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "quota_truth.cli", *args],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )


class ExampleTests(unittest.TestCase):
    def test_documented_example_exits_2_with_exact_output(self):
        r = run_cli(
            "--events",
            os.path.join(EX, "events.json"),
            "--snapshots",
            os.path.join(EX, "snapshots.json"),
        )
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("1 issue(s)", r.stdout)
        self.assertIn("acct/5h", r.stdout)
        self.assertIn("reported 50.00% vs local 15.00%", r.stdout)
        self.assertIn("delta +35.00 points", r.stdout)

    def test_examples_are_valid_json(self):
        for name in ("events.json", "snapshots.json"):
            with open(os.path.join(EX, name), encoding="utf-8") as fh:
                json.load(fh)

    def test_json_mode_reports_bad_pair(self):
        r = run_cli(
            "--json",
            "--events",
            os.path.join(EX, "events.json"),
            "--snapshots",
            os.path.join(EX, "snapshots.json"),
        )
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        payload = json.loads(r.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["exit_code"], 2)

    def test_json_mode_clean_pair_exits_zero(self):
        with tempfile.TemporaryDirectory() as d:
            events = os.path.join(d, "events.json")
            snapshots = os.path.join(d, "snapshots.json")
            with open(events, "w", encoding="utf-8") as fh:
                json.dump(
                    [
                        {
                            "event_id": "evt-0001",
                            "account": "acct/5h",
                            "window": "5h",
                            "ts": "2026-01-01T00:00:00Z",
                            "input_tokens": 100,
                            "output_tokens": 50,
                            "limit": 1000,
                        }
                    ],
                    fh,
                )
            with open(snapshots, "w", encoding="utf-8") as fh:
                json.dump(
                    [
                        {
                            "account": "acct/5h",
                            "window": "5h",
                            "as_of": "2026-01-01T02:00:00Z",
                            "percent": 15,
                        }
                    ],
                    fh,
                )
            r = run_cli("--json", "--events", events, "--snapshots", snapshots)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            payload = json.loads(r.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["exit_code"], 0)


if __name__ == "__main__":
    unittest.main()