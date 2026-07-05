"""Prompts for the A2 Well-Architected agent's LLM review pass."""
from __future__ import annotations

WAF_LLM_REVIEW_PROMPT = """\
You are an AWS Well-Architected Framework (WAF) expert.

Review the following canonical architecture model for issues that cannot be
detected by deterministic graph checks alone.  Focus on:
- Implicit trust relationships
- Missing defence-in-depth layers
- Cross-account flow risks (rule WAF-SEC-009)
- Any HIGH or CRITICAL issues not already captured in the provided findings list

Already-detected findings (do NOT duplicate these):
{existing_findings_json}

Canonical model:
{model_json}

Return a JSON array of findings. Each object must have:
  - title: str
  - severity: "CRITICAL"|"HIGH"|"MEDIUM"|"LOW"|"INFO"
  - category: "security"|"reliability"|"performance"|"cost"|"operational_excellence"
  - affected_components: [list of node/edge ids]
  - controls: [list of control ids, e.g. "WAF-SEC-009"]
  - evidence: str (one sentence citing the specific model attribute)
  - rule_pack: "aws_well_architected"
  - rule_id: str

Only return the JSON array. If no additional issues are found, return [].
"""
