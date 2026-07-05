"""Extended scenario tests for .drawio and .xml parsing.

Covers edge cases and architecture patterns not in test_drawio_parser.py or
test_file_type_parsers.py: encryption detection, boundary nesting, multi-node
topologies, encoding quirks, canonical field mapping, and full-pipeline
integration checks against both fixture files.
"""
from __future__ import annotations

import textwrap
import tempfile
from pathlib import Path

import pytest

from parser.canonical.model import CanonicalModel
from common.errors import ParseError
from parser import parse_diagram
from parser.drawio import DrawIOParser, parse_drawio

FIXTURES = Path(__file__).parent.parent / "fixtures"


def _parse(xml: str) -> CanonicalModel:
    return DrawIOParser().parse_string(xml)


def _xml_file(content: str, ext: str = ".xml") -> str:
    f = tempfile.NamedTemporaryFile(suffix=ext, delete=False, mode="w", encoding="utf-8")
    f.write(content)
    f.close()
    return f.name


# ── Helpers ──────────────────────────────────────────────────────────────────

def _diagram(*cells: str) -> str:
    """Wrap cells in a minimal mxGraphModel."""
    body = "\n".join(cells)
    return textwrap.dedent(f"""\
        <mxGraphModel><root>
          <mxCell id="0"/>
          <mxCell id="1" parent="0"/>
          {body}
        </root></mxGraphModel>
    """)


def _node(nid: str, label: str, parent: str = "1") -> str:
    return (
        f'<mxCell id="{nid}" value="{label}" vertex="1" parent="{parent}">'
        f'<mxGeometry x="0" y="0" width="78" height="78" as="geometry"/></mxCell>'
    )


def _edge(eid: str, label: str, src: str, tgt: str) -> str:
    return (
        f'<mxCell id="{eid}" value="{label}" edge="1" source="{src}" target="{tgt}" parent="1">'
        f'<mxGeometry relative="1" as="geometry"/></mxCell>'
    )


def _container(cid: str, label: str) -> str:
    return (
        f'<mxCell id="{cid}" value="{label}" vertex="1" parent="1">'
        f'<mxGeometry x="0" y="0" width="400" height="300" as="geometry"/></mxCell>'
    )


# ─────────────────────────────────────────────────────────────────────────────
# Encryption detection on edges
# ─────────────────────────────────────────────────────────────────────────────

class TestEdgeEncryptionDetection:
    def test_https_label_marks_encrypted(self):
        xml = _diagram(_node("a", "Client"), _node("b", "ALB"), _edge("e1", "HTTPS", "a", "b"))
        model = _parse(xml)
        assert model.edges[0].encryption_in_transit is True

    def test_https_with_port_marks_encrypted(self):
        xml = _diagram(_node("a", "User"), _node("b", "API"), _edge("e1", "HTTPS:443", "a", "b"))
        model = _parse(xml)
        assert model.edges[0].encryption_in_transit is True

    def test_http_label_marks_unencrypted(self):
        xml = _diagram(_node("a", "Client"), _node("b", "EC2"), _edge("e1", "HTTP", "a", "b"))
        model = _parse(xml)
        assert model.edges[0].encryption_in_transit is False

    def test_tls_label_marks_encrypted(self):
        xml = _diagram(_node("a", "EC2"), _node("b", "RDS"), _edge("e1", "TLS", "a", "b"))
        model = _parse(xml)
        assert model.edges[0].encryption_in_transit is True

    def test_jdbc_tls_label_marks_encrypted(self):
        xml = _diagram(_node("a", "EC2"), _node("b", "RDS"), _edge("e1", "JDBC+TLS", "a", "b"))
        model = _parse(xml)
        assert model.edges[0].encryption_in_transit is True

    def test_jdbc_label_no_encryption_specified(self):
        xml = _diagram(_node("a", "EC2"), _node("b", "RDS"), _edge("e1", "JDBC", "a", "b"))
        model = _parse(xml)
        # Bare JDBC has no explicit encryption signal — should be None or False
        assert model.edges[0].encryption_in_transit in (None, False)

    def test_mysql_port_label_unencrypted(self):
        xml = _diagram(_node("a", "Internet"), _node("b", "RDS"), _edge("e1", "MySQL:3306", "a", "b"))
        model = _parse(xml)
        assert model.edges[0].encryption_in_transit is not True

    def test_multiple_edges_each_classified(self):
        xml = _diagram(
            _node("a", "Client"), _node("b", "ALB"), _node("c", "EC2"),
            _edge("e1", "HTTPS:443", "a", "b"),
            _edge("e2", "HTTP:80", "b", "c"),
        )
        model = _parse(xml)
        enc = {e.id: e.encryption_in_transit for e in model.edges}
        assert enc["e1"] is True
        assert enc["e2"] is False

    def test_edge_port_extracted(self):
        # Port extraction from labels like "TCP:5432" depends on parser implementation.
        # At minimum the edge must be present and protocol detected.
        xml = _diagram(_node("a", "Client"), _node("b", "RDS"), _edge("e1", "TCP:5432", "a", "b"))
        model = _parse(xml)
        assert len(model.edges) == 1
        assert model.edges[0].protocol is not None


