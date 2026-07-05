"""Tests for all supported diagram file types: .drawio, .xml, .jpg, .jpeg, .png."""
from __future__ import annotations

import struct
import tempfile
import textwrap
import zlib
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from parser.canonical.model import CanonicalModel
from common.errors import ParseError
from llm.client import LLMClient
from parser import parse_diagram
from parser.drawio import parse_drawio
from parser.vision import parse_image, _fallback_model

FIXTURES = Path(__file__).parent.parent / "fixtures"

# ---------------------------------------------------------------------------
# Helpers — minimal valid image bytes (no external deps)
# ---------------------------------------------------------------------------

def _make_png(width: int = 1, height: int = 1) -> bytes:
    """Build a minimal valid PNG file in memory."""
    sig = b"\x89PNG\r\n\x1a\n"

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    raw_row = b"\x00" + b"\xff\x00\x00" * width  # filter byte + RGB pixels
    idat = chunk(b"IDAT", zlib.compress(raw_row * height))
    iend = chunk(b"IEND", b"")
    return sig + ihdr + idat + iend


def _make_jpeg() -> bytes:
    """Build a minimal valid JPEG file in memory (single grey pixel)."""
    # Minimal JFIF JPEG — SOI + APP0 + SOF0 + DHT stubs + SOS + EOI
    # Using a pre-built 1x1 white JPEG byte sequence
    return bytes([
        0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00, 0x01,
        0x01, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00, 0xFF, 0xDB, 0x00, 0x43,
        0x00, 0x08, 0x06, 0x06, 0x07, 0x06, 0x05, 0x08, 0x07, 0x07, 0x07, 0x09,
        0x09, 0x08, 0x0A, 0x0C, 0x14, 0x0D, 0x0C, 0x0B, 0x0B, 0x0C, 0x19, 0x12,
        0x13, 0x0F, 0x14, 0x1D, 0x1A, 0x1F, 0x1E, 0x1D, 0x1A, 0x1C, 0x1C, 0x20,
        0x24, 0x2E, 0x27, 0x20, 0x22, 0x2C, 0x23, 0x1C, 0x1C, 0x28, 0x37, 0x29,
        0x2C, 0x30, 0x31, 0x34, 0x34, 0x34, 0x1F, 0x27, 0x39, 0x3D, 0x38, 0x32,
        0x3C, 0x2E, 0x33, 0x34, 0x32, 0xFF, 0xC0, 0x00, 0x0B, 0x08, 0x00, 0x01,
        0x00, 0x01, 0x01, 0x01, 0x11, 0x00, 0xFF, 0xC4, 0x00, 0x1F, 0x00, 0x00,
        0x01, 0x05, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00,
        0x00, 0x00, 0x00, 0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08,
        0x09, 0x0A, 0x0B, 0xFF, 0xC4, 0x00, 0xB5, 0x10, 0x00, 0x02, 0x01, 0x03,
        0x03, 0x02, 0x04, 0x03, 0x05, 0x05, 0x04, 0x04, 0x00, 0x00, 0x01, 0x7D,
        0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06,
        0x13, 0x51, 0x61, 0x07, 0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xA1, 0x08,
        0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1, 0xF0, 0x24, 0x33, 0x62, 0x72,
        0x82, 0x09, 0x0A, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x25, 0x26, 0x27, 0x28,
        0x29, 0x2A, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3A, 0x43, 0x44, 0x45,
        0x46, 0x47, 0x48, 0x49, 0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59,
        0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x73, 0x74, 0x75,
        0x76, 0x77, 0x78, 0x79, 0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
        0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3,
        0xA4, 0xA5, 0xA6, 0xA7, 0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6,
        0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9,
        0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE1, 0xE2,
        0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA, 0xF1, 0xF2, 0xF3, 0xF4,
        0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA, 0xFF, 0xDA, 0x00, 0x08, 0x01, 0x01,
        0x00, 0x00, 0x3F, 0x00, 0xFB, 0xD2, 0x8A, 0x28, 0x03, 0xFF, 0xD9,
    ])


