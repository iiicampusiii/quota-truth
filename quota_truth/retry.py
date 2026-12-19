"""Classify HTTP 429 responses so an exhausted quota is never retried.

The failure mode this module targets: a quota-exhausted response is treated as
transient and retried, which burns the allowance it is reporting. A 429 whose
body says the quota is exhausted is non-retryable even when a Retry-After
header is present.

Standard library only.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Mapping, Optional

QUOTA_MARKERS = (
    "exceeded your current quota",
    "you have exceeded your quota",
    "quota exceeded",
    "quota exceeded for the period",
    "quota is exhausted",
    "insufficient_quota",
    "quota exhausted",
)


@dataclass(frozen=True)
class Decision:
    retryable: bool
    retry_after: Optional[float]
    reason: str
    detail: str


def parse_retry_after(value: Optional[str]) -> Optional[float]:
    """Parse a Retry-After value (seconds or HTTP-date) into seconds."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def classify_429(
    headers: Optional[Mapping[str, str]],
    body: str = "",
) -> Decision:
    """Decide whether a 429 may be retried.

    Quota-exhausted bodies win over any Retry-After: retrying them is exactly
    the burn this module exists to prevent. Otherwise a Retry-After is honoured,
    and a 429 with neither marker nor header is treated as transient.
    """
    header = None
    if headers:
        header = headers.get("retry-after") or headers.get("Retry-After")
    retry_after = parse_retry_after(header)
    text = (body or "").lower()
    marker = next((item for item in QUOTA_MARKERS if item in text), None)
    if marker:
        return Decision(
            False,
            None,
            "quota_exhausted",
            f"body matches {marker!r}; retrying would burn the quota",
        )
    if retry_after is not None:
        return Decision(
            True,
            retry_after,
            "rate_limited_retry_after",
            f"Retry-After: {retry_after:g}s",
        )
    return Decision(
        True,
        None,
        "rate_limited_no_retry_after",
        "429 without a quota marker or Retry-After; transient by default",
    )


def plan_retry(
    decision: Decision,
    attempt: int,
    base_delay: float = 1.0,
    cap: float = 60.0,
) -> Optional[float]:
    """Seconds to wait before ``attempt`` (1-based).

    A server-supplied Retry-After is returned as-is: capping it would retry
    before the server asked. Computed backoff is capped.
    """
    if not decision.retryable:
        return None
    if attempt < 1:
        raise ValueError("attempt must be >= 1")
    if decision.retry_after is not None:
        return decision.retry_after
    delay = base_delay * (2 ** (attempt - 1))
    return max(0.0, min(delay, cap))