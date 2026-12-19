"""Reconcile a local usage ledger with provider quota snapshots.

Standard library only. No network, no API keys, no runtime cost.

The tool is deliberately conservative: it never guesses a unit, never sums a
conflicting event twice, and reports a delta instead of trusting either side.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

DEFAULT_TOLERANCE_PCT = 2.0
QUOTA_RISK_PCT = 95.0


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
        # Naive timestamps are interpreted as UTC. This is stated in DESIGN.md
        # so the comparison rule is never implicit.
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _count(value: Any, label: str) -> int:
    """A non-negative integer-valued number (100 and 100.0 are both valid)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LedgerError(f"{label}: must be a non-negative number")
    if isinstance(value, float):
        if not value.is_integer():
            raise LedgerError(f"{label}: must be an integer value")
        value = int(value)
    if value < 0:
        raise LedgerError(f"{label}: must be non-negative")
    return value


def _positive_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LedgerError(f"{label}: must be a positive integer")
    if isinstance(value, float):
        if not value.is_integer() or value <= 0:
            raise LedgerError(f"{label}: must be a positive integer")
        value = int(value)
    if value <= 0:
        raise LedgerError(f"{label}: must be a positive integer")
    return value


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
    if "input_tokens" not in raw or "output_tokens" not in raw:
        raise LedgerError(
            f"event {event_id}: input_tokens and output_tokens are required "
            "(an explicit 0 is allowed)"
        )
    inp = _count(raw["input_tokens"], f"event {event_id}: input_tokens")
    out = _count(raw["output_tokens"], f"event {event_id}: output_tokens")
    limit = raw.get("limit")
    if limit is not None:
        limit = _positive_int(limit, f"event {event_id}: limit")
    reset = raw.get("reset", False)
    if not isinstance(reset, bool):
        raise LedgerError(f"event {event_id}: reset must be a boolean when present")
    return {
        "event_id": event_id,
        "account": account,
        "window": window,
        "input_tokens": inp,
        "output_tokens": out,
        "limit": limit,
        "reset": reset,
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
    if token_limit is not None:
        token_limit = _positive_int(token_limit, f"snapshots[{index}]: limit")

    reset = raw.get("reset", False)
    if not isinstance(reset, bool):
        raise LedgerError(
            f"snapshots[{index}]: reset must be a boolean when present"
        )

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
        if used > token_limit:
            raise LedgerError(
                f"snapshots[{index}]: 'used' cannot exceed 'limit'"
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
        "reset": reset,
    }


def _number(value: Any, label: str, *, minimum: float = 0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LedgerError(f"{label}: must be a number")
    if not math.isfinite(value):
        raise LedgerError(f"{label}: must be finite")
    if value < minimum:
        raise LedgerError(f"{label}: must be >= {minimum}")
    return float(value)


def _segments(events: Sequence[dict], key: tuple[str, str]) -> list[dict]:
    """Split one account/window's events into reset-bounded segments."""
    selected = sorted(
        (e for e in events if (e["account"], e["window"]) == key),
        key=lambda e: e["ts"],
    )
    segments: list[dict] = []
    current: dict | None = None
    for event in selected:
        if event["reset"] and current is not None and current["events"]:
            segments.append(current)
            current = None
        if current is None:
            current = {"events": [], "limits": set()}
        current["events"].append(event)
        if event["limit"] is not None:
            current["limits"].add(event["limit"])
    if current is not None and current["events"]:
        segments.append(current)
    return segments


def _usage_up_to(
    events: Sequence[dict], key: tuple[str, str], cutoff: datetime
) -> tuple[int, int | None]:
    """Fold one account/window up to ``cutoff``, honouring reset boundaries."""
    tokens = 0
    limit: int | None = None
    selected = sorted(
        (e for e in events if (e["account"], e["window"]) == key and e["ts"] <= cutoff),
        key=lambda e: e["ts"],
    )
    for event in selected:
        if event["reset"]:
            tokens = 0
            # A reset starts a new segment and may carry a new limit. Do not
            # inherit the previous segment's limit; a missing limit stays
            # unknown until the new segment supplies one.
            limit = event["limit"]
            continue
        tokens += event["input_tokens"] + event["output_tokens"]
        if event["limit"] is not None and limit is None:
            limit = event["limit"]
    return tokens, limit


def reconcile(
    events: Sequence[Any],
    snapshots: Sequence[Any],
    tolerance_pct: float = DEFAULT_TOLERANCE_PCT,
) -> Report:
    """Compare reported quota usage with local usage.

    Events are deduplicated by ``event_id``: identical repeats collapse with a
    warning, conflicting repeats are an error and are not summed. A ``reset``
    event starts a new ledger segment for its account/window. Snapshots are
    compared per (account, window) against usage up to the snapshot's ``as_of``.
    The latest snapshot per key is reconciled; earlier snapshots are used only
    to detect regressions.
    """
    if not isinstance(events, list):
        raise LedgerError("events must be a list")
    if not isinstance(snapshots, list):
        raise LedgerError("snapshots must be a list")
    if (
        isinstance(tolerance_pct, bool)
        or not isinstance(tolerance_pct, (int, float))
        or not math.isfinite(tolerance_pct)
        or tolerance_pct < 0
    ):
        raise LedgerError("tolerance_pct must be a finite non-negative number")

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

    event_list = list(unique.values())
    by_key: dict[tuple[str, str], list[dict]] = {}
    for event in event_list:
        by_key.setdefault((event["account"], event["window"]), []).append(event)

    snapshots = [_normalize_snapshot(raw, index) for index, raw in enumerate(snapshots)]
    snapshots_by_key: dict[tuple[str, str], list[dict]] = {}
    for snapshot in snapshots:
        snapshots_by_key.setdefault((snapshot["account"], snapshot["window"]), []).append(snapshot)
    for items in snapshots_by_key.values():
        items.sort(key=lambda item: item["as_of"])

    for key in sorted(set(by_key) | set(snapshots_by_key)):
        account, window = key
        events = by_key.get(key, [])
        items = snapshots_by_key.get(key, [])
        latest = items[-1] if items else None

        # Risk is evaluated from whichever side is available, before any
        # continue, so a 99% snapshot with no ledger limit still exits 3 and a
        # 96% ledger with no snapshot still exits 3.
        cutoff = latest["as_of"] if latest else (
            max((e["ts"] for e in events), default=None)
        )
        tokens: int | None = None
        limit: int | None = None
        if events and cutoff is not None:
            tokens, limit = _usage_up_to(event_list, key, cutoff)
            if limit is None and latest is not None:
                limit = latest["limit"]
        local_pct = (
            tokens / limit * 100.0
            if tokens is not None and limit is not None and limit > 0
            else None
        )
        candidates = [
            value for value in (latest["percent"] if latest else None, local_pct) if value is not None
        ]
        if candidates and max(candidates) >= QUOTA_RISK_PCT:
            report.add(
                Issue(
                    "quota_near_limit",
                    "risk",
                    account,
                    window,
                    f"usage at {max(candidates):.2f}% is at or above the "
                    f"{QUOTA_RISK_PCT:.0f}% risk threshold",
                    {
                        "reported": latest["percent"] if latest else None,
                        "local": local_pct,
                        "peak": max(candidates),
                    },
                )
            )

        if not events:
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
                    {"events": len(events)},
                )
            )
            continue

        assert latest is not None  # items is non-empty; narrows for type checkers

        for segment in _segments(event_list, key):
            if len(segment["limits"]) > 1:
                report.add(
                    Issue(
                        "limit_conflict",
                        "error",
                        account,
                        window,
                        "ledger carries two different window limits in one reset-free "
                        f"segment ({', '.join(str(v) for v in sorted(segment['limits']))}); "
                        "refusing to pick one",
                        {"limits": sorted(segment["limits"])},
                    )
                )
                break

        for previous, current in zip(items, items[1:]):
            ledger_reset_between = any(
                event["reset"] and previous["as_of"] < event["ts"] < current["as_of"]
                for event in events
            )
            if (
                not current["reset"]
                and not ledger_reset_between
                and current["percent"] < previous["percent"]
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

        if events and max(e["ts"] for e in events) > latest["as_of"]:
            report.add(
                Issue(
                    "stale_snapshot",
                    "warning",
                    account,
                    window,
                    "the ledger has events after the latest snapshot; reconciliation may be outdated",
                    {
                        "ledger_last": max(e["ts"] for e in events).isoformat(),
                        "snapshot_as_of": latest["as_of"].isoformat(),
                    },
                )
            )

        tokens, limit = _usage_up_to(event_list, key, latest["as_of"])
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
        if latest["limit"] is not None and limit != latest["limit"]:
            report.add(
                Issue(
                    "limit_conflict",
                    "error",
                    account,
                    window,
                    f"ledger limit ({limit}) and snapshot limit ({latest['limit']}) "
                    "differ; refusing to compute a delta against two limits",
                    {"ledger_limit": limit, "snapshot_limit": latest["limit"]},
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

    return report


def load_document(path: str, key: str) -> list:
    """Load a JSON list from a file, accepting ``{"<key>": [...]}`` wrappers."""
    if not os.path.isfile(path):
        raise LedgerError(f"{path}: file not found")
    try:
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle)
    except OSError as exc:
        raise LedgerError(f"{path}: cannot read file: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise LedgerError(f"{path}: file is not valid UTF-8: {exc}") from exc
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