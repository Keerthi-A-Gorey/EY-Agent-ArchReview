"""Deterministic graph checks for the A2 Well-Architected agent.

Every function here traverses the CanonicalModel and returns Findings.
No LLM calls are made in this module.
"""
from __future__ import annotations

from typing import Any, Dict, List

from parser.canonical.model import CanonicalModel, Node
from common.types import Finding, Severity


def _make_finding(
    rule: Dict[str, Any],
    node: Node | None = None,
    edge_id: str = "",
    source_label: str = "",
    target_label: str = "",
    value: Any = None,
) -> Finding:
    """Build a Finding from a rule dict and the offending component."""
    rule_id = rule.get("id", "UNKNOWN")
    pack_id = rule.get("_pack_full_id", rule.get("_pack_id", "aws_well_architected"))
    controls = list(rule.get("controls", [rule_id]))

    if node is not None:
        tmpl = rule.get("evidence_template", "Node {node_id} ({label}) violates {rule_id}")
        evidence = tmpl.format(
            node_id=node.id,
            label=node.label,
            value=value,
            rule_id=rule_id,
        )
        affected = [node.id]
    else:
        tmpl = rule.get(
            "evidence_template",
            "Edge {edge_id} ({source} → {target}) violates {rule_id}",
        )
        evidence = tmpl.format(
            edge_id=edge_id,
            source=source_label,
            target=target_label,
            value=value,
            rule_id=rule_id,
        )
        affected = [edge_id]

    return Finding(
        title=rule.get("title", rule_id),
        severity=Severity(rule.get("severity", "MEDIUM")),
        category=rule.get("_pillar", "security"),
        affected_components=affected,
        controls=controls,
        evidence=evidence,
        recommendation=rule.get("recommendation", ""),
        rule_pack=pack_id,
        rule_id=rule_id,
        source_agent="a2_well_architected",
    )


# ---------------------------------------------------------------------------
# Node-level checks
# ---------------------------------------------------------------------------

def check_public_exposure(model: CanonicalModel, rules: List[Dict[str, Any]]) -> List[Finding]:
    """WAF-SEC-001, WAF-SEC-007: RDS/datastore must not be publicly accessible."""
    findings: List[Finding] = []

    relevant_rules = [
        r for r in rules if r.get("check_attribute") == "public_exposure"
        and r.get("check_type") == "deterministic"
    ]

    for rule in relevant_rules:
        node_types = rule.get("check_node_types", [])
        aws_services = rule.get("check_aws_services", [])
        condition = rule.get("condition", "")

        for node in model.nodes:
            if node_types and node.type not in node_types:
                continue
            if aws_services and node.aws_service not in aws_services:
                continue

            if "unknown must be flagged" in condition:
                if node.public_exposure is None:
                    findings.append(_make_finding(rule, node=node, value="UNKNOWN"))
            elif "must be false" in condition:
                if node.public_exposure is True:
                    findings.append(_make_finding(rule, node=node, value=True))

    return findings


def check_encryption_at_rest(model: CanonicalModel, rules: List[Dict[str, Any]]) -> List[Finding]:
    """WAF-SEC-002, WAF-SEC-005, WAF-SEC-006: encryption at rest on datastores/storage."""
    findings: List[Finding] = []

    relevant_rules = [
        r for r in rules if r.get("check_attribute") == "encryption_at_rest"
        and r.get("check_type") == "deterministic"
    ]

    for rule in relevant_rules:
        node_types = rule.get("check_node_types", [])
        aws_services = rule.get("check_aws_services", [])
        condition = rule.get("condition", "")

        for node in model.nodes:
            if node_types and node.type not in node_types:
                continue
            if aws_services and node.aws_service not in aws_services:
                continue

            if "unknown must be flagged" in condition:
                if node.encryption_at_rest is None:
                    findings.append(_make_finding(rule, node=node, value="UNKNOWN"))
            elif "must be true" in condition:
                if node.encryption_at_rest is False:
                    findings.append(_make_finding(rule, node=node, value=False))
                # Note: None (UNKNOWN) is caught by the WAF-SEC-006 rule

    return findings


