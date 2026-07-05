"""ArchGuard CLI entry point.

Usage:
    python -m archguard.cli path/to/diagram.drawio [--profile default]

Prints the verdict JSON to stdout and exits with:
    0 — PASS
    1 — PASS_WITH_CONDITIONS
    2 — FAIL
    3 — internal error
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import uuid
from pathlib import Path

from common.config import load_config
from common.types import GateDecision, Verdict
from llm.client import LLMClient
from orchestrator.graph import build_graph
from orchestrator.hitl import trigger_human_review
from orchestrator.routing import verdict_to_gate
from parser.drawio import parse_drawio
from reporting.verdict_object import build_verdict_object, format_verdict_json

logger = logging.getLogger(__name__)

_EXIT_CODES = {
    Verdict.PASS: 0,
    Verdict.PASS_WITH_CONDITIONS: 1,
    Verdict.FAIL: 2,
}


def run_review(diagram_path: str, profile: str = "default") -> dict:
    """Execute a full ArchGuard review and return the verdict object dict."""
    review_id = str(uuid.uuid4())
    logger.info("Starting review %s for %s", review_id, diagram_path)

    # Load configuration — walk up from cli.py: archguard/ → src/ → project root
    # src/archguard/cli.py → src/archguard → src → project_root
    project_root = Path(__file__).resolve().parent.parent.parent
    config = load_config(project_root)

    # Set up LLM client
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if api_key:
        llm_client = LLMClient(api_key=api_key, model=config.settings.llm_model)
    else:
        logger.warning("ANTHROPIC_API_KEY not set — LLM features disabled")
        llm_client = LLMClient.create_mock(response="[]")

    # Parse the diagram
    canonical_model = parse_drawio(diagram_path)

    # Build and run the graph
    pipeline = build_graph()
    initial_state = {
        "canonical_model": canonical_model,
        "review_id": review_id,
        "input_path": diagram_path,
        "all_findings": [],
        "llm_client": llm_client,
        "config": config,
        "errors": [],
    }

    final_state = pipeline.invoke(initial_state)

    # Extract results
    scoring_result = final_state.get("scoring_result")
    findings = final_state.get("deduplicated_findings", [])
    clusters = final_state.get("finding_clusters", {})
    errors = final_state.get("errors", [])

    if scoring_result is None:
        logger.error("No scoring result in final state — pipeline may have failed")
        sys.exit(3)

    # Determine gate decision
    gate = verdict_to_gate(scoring_result.verdict, scoring_result.score)

    # HITL trigger if needed
    if gate == GateDecision.REQUIRE_HUMAN_APPROVAL:
        trigger_human_review(
            review_id=review_id,
            gate_decision=gate,
            findings=findings,
            score=scoring_result.score,
            metadata={"input_path": diagram_path, "profile": profile},
        )

    # Build and return verdict object
    verdict_obj = build_verdict_object(
        review_id=review_id,
        input_path=diagram_path,
        scoring_result=scoring_result,
        findings=findings,
        gate_decision=gate,
        finding_clusters=clusters,
        errors=errors,
    )
    return verdict_obj


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="archguard",
        description="ArchGuard — AWS architecture validation pipeline",
    )
    parser.add_argument(
        "diagram",
        help="Path to the .drawio diagram file",
    )
    parser.add_argument(
        "--profile",
        default="default",
        help="Review profile (default: default)",
    )
    parser.add_argument(
        "--log-level",
        default="WARNING",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        verdict_obj = run_review(args.diagram, profile=args.profile)
        print(format_verdict_json(verdict_obj))
        verdict = Verdict(verdict_obj["verdict"])
        sys.exit(_EXIT_CODES.get(verdict, 3))
    except Exception as exc:
        logger.error("ArchGuard failed: %s", exc, exc_info=True)
        print(f'{{"error": "{exc}", "verdict": "FAIL"}}', file=sys.stderr)
        sys.exit(3)


if __name__ == "__main__":
    main()
