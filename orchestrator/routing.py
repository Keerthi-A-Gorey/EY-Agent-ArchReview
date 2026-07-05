"""Gate routing: maps Verdict → GateDecision."""
from __future__ import annotations

import logging

from common.types import GateDecision, Verdict

logger = logging.getLogger(__name__)

# Severity thresholds that trigger human approval instead of auto-block
_HUMAN_APPROVAL_SCORE_RANGE = (40, 60)  # score in [40, 60) → require human review


def verdict_to_gate(verdict: Verdict, score: int) -> GateDecision:
    """Convert a Verdict + score into a GateDecision.

    Logic:
    - PASS → ALLOW
    - PASS_WITH_CONDITIONS → REQUIRE_HUMAN_APPROVAL
    - FAIL, score in [40,60) → REQUIRE_HUMAN_APPROVAL (borderline)
    - FAIL, score < 40       → BLOCK
    """
    if verdict == Verdict.PASS:
        logger.info("Gate: ALLOW (verdict=PASS, score=%d)", score)
        return GateDecision.ALLOW

    if verdict == Verdict.PASS_WITH_CONDITIONS:
        logger.info("Gate: REQUIRE_HUMAN_APPROVAL (verdict=PASS_WITH_CONDITIONS, score=%d)", score)
        return GateDecision.REQUIRE_HUMAN_APPROVAL

    # FAIL
    low, high = _HUMAN_APPROVAL_SCORE_RANGE
    if low <= score < high:
        logger.info(
            "Gate: REQUIRE_HUMAN_APPROVAL (verdict=FAIL but borderline score=%d)", score
        )
        return GateDecision.REQUIRE_HUMAN_APPROVAL

    logger.info("Gate: BLOCK (verdict=FAIL, score=%d)", score)
    return GateDecision.BLOCK
