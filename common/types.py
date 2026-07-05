"""Shared types used across all ArchGuard modules."""
from enum import Enum
from dataclasses import dataclass, field
from typing import Optional, List
import uuid


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


class Verdict(str, Enum):
    PASS = "PASS"
    PASS_WITH_CONDITIONS = "PASS_WITH_CONDITIONS"
    FAIL = "FAIL"


class GateDecision(str, Enum):
    ALLOW = "allow"
    BLOCK = "block"
    REQUIRE_HUMAN_APPROVAL = "require_human_approval"


@dataclass
class Finding:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    title: str = ""
    severity: Severity = Severity.MEDIUM
    category: str = ""  # "security" | "reliability" | etc.
    affected_components: List[str] = field(default_factory=list)
    controls: List[str] = field(default_factory=list)  # e.g. ["CIS-2.3.2"]
    evidence: str = ""
    recommendation: str = ""
    confidence: float = 1.0
    rule_pack: str = ""  # which pack this came from
    rule_id: str = ""  # specific rule within that pack
    source_agent: str = ""  # "a2_well_architected" etc.

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "severity": self.severity.value,
            "category": self.category,
            "affected_components": self.affected_components,
            "controls": self.controls,
            "evidence": self.evidence,
            "recommendation": self.recommendation,
            "confidence": self.confidence,
            "rule_pack": self.rule_pack,
            "rule_id": self.rule_id,
            "source_agent": self.source_agent,
        }
