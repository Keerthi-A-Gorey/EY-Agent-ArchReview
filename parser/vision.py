"""Vision parser — extracts a CanonicalModel from a JPEG/PNG architecture diagram.

Uses the offline custom vision model (CV + OCR) from parser.custom_vision.
Falls back to the Anthropic LLM vision path if ANTHROPIC_API_KEY is set and the
custom model returns no nodes.
"""
from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path
from typing import Optional

from parser.canonical.model import Boundary, CanonicalModel, Edge, Node
from common.errors import ParseError
from ontology.aws_services import classify_node

logger = logging.getLogger(__name__)


def _run_custom_model(image_path: str) -> dict:
    """Call the offline custom vision model. Returns raw graph dict."""
    try:
        from parser.custom_vision.vision import parse_diagram as custom_parse
        return custom_parse(image_path, provider="aws")
    except Exception as exc:
        raise ParseError(f"Custom vision model failed: {exc}") from exc


def _custom_graph_to_canonical(graph: dict, source_path: str) -> CanonicalModel:
    """Convert the custom model's graph dict into ArchGuard's CanonicalModel."""
    nodes: list[Node] = []
    edges: list[Edge] = []
    boundaries: list[Boundary] = []
    unknowns: list[dict] = []
    node_ids: set[str] = set()

    for raw in graph.get("nodes", []):
        nid = str(raw.get("id", uuid.uuid4().hex[:8]))
        label = raw.get("label") or "Unlabelled"
        aws_service = raw.get("aws_service", "UNKNOWN")
        if aws_service == "UNKNOWN":
            aws_service = None
        node_type = raw.get("type", "unknown")
        confidence = float(raw.get("confidence", 0.5))

        # Map custom model field names to canonical ones
        enc_at_rest = raw.get("encryption_at_rest", "UNKNOWN")
        enc_at_rest = None if enc_at_rest == "UNKNOWN" else enc_at_rest
        public_exp = raw.get("public_exposure", "UNKNOWN")
        public_exp = None if public_exp == "UNKNOWN" else public_exp

        node = Node(
            id=nid,
            label=label,
            type=node_type,
            aws_service=aws_service,
            encryption_at_rest=enc_at_rest,
            public_exposure=public_exp,
            extraction_confidence=confidence,
        )
        nodes.append(node)
        node_ids.add(nid)

        for attr in ("encryption_at_rest", "public_exposure"):
            if getattr(node, attr) is None:
                unknowns.append({
                    "component_id": nid,
                    "attribute": attr,
                    "value": "UNKNOWN",
                    "source": "inferred" if confidence >= 0.5 else "missing",
                })

    for raw_e in graph.get("edges", []):
        src = str(raw_e.get("source", ""))
        tgt = str(raw_e.get("target", ""))
        if src not in node_ids or tgt not in node_ids:
            continue
        eid = f"e-{src}-{tgt}"
        confidence = float(raw_e.get("confidence", 0.8))
        edge = Edge(
            id=eid,
            source=src,
            target=tgt,
            encryption_in_transit=None,  # custom model doesn't classify this yet
            is_egress_to_internet=False,
        )
        edges.append(edge)
        unknowns.append({
            "component_id": eid,
            "attribute": "encryption_in_transit",
            "value": "UNKNOWN",
            "source": "inferred",
        })

    for raw_b in graph.get("boundaries", []):
        bid = str(raw_b.get("id", uuid.uuid4().hex[:8]))
        contains = [n for n in raw_b.get("nodes", []) if n in node_ids]
        boundaries.append(Boundary(
            id=bid,
            label=raw_b.get("label", "Boundary"),
            type=raw_b.get("type", "vpc"),
            contains=contains,
        ))

    overall_conf = (
        sum(n.extraction_confidence for n in nodes) / len(nodes) if nodes else 0.0
    )

    logger.info(
        "Custom vision: extracted %d nodes, %d edges, %d boundaries from %s (conf=%.2f)",
        len(nodes), len(edges), len(boundaries), Path(source_path).name, overall_conf,
    )
    return CanonicalModel(
        nodes=nodes,
        edges=edges,
        boundaries=boundaries,
        unknowns=unknowns,
        extraction_confidence=overall_conf,
        input_type="image",
    )

_SYSTEM_PROMPT = """\
You are an expert AWS solutions architect and diagram analyst. \
Your job is to extract a structured representation of an AWS architecture diagram. \
Return ONLY valid JSON — no prose, no markdown fences."""

