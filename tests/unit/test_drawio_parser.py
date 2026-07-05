"""Unit tests for the draw.io XML parser."""
from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from parser.canonical.model import CanonicalModel
from common.errors import ParseError
from parser.drawio import DrawIOParser, parse_drawio

FIXTURES = Path(__file__).parent.parent / "fixtures"


def _parser() -> DrawIOParser:
    return DrawIOParser()


class TestParseString:
    def test_simple_diagram_nodes_and_edges(self):
        xml = textwrap.dedent("""\
            <mxGraphModel>
              <root>
                <mxCell id="0"/>
                <mxCell id="1" parent="0"/>
                <mxCell id="2" value="EC2 Instance" style="shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.ec2;" vertex="1" parent="1">
                  <mxGeometry x="100" y="100" width="78" height="78" as="geometry"/>
                </mxCell>
                <mxCell id="3" value="RDS Database" style="shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.rds;" vertex="1" parent="1">
                  <mxGeometry x="300" y="100" width="78" height="78" as="geometry"/>
                </mxCell>
                <mxCell id="4" value="JDBC" edge="1" source="2" target="3" parent="1">
                  <mxGeometry relative="1" as="geometry"/>
                </mxCell>
              </root>
            </mxGraphModel>
        """)
        model = _parser().parse_string(xml)
        assert len(model.nodes) == 2
        assert len(model.edges) == 1
        assert model.edges[0].source == "2"
        assert model.edges[0].target == "3"
        assert model.input_type == "drawio"

    def test_node_labels_extracted(self):
        xml = textwrap.dedent("""\
            <mxGraphModel><root>
              <mxCell id="0"/><mxCell id="1" parent="0"/>
              <mxCell id="n1" value="My S3 Bucket" vertex="1" parent="1">
                <mxGeometry x="0" y="0" width="78" height="78" as="geometry"/>
              </mxCell>
            </root></mxGraphModel>
        """)
        model = _parser().parse_string(xml)
        assert model.nodes[0].label == "My S3 Bucket"

    def test_html_tags_stripped_from_label(self):
        xml = textwrap.dedent("""\
            <mxGraphModel><root>
              <mxCell id="0"/><mxCell id="1" parent="0"/>
              <mxCell id="n1" value="&lt;b&gt;Web Server&lt;/b&gt;" vertex="1" parent="1">
                <mxGeometry x="0" y="0" width="78" height="78" as="geometry"/>
              </mxCell>
            </root></mxGraphModel>
        """)
        model = _parser().parse_string(xml)
        assert model.nodes[0].label == "Web Server"

    def test_container_becomes_boundary(self):
        xml = textwrap.dedent("""\
            <mxGraphModel><root>
              <mxCell id="0"/><mxCell id="1" parent="0"/>
              <mxCell id="vpc1" value="My VPC" vertex="1" parent="1">
                <mxGeometry x="0" y="0" width="400" height="300" as="geometry"/>
              </mxCell>
              <mxCell id="ec2" value="EC2" vertex="1" parent="vpc1">
                <mxGeometry x="50" y="50" width="78" height="78" as="geometry"/>
              </mxCell>
            </root></mxGraphModel>
        """)
        model = _parser().parse_string(xml)
        assert len(model.boundaries) == 1
        assert "vpc1" == model.boundaries[0].id
        assert "ec2" in model.boundaries[0].contains

    def test_edge_without_endpoints_skipped(self):
        xml = textwrap.dedent("""\
            <mxGraphModel><root>
              <mxCell id="0"/><mxCell id="1" parent="0"/>
              <mxCell id="dangling" value="" edge="1" parent="1">
                <mxGeometry relative="1" as="geometry"/>
              </mxCell>
            </root></mxGraphModel>
        """)
        model = _parser().parse_string(xml)
        assert len(model.edges) == 0

    def test_https_edge_marked_encrypted(self):
        xml = textwrap.dedent("""\
            <mxGraphModel><root>
              <mxCell id="0"/><mxCell id="1" parent="0"/>
              <mxCell id="n1" value="Client" vertex="1" parent="1">
                <mxGeometry x="0" y="0" width="78" height="78" as="geometry"/>
              </mxCell>
              <mxCell id="n2" value="ALB" vertex="1" parent="1">
                <mxGeometry x="200" y="0" width="78" height="78" as="geometry"/>
              </mxCell>
              <mxCell id="e1" value="HTTPS:443" edge="1" source="n1" target="n2" parent="1">
                <mxGeometry relative="1" as="geometry"/>
              </mxCell>
            </root></mxGraphModel>
        """)
        model = _parser().parse_string(xml)
        assert model.edges[0].encryption_in_transit is True

    def test_invalid_xml_raises_parse_error(self):
        with pytest.raises(ParseError):
            _parser().parse_string("<not valid xml><<")


class TestParseFile:
    def test_vulnerable_fixture_parses(self):
        path = FIXTURES / "sample_vulnerable.drawio"
        model = parse_drawio(path)
        assert len(model.nodes) >= 3
        assert len(model.edges) >= 2

    def test_secure_fixture_parses(self):
        path = FIXTURES / "sample_secure.drawio"
        model = parse_drawio(path)
        assert len(model.nodes) >= 4

    def test_nonexistent_file_raises(self):
        with pytest.raises(ParseError):
            parse_drawio("/nonexistent/path/diagram.drawio")


class TestOntologyIntegration:
    def test_rds_label_classified_correctly(self):
        xml = textwrap.dedent("""\
            <mxGraphModel><root>
              <mxCell id="0"/><mxCell id="1" parent="0"/>
              <mxCell id="rds1" value="RDS Database" vertex="1" parent="1">
                <mxGeometry x="0" y="0" width="78" height="78" as="geometry"/>
              </mxCell>
            </root></mxGraphModel>
        """)
        model = _parser().parse_string(xml)
        node = model.nodes[0]
        assert node.type == "datastore"
        assert node.aws_service == "rds"

    def test_s3_label_classified_correctly(self):
        xml = textwrap.dedent("""\
            <mxGraphModel><root>
              <mxCell id="0"/><mxCell id="1" parent="0"/>
              <mxCell id="s31" value="S3 Bucket" vertex="1" parent="1">
                <mxGeometry x="0" y="0" width="78" height="78" as="geometry"/>
              </mxCell>
            </root></mxGraphModel>
        """)
        model = _parser().parse_string(xml)
        node = model.nodes[0]
        assert node.type == "storage"
        assert node.aws_service == "s3"
