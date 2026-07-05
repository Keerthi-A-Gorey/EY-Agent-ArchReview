"""Canonical representation of an architecture diagram."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class Node:
    """Represents a single component in the architecture."""

    id: str
    label: str
    # compute | storage | datastore | network | identity | queue | external | managed-service
    type: str
    aws_service: Optional[str] = None  # e.g. "rds", "s3", "ec2"
    encryption_at_rest: Optional[bool] = None  # None = UNKNOWN
    public_exposure: Optional[bool] = None
    multi_az: Optional[bool] = None
    iam_role: Optional[str] = None
    data_classification_handled: Optional[str] = None  # "PII"|"sensitive"|"public"
    region: Optional[str] = None
    account: Optional[str] = None
    config: Dict = field(default_factory=dict)
    extraction_confidence: float = 1.0

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "type": self.type,
            "aws_service": self.aws_service,
            "encryption_at_rest": self.encryption_at_rest,
            "public_exposure": self.public_exposure,
            "multi_az": self.multi_az,
            "iam_role": self.iam_role,
            "data_classification_handled": self.data_classification_handled,
            "region": self.region,
            "account": self.account,
            "config": self.config,
            "extraction_confidence": self.extraction_confidence,
        }


@dataclass
class Edge:
    """Represents a data flow or connection between two nodes."""

    id: str
    source: str  # node id
    target: str  # node id
    direction: str = "unidirectional"
    protocol: Optional[str] = None
    port: Optional[int] = None
    encryption_in_transit: Optional[bool] = None
    auth_mechanism: Optional[str] = None
    data_classification: Optional[str] = None
    is_cross_account: bool = False
    is_cross_region: bool = False
    is_egress_to_internet: bool = False

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source": self.source,
            "target": self.target,
            "direction": self.direction,
            "protocol": self.protocol,
            "port": self.port,
            "encryption_in_transit": self.encryption_in_transit,
            "auth_mechanism": self.auth_mechanism,
            "data_classification": self.data_classification,
            "is_cross_account": self.is_cross_account,
            "is_cross_region": self.is_cross_region,
            "is_egress_to_internet": self.is_egress_to_internet,
        }


@dataclass
class Boundary:
    """Represents a logical or network boundary (VPC, subnet, SG, account, region)."""

    id: str
    label: str
    # vpc | subnet | security_group | account | region
    type: str
    contains: List[str] = field(default_factory=list)  # node ids

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "type": self.type,
            "contains": self.contains,
        }


@dataclass
class CanonicalModel:
    """The full parsed and normalised architecture model."""

    nodes: List[Node] = field(default_factory=list)
    edges: List[Edge] = field(default_factory=list)
    boundaries: List[Boundary] = field(default_factory=list)
    # Records for attributes we couldn't determine
    unknowns: List[dict] = field(default_factory=list)  # {component_id, attribute, source}
    extraction_confidence: float = 1.0
    input_type: str = "unknown"

    # Convenience lookups (populated by build_index)
    _node_index: Dict[str, Node] = field(default_factory=dict, repr=False)
    _edge_index: Dict[str, Edge] = field(default_factory=dict, repr=False)

    def build_index(self) -> None:
        """Build O(1) lookup maps after model is populated."""
        self._node_index = {n.id: n for n in self.nodes}
        self._edge_index = {e.id: e for e in self.edges}

    def get_node(self, node_id: str) -> Optional[Node]:
        return self._node_index.get(node_id)

    def get_edge(self, edge_id: str) -> Optional[Edge]:
        return self._edge_index.get(edge_id)

    def nodes_by_type(self, node_type: str) -> List[Node]:
        return [n for n in self.nodes if n.type == node_type]

    def nodes_by_service(self, aws_service: str) -> List[Node]:
        return [n for n in self.nodes if n.aws_service == aws_service]

    def outgoing_edges(self, node_id: str) -> List[Edge]:
        return [e for e in self.edges if e.source == node_id]

    def incoming_edges(self, node_id: str) -> List[Edge]:
        return [e for e in self.edges if e.target == node_id]

    def boundary_for_node(self, node_id: str) -> Optional[Boundary]:
        for b in self.boundaries:
            if node_id in b.contains:
                return b
        return None

    def add_unknown(self, component_id: str, attribute: str, source: str) -> None:
        self.unknowns.append(
            {"component_id": component_id, "attribute": attribute, "source": source}
        )

    def to_dict(self) -> dict:
        return {
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
            "boundaries": [b.to_dict() for b in self.boundaries],
            "unknowns": self.unknowns,
            "extraction_confidence": self.extraction_confidence,
            "input_type": self.input_type,
        }