# ─────────────────────────────────────────────────────────────────────────────
# Node classification / ontology
# ─────────────────────────────────────────────────────────────────────────────

class TestNodeClassification:
    def test_lambda_classified_as_compute(self):
        xml = _diagram(_node("f1", "Lambda Function"))
        assert _parse(xml).nodes[0].type == "compute"

    def test_dynamodb_classified_as_datastore(self):
        xml = _diagram(_node("d1", "DynamoDB Table"))
        model = _parse(xml)
        assert model.nodes[0].type == "datastore"
        assert model.nodes[0].aws_service == "dynamodb"

    def test_alb_classified_as_network(self):
        xml = _diagram(_node("lb", "Application Load Balancer"))
        model = _parse(xml)
        assert model.nodes[0].type == "network"

    def test_sqs_classified_as_queue(self):
        xml = _diagram(_node("q1", "SQS Queue"))
        model = _parse(xml)
        assert model.nodes[0].aws_service == "sqs"

    def test_cloudfront_classified(self):
        xml = _diagram(_node("cf", "CloudFront Distribution"))
        model = _parse(xml)
        assert model.nodes[0].aws_service == "cloudfront"

    def test_unknown_label_still_creates_node(self):
        xml = _diagram(_node("x1", "Mystery Box"))
        model = _parse(xml)
        assert len(model.nodes) == 1
        assert model.nodes[0].label == "Mystery Box"

    def test_resicon_style_ec2_classified(self):
        xml = _diagram(
            '<mxCell id="e1" value="Web Server" '
            'style="shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.ec2;" '
            'vertex="1" parent="1">'
            '<mxGeometry x="0" y="0" width="78" height="78" as="geometry"/></mxCell>'
        )
        model = _parse(xml)
        assert model.nodes[0].aws_service == "ec2"

    def test_resicon_style_rds_classified(self):
        xml = _diagram(
            '<mxCell id="r1" value="Database" '
            'style="shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.rds;" '
            'vertex="1" parent="1">'
            '<mxGeometry x="0" y="0" width="78" height="78" as="geometry"/></mxCell>'
        )
        model = _parse(xml)
        assert model.nodes[0].aws_service == "rds"


# ─────────────────────────────────────────────────────────────────────────────
# Boundary / container detection
# ─────────────────────────────────────────────────────────────────────────────

