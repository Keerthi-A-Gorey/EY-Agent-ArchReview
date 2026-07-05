"""Deduplication and clustering of findings by root cause.

Groups findings that share the same (rule_id, affected_component) pair
and collapses duplicates, keeping the highest severity.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from common.types import Finding
from scoring.severity import severity_rank


def _cluster_key(finding: Finding) -> Tuple[str, str]:
    """Cluster key: rule_id + sorted affected_components."""
    components = ",".join(sorted(finding.affected_components))
    return (finding.rule_id, components)


def deduplicate(findings: List[Finding]) -> List[Finding]:
    """Remove duplicate findings, keeping the one with the highest severity.

    Two findings are considered duplicates if they share the same rule_id
    and the same set of affected_components.
    """
    clusters: Dict[Tuple[str, str], Finding] = {}

    for finding in findings:
        key = _cluster_key(finding)
        if key not in clusters:
            clusters[key] = finding
        else:
            existing = clusters[key]
            # Keep the more severe finding
            if severity_rank(finding.severity) < severity_rank(existing.severity):
                clusters[key] = finding

    return list(clusters.values())


def cluster_by_root_cause(findings: List[Finding]) -> Dict[str, List[Finding]]:
    """Group findings by root cause category for reporting.

    Returns a dict of category → [findings].
    """
    groups: Dict[str, List[Finding]] = {}
    for finding in findings:
        category = finding.category or "uncategorised"
        groups.setdefault(category, []).append(finding)
    return groups