_EXTRACTION_PROMPT = """\
Analyse this AWS architecture diagram carefully. Extract all components and connections.

Return a JSON object with this exact shape:
{
  "nodes": [
    {
      "id": "<short-unique-id>",
      "label": "<text label visible in diagram>",
      "type": "<compute|storage|datastore|network|identity|queue|external|managed-service>",
      "aws_service": "<rds|ec2|s3|lambda|alb|apigw|dynamodb|sqs|sns|cloudfront|elasticache|ecs|eks|igw|nat|vpc|subnet|sg|iam|kms|secrets-manager|waf|shield|route53|null>",
      "encryption_at_rest": <true|false|null>,
      "public_exposure": <true|false|null>,
      "multi_az": <true|false|null>,
      "data_classification_handled": "<PII|sensitive|public|null>",
      "region": "<region string or null>",
      "extraction_confidence": <0.0-1.0>
    }
  ],
  "edges": [
    {
      "id": "<short-unique-id>",
      "source": "<source node id>",
      "target": "<target node id>",
      "protocol": "<HTTPS|HTTP|TCP|TLS|gRPC|null>",
      "port": <port number or null>,
      "encryption_in_transit": <true|false|null>,
      "is_egress_to_internet": <true|false>
    }
  ],
  "boundaries": [
    {
      "id": "<short-unique-id>",
      "label": "<VPC name / subnet name / etc.>",
      "type": "<vpc|subnet|security_group|account|region>",
      "contains": ["<node id>", ...]
    }
  ]
}

Rules:
- Use null for any attribute you cannot determine from the diagram.
- Set public_exposure=true for any component directly reachable from the internet.
- Set encryption_in_transit=false for HTTP (not HTTPS) connections.
- Set encryption_at_rest=false only if the diagram explicitly shows it is OFF.
- If a database or storage is in a public subnet or has a direct internet connection, set public_exposure=true.
- extraction_confidence: 1.0 = clearly labelled, 0.5 = inferred, 0.2 = guessed.
- Every edge source and target must reference a node id you defined above.
"""


def parse_image(image_path: str, llm_client: Optional[object] = None) -> CanonicalModel:  # noqa: C901
    """Parse a JPEG/PNG architecture diagram into a CanonicalModel.

    Args:
        image_path: Absolute or relative path to a .jpg/.jpeg/.png file.
        llm_client: An LLMClient instance. If None, one is created from env.

    Returns:
        A CanonicalModel. Low-confidence extractions are flagged as unknowns.

    Raises:
        ParseError: If the file is missing or the LLM response cannot be parsed.
    """
    path = Path(image_path)
    if not path.exists():
        raise ParseError(f"Image file not found: {image_path}")

    suffix = path.suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png"}:
        raise ParseError(f"Unsupported image type: {suffix}. Expected .jpg/.jpeg/.png")

    # ── Step 1: try the offline custom vision model (no API key needed) ──────
    try:
        graph = _run_custom_model(str(path))
        if graph.get("nodes"):
            logger.info("Custom vision model succeeded — using its output.")
            return _custom_graph_to_canonical(graph, str(path))
        else:
            logger.warning("Custom vision model returned no nodes — falling through to LLM.")
    except ParseError as exc:
        logger.warning("Custom vision model failed (%s) — falling through to LLM.", exc)

    # ── Step 2: LLM fallback (requires ANTHROPIC_API_KEY) ────────────────────
    if llm_client is None:
        from llm.client import LLMClient
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key:
            logger.warning(
                "Custom model returned no nodes and ANTHROPIC_API_KEY not set. "
                "Returning minimal fallback model."
            )
            return _fallback_model(image_path)
        llm_client = LLMClient(api_key=api_key)

    # Skip LLM if it's a mock that returns "[]" (test / no-key scenario)
    try:
        raw = llm_client.complete_vision(  # type: ignore[union-attr]
            image_path=str(path),
            prompt=_EXTRACTION_PROMPT,
            max_tokens=3000,
            system=_SYSTEM_PROMPT,
        )
    except Exception as exc:
        raise ParseError(f"Vision model call failed: {exc}") from exc

    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"Vision model returned non-JSON: {exc}\nRaw: {raw[:500]}") from exc

    if not isinstance(data, dict) or not data.get("nodes"):
        logger.warning(
            "Vision parser: LLM returned no architecture data (got %s) — using fallback model",
            type(data).__name__,
        )
        return _fallback_model(image_path)

    return _build_model(data, image_path)


