"""A1 Ingestion Agent — parses the input diagram and builds the canonical model."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List

from agents.base import Agent
from agents.a1_ingestion.normalise import normalise_model
from agents.a1_ingestion.prompts.extract import EXTRACT_UNKNOWNS_PROMPT
from parser.canonical.model import CanonicalModel
from parser.canonical.validators import run_all_validators
from common.types import Finding, Severity

logger = logging.getLogger(__name__)


class A1IngestionAgent(Agent):
    """Parses a draw.io diagram into a CanonicalModel and normalises it.

    For P0 the diagram is already parsed by the time this agent runs
    (the CLI pre-parses it). A1's job is to:
    1. Validate structural integrity of the model.
    2. Run normalisation (label enrichment, UNKNOWN flagging).
    3. Optionally use LLM to resolve remaining UNKNOWNs (if budget permits).
    """

    @property
    def agent_id(self) -> str:
        return "a1_ingestion"

    def run(self, model: CanonicalModel, ctx: Dict[str, Any]) -> List[Finding]:
        findings: List[Finding] = []

        # Step 1: structural validation
        errors = run_all_validators(model)
        for error in errors:
            logger.warning("Structural validation error: %s", error)
            # Structural issues become INFO findings
            findings.append(
                Finding(
                    title=f"Structural issue: {error}",
                    severity=Severity.INFO,
                    category="structural",
                    evidence=error,
                    rule_pack="archguard.core",
                    rule_id="STRUCT-001",
                    source_agent=self.agent_id,
                )
            )

        # Step 2: normalise labels / enrich attributes
        norm_findings = normalise_model(model)
        findings.extend(norm_findings)

        # Step 3: LLM-assisted unknown resolution (optional, skipped if no client/budget)
        llm_client = ctx.get("llm_client")
        if llm_client and model.unknowns:
            findings.extend(self._resolve_unknowns_with_llm(model, llm_client, ctx))

        logger.info(
            "A1 ingestion complete: %d nodes, %d edges, %d boundaries, %d unknowns, %d findings",
            len(model.nodes),
            len(model.edges),
            len(model.boundaries),
            len(model.unknowns),
            len(findings),
        )
        return findings

    def _resolve_unknowns_with_llm(
        self, model: CanonicalModel, llm_client: Any, ctx: Dict[str, Any]
    ) -> List[Finding]:
        """Use LLM to attempt to resolve UNKNOWN attributes."""
        findings: List[Finding] = []
        try:
            prompt = EXTRACT_UNKNOWNS_PROMPT.format(
                unknowns_json=json.dumps(model.unknowns, indent=2),
                model_json=json.dumps(model.to_dict(), indent=2),
            )
            response = llm_client.complete(prompt, max_tokens=1500)
            # Parse the JSON array response
            inferences = json.loads(response)
            for inf in inferences:
                component_id = inf.get("component_id", "")
                attribute = inf.get("attribute", "")
                value = inf.get("inferred_value")
                confidence = float(inf.get("confidence", 0.0))

                if value is not None and confidence >= 0.6:
                    node = model.get_node(component_id)
                    if node and hasattr(node, attribute):
                        setattr(node, attribute, value)
                        node.extraction_confidence = min(
                            node.extraction_confidence, confidence
                        )
                        logger.debug(
                            "LLM resolved %s.%s = %s (conf=%.2f)",
                            component_id, attribute, value, confidence
                        )
        except Exception as exc:
            logger.warning("LLM unknown resolution failed: %s", exc)

        return findings
