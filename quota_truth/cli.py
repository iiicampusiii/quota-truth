"""Command line interface for quota-truth."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Optional, Sequence

from .ledger import LedgerError, load_document, reconcile


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="quota-truth",
        description=(
            "Reconcile a local usage ledger against provider quota snapshots "
            "and classify HTTP 429 responses."
        ),
    )
    parser.add_argument("--events", required=True, help="JSON file of usage events")
    parser.add_argument("--snapshots", required=True, help="JSON file of quota snapshots")
    parser.add_argument(
        "--tolerance",
        type=float,
        default=2.0,
        help="allowed percent-point delta (default: 2.0)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit the machine-readable report instead of text",
    )
    return parser


def _print_report(report) -> None:
    if not report.issues:
        print("quota-truth: clean")
        return
    print(f"quota-truth: {len(report.issues)} issue(s)")
    for issue in report.issues:
        print(
            f"{issue.severity.upper():5} {issue.code:32} "
            f"{issue.account}/{issue.window}: {issue.message}"
        )
    print(f"quota-truth: exit {report.exit_code()}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        events = load_document(args.events, "events")
        snapshots = load_document(args.snapshots, "snapshots")
        report = reconcile(events, snapshots, args.tolerance)
    except LedgerError as exc:
        print(f"quota-truth: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False))
    else:
        _print_report(report)
    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())