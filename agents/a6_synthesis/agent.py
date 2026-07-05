"""A6 Synthesis Agent — deduplicates findings and produces the final verdict."""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from agents.base import Agent
from agents.a6_synthesis.dedupe import deduplicate, cluster_by_root_cause
from agents.a6_synthesis.verdict import compute_verdict
from parser.canonical.model import CanonicalModel
from common.types import Finding
from scoring.scorer import Scorer, ScoringResult

logger = logging.getLogger(__name__)


class A6SynthesisAgent(Agent):
    """Aggregates findings from all upstream agents and produces the final verdict.

    Steps:
    1. Deduplicate findings (same rule_id + same components = keep highest sev)
    2. Cluster by root cause for the report
    3. Score and determine Verdict
    4. Write ScoringResult into ctx["scoring_result"]
    """

    @property
    def agent_id(self) -> str:
        return "a6_synthesis"

    def run(self, model: CanonicalModel, ctx: Dict[str, Any]) -> List[Finding]:
        all_findings: List[Finding] = ctx.get("all_findings", [])

        # Step 1: Deduplication
        deduplicated = deduplicate(all_findings)
        removed = len(all_findings) - len(deduplicated)
        if removed:
            logger.info("A6 deduplication removed %d duplicate findings", removed)

        # Step 2: Build scorer from config if available
        config = ctx.get("config")
        scorer: Scorer
        if config:
            weights = config.weights
            scorer = Scorer(
                deductions=weights.deductions,
                pass_min_score=weights.pass_min_score,
                pwc_min_score=weights.pwc_min_score,
            )
        else:
            scorer = Scorer()

        # Step 3: Compute final verdict
        result: ScoringResult = compute_verdict(deduplicated, scorer=scorer)

        # Step 4: Persist result into shared context
        ctx["scoring_result"] = result
        ctx["deduplicated_findings"] = deduplicated
        ctx["finding_clusters"] = cluster_by_root_cause(deduplicated)

        logger.info(
            "A6 synthesis complete: %d findings → score=%d, verdict=%s",
            len(deduplicated),
            result.score,
            result.verdict.value,
        )

        # A6 doesn't produce new findings; it synthesises existing ones
        return []
