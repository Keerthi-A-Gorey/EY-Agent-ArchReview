"""LangGraph orchestrator — P0 linear pipeline: A1 → A2 → A6."""
from __future__ import annotations

import logging
from typing import Any

from agents.a1_ingestion.agent import A1IngestionAgent
from agents.a2_well_architected.agent import A2WellArchitectedAgent
from agents.a6_synthesis.agent import A6SynthesisAgent
from orchestrator.state import ArchGuardState

logger = logging.getLogger(__name__)

# Instantiate agents at module level (they are stateless)
_a1 = A1IngestionAgent()
_a2 = A2WellArchitectedAgent()
_a6 = A6SynthesisAgent()


def _ensure_config(state: ArchGuardState) -> None:
    """Load config from disk if not already in state (supports Streamlit / API callers)."""
    if state.get("config") is not None:
        return
    try:
        from pathlib import Path
        from common.config import load_config
        # graph.py lives at orchestrator/graph.py → project root is 1 level up
        project_root = Path(__file__).resolve().parents[1]
        state["config"] = load_config(project_root)
        logger.debug("Auto-loaded config from %s", project_root)
    except Exception as exc:
        logger.warning("Could not auto-load config: %s", exc)


def run_a1(state: ArchGuardState) -> ArchGuardState:
    """LangGraph node: A1 Ingestion — parses diagram if not already in state."""
    from common.errors import ParseError

    _ensure_config(state)

    model = state.get("canonical_model")
    if model is None:
        input_path = state.get("input_path")
        if not input_path:
            logger.error("A1: neither canonical_model nor input_path in state")
            state.setdefault("errors", []).append("no diagram source in state")
            return state
        try:
            from parser import parse_diagram
            model = parse_diagram(input_path, llm_client=state.get("llm_client"))
            state["canonical_model"] = model
        except ParseError as exc:
            logger.error("A1: failed to parse diagram: %s", exc)
            state.setdefault("errors", []).append(str(exc))
            return state

        # Fail-closed: image with zero extraction confidence means vision was unavailable.
        # Inject a CRITICAL finding so A6 never produces a false PASS.
        if model.input_type == "image" and model.extraction_confidence == 0.0:
            from common.types import Finding, Severity
            state.setdefault("all_findings", []).append(Finding(
                id="VIS-001",
                title="Architecture diagram could not be analyzed — vision extraction unavailable",
                severity=Severity.CRITICAL,
                category="operability",
                affected_components=["image-diagram"],
                controls=["WAF-OPS-001"],
                evidence=(
                    "No ANTHROPIC_API_KEY is set. The image diagram was not parsed — "
                    "all component attributes are UNKNOWN. "
                    "Set ANTHROPIC_API_KEY and re-upload to get a real assessment."
                ),
                confidence=1.0,
                rule_pack="system",
                rule_id="VIS-001",
                source_agent="a1_ingestion",
            ))
            return state

    ctx: dict[str, Any] = {
        "llm_client": state.get("llm_client"),
        "config": state.get("config"),
    }
    findings = _a1.run(model, ctx)
    existing = list(state.get("all_findings") or [])
    state["all_findings"] = existing + findings
    return state


def run_a2(state: ArchGuardState) -> ArchGuardState:
    """LangGraph node: A2 Well-Architected."""
    model = state.get("canonical_model")
    if model is None:
        logger.error("A2: canonical_model not in state")
        state.setdefault("errors", []).append("canonical_model missing from state in A2")
        return state

    ctx: dict[str, Any] = {
        "llm_client": state.get("llm_client"),
        "config": state.get("config"),
    }
    findings = _a2.run(model, ctx)
    existing = list(state.get("all_findings") or [])
    state["all_findings"] = existing + findings
    return state


def run_a6(state: ArchGuardState) -> ArchGuardState:
    """LangGraph node: A6 Synthesis."""
    model = state.get("canonical_model")
    if model is None:
        logger.error("A6: canonical_model not in state")
        state.setdefault("errors", []).append("canonical_model missing from state in A6")
        return state

    ctx: dict[str, Any] = {
        "llm_client": state.get("llm_client"),
        "config": state.get("config"),
        "all_findings": list(state.get("all_findings") or []),
    }
    _a6.run(model, ctx)  # A6 writes results into ctx, not return value

    # Persist A6 outputs back into state
    state["scoring_result"] = ctx.get("scoring_result")
    state["deduplicated_findings"] = ctx.get("deduplicated_findings", [])
    state["finding_clusters"] = ctx.get("finding_clusters", {})
    return state


def build_graph():
    """Build and compile the P0 linear LangGraph pipeline.

    Returns a compiled LangGraph application (runnable with .invoke()).
    """
    try:
        from langgraph.graph import StateGraph, END  # type: ignore[import]
    except ImportError as exc:
        raise ImportError(
            "langgraph is required. Install with: pip install langgraph"
        ) from exc

    graph = StateGraph(ArchGuardState)
    graph.add_node("ingestion", run_a1)
    graph.add_node("well_architected", run_a2)
    graph.add_node("synthesis", run_a6)

    graph.set_entry_point("ingestion")
    graph.add_edge("ingestion", "well_architected")
    graph.add_edge("well_architected", "synthesis")
    graph.add_edge("synthesis", END)

    return graph.compile()
