"""Human-in-the-loop (HITL) stub.

In P0 this simply prints the trigger event to stdout.
In production this would send a notification to a review queue.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List

from common.types import Finding, GateDecision

logger = logging.getLogger(__name__)


def trigger_human_review(
    review_id: str,
    gate_decision: GateDecision,
    findings: List[Finding],
    score: int,
    metadata: Dict[str, Any] | None = None,
) -> None:
    """Emit a HITL trigger event.

    Args:
        review_id: The unique review identifier.
        gate_decision: The gate decision that triggered human review.
        findings: The full list of deduplicated findings.
        score: The overall architecture score.
        metadata: Optional additional context (diagram path, etc.)
    """
    payload = {
        "event": "HITL_REVIEW_REQUESTED",
        "review_id": review_id,
        "gate_decision": gate_decision.value,
        "score": score,
        "finding_count": len(findings),
        "critical_count": sum(1 for f in findings if f.severity.value == "CRITICAL"),
        "high_count": sum(1 for f in findings if f.severity.value == "HIGH"),
        "metadata": metadata or {},
    }
    # In P0: print to stderr (would be a queue message in production)
    import sys
    print(f"\n[HITL] Human review required:\n{json.dumps(payload, indent=2)}\n", file=sys.stderr)
    logger.info("HITL trigger fired: review_id=%s gate=%s", review_id, gate_decision.value)