_MINIMAL_DRAWIO_XML = textwrap.dedent("""\
    <mxGraphModel><root>
      <mxCell id="0"/><mxCell id="1" parent="0"/>
      <mxCell id="ec2" value="EC2 Instance" vertex="1" parent="1">
        <mxGeometry x="0" y="0" width="78" height="78" as="geometry"/>
      </mxCell>
      <mxCell id="rds" value="RDS Database" vertex="1" parent="1">
        <mxGeometry x="200" y="0" width="78" height="78" as="geometry"/>
      </mxCell>
      <mxCell id="e1" value="JDBC" edge="1" source="ec2" target="rds" parent="1">
        <mxGeometry relative="1" as="geometry"/>
      </mxCell>
    </root></mxGraphModel>
""")

_LLM_VISION_RESPONSE = """{
  "nodes": [
    {
      "id": "alb-1",
      "label": "Application Load Balancer",
      "type": "network",
      "aws_service": "alb",
      "encryption_at_rest": null,
      "public_exposure": true,
      "multi_az": true,
      "data_classification_handled": null,
      "region": "us-east-1",
      "extraction_confidence": 0.95
    },
    {
      "id": "ec2-1",
      "label": "EC2 Web Server",
      "type": "compute",
      "aws_service": "ec2",
      "encryption_at_rest": null,
      "public_exposure": false,
      "multi_az": null,
      "data_classification_handled": null,
      "region": "us-east-1",
      "extraction_confidence": 0.9
    },
    {
      "id": "rds-1",
      "label": "RDS PostgreSQL",
      "type": "datastore",
      "aws_service": "rds",
      "encryption_at_rest": true,
      "public_exposure": false,
      "multi_az": true,
      "data_classification_handled": null,
      "region": "us-east-1",
      "extraction_confidence": 0.88
    }
  ],
  "edges": [
    {
      "id": "e-alb-ec2",
      "source": "alb-1",
      "target": "ec2-1",
      "protocol": "HTTPS",
      "port": 443,
      "encryption_in_transit": true,
      "is_egress_to_internet": false
    },
    {
      "id": "e-ec2-rds",
      "source": "ec2-1",
      "target": "rds-1",
      "protocol": "TCP",
      "port": 5432,
      "encryption_in_transit": true,
      "is_egress_to_internet": false
    }
  ],
  "boundaries": [
    {
      "id": "vpc-1",
      "label": "Production VPC",
      "type": "vpc",
      "contains": ["ec2-1", "rds-1"]
    }
  ]
}"""


# ---------------------------------------------------------------------------
# Helper: write bytes to a temp file with the given suffix
# ---------------------------------------------------------------------------

def _tmp_file(content: bytes, suffix: str) -> str:
    f = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    f.write(content)
    f.flush()
    f.close()
    return f.name


# ---------------------------------------------------------------------------
# draw.io (.drawio) tests
# ---------------------------------------------------------------------------

class TestDrawioParser:
    def test_drawio_extension_routes_to_drawio_parser(self):
        path = _tmp_file(_MINIMAL_DRAWIO_XML.encode(), ".drawio")
        model = parse_diagram(path)
        assert isinstance(model, CanonicalModel)
        assert model.input_type == "drawio"

    def test_drawio_parses_nodes_and_edges(self):
        path = _tmp_file(_MINIMAL_DRAWIO_XML.encode(), ".drawio")
        model = parse_diagram(path)
        assert len(model.nodes) == 2
        assert len(model.edges) == 1

    def test_drawio_node_labels_extracted(self):
        path = _tmp_file(_MINIMAL_DRAWIO_XML.encode(), ".drawio")
        model = parse_diagram(path)
        labels = {n.label for n in model.nodes}
        assert "EC2 Instance" in labels
        assert "RDS Database" in labels

    def test_drawio_fixture_vulnerable(self):
        model = parse_diagram(str(FIXTURES / "sample_vulnerable.drawio"))
        assert model.input_type == "drawio"
        assert len(model.nodes) >= 3
        assert len(model.edges) >= 2

    def test_drawio_fixture_secure(self):
        model = parse_diagram(str(FIXTURES / "sample_secure.drawio"))
        assert len(model.nodes) >= 4

    def test_drawio_missing_file_raises(self):
        with pytest.raises(ParseError):
            parse_diagram("/nonexistent/diagram.drawio")


