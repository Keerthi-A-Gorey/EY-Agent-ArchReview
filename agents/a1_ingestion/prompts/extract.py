"""Prompts for the A1 ingestion agent's LLM-assisted extraction."""
from __future__ import annotations

EXTRACT_UNKNOWNS_PROMPT = """\
You are reviewing a partially-parsed AWS architecture canonical model.
The following components have UNKNOWN attributes that could not be determined
from the diagram labels or styles alone.

Unknowns to resolve:
{unknowns_json}

Full canonical model:
{model_json}

For each unknown, return a JSON array of objects with fields:
  - component_id: the node/edge id
  - attribute: the attribute name
  - inferred_value: your best guess (boolean, string, or null if truly unknown)
  - confidence: float 0.0-1.0
  - reasoning: one sentence

Only respond with the JSON array. Do not add CRITICAL findings — that is
another agent's job. If you cannot determine the value with confidence > 0.5,
set inferred_value to null.

Example:
[
  {{"component_id": "node-5", "attribute": "encryption_at_rest",
    "inferred_value": null, "confidence": 0.3,
    "reasoning": "No encryption indicators in label or style."}}
]
"""
