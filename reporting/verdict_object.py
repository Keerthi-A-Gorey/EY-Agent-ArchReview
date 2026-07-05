"""Verdict object — the JSON shape returned by ArchGuard (PRD Appendix B)."""
from __future__ import annotations

import datetime
import json
from typing import Any, Dict, List, Optional

from common.types import Finding, GateDecision, Verdict
from scoring.scorer import ScoringResult


def build_verdict_object(
    review_id: str,
    input_path: str,
    scoring_result: ScoringResult,
    findings: List[Finding],
    gate_decision: GateDecision,
    finding_clusters: Optional[Dict[str, List[Finding]]] = None,
    errors: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Assemble the final JSON verdict object.

    This is the canonical output format consumed by downstream systems.
    """
    finding_clusters = finding_clusters or {}
    errors = errors or []

    # Per-severity breakdown
    severity_counts: Dict[str, int] = {
        "CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 0
    }
    for f in findings:
        severity_counts[f.severity.value] = severity_counts.get(f.severity.value, 0) + 1

    # Category breakdown
    category_summary: Dict[str, Dict[str, Any]] = {}
    for category, cat_findings in finding_clusters.items():
        cat_counts: Dict[str, int] = {}
        for f in cat_findings:
            cat_counts[f.severity.value] = cat_counts.get(f.severity.value, 0) + 1
        category_summary[category] = {
            "finding_count": len(cat_findings),
            "severity_breakdown": cat_counts,
        }

    return {
        "schema_version": "1.0",
        "review_id": review_id,
        "timestamp": datetime.datetime.utcnow().isoformat() + "Z",
        "input": {
            "path": input_path,
            "type": "drawio",
        },
        "verdict": scoring_result.verdict.value,
        "gate_decision": gate_decision.value,
        "score": scoring_result.score,
        "highest_severity": scoring_result.highest_severity.value,
        "summary": {
            "total_findings": len(findings),
            "severity_breakdown": severity_counts,
            "category_breakdown": category_summary,
        },
        "findings": [f.to_dict() for f in findings],
        "errors": errors,
    }


def format_verdict_json(verdict_obj: Dict[str, Any], indent: int = 2) -> str:
    """Serialise the verdict object to a JSON string."""
    return json.dumps(verdict_obj, indent=indent, default=str)