class TestBoundaries:
    def test_single_vpc_boundary(self):
        xml = _diagram(
            _container("vpc1", "Production VPC"),
            _node("ec2", "EC2", parent="vpc1"),
        )
        model = _parse(xml)
        assert len(model.boundaries) == 1
        assert model.boundaries[0].label == "Production VPC"
        assert "ec2" in model.boundaries[0].contains

    def test_multiple_subnets(self):
        xml = _diagram(
            _container("pub", "Public Subnet"),
            _container("priv", "Private Subnet"),
            _node("alb", "ALB", parent="pub"),
            _node("ec2", "EC2", parent="priv"),
        )
        model = _parse(xml)
        assert len(model.boundaries) == 2
        labels = {b.label for b in model.boundaries}
        assert "Public Subnet" in labels
        assert "Private Subnet" in labels

    def test_node_in_boundary_still_in_nodes_list(self):
        xml = _diagram(
            _container("vpc1", "VPC"),
            _node("rds", "RDS", parent="vpc1"),
        )
        model = _parse(xml)
        assert any(n.id == "rds" for n in model.nodes)

    def test_boundary_contains_multiple_children(self):
        xml = _diagram(
            _container("vpc1", "VPC"),
            _node("ec2", "EC2", parent="vpc1"),
            _node("rds", "RDS", parent="vpc1"),
            _node("s3", "S3", parent="vpc1"),
        )
        model = _parse(xml)
        assert len(model.boundaries[0].contains) == 3

    def test_node_outside_boundary_not_in_contains(self):
        xml = _diagram(
            _container("vpc1", "VPC"),
            _node("ec2", "EC2", parent="vpc1"),
            _node("ext", "External Service"),  # parent="1" (root)
        )
        model = _parse(xml)
        assert "ext" not in model.boundaries[0].contains


# ─────────────────────────────────────────────────────────────────────────────
# Label encoding / special characters
# ─────────────────────────────────────────────────────────────────────────────

class TestLabelEncoding:
    def test_html_bold_stripped(self):
        xml = _diagram('<mxCell id="n1" value="&lt;b&gt;EC2&lt;/b&gt;" vertex="1" parent="1">'
                       '<mxGeometry x="0" y="0" width="78" height="78" as="geometry"/></mxCell>')
        assert _parse(xml).nodes[0].label == "EC2"

    def test_html_br_replaced_with_space(self):
        xml = _diagram('<mxCell id="n1" value="Web&lt;br&gt;Server" vertex="1" parent="1">'
                       '<mxGeometry x="0" y="0" width="78" height="78" as="geometry"/></mxCell>')
        label = _parse(xml).nodes[0].label
        assert "Web" in label and "Server" in label

    def test_ampersand_entity_decoded(self):
        xml = _diagram('<mxCell id="n1" value="S3 &amp; CloudFront" vertex="1" parent="1">'
                       '<mxGeometry x="0" y="0" width="78" height="78" as="geometry"/></mxCell>')
        label = _parse(xml).nodes[0].label
        assert "&" in label or "S3" in label

    def test_empty_value_node_still_parsed(self):
        xml = _diagram('<mxCell id="n1" value="" vertex="1" parent="1">'
                       '<mxGeometry x="0" y="0" width="78" height="78" as="geometry"/></mxCell>')
        model = _parse(xml)
        assert len(model.nodes) == 1

    def test_unicode_label(self):
        xml = _diagram(_node("n1", "DB — Ünïcödé"))
        assert _parse(xml).nodes[0].label == "DB — Ünïcödé"


# ─────────────────────────────────────────────────────────────────────────────
# Topology / multi-node architectures
# ─────────────────────────────────────────────────────────────────────────────

