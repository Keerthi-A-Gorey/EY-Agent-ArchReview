"""Weighted scoring engine.

Starts at 100 and deducts points per finding severity.
Applies the verdict thresholds from config/weights.yaml.
"""
from __future__ import annotations

from typing import List

from common.types import Finding, Severity, Verdict
from scoring.severity import max_severity


_DEFAULT_DEDUCTIONS = {
    Severity.CRITICAL: 30,
    Severity.HIGH: 15,
    Severity.MEDIUM: 7,
    Severity.LOW: 2,
    Severity.INFO: 0,
}

_DEFAULT_PASS_MIN = 80
_DEFAULT_PWC_MIN = 60


class ScoringResult:
    """Result of a scoring run."""

    def __init__(
        self,
        score: int,
        verdict: Verdict,
        findings: List[Finding],
        deductions: dict,
    ) -> None:
        self.score = score
        self.verdict = verdict
        self.findings = findings
        self.deductions = deductions  # severity → count
        self.highest_severity = max_severity([f.severity for f in findings]) if findings else Severity.INFO

    def to_dict(self) -> dict:
        return {
            "score": self.score,
            "verdict": self.verdict.value,
            "highest_severity": self.highest_severity.value,
            "finding_counts": {k.value: v for k, v in self.deductions.items()},
        }


class Scorer:
    """Computes an overall score and Verdict from a list of Findings."""

    def __init__(
        self,
        deductions: dict | None = None,
        pass_min_score: int = _DEFAULT_PASS_MIN,
        pwc_min_score: int = _DEFAULT_PWC_MIN,
    ) -> None:
        self._deductions: dict[Severity, int] = {}
        raw = deductions or _DEFAULT_DEDUCTIONS
        for k, v in raw.items():
            if isinstance(k, str):
                k = Severity(k)
            self._deductions[k] = v
        self._pass_min = pass_min_score
        self._pwc_min = pwc_min_score

    def score(self, findings: List[Finding]) -> ScoringResult:
        """Compute score and verdict for a list of findings."""
        counts: dict[Severity, int] = {s: 0 for s in Severity}
        total_deduction = 0

        for finding in findings:
            sev = finding.severity
            counts[sev] = counts.get(sev, 0) + 1
            total_deduction += self._deductions.get(sev, 0)

        final_score = max(0, 100 - total_deduction)
        verdict = self._determine_verdict(final_score, counts)

        return ScoringResult(
            score=final_score,
            verdict=verdict,
            findings=findings,
            deductions=counts,
        )

    def _determine_verdict(self, score: int, counts: dict[Severity, int]) -> Verdict:
        has_critical = counts.get(Severity.CRITICAL, 0) > 0

        if has_critical or score < self._pwc_min:
            return Verdict.FAIL

        if score >= self._pass_min and not has_critical:
            has_high = counts.get(Severity.HIGH, 0) > 0
            if not has_high:
                return Verdict.PASS

        return Verdict.PASS_WITH_CONDITIONS
