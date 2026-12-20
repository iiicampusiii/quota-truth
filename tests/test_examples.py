import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ExampleTests(unittest.TestCase):
    def test_documented_example_exits_2(self):
        cmd = [
            sys.executable,
            "-m",
            "quota_truth.cli",
            "--events",
            os.path.join(ROOT, "examples", "events.json"),
            "--snapshots",
            os.path.join(ROOT, "examples", "snapshots.json"),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("reported_exceeds_local", r.stdout)
        self.assertIn("50.00%", r.stdout)
        self.assertIn("15.00%", r.stdout)

    def test_examples_are_valid_json(self):
        for name in ("events.json", "snapshots.json"):
            path = os.path.join(ROOT, "examples", name)
            with open(path, encoding="utf-8") as fh:
                json.load(fh)


if __name__ == "__main__":
    unittest.main()