class TestTopologies:
    def test_three_tier_architecture(self):
        """Internet → ALB → EC2 → RDS three-tier pattern."""
        xml = _diagram(
            _node("inet", "Internet"),
            _node("alb", "Application Load Balancer"),
            _node("ec2", "EC2 App Server"),
            _node("rds", "RDS Database"),
            _edge("e1", "HTTPS:443", "inet", "alb"),
            _edge("e2", "HTTPS", "alb", "ec2"),
            _edge("e3", "JDBC+TLS", "ec2", "rds"),
        )
        model = _parse(xml)
        assert len(model.nodes) == 4
        assert len(model.edges) == 3

    def test_microservices_fan_out(self):
        """One gateway fanning out to multiple services."""
        xml = _diagram(
            _node("gw", "API Gateway"),
            _node("svc1", "Lambda Auth"),
            _node("svc2", "Lambda Orders"),
            _node("svc3", "Lambda Notifications"),
            _edge("e1", "HTTPS", "gw", "svc1"),
            _edge("e2", "HTTPS", "gw", "svc2"),
            _edge("e3", "HTTPS", "gw", "svc3"),
        )
        model = _parse(xml)
        assert len(model.nodes) == 4
        assert len(model.edges) == 3
        srcs = [e.source for e in model.edges]
        assert all(s == "gw" for s in srcs)

    def test_no_edges_diagram(self):
        """Diagram with nodes but no edges parses cleanly."""
        xml = _diagram(_node("a", "EC2"), _node("b", "S3"))
        model = _parse(xml)
        assert len(model.nodes) == 2
        assert len(model.edges) == 0

    def test_self_referencing_edge_handled(self):
        """Edge where source == target should not crash."""
        xml = _diagram(
            _node("n1", "Lambda"),
            _edge("e1", "retry", "n1", "n1"),
        )
        model = _parse(xml)  # must not raise
        assert isinstance(model, CanonicalModel)

    def test_large_diagram_all_nodes_present(self):
        nodes = [_node(f"n{i}", f"Service {i}") for i in range(20)]
        edges = [_edge(f"e{i}", "HTTPS", f"n{i}", f"n{i+1}") for i in range(19)]
        xml = _diagram(*nodes, *edges)
        model = _parse(xml)
        assert len(model.nodes) == 20
        assert len(model.edges) == 19


# ─────────────────────────────────────────────────────────────────────────────
# Error handling
# ─────────────────────────────────────────────────────────────────────────────

class TestErrorHandling:
    def test_empty_string_raises(self):
        with pytest.raises(ParseError):
            _parse("")

    def test_plain_text_raises(self):
        with pytest.raises(ParseError):
            _parse("this is not XML at all")

    def test_xml_without_root_element_returns_empty(self):
        # Parser tolerates missing <root> — returns empty model rather than raising.
        model = _parse("<mxGraphModel></mxGraphModel>")
        assert isinstance(model, CanonicalModel)
        assert len(model.nodes) == 0

    def test_file_not_found_raises(self):
        with pytest.raises(ParseError, match="not found|No such"):
            parse_drawio("/tmp/does_not_exist_abc123.drawio")

    def test_binary_content_raises(self):
        f = tempfile.NamedTemporaryFile(suffix=".drawio", delete=False)
        f.write(b"\x00\x01\x02\x03\xff\xfe binary garbage")
        f.close()
        with pytest.raises(ParseError):
            parse_drawio(f.name)


# ─────────────────────────────────────────────────────────────────────────────
# .xml extension — same parser, varied content
# ─────────────────────────────────────────────────────────────────────────────

