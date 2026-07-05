"""draw.io XML parser → CanonicalModel.

Parses the mxGraphModel XML format used by draw.io / diagrams.net.
Vertex cells become Nodes, edge cells become Edges.
Container cells (with children) become Boundaries.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from parser.canonical.model import Boundary, CanonicalModel, Edge, Node
from common.errors import ParseError
from ontology.aws_services import classify_node


def _strip_html(text: str) -> str:
    """Remove HTML tags from draw.io label values."""
    return re.sub(r"<[^>]+>", "", text).strip()


def _parse_port(style: str) -> Optional[int]:
    """Extract port number from style string if present."""
    m = re.search(r"port=(\d+)", style, re.I)
    if m:
        return int(m.group(1))
    return None


def _parse_protocol(label: str, style: str) -> Optional[str]:
    """Guess protocol from label or style."""
    combined = (label + " " + style).lower()
    for proto in ("https", "http", "tls", "ssl", "jdbc", "amqp", "mqtt", "grpc", "tcp", "udp"):
        if proto in combined:
            return proto
    return None


def _is_encrypted_in_transit(label: str, style: str) -> Optional[bool]:
    """Infer encryption-in-transit from label/style keywords."""
    combined = (label + " " + style).lower()
    if any(k in combined for k in ("https", "tls", "ssl", "encrypted")):
        return True
    if any(k in combined for k in ("http", "unencrypted", "plaintext", "plain")):
        return False
    return None  # UNKNOWN


def _is_internet_node(label: str, style: str) -> bool:
    """Heuristic: is this cell the "internet" / external user node?"""
    combined = (label + " " + style).lower()
    internet_keywords = ("internet", "user", "client", "browser", "external", "www", "igw")
    return any(k in combined for k in internet_keywords)


def _infer_public_exposure(label: str, style: str) -> Optional[bool]:
    """Infer public_exposure from label hints."""
    combined = label.lower()
    if "public" in combined:
        return True
    if "private" in combined:
        return False
    return None  # UNKNOWN


def _infer_encryption_at_rest(label: str, style: str) -> Optional[bool]:
    """Infer encryption_at_rest from label hints."""
    combined = label.lower()
    if "unencrypted" in combined or "no-encrypt" in combined:
        return False
    if "encrypted" in combined or "kms" in combined:
        return True
    return None  # UNKNOWN


class DrawIOParser:
    """Parses a draw.io .drawio (XML) file into a CanonicalModel."""

    def parse_file(self, path: str | Path) -> CanonicalModel:
        """Parse a draw.io file from disk."""
        path = Path(path)
        if not path.exists():
            raise ParseError(f"draw.io file not found: {path}")
        try:
            tree = ET.parse(str(path))
        except ET.ParseError as exc:
            raise ParseError(f"XML parse error in {path}: {exc}") from exc
        return self._parse_tree(tree.getroot())

    def parse_string(self, xml_content: str) -> CanonicalModel:
        """Parse draw.io XML from a string."""
        try:
            root = ET.fromstring(xml_content)
        except ET.ParseError as exc:
            raise ParseError(f"XML parse error: {exc}") from exc
        return self._parse_tree(root)

    def _parse_tree(self, root: ET.Element) -> CanonicalModel:
        """Walk the mxGraphModel tree and build a CanonicalModel."""
        model = CanonicalModel(input_type="drawio")

        # Find the <root> element
        graph_root = root.find(".//root")
        if graph_root is None:
            # Maybe the element IS the root
            graph_root = root

        cells = graph_root.findall("mxCell")

        # First pass: collect all cells
        vertices: Dict[str, ET.Element] = {}
        edges_raw: List[ET.Element] = {}  # type: ignore[assignment]
        edges_raw_list: List[ET.Element] = []
        parent_children: Dict[str, List[str]] = {}  # parent_id → [child_ids]

        for cell in cells:
            cell_id = cell.get("id", "")
            if cell_id in ("0", "1"):
                continue  # skip draw.io root pseudo-cells

            is_edge = cell.get("edge") == "1"
            is_vertex = cell.get("vertex") == "1"
            parent_id = cell.get("parent", "")

            if is_edge:
                edges_raw_list.append(cell)
            elif is_vertex:
                vertices[cell_id] = cell
                if parent_id and parent_id not in ("0", "1"):
                    parent_children.setdefault(parent_id, []).append(cell_id)

        # Identify containers (parents that contain other vertices)
        container_ids: Set[str] = set(parent_children.keys())

        # Second pass: build Nodes and Boundaries
        for cell_id, cell in vertices.items():
            label = _strip_html(cell.get("value", "") or "")
            style = cell.get("style", "") or ""

            if cell_id in container_ids:
                # Treat as a Boundary
                btype = self._infer_boundary_type(label, style)
                boundary = Boundary(
                    id=cell_id,
                    label=label or f"boundary-{cell_id}",
                    type=btype,
                    contains=parent_children.get(cell_id, []),
                )
                model.boundaries.append(boundary)
            else:
                # Treat as a Node
                node = self._build_node(cell_id, label, style, model)
                model.nodes.append(node)

        # Build node index for edge resolution
        model.build_index()

        # Third pass: build Edges
        node_ids = {n.id for n in model.nodes}
        # Also collect boundary ids
        boundary_ids = {b.id for b in model.boundaries}

        for cell in edges_raw_list:
            edge = self._build_edge(cell, node_ids, boundary_ids, model)
            if edge is not None:
                model.edges.append(edge)

        # Compute overall extraction confidence
        total = len(model.nodes)
        if total > 0:
            avg_conf = sum(n.extraction_confidence for n in model.nodes) / total
            model.extraction_confidence = round(avg_conf, 3)

        # Rebuild index with final state
        model.build_index()
        return model

    def _infer_boundary_type(self, label: str, style: str) -> str:
        combined = (label + " " + style).lower()
        if "subnet" in combined:
            return "subnet"
        if "security.group" in combined or "sg" in combined or "securitygroup" in combined:
            return "security_group"
        if "account" in combined:
            return "account"
        if "region" in combined:
            return "region"
        return "vpc"

    def _build_node(
        self, cell_id: str, label: str, style: str, model: CanonicalModel
    ) -> Node:
        node_type, aws_service = classify_node(label, style)
        confidence = 1.0

        if node_type == "unknown":
            confidence = 0.5
            model.add_unknown(cell_id, "type", "ontology")

        public_exposure = _infer_public_exposure(label, style)
        if public_exposure is None and node_type in ("datastore", "storage"):
            model.add_unknown(cell_id, "public_exposure", "label_inference")

        encryption_at_rest = _infer_encryption_at_rest(label, style)
        if encryption_at_rest is None and node_type in ("datastore", "storage"):
            model.add_unknown(cell_id, "encryption_at_rest", "label_inference")

        return Node(
            id=cell_id,
            label=label or f"node-{cell_id}",
            type=node_type,
            aws_service=aws_service,
            public_exposure=public_exposure,
            encryption_at_rest=encryption_at_rest,
            extraction_confidence=confidence,
        )

    def _build_edge(
        self,
        cell: ET.Element,
        node_ids: Set[str],
        boundary_ids: Set[str],
        model: CanonicalModel,
    ) -> Optional[Edge]:
        cell_id = cell.get("id", "")
        source_id = cell.get("source", "")
        target_id = cell.get("target", "")
        label = _strip_html(cell.get("value", "") or "")
        style = cell.get("style", "") or ""

        # Skip edges without both endpoints
        if not source_id or not target_id:
            return None

        # Resolve source/target — must be actual nodes (not boundaries for P0)
        if source_id not in node_ids and source_id not in boundary_ids:
            return None
        if target_id not in node_ids and target_id not in boundary_ids:
            return None

        # Determine if source or target is an internet/external node
        source_node = model.get_node(source_id)
        target_node = model.get_node(target_id)

        is_egress = False
        if source_node and _is_internet_node(source_node.label, ""):
            is_egress = True
        if target_node and _is_internet_node(target_node.label, ""):
            is_egress = True

        enc_transit = _is_encrypted_in_transit(label, style)
        protocol = _parse_protocol(label, style)
        port = _parse_port(style)

        return Edge(
            id=cell_id or f"edge-{source_id}-{target_id}",
            source=source_id,
            target=target_id,
            protocol=protocol,
            port=port,
            encryption_in_transit=enc_transit,
            is_egress_to_internet=is_egress,
        )


def parse_drawio(path: str | Path) -> CanonicalModel:
    """Convenience function: parse a draw.io file and return a CanonicalModel."""
    return DrawIOParser().parse_file(path)
