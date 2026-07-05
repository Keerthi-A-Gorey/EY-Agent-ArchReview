"""Unit tests for the canonical model dataclasses."""
from __future__ import annotations

import pytest

from parser.canonical.model import Boundary, CanonicalModel, Edge, Node


def make_node(id: str = "n1", label: str = "Test", node_type: str = "compute") -> Node:
    return Node(id=id, label=label, type=node_type)


def make_edge(id: str = "e1", source: str = "n1", target: str = "n2") -> Edge:
    return Edge(id=id, source=source, target=target)


class TestNode:
    def test_defaults(self):
        node = make_node()
        assert node.encryption_at_rest is None
        assert node.public_exposure is None
        assert node.extraction_confidence == 1.0

    def test_to_dict_has_required_keys(self):
        node = make_node()
        d = node.to_dict()
        for key in ("id", "label", "type", "aws_service", "encryption_at_rest"):
            assert key in d


class TestEdge:
    def test_defaults(self):
        edge = make_edge()
        assert edge.is_cross_account is False
        assert edge.is_egress_to_internet is False
        assert edge.encryption_in_transit is None

    def test_to_dict(self):
        edge = make_edge()
        d = edge.to_dict()
        assert d["source"] == "n1"
        assert d["target"] == "n2"


class TestCanonicalModel:
    def test_build_index(self):
        model = CanonicalModel()
        n1 = make_node("n1")
        n2 = make_node("n2")
        e1 = make_edge("e1", "n1", "n2")
        model.nodes = [n1, n2]
        model.edges = [e1]
        model.build_index()
        assert model.get_node("n1") is n1
        assert model.get_edge("e1") is e1

    def test_outgoing_and_incoming_edges(self):
        model = CanonicalModel()
        model.nodes = [make_node("n1"), make_node("n2"), make_node("n3")]
        model.edges = [
            make_edge("e1", "n1", "n2"),
            make_edge("e2", "n1", "n3"),
            make_edge("e3", "n2", "n3"),
        ]
        model.build_index()
        assert len(model.outgoing_edges("n1")) == 2
        assert len(model.incoming_edges("n3")) == 2

    def test_boundary_for_node(self):
        model = CanonicalModel()
        n = make_node("n1")
        b = Boundary(id="b1", label="VPC", type="vpc", contains=["n1"])
        model.nodes = [n]
        model.boundaries = [b]
        model.build_index()
        assert model.boundary_for_node("n1") is b
        assert model.boundary_for_node("n999") is None

    def test_add_unknown(self):
        model = CanonicalModel()
        model.add_unknown("n1", "encryption_at_rest", "test")
        assert len(model.unknowns) == 1
        assert model.unknowns[0]["component_id"] == "n1"

    def test_to_dict_structure(self):
        model = CanonicalModel()
        model.nodes = [make_node()]
        model.edges = [make_edge()]
        d = model.to_dict()
        assert "nodes" in d
        assert "edges" in d
        assert "boundaries" in d
        assert "unknowns" in d