# ---------------------------------------------------------------------------
# XML (.xml) tests  — same parser, different extension
# ---------------------------------------------------------------------------

class TestXmlParser:
    def test_xml_extension_routes_to_drawio_parser(self):
        path = _tmp_file(_MINIMAL_DRAWIO_XML.encode(), ".xml")
        model = parse_diagram(path)
        assert isinstance(model, CanonicalModel)
        assert model.input_type == "drawio"

    def test_xml_parses_correctly(self):
        path = _tmp_file(_MINIMAL_DRAWIO_XML.encode(), ".xml")
        model = parse_diagram(path)
        assert len(model.nodes) == 2
        assert len(model.edges) == 1

    def test_xml_invalid_content_raises(self):
        path = _tmp_file(b"not xml at all <<<", ".xml")
        with pytest.raises(ParseError):
            parse_diagram(path)

    def test_xml_missing_file_raises(self):
        with pytest.raises(ParseError):
            parse_diagram("/nonexistent/diagram.xml")


# ---------------------------------------------------------------------------
# PNG (.png) tests
# ---------------------------------------------------------------------------

class TestPngParser:
    def test_png_extension_routes_to_vision_parser_with_mock(self):
        path = _tmp_file(_make_png(), ".png")
        mock_client = LLMClient.create_mock(response=_LLM_VISION_RESPONSE)
        model = parse_diagram(path, llm_client=mock_client)
        assert isinstance(model, CanonicalModel)
        assert model.input_type == "image"

    def test_png_extracts_nodes_from_llm_response(self):
        path = _tmp_file(_make_png(), ".png")
        mock_client = LLMClient.create_mock(response=_LLM_VISION_RESPONSE)
        model = parse_diagram(path, llm_client=mock_client)
        assert len(model.nodes) == 3
        labels = {n.label for n in model.nodes}
        assert "EC2 Web Server" in labels
        assert "RDS PostgreSQL" in labels

    def test_png_extracts_edges_from_llm_response(self):
        path = _tmp_file(_make_png(), ".png")
        mock_client = LLMClient.create_mock(response=_LLM_VISION_RESPONSE)
        model = parse_diagram(path, llm_client=mock_client)
        assert len(model.edges) == 2
        assert all(e.encryption_in_transit is True for e in model.edges)

    def test_png_extracts_boundaries_from_llm_response(self):
        path = _tmp_file(_make_png(), ".png")
        mock_client = LLMClient.create_mock(response=_LLM_VISION_RESPONSE)
        model = parse_diagram(path, llm_client=mock_client)
        assert len(model.boundaries) == 1
        assert model.boundaries[0].type == "vpc"

    def test_png_no_api_key_returns_fallback_model(self):
        path = _tmp_file(_make_png(), ".png")
        with patch.dict("os.environ", {}, clear=True):
            # No API key and no llm_client → fallback
            model = parse_image(str(path))
        assert model.input_type == "image"
        assert len(model.unknowns) >= 1
        assert model.extraction_confidence == 0.0

    def test_png_mock_returns_empty_list_falls_back(self):
        """Mock returning '[]' (not a dict) must not crash — uses fallback model."""
        path = _tmp_file(_make_png(), ".png")
        mock_client = LLMClient.create_mock(response="[]")
        model = parse_image(str(path), llm_client=mock_client)
        assert model.input_type == "image"
        assert model.extraction_confidence == 0.0

    def test_png_mock_returns_invalid_json_raises(self):
        path = _tmp_file(_make_png(), ".png")
        mock_client = LLMClient.create_mock(response="not json {{{")
        with pytest.raises(ParseError, match="non-JSON"):
            parse_image(str(path), llm_client=mock_client)

    def test_png_missing_file_raises(self):
        with pytest.raises(ParseError):
            parse_image("/nonexistent/diagram.png")

    def test_png_unknown_attributes_flagged(self):
        path = _tmp_file(_make_png(), ".png")
        mock_client = LLMClient.create_mock(response=_LLM_VISION_RESPONSE)
        model = parse_diagram(path, llm_client=mock_client)
        unknown_attrs = {u["attribute"] for u in model.unknowns}
        # ALB and EC2 have null encryption_at_rest → should be flagged
        assert "encryption_at_rest" in unknown_attrs

    def test_png_extraction_confidence_computed(self):
        path = _tmp_file(_make_png(), ".png")
        mock_client = LLMClient.create_mock(response=_LLM_VISION_RESPONSE)
        model = parse_diagram(path, llm_client=mock_client)
        assert 0.0 < model.extraction_confidence <= 1.0


