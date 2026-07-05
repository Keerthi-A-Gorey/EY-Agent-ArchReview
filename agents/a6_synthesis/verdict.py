"""Severity reconciliation and final verdict computation for A6."""
from __future__ import annotations

from typing import List, Optional

from common.types import Finding, Severity, Verdict
from scoring.scorer import Scorer, ScoringResult
from scoring.severity import max_severity


def reconcile_severity(findings: List[Finding]) -> Severity:
    """Return the maximum severity across all findings."""
    if not findings:
        return Severity.INFO
    return max_severity([f.severity for f in findings])


def compute_verdict(
    findings: List[Finding],
    scorer: Optional[Scorer] = None,
) -> ScoringResult:
    """Compute the final verdict and score from the deduplicated findings list.

    Args:
        findings: All findings after deduplication.
        scorer: Optional Scorer instance; a default one is created if not provided.

    Returns:
        ScoringResult with score, verdict, and per-severity counts.
    """
    if scorer is None:
        scorer = Scorer()
    return scorer.score(findings)
