"""Structural validators for the canonical model.

These validators check graph integrity (dangling edges, unlabelled nodes,
orphan sinks) and return a list of validation errors as strings.
They do NOT produce Findings — that is the agents' job.
"""
from __future__ import annotations

from typing import List

from parser.canonical.model import CanonicalModel


def validate_no_dangling_edges(model: CanonicalModel) -> List[str]:
    """Every edge source/target must reference an existing node."""
    errors: List[str] = []
    node_ids = {n.id for n in model.nodes}
    for edge in model.edges:
        if edge.source not in node_ids:
            errors.append(
                f"Edge {edge.id}: source '{edge.source}' does not reference any node"
            )
        if edge.target not in node_ids:
            errors.append(
                f"Edge {edge.id}: target '{edge.target}' does not reference any node"
            )
    return errors


def validate_no_unlabelled_nodes(model: CanonicalModel) -> List[str]:
    """Every node must have a non-empty label."""
    errors: List[str] = []
    for node in model.nodes:
        if not node.label or not node.label.strip():
            errors.append(f"Node {node.id}: label is empty or missing")
    return errors


def validate_no_orphan_sinks(model: CanonicalModel) -> List[str]:
    """Warn about nodes with no incoming OR outgoing edges (isolated islands).

    An orphan is a node that has neither any incoming edge nor any outgoing
    edge. Single-node diagrams are excluded (trivially connected).
    """
    errors: List[str] = []
    if len(model.nodes) <= 1:
        return errors

    connected: set = set()
    for edge in model.edges:
        connected.add(edge.source)
        connected.add(edge.target)

    for node in model.nodes:
        if node.id not in connected:
            errors.append(
                f"Node {node.id} ('{node.label}'): orphan — no edges connect to or from it"
            )
    return errors


def validate_boundary_members_exist(model: CanonicalModel) -> List[str]:
    """Every node referenced in a boundary's contains list must exist."""
    errors: List[str] = []
    node_ids = {n.id for n in model.nodes}
    for boundary in model.boundaries:
        for member_id in boundary.contains:
            if member_id not in node_ids:
                errors.append(
                    f"Boundary {boundary.id} ('{boundary.label}'): "
                    f"contains reference to non-existent node '{member_id}'"
                )
    return errors


def run_all_validators(model: CanonicalModel) -> List[str]:
    """Run all structural validators and return a combined list of errors."""
    errors: List[str] = []
    errors.extend(validate_no_dangling_edges(model))
    errors.extend(validate_no_unlabelled_nodes(model))
    errors.extend(validate_no_orphan_sinks(model))
    errors.extend(validate_boundary_members_exist(model))
    return errors
