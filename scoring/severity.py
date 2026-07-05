"""Severity ordering utilities."""
from __future__ import annotations

from common.types import Severity

# Ordered from most severe to least severe
SEVERITY_ORDER = [
    Severity.CRITICAL,
    Severity.HIGH,
    Severity.MEDIUM,
    Severity.LOW,
    Severity.INFO,
]

_SEVERITY_RANK = {s: i for i, s in enumerate(SEVERITY_ORDER)}


def severity_rank(severity: Severity) -> int:
    """Lower rank = more severe (CRITICAL=0, INFO=4)."""
    return _SEVERITY_RANK.get(severity, 99)


def max_severity(severities: list[Severity]) -> Severity:
    """Return the most severe severity from a list. Returns INFO for empty list."""
    if not severities:
        return Severity.INFO
    return min(severities, key=severity_rank)


def is_at_least(severity: Severity, threshold: Severity) -> bool:
    """Return True if `severity` is at least as severe as `threshold`."""
    return severity_rank(severity) <= severity_rank(threshold)
