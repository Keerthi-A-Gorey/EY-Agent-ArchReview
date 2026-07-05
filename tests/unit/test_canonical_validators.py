"""Unit tests for canonical model structural validators."""
from __future__ import annotations

import pytest

from parser.canonical.model import Boundary, CanonicalModel, Edge, Node
from parser.canonical.validators import (
    run_all_validators,
    validate_boundary_members_exist,
    validate_no_dangling_edges,
    validate_no_orphan_sinks,
    validate_no_unlabelled_nodes,
)


def _model_with_nodes_and_edges() -> CanonicalModel:
    m = CanonicalModel()
    m.nodes = [
        Node(id="n1", label="EC2", type="compute"),
        Node(id="n2", label="RDS", type="datastore"),
    ]
    m.edges = [Edge(id="e1", source="n1", target="n2")]
    m.build_index()
    return m


class TestDanglingEdges:
    def test_valid_model_no_errors(self):
        m = _model_with_nodes_and_edges()
        assert validate_no_dangling_edges(m) == []

    def test_dangling_source(self):
        m = CanonicalModel()
        m.nodes = [Node(id="n1", label="A", type="compute")]
        m.edges = [Edge(id="e1", source="MISSING", target="n1")]
        m.build_index()
        errors = validate_no_dangling_edges(m)
        assert len(errors) == 1
        assert "MISSING" in errors[0]

    def test_dangling_target(self):
        m = CanonicalModel()
        m.nodes = [Node(id="n1", label="A", type="compute")]
        m.edges = [Edge(id="e1", source="n1", target="MISSING")]
        m.build_index()
        errors = validate_no_dangling_edges(m)
        assert any("MISSING" in e for e in errors)


class TestUnlabelledNodes:
    def test_valid(self):
        m = CanonicalModel()
        m.nodes = [Node(id="n1", label="Web Server", type="compute")]
        assert validate_no_unlabelled_nodes(m) == []

    def test_empty_label(self):
        m = CanonicalModel()
        m.nodes = [Node(id="n1", label="", type="compute")]
        errors = validate_no_unlabelled_nodes(m)
        assert len(errors) == 1

    def test_whitespace_label(self):
        m = CanonicalModel()
        m.nodes = [Node(id="n1", label="   ", type="compute")]
        errors = validate_no_unlabelled_nodes(m)
        assert len(errors) == 1


class TestOrphanSinks:
    def test_connected_nodes_no_orphan(self):
        m = _model_with_nodes_and_edges()
        assert validate_no_orphan_sinks(m) == []

    def test_single_node_not_orphan(self):
        m = CanonicalModel()
        m.nodes = [Node(id="n1", label="Solo", type="compute")]
        assert validate_no_orphan_sinks(m) == []

    def test_isolated_node_is_orphan(self):
        m = CanonicalModel()
        m.nodes = [
            Node(id="n1", label="Connected", type="compute"),
            Node(id="n2", label="Orphan", type="compute"),
        ]
        m.edges = [Edge(id="e1", source="n1", target="n1")]  # self-loop, n2 isolated
        m.build_index()
        errors = validate_no_orphan_sinks(m)
        assert any("Orphan" in e for e in errors)


class TestBoundaryMembers:
    def test_valid_boundary(self):
        m = CanonicalModel()
        m.nodes = [Node(id="n1", label="A", type="compute")]
        m.boundaries = [Boundary(id="b1", label="VPC", type="vpc", contains=["n1"])]
        errors = validate_boundary_members_exist(m)
        assert errors == []

    def test_missing_boundary_member(self):
        m = CanonicalModel()
        m.nodes = [Node(id="n1", label="A", type="compute")]
        m.boundaries = [Boundary(id="b1", label="VPC", type="vpc", contains=["MISSING"])]
        errors = validate_boundary_members_exist(m)
        assert len(errors) == 1
        assert "MISSING" in errors[0]


class TestRunAllValidators:
    def test_clean_model(self):
        m = _model_with_nodes_and_edges()
        errors = run_all_validators(m)
        assert errors == []
