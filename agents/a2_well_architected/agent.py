"""A2 Well-Architected Agent — runs WAF rule checks against the canonical model."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List

from agents.base import Agent
from agents.a2_well_architected.checks import run_deterministic_checks
from agents.a2_well_architected.prompts.waf_review import WAF_LLM_REVIEW_PROMPT
from parser.canonical.model import CanonicalModel
from common.types import Finding, Severity

logger = logging.getLogger(__name__)


class A2WellArchitectedAgent(Agent):
    """Evaluates the canonical model against AWS Well-Architected Framework rules.

    P0 scope:
    - All deterministic checks from checks.py
    - Optional LLM pass for cross-account flows (WAF-SEC-009) and anything
      not caught by deterministic rules
    """

    @property
    def agent_id(self) -> str:
        return "a2_well_architected"

    def run(self, model: CanonicalModel, ctx: Dict[str, Any]) -> List[Finding]:
        config = ctx.get("config")
        rules: List[Dict[str, Any]] = []

        if config:
            rules = config.all_rules()
        else:
            logger.warning("No config in ctx — A2 will run with empty rule set")

        # 1. Run all deterministic graph checks
        findings = run_deterministic_checks(model, rules)
        logger.info("A2 deterministic checks: %d findings", len(findings))

        # 2. Optional LLM pass for LLM-typed rules
        llm_client = ctx.get("llm_client")
        if llm_client:
            llm_findings = self._run_llm_checks(model, rules, findings, llm_client)
            findings.extend(llm_findings)
            logger.info("A2 LLM checks added %d findings", len(llm_findings))

        # Tag all findings with this agent
        for f in findings:
            if not f.source_agent:
                f.source_agent = self.agent_id

        return findings

    def _run_llm_checks(
        self,
        model: CanonicalModel,
        rules: List[Dict[str, Any]],
        existing: List[Finding],
        llm_client: Any,
    ) -> List[Finding]:
        """Run the LLM review for issues deterministic checks can't catch."""
        findings: List[Finding] = []
        try:
            existing_dicts = [f.to_dict() for f in existing]
            prompt = WAF_LLM_REVIEW_PROMPT.format(
                existing_findings_json=json.dumps(existing_dicts, indent=2),
                model_json=json.dumps(model.to_dict(), indent=2),
            )
            response = llm_client.complete(prompt, max_tokens=2000)
            llm_items = json.loads(response)
            for item in llm_items:
                sev_str = item.get("severity", "MEDIUM")
                try:
                    sev = Severity(sev_str)
                except ValueError:
                    sev = Severity.MEDIUM

                f = Finding(
                    title=item.get("title", "LLM-detected issue"),
                    severity=sev,
                    category=item.get("category", "security"),
                    affected_components=item.get("affected_components", []),
                    controls=item.get("controls", []),
                    evidence=item.get("evidence", ""),
                    rule_pack=item.get("rule_pack", "aws_well_architected"),
                    rule_id=item.get("rule_id", "LLM-REVIEW"),
                    source_agent=self.agent_id,
                    confidence=0.8,  # LLM findings are less certain
                )
                findings.append(f)
        except Exception as exc:
            logger.warning("A2 LLM review failed: %s", exc)

        return findings
