"""Unit tests for the scoring engine."""
from __future__ import annotations

import pytest

from common.types import Finding, Severity, Verdict
from scoring.scorer import Scorer, ScoringResult
from scoring.severity import is_at_least, max_severity, severity_rank


class TestSeverityHelpers:
    def test_rank_order(self):
        assert severity_rank(Severity.CRITICAL) < severity_rank(Severity.HIGH)
        assert severity_rank(Severity.HIGH) < severity_rank(Severity.MEDIUM)
        assert severity_rank(Severity.MEDIUM) < severity_rank(Severity.LOW)
        assert severity_rank(Severity.LOW) < severity_rank(Severity.INFO)

    def test_max_severity(self):
        sevs = [Severity.LOW, Severity.CRITICAL, Severity.MEDIUM]
        assert max_severity(sevs) == Severity.CRITICAL

    def test_max_severity_empty(self):
        assert max_severity([]) == Severity.INFO

    def test_is_at_least(self):
        assert is_at_least(Severity.CRITICAL, Severity.HIGH)
        assert is_at_least(Severity.HIGH, Severity.HIGH)
        assert not is_at_least(Severity.LOW, Severity.HIGH)


def _finding(severity: Severity) -> Finding:
    return Finding(
        title="Test",
        severity=severity,
        rule_pack="test",
        rule_id="TEST-001",
        source_agent="test",
        evidence="test evidence",
        controls=["TEST-001"],
    )


class TestScorer:
    def setup_method(self):
        self.scorer = Scorer()

    def test_no_findings_passes_100(self):
        result = self.scorer.score([])
        assert result.score == 100
        assert result.verdict == Verdict.PASS

    def test_single_critical_fails(self):
        result = self.scorer.score([_finding(Severity.CRITICAL)])
        assert result.verdict == Verdict.FAIL
        assert result.score == 70  # 100 - 30

    def test_score_floors_at_zero(self):
        findings = [_finding(Severity.CRITICAL)] * 10
        result = self.scorer.score(findings)
        assert result.score == 0

    def test_high_findings_give_pass_with_conditions(self):
        # Score = 100 - 15 = 85, but has HIGH → PASS_WITH_CONDITIONS
        result = self.scorer.score([_finding(Severity.HIGH)])
        assert result.verdict == Verdict.PASS_WITH_CONDITIONS
        assert result.score == 85

    def test_medium_only_can_pass(self):
        # Score = 100 - 7 = 93, no critical/high → PASS
        result = self.scorer.score([_finding(Severity.MEDIUM)])
        assert result.verdict == Verdict.PASS
        assert result.score == 93

    def test_many_medium_can_fail(self):
        # 7 mediums → 100 - 7*7 = 51 < 60 → FAIL
        result = self.scorer.score([_finding(Severity.MEDIUM)] * 7)
        assert result.score == 51
        assert result.verdict == Verdict.FAIL

    def test_scoring_result_has_correct_counts(self):
        findings = [
            _finding(Severity.CRITICAL),
            _finding(Severity.HIGH),
            _finding(Severity.HIGH),
            _finding(Severity.MEDIUM),
        ]
        result = self.scorer.score(findings)
        assert result.deductions[Severity.CRITICAL] == 1
        assert result.deductions[Severity.HIGH] == 2
        assert result.deductions[Severity.MEDIUM] == 1

    def test_custom_deductions(self):
        scorer = Scorer(deductions={"CRITICAL": 50, "HIGH": 20, "MEDIUM": 5, "LOW": 1, "INFO": 0})
        result = scorer.score([_finding(Severity.CRITICAL)])
        assert result.score == 50