# ---------------------------------------------------------------------------
# JPEG (.jpg / .jpeg) tests
# ---------------------------------------------------------------------------

class TestJpegParser:
    def test_jpg_extension_routes_to_vision_parser(self):
        path = _tmp_file(_make_jpeg(), ".jpg")
        mock_client = LLMClient.create_mock(response=_LLM_VISION_RESPONSE)
        model = parse_diagram(path, llm_client=mock_client)
        assert isinstance(model, CanonicalModel)
        assert model.input_type == "image"

    def test_jpeg_extension_routes_to_vision_parser(self):
        path = _tmp_file(_make_jpeg(), ".jpeg")
        mock_client = LLMClient.create_mock(response=_LLM_VISION_RESPONSE)
        model = parse_diagram(path, llm_client=mock_client)
        assert model.input_type == "image"

    def test_jpg_parses_same_as_png(self):
        png_path = _tmp_file(_make_png(), ".png")
        jpg_path = _tmp_file(_make_jpeg(), ".jpg")
        mock_client = LLMClient.create_mock(response=_LLM_VISION_RESPONSE)
        png_model = parse_diagram(png_path, llm_client=mock_client)
        jpg_model = parse_diagram(jpg_path, llm_client=mock_client)
        assert len(png_model.nodes) == len(jpg_model.nodes)
        assert len(png_model.edges) == len(jpg_model.edges)

    def test_jpg_no_api_key_returns_fallback(self):
        path = _tmp_file(_make_jpeg(), ".jpg")
        with patch.dict("os.environ", {}, clear=True):
            model = parse_image(str(path))
        assert model.extraction_confidence == 0.0
        assert any("UNKNOWN" in str(u.get("value", "")) for u in model.unknowns)

    def test_jpeg_mock_empty_list_falls_back(self):
        path = _tmp_file(_make_jpeg(), ".jpeg")
        mock_client = LLMClient.create_mock(response="[]")
        model = parse_image(str(path), llm_client=mock_client)
        assert model.extraction_confidence == 0.0

    def test_jpg_missing_file_raises(self):
        with pytest.raises(ParseError):
            parse_image("/nonexistent/diagram.jpg")

    def test_jpeg_missing_file_raises(self):
        with pytest.raises(ParseError):
            parse_image("/nonexistent/diagram.jpeg")


# ---------------------------------------------------------------------------
# Dispatcher edge cases
# ---------------------------------------------------------------------------

class TestDispatcher:
    def test_unsupported_extension_raises(self):
        with pytest.raises(ParseError, match="Unsupported file type"):
            parse_diagram("/some/diagram.pdf")

    def test_unsupported_extension_svg_raises(self):
        with pytest.raises(ParseError, match="Unsupported file type"):
            parse_diagram("/some/diagram.svg")

    def test_drawio_and_xml_both_accepted(self):
        for ext in (".drawio", ".xml"):
            path = _tmp_file(_MINIMAL_DRAWIO_XML.encode(), ext)
            model = parse_diagram(path)
            assert model.input_type == "drawio"

    def test_all_image_extensions_accepted(self):
        mock_client = LLMClient.create_mock(response=_LLM_VISION_RESPONSE)
        for ext, data in [(".png", _make_png()), (".jpg", _make_jpeg()), (".jpeg", _make_jpeg())]:
            path = _tmp_file(data, ext)
            model = parse_diagram(path, llm_client=mock_client)
            assert model.input_type == "image", f"Failed for {ext}"
