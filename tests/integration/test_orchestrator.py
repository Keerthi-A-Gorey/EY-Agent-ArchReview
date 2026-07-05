"""Integration tests for the full A1 → A2 → A6 pipeline.

All LLM calls are mocked. No network access required.
"""
from __future__ import annotations

from pathlib import Path
from typing import List

import pytest

from common.config import load_config
from common.types import Finding, Severity, Verdict
from llm.client import LLMClient
from orchestrator.graph import build_graph
from parser.drawio import parse_drawio
from scoring.scorer import ScoringResult

FIXTURES = Path(__file__).parent.parent / "fixtures"
PROJECT_ROOT = Path(__file__).parent.parent.parent


def _run_pipeline(fixture_name: str) -> dict:
    """Parse a fixture and run the full pipeline with mocked LLM."""
    diagram_path = FIXTURES / fixture_name
    model = parse_drawio(diagram_path)

    config = load_config(PROJECT_ROOT)
    llm_client = LLMClient.create_mock(response="[]")  # LLM returns no extra findings

    pipeline = build_graph()
    initial_state = {
        "canonical_model": model,
        "review_id": "test-review-001",
        "input_path": str(diagram_path),
        "all_findings": [],
        "llm_client": llm_client,
        "config": config,
        "errors": [],
    }
    return pipeline.invoke(initial_state)


class TestVulnerableDiagramPipeline:
    """Tests using the sample_vulnerable.drawio fixture."""

    def setup_method(self):
        self.state = _run_pipeline("sample_vulnerable.drawio")

    def test_parse_succeeds(self):
        model = self.state.get("canonical_model")
        assert model is not None
        assert len(model.nodes) >= 3, "Expected at least 3 nodes in vulnerable diagram"

    def test_a2_finds_at_least_one_critical(self):
        findings: List[Finding] = self.state.get("deduplicated_findings", [])
        critical = [f for f in findings if f.severity == Severity.CRITICAL]
        assert len(critical) >= 1, (
            f"Expected at least 1 CRITICAL finding, got 0. "
            f"All findings: {[(f.rule_id, f.severity, f.title) for f in findings]}"
        )

    def test_a6_verdict_is_fail(self):
        result: ScoringResult = self.state.get("scoring_result")
        assert result is not None
        assert result.verdict == Verdict.FAIL, (
            f"Expected FAIL verdict, got {result.verdict}. Score={result.score}"
        )

    def test_findings_have_controls(self):
        findings: List[Finding] = self.state.get("deduplicated_findings", [])
        for finding in findings:
            assert finding.controls or finding.rule_id, (
                f"Finding '{finding.title}' has no controls or rule_id"
            )
            assert finding.evidence, (
                f"Finding '{finding.title}' has no evidence"
            )

    def test_findings_have_source_agent(self):
        findings: List[Finding] = self.state.get("deduplicated_findings", [])
        for finding in findings:
            assert finding.source_agent, (
                f"Finding '{finding.title}' has no source_agent"
            )

    def test_pipeline_has_no_errors(self):
        errors = self.state.get("errors", [])
        assert errors == [], f"Pipeline produced errors: {errors}"

    def test_scoring_result_present(self):
        result = self.state.get("scoring_result")
        assert result is not None
        assert 0 <= result.score <= 100

    def test_rds_public_exposure_finding_present(self):
        """Specifically check that the public RDS is flagged."""
        findings: List[Finding] = self.state.get("deduplicated_findings", [])
        rds_findings = [
            f for f in findings
            if "rds" in f.title.lower() or "WAF-SEC-001" in f.rule_id
            or any("rds" in comp.lower() for comp in f.affected_components)
        ]
        # At minimum, the RDS should be flagged (either for public exposure or UNKNOWN)
        assert len(rds_findings) >= 1, (
            f"Expected findings about RDS, found none. "
            f"All rules: {[f.rule_id for f in findings]}"
        )


class TestSecureDiagramPipeline:
    """Tests using the sample_secure.drawio fixture."""

    def setup_method(self):
        self.state = _run_pipeline("sample_secure.drawio")

    def test_parse_succeeds(self):
        model = self.state.get("canonical_model")
        assert model is not None
        assert len(model.nodes) >= 4

    def test_no_critical_internet_to_datastore_finding(self):
        findings: List[Finding] = self.state.get("deduplicated_findings", [])
        # Should have no WAF-SEC-004 finding (no direct internet→DB connection)
        internet_db_findings = [f for f in findings if f.rule_id == "WAF-SEC-004"]
        assert len(internet_db_findings) == 0, (
            f"Secure diagram should have no WAF-SEC-004 findings, got: {internet_db_findings}"
        )

    def test_scoring_result_present(self):
        result = self.state.get("scoring_result")
        assert result is not None


class TestStateIsolation:
    """Verify agents do not bleed state between pipeline runs."""

    def test_two_runs_produce_independent_results(self):
        state1 = _run_pipeline("sample_vulnerable.drawio")
        state2 = _run_pipeline("sample_vulnerable.drawio")

        findings1: List[Finding] = state1.get("deduplicated_findings", [])
        findings2: List[Finding] = state2.get("deduplicated_findings", [])

        # Same fixture → same finding count
        assert len(findings1) == len(findings2)

        # But findings have different UUIDs (no shared mutable state)
        ids1 = {f.id for f in findings1}
        ids2 = {f.id for f in findings2}
        assert ids1.isdisjoint(ids2), "Findings from two runs share IDs — mutable state leak!"
