"""Prompt for evaluating user-authored free-text custom policies."""
from __future__ import annotations

CUSTOM_POLICY_REVIEW_PROMPT = """\
You are a cloud architecture reviewer. Evaluate whether the architecture model
below violates each of the following custom policies, written in plain English
by the user.

Policies:
{policies_json}

Canonical model:
{model_json}

For each policy, decide whether the architecture violates it. Return a JSON
array containing one object per VIOLATED policy only:
  - policy_id: str (must exactly match the given policy's "id")
  - evidence: str (one sentence citing the specific component/edge that violates the policy)
  - affected_components: [list of node/edge ids]

If a policy is not violated, or there isn't enough information in the model to
tell, omit it from the array. Only return the JSON array, nothing else.
"""
