"""Shared state for the LangGraph orchestrator."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, TypedDict

from parser.canonical.model import CanonicalModel
from common.types import Finding


class ArchGuardState(TypedDict, total=False):
    """Shared state object passed between LangGraph nodes.

    All agents read from and write to this state.
    Agents communicate ONLY through this state — never by calling each other.
    """

    # Set by the CLI before the graph runs
    canonical_model: Optional[CanonicalModel]
    review_id: str
    input_path: str

    # Accumulated findings — each agent appends to this list
    all_findings: List[Finding]

    # Set by A6 synthesis
    scoring_result: Optional[Any]          # ScoringResult
    deduplicated_findings: List[Finding]
    finding_clusters: Dict[str, List[Finding]]

    # Shared services (injected by the runner, read-only for agents)
    llm_client: Optional[Any]             # LLMClient
    config: Optional[Any]                 # Config

    # Gate decision set by routing.py
    gate_decision: Optional[str]

    # Error tracking
    errors: List[str]