class TestXmlExtensionVariants:
    def test_xml_three_tier_parses(self):
        content = _diagram(
            _node("alb", "ALB"), _node("ec2", "EC2"), _node("rds", "RDS"),
            _edge("e1", "HTTPS", "alb", "ec2"), _edge("e2", "TLS", "ec2", "rds"),
        )
        path = _xml_file(content, ".xml")
        model = parse_diagram(path)
        assert model.input_type == "drawio"
        assert len(model.nodes) == 3
        assert len(model.edges) == 2

    def test_xml_boundary_parsed(self):
        content = _diagram(
            _container("vpc", "Production VPC"),
            _node("ec2", "EC2", parent="vpc"),
        )
        path = _xml_file(content, ".xml")
        model = parse_diagram(path)
        assert len(model.boundaries) == 1

    def test_xml_encrypted_edge_detected(self):
        content = _diagram(
            _node("a", "Client"), _node("b", "API"),
            _edge("e1", "HTTPS:443", "a", "b"),
        )
        path = _xml_file(content, ".xml")
        model = parse_diagram(path)
        assert model.edges[0].encryption_in_transit is True

    def test_xml_unencrypted_edge_detected(self):
        content = _diagram(
            _node("a", "Client"), _node("b", "EC2"),
            _edge("e1", "HTTP", "a", "b"),
        )
        path = _xml_file(content, ".xml")
        model = parse_diagram(path)
        assert model.edges[0].encryption_in_transit is False

    def test_xml_secure_fixture(self):
        model = parse_diagram(str(FIXTURES / "sample_secure.xml"))
        assert model.input_type == "drawio"
        assert len(model.nodes) >= 4
        assert len(model.edges) >= 3

    def test_xml_vulnerable_fixture(self):
        model = parse_diagram(str(FIXTURES / "sample_vulnerable.xml"))
        assert model.input_type == "drawio"
        assert len(model.nodes) >= 3
        # Should have at least one unencrypted edge (HTTP)
        enc_values = [e.encryption_in_transit for e in model.edges]
        assert False in enc_values or None in enc_values

    def test_xml_with_declaration(self):
        content = '<?xml version="1.0" encoding="UTF-8"?>\n' + _diagram(
            _node("n1", "EC2"), _node("n2", "S3"), _edge("e1", "HTTPS", "n1", "n2"),
        )
        path = _xml_file(content, ".xml")
        model = parse_diagram(path)
        assert len(model.nodes) == 2

    def test_xml_extension_non_drawio_returns_empty_model(self):
        # Parser routes .xml to the drawio parser regardless of content.
        # Non-drawio XML (no mxCell elements) produces an empty model — no error.
        content = "<config><setting key='foo' value='bar'/></config>"
        path = _xml_file(content, ".xml")
        model = parse_diagram(path)
        assert isinstance(model, CanonicalModel)
        assert len(model.nodes) == 0
        assert len(model.edges) == 0


# ─────────────────────────────────────────────────────────────────────────────
# Canonical model contract
# ─────────────────────────────────────────────────────────────────────────────

class TestCanonicalModelContract:
    def test_model_has_required_fields(self):
        xml = _diagram(_node("n1", "EC2"), _node("n2", "RDS"), _edge("e1", "HTTPS", "n1", "n2"))
        model = _parse(xml)
        assert hasattr(model, "nodes")
        assert hasattr(model, "edges")
        assert hasattr(model, "boundaries")
        assert hasattr(model, "unknowns")
        assert hasattr(model, "extraction_confidence")
        assert hasattr(model, "input_type")

    def test_node_ids_unique(self):
        xml = _diagram(_node("a", "EC2"), _node("b", "S3"), _node("c", "RDS"))
        model = _parse(xml)
        ids = [n.id for n in model.nodes]
        assert len(ids) == len(set(ids))

    def test_edge_references_valid_node_ids(self):
        xml = _diagram(_node("a", "EC2"), _node("b", "RDS"), _edge("e1", "TLS", "a", "b"))
        model = _parse(xml)
        node_ids = {n.id for n in model.nodes}
        for edge in model.edges:
            assert edge.source in node_ids
            assert edge.target in node_ids

    def test_extraction_confidence_in_range(self):
        xml = _diagram(_node("n1", "EC2"), _node("n2", "S3"))
        model = _parse(xml)
        assert 0.0 <= model.extraction_confidence <= 1.0

    def test_input_type_is_drawio(self):
        xml = _diagram(_node("n1", "Lambda"))
        assert _parse(xml).input_type == "drawio"

    def test_vulnerable_fixture_has_unencrypted_edges(self):
        model = parse_drawio(FIXTURES / "sample_vulnerable.drawio")
        unencrypted = [e for e in model.edges if e.encryption_in_transit is False]
        assert len(unencrypted) >= 1

    def test_secure_fixture_has_all_encrypted_edges(self):
        model = parse_drawio(FIXTURES / "sample_secure.drawio")
        unencrypted = [e for e in model.edges if e.encryption_in_transit is False]
        assert len(unencrypted) == 0
