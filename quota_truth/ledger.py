"""Reconcile a local usage ledger with provider quota snapshots.

Standard library only. No network, no API keys, no runtime cost.

The tool is deliberately conservative: it never guesses a unit, never sums a
conflicting event twice, and reports a delta instead of trusting either side.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

DEFAULT_TOLERANCE_PCT = 2.0
QUOTA_RISK_PCT = 95.0
REGRESSION_EPS_PCT = 0.5


class LedgerError(ValueError):
    """An input document cannot be interpreted."""


@dataclass(frozen=True)
class Issue:
    code: str
    severity: str  # "error" | "warning" | "risk"
    account: str
    window: str
    message: str
    detail: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "severity": self.severity,
            "account": self.account,
            "window": self.window,
            "message": self.message,
            "detail": self.detail,
        }


@dataclass
class Report:
    issues: list = field(default_factory=list)
    totals: dict = field(default_factory=dict)

    def add(self, issue: Issue) -> None:
        self.issues.append(issue)

    @property
    def errors(self) -> list:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def risks(self) -> list:
        return [i for i in self.issues if i.severity == "risk"]

    def exit_code(self) -> int:
        if self.errors:
            return 2
        if self.risks:
            return 3
        return 0

    def as_dict(self) -> dict:
        return {
            "ok": not self.errors and not self.risks,
            "exit_code": self.exit_code(),
            "totals": self.totals,
            "issues": [i.as_dict() for i in self.issues],
        }


def _parse_ts(value: Any, label: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise LedgerError(f"{label}: ts/as_of must be an ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise LedgerError(f"{label}: invalid timestamp {value!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _number(value: Any, label: str, *, minimum: float = 0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LedgerError(f"{label}: must be a number")
    if value < minimum:
        raise LedgerError(f"{label}: must be >= {minimum}")
    return float(value)


def _normalize_event(raw: Any, index: int) -> dict:
    if not isinstance(raw, Mapping):
        raise LedgerError(f"events[{index}]: must be an object")
    event_id = raw.get("event_id")
    if not isinstance(event_id, str) or not event_id:
        raise LedgerError(f"events[{index}]: event_id must be a non-empty string")
    account = raw.get("account")
    window = raw.get("window")
    if not isinstance(account, str) or not account:
        raise LedgerError(f"event {event_id}: account must be a non-empty string")
    if not isinstance(window, str) or not window:
        raise LedgerError(f"event {event_id}: window must be a non-empty string")
    inp = raw.get("input_tokens", 0)
    out = raw.get("output_tokens", 0)
    for name, value in (("input_tokens", inp), ("output_tokens", out)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise LedgerError(f"event {event_id}: {name} must be a non-negative integer")
    limit = raw.get("limit")
    if limit is not None and (
        isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0
    ):
        raise LedgerError(f"event {event_id}: limit must be a positive integer when present")
    return {
        "event_id": event_id,
        "account": account,
        "window": window,
        "input_tokens": inp,
        "output_tokens": out,
        "limit": limit,
        "ts": _parse_ts(raw.get("ts"), f"event {event_id}"),
    }


def _normalize_snapshot(raw: Any, index: int) -> dict:
    if not isinstance(raw, Mapping):
        raise LedgerError(f"snapshots[{index}]: must be an object")
    account = raw.get("account")
    window = raw.get("window")
    if not isinstance(account, str) or not account:
        raise LedgerError(f"snapshots[{index}]: account must be a non-empty string")
    if not isinstance(window, str) or not window:
        raise LedgerError(f"snapshots[{index}]: window must be a non-empty string")
    as_of = _parse_ts(raw.get("as_of"), f"snapshot {index}")

    unit = raw.get("unit")
    if unit is not None and unit not in ("percent", "fraction"):
        raise LedgerError(
            f"snapshots[{index}]: unit must be 'percent' or 'fraction' when present"
        )

    token_limit = raw.get("limit")
    if token_limit is not None and (
        isinstance(token_limit, bool) or not isinstance(token_limit, int) or token_limit <= 0
    ):
        raise LedgerError(f"snapshots[{index}]: limit must be a positive integer when present")

    forms = sum(1 for marker in ("percent", "used", "utilization") if marker in raw)
    if forms != 1:
        raise LedgerError(
            f"snapshots[{index}]: provide exactly one usage form "
            "('percent', 'used'+'limit', or 'utilization'+unit)"
        )

    if "percent" in raw:
        if unit == "fraction":
            raise LedgerError(
                f"snapshots[{index}]: 'percent' is already a percentage; "
                "remove unit='fraction'"
            )
        pct = _number(raw["percent"], f"snapshots[{index}]: percent", minimum=0)
        if pct > 100:
            raise LedgerError(f"snapshots[{index}]: percent must be <= 100")
    elif "used" in raw:
        if unit is not None:
            raise LedgerError(
                f"snapshots[{index}]: unit is not applicable to token counts; remove it"
            )
        used = _number(raw["used"], f"snapshots[{index}]: used", minimum=0)
        if token_limit is None:
            raise LedgerError(
                f"snapshots[{index}]: 'used' requires a positive integer 'limit'"
            )
        pct = used / token_limit * 100.0
    else:  # utilization
        util = _number(
            raw["utilization"], f"snapshots[{index}]: utilization", minimum=0
        )
        if unit is None:
            # The exact failure this tool exists to catch: a percentage misread
            # as a fraction (or the reverse). Refusing to guess is the fix.
            raise LedgerError(
                f"snapshots[{index}]: unit is required with 'utilization' "
                "('percent' for 0-100, 'fraction' for 0-1); refusing to guess"
            )
        pct = util * 100.0 if unit == "fraction" else util
        if pct > 100:
            raise LedgerError(
                f"snapshots[{index}]: utilization out of range after unit conversion"
            )

    return {
        "account": account,
        "window": window,
        "as_of": as_of,
        "percent": pct,
        "limit": token_limit,
        "reset": bool(raw.get("reset", False)),
    }


def reconcile(
    events: Sequence[Any],
    snapshots: Sequence[Any],
    tolerance_pct: float = DEFAULT_TOLERANCE_PCT,
) -> Report:
    """Compare reported quota usage with local usage.

    Events are deduplicated by ``event_id``: identical repeats are collapsed
    with a warning, conflicting repeats are an error and are not summed.
    Snapshots are compared per (account, window) against usage up to the
    snapshot's ``as_of``. The latest snapshot per key is reconciled; earlier
    snapshots are used only to detect regressions.
    """
    if not isinstance(events, list):
        raise LedgerError("events must be a list")
    if not isinstance(snapshots, list):
        raise LedgerError("snapshots must be a list")
    if (
        isinstance(tolerance_pct, bool)
        or not isinstance(tolerance_pct, (int, float))
        or tolerance_pct < 0
    ):
        raise LedgerError("tolerance_pct must be a non-negative number")

    report = Report()
    report.totals = {"events_input": len(events), "snapshots_input": len(snapshots)}

    unique: dict[str, dict] = {}
    for index, raw in enumerate(events):
        event = _normalize_event(raw, index)
        event_id = event["event_id"]
        if event_id in unique:
            if unique[event_id] == event:
                report.add(
                    Issue(
                        "duplicate_event_id",
                        "warning",
                        event["account"],
                        event["window"],
                        f"event_id {event_id!r} is repeated with an identical payload; counted once",
                        {"event_id": event_id},
                    )
                )
            else:
                report.add(
                    Issue(
                        "duplicate_event_id_conflict",
                        "error",
                        event["account"],
                        event["window"],
                        f"event_id {event_id!r} is repeated with different payloads; refusing to sum it twice",
                        {"event_id": event_id},
                    )
                )
            continue
        unique[event_id] = event

    local: dict[tuple[str, str], dict] = {}
    limit_conflicts: set[tuple[str, str]] = set()
    for event in unique.values():
        key = (event["account"], event["window"])
        bucket = local.setdefault(
            key, {"tokens": 0, "limit": None, "last_ts": event["ts"]}
        )
        bucket["tokens"] += event["input_tokens"] + event["output_tokens"]
        if event["limit"] is not None:
            if bucket["limit"] is None:
                bucket["limit"] = event["limit"]
            elif bucket["limit"] != event["limit"] and key not in limit_conflicts:
                limit_conflicts.add(key)
                report.add(
                    Issue(
                        "limit_conflict",
                        "error",
                        event["account"],
                        event["window"],
                        f"ledger carries two different window limits "
                        f"({bucket['limit']} and {event['limit']}); refusing to pick one",
                        {"limits": [bucket["limit"], event["limit"]]},
                    )
                )
        if event["ts"] > bucket["last_ts"]:
            bucket["last_ts"] = event["ts"]

    snapshots = [_normalize_snapshot(raw, index) for index, raw in enumerate(snapshots)]
    by_key: dict[tuple[str, str], list[dict]] = {}
    for snapshot in snapshots:
        by_key.setdefault((snapshot["account"], snapshot["window"]), []).append(snapshot)
    for items in by_key.values():
        items.sort(key=lambda item: item["as_of"])

    for key in sorted(set(local) | set(by_key)):
        account, window = key
        bucket = local.get(key)
        items = by_key.get(key, [])

        if bucket is None:
            report.add(
                Issue(
                    "ledger_missing",
                    "warning",
                    account,
                    window,
                    "snapshot exists but the ledger has no events for this account/window",
                    {"snapshots": len(items)},
                )
            )
            continue
        if not items:
            report.add(
                Issue(
                    "snapshot_missing",
                    "warning",
                    account,
                    window,
                    "ledger events exist but there is no snapshot to reconcile against",
                    {"events": sum(
                        1
                        for event in unique.values()
                        if (event["account"], event["window"]) == key
                    )},
                )
            )
            continue

        for previous, current in zip(items, items[1:]):
            if (
                not current["reset"]
                and current["percent"] < previous["percent"] - REGRESSION_EPS_PCT
            ):
                report.add(
                    Issue(
                        "usage_regression",
                        "error",
                        account,
                        window,
                        f"reported usage dropped from {previous['percent']:.2f}% to "
                        f"{current['percent']:.2f}% between "
                        f"{previous['as_of'].isoformat()} and "
                        f"{current['as_of'].isoformat()} without a reset",
                        {
                            "from": previous["percent"],
                            "to": current["percent"],
                            "previous_as_of": previous["as_of"].isoformat(),
                            "current_as_of": current["as_of"].isoformat(),
                        },
                    )
                )

        latest = items[-1]
        if bucket["last_ts"] > latest["as_of"]:
            report.add(
                Issue(
                    "stale_snapshot",
                    "warning",
                    account,
                    window,
                    "the ledger has events after the latest snapshot; reconciliation may be outdated",
                    {
                        "ledger_last": bucket["last_ts"].isoformat(),
                        "snapshot_as_of": latest["as_of"].isoformat(),
                    },
                )
            )

        cutoff = latest["as_of"]
        tokens = 0
        limit = bucket["limit"]
        for event in unique.values():
            if (event["account"], event["window"]) != key or event["ts"] > cutoff:
                continue
            tokens += event["input_tokens"] + event["output_tokens"]
            if event["limit"] is not None and limit is None:
                limit = event["limit"]
        if limit is None:
            limit = latest["limit"]
        if limit is None:
            report.add(
                Issue(
                    "limit_missing",
                    "warning",
                    account,
                    window,
                    "no window limit in the ledger or the latest snapshot; "
                    "cannot compute local usage percent",
                )
            )
            continue

        local_pct = tokens / limit * 100.0
        delta = latest["percent"] - local_pct
        if abs(delta) > tolerance_pct:
            code = "reported_exceeds_local" if delta > 0 else "local_exceeds_reported"
            report.add(
                Issue(
                    code,
                    "error",
                    account,
                    window,
                    f"reported {latest['percent']:.2f}% vs local {local_pct:.2f}% "
                    f"(delta {delta:+.2f} points, tolerance {tolerance_pct:.2f})",
                    {
                        "reported": latest["percent"],
                        "local": local_pct,
                        "delta": delta,
                        "tolerance": tolerance_pct,
                        "tokens": tokens,
                        "limit": limit,
                    },
                )
            )

        peak = max(latest["percent"], local_pct)
        if peak >= QUOTA_RISK_PCT:
            report.add(
                Issue(
                    "quota_near_limit",
                    "risk",
                    account,
                    window,
                    f"usage at {peak:.2f}% is at or above the "
                    f"{QUOTA_RISK_PCT:.0f}% risk threshold",
                    {"reported": latest["percent"], "local": local_pct, "peak": peak},
                )
            )

    return report


def load_document(path: str, key: str) -> list:
    """Load a JSON list from a file, accepting ``{"<key>": [...]}`` wrappers."""
    if not os.path.isfile(path):
        raise LedgerError(f"{path}: file not found")
    try:
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle)
    except json.JSONDecodeError as exc:
        raise LedgerError(f"{path}: invalid JSON: {exc}") from exc
    if isinstance(document, dict):
        if key not in document:
            raise LedgerError(
                f"{path}: expected a top-level '{key}' list or a bare list"
            )
        document = document[key]
    if not isinstance(document, list):
        raise LedgerError(f"{path}: expected a list")
    return document