def check_iam_role(model: CanonicalModel, rules: List[Dict[str, Any]]) -> List[Finding]:
    """WAF-SEC-008: compute resources must have an IAM role."""
    findings: List[Finding] = []

    relevant_rules = [
        r for r in rules if r.get("check_attribute") == "iam_role"
        and r.get("check_type") == "deterministic"
    ]

    for rule in relevant_rules:
        node_types = rule.get("check_node_types", [])
        aws_services = rule.get("check_aws_services", [])
        condition = rule.get("condition", "")

        for node in model.nodes:
            if node_types and node.type not in node_types:
                continue
            if aws_services and node.aws_service not in aws_services:
                continue

            if "must not be null" in condition:
                if node.iam_role is None:
                    findings.append(_make_finding(rule, node=node, value=None))

    return findings


def check_boundary_membership(model: CanonicalModel, rules: List[Dict[str, Any]]) -> List[Finding]:
    """WAF-SEC-010: datastores must be inside a network boundary."""
    findings: List[Finding] = []

    relevant_rules = [
        r for r in rules if r.get("check_attribute") == "boundary_membership"
        and r.get("check_type") == "deterministic"
    ]

    for rule in relevant_rules:
        node_types = rule.get("check_node_types", [])

        for node in model.nodes:
            if node_types and node.type not in node_types:
                continue

            boundary = model.boundary_for_node(node.id)
            if boundary is None:
                findings.append(_make_finding(rule, node=node, value="no boundary"))

    return findings


# ---------------------------------------------------------------------------
# Edge-level checks
# ---------------------------------------------------------------------------

def check_encryption_in_transit(model: CanonicalModel, rules: List[Dict[str, Any]]) -> List[Finding]:
    """WAF-SEC-003: all edges must use encryption in transit."""
    findings: List[Finding] = []

    relevant_rules = [
        r for r in rules if r.get("check_attribute") == "encryption_in_transit"
        and r.get("check_type") == "deterministic"
    ]

    node_map = {n.id: n for n in model.nodes}

    for rule in relevant_rules:
        condition = rule.get("condition", "")
        for edge in model.edges:
            if "must be true" in condition:
                if edge.encryption_in_transit is False:
                    src = node_map.get(edge.source)
                    tgt = node_map.get(edge.target)
                    findings.append(
                        _make_finding(
                            rule,
                            edge_id=edge.id,
                            source_label=src.label if src else edge.source,
                            target_label=tgt.label if tgt else edge.target,
                            value=False,
                        )
                    )

    return findings


def check_internet_to_datastore(model: CanonicalModel, rules: List[Dict[str, Any]]) -> List[Finding]:
    """WAF-SEC-004: internet must not connect directly to a datastore."""
    findings: List[Finding] = []

    relevant_rules = [
        r for r in rules if r.get("id") == "WAF-SEC-004"
    ]
    if not relevant_rules:
        # Fall back to checking by condition text
        relevant_rules = [
            r for r in rules
            if "internet must not connect directly to datastore" in r.get("condition", "")
        ]

    node_map = {n.id: n for n in model.nodes}

    for rule in relevant_rules:
        for edge in model.edges:
            src_node = node_map.get(edge.source)
            tgt_node = node_map.get(edge.target)

            if src_node is None or tgt_node is None:
                continue

            src_is_internet = src_node.type == "external"
            tgt_is_datastore = tgt_node.type in ("datastore", "storage")

            if src_is_internet and tgt_is_datastore:
                findings.append(
                    _make_finding(
                        rule,
                        edge_id=edge.id,
                        source_label=src_node.label,
                        target_label=tgt_node.label,
                    )
                )

    return findings


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def run_deterministic_checks(
    model: CanonicalModel, rules: List[Dict[str, Any]]
) -> List[Finding]:
    """Run all deterministic checks and return combined findings."""
    findings: List[Finding] = []
    findings.extend(check_public_exposure(model, rules))
    findings.extend(check_encryption_at_rest(model, rules))
    findings.extend(check_iam_role(model, rules))
    findings.extend(check_boundary_membership(model, rules))
    findings.extend(check_encryption_in_transit(model, rules))
    findings.extend(check_internet_to_datastore(model, rules))
    return findings