def _build_model(data: dict, source_path: str) -> CanonicalModel:
    """Convert the LLM JSON response into a CanonicalModel."""
    nodes: list[Node] = []
    edges: list[Edge] = []
    boundaries: list[Boundary] = []
    unknowns: list[dict] = []

    node_ids: set[str] = set()

    for raw_node in data.get("nodes", []):
        nid = raw_node.get("id") or f"node-{uuid.uuid4().hex[:8]}"
        label = raw_node.get("label", "Unlabelled")
        _node_type, aws_service = classify_node(label)
        aws_service = raw_node.get("aws_service") or aws_service
        node_type = raw_node.get("type") or _node_type
        confidence = float(raw_node.get("extraction_confidence", 0.8))

        node = Node(
            id=nid,
            label=label,
            type=node_type,
            aws_service=aws_service if aws_service and aws_service != "unknown" else None,
            encryption_at_rest=raw_node.get("encryption_at_rest"),
            public_exposure=raw_node.get("public_exposure"),
            multi_az=raw_node.get("multi_az"),
            data_classification_handled=raw_node.get("data_classification_handled"),
            region=raw_node.get("region"),
            extraction_confidence=confidence,
        )
        nodes.append(node)
        node_ids.add(nid)

        # Flag low-confidence or null-attribute nodes as unknowns
        for attr in ("encryption_at_rest", "public_exposure"):
            if getattr(node, attr) is None:
                unknowns.append({
                    "component_id": nid,
                    "attribute": attr,
                    "value": "UNKNOWN",
                    "source": "inferred" if confidence >= 0.5 else "missing",
                })

    for raw_edge in data.get("edges", []):
        eid = raw_edge.get("id") or f"edge-{uuid.uuid4().hex[:8]}"
        src = raw_edge.get("source", "")
        tgt = raw_edge.get("target", "")
        if src not in node_ids or tgt not in node_ids:
            logger.warning("Vision parser: skipping edge %s — unknown node ref (%s→%s)", eid, src, tgt)
            continue
        edge = Edge(
            id=eid,
            source=src,
            target=tgt,
            protocol=raw_edge.get("protocol"),
            port=raw_edge.get("port"),
            encryption_in_transit=raw_edge.get("encryption_in_transit"),
            is_egress_to_internet=bool(raw_edge.get("is_egress_to_internet", False)),
        )
        edges.append(edge)

        if edge.encryption_in_transit is None:
            unknowns.append({
                "component_id": eid,
                "attribute": "encryption_in_transit",
                "value": "UNKNOWN",
                "source": "inferred",
            })

    for raw_b in data.get("boundaries", []):
        bid = raw_b.get("id") or f"boundary-{uuid.uuid4().hex[:8]}"
        contains = [c for c in raw_b.get("contains", []) if c in node_ids]
        boundaries.append(Boundary(
            id=bid,
            label=raw_b.get("label", "Boundary"),
            type=raw_b.get("type", "vpc"),
            contains=contains,
        ))

    # Overall confidence = mean of node confidences
    overall_conf = (
        sum(n.extraction_confidence for n in nodes) / len(nodes) if nodes else 0.5
    )

    model = CanonicalModel(
        nodes=nodes,
        edges=edges,
        boundaries=boundaries,
        unknowns=unknowns,
        extraction_confidence=overall_conf,
        input_type="image",
    )
    logger.info(
        "Vision parser: extracted %d nodes, %d edges, %d boundaries from %s (conf=%.2f)",
        len(nodes), len(edges), len(boundaries), Path(source_path).name, overall_conf,
    )
    return model


def _fallback_model(image_path: str) -> CanonicalModel:
    """Return a minimal model flagging the entire diagram as UNKNOWN (no API key)."""
    nid = "image-diagram"
    return CanonicalModel(
        nodes=[Node(
            id=nid,
            label=Path(image_path).name,
            type="external",
            extraction_confidence=0.0,
        )],
        edges=[],
        boundaries=[],
        unknowns=[{
            "component_id": nid,
            "attribute": "all",
            "value": "UNKNOWN",
            "source": "missing",
            "reason": "No ANTHROPIC_API_KEY — vision extraction unavailable",
        }],
        extraction_confidence=0.0,
        input_type="image",
    )
