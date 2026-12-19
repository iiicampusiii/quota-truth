import json
import os
import subprocess
import sys
import tempfile
import unittest
from typing import Optional

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def event(event_id, ts, *, inp=100, out=50, limit: Optional[int] = 1000):
    return {
        "event_id": event_id,
        "ts": ts,
        "account": "acct",
        "window": "5h",
        "input_tokens": inp,
        "output_tokens": out,
        "limit": limit,
    }


def snapshot(percent, ts, **extra):
    data = {
        "account": "acct",
        "window": "5h",
        "as_of": ts,
        "percent": percent,
    }
    data.update(extra)
    return data


def run_cli(events, snapshots):
    with tempfile.TemporaryDirectory() as tmp:
        events_path = os.path.join(tmp, "events.json")
        snapshots_path = os.path.join(tmp, "snapshots.json")
        with open(events_path, "w", encoding="utf-8") as handle:
            json.dump(events, handle)
        with open(snapshots_path, "w", encoding="utf-8") as handle:
            json.dump(snapshots, handle)
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "quota_truth.cli",
                "--events",
                events_path,
                "--snapshots",
                snapshots_path,
            ],
            capture_output=True,
            text=True,
            cwd=REPO,
        )


class CliTests(unittest.TestCase):
    def test_clean_exits_zero(self):
        result = run_cli(
            [event("e1", "2026-12-01T10:00:00Z")],
            [snapshot(15.0, "2026-12-01T11:00:00Z")],
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("clean", result.stdout)

    def test_mismatch_exits_two(self):
        result = run_cli(
            [event("e1", "2026-12-01T10:00:00Z")],
            [snapshot(50.0, "2026-12-01T11:00:00Z")],
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("reported_exceeds_local", result.stdout)

    def test_risk_exits_three(self):
        result = run_cli(
            [event("e1", "2026-12-01T10:00:00Z", inp=960, out=0)],
            [snapshot(96.0, "2026-12-01T11:00:00Z")],
        )
        self.assertEqual(result.returncode, 3)
        self.assertIn("quota_near_limit", result.stdout)

    def test_invalid_utf8_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            events_path = os.path.join(tmp, "events.json")
            snapshots_path = os.path.join(tmp, "snapshots.json")
            with open(events_path, "wb") as handle:
                handle.write(b"\xff\xfe\x00not utf-8")
            with open(snapshots_path, "w", encoding="utf-8") as handle:
                json.dump([snapshot(15.0, "2026-12-01T11:00:00Z")], handle)
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "quota_truth.cli",
                    "--events",
                    events_path,
                    "--snapshots",
                    snapshots_path,
                ],
                capture_output=True,
                text=True,
                cwd=REPO,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("UTF-8", result.stderr)

    def test_missing_file_exits_two(self):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "quota_truth.cli",
                "--events",
                "/tmp/does-not-exist-quota-truth.json",
                "--snapshots",
                "/tmp/does-not-exist-quota-truth-snapshots.json",
            ],
            capture_output=True,
            text=True,
            cwd=REPO,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("file not found", result.stderr)

    def test_non_finite_tolerance_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            events_path = os.path.join(tmp, "events.json")
            snapshots_path = os.path.join(tmp, "snapshots.json")
            with open(events_path, "w", encoding="utf-8") as handle:
                json.dump([event("e1", "2026-12-01T10:00:00Z")], handle)
            with open(snapshots_path, "w", encoding="utf-8") as handle:
                json.dump([snapshot(50.0, "2026-12-01T11:00:00Z")], handle)
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "quota_truth.cli",
                    "--events",
                    events_path,
                    "--snapshots",
                    snapshots_path,
                    "--tolerance",
                    "nan",
                ],
                capture_output=True,
                text=True,
                cwd=REPO,
            )
            self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()