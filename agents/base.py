"""Abstract base class for all ArchGuard agents."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List

from parser.canonical.model import CanonicalModel
from common.types import Finding


class Agent(ABC):
    """All agents must implement this interface.

    Agents communicate exclusively through the orchestrator's shared state.
    Agents must NEVER import other agents.
    LLM calls must only happen via archguard.llm.client.LLMClient — never directly.
    """

    @property
    @abstractmethod
    def agent_id(self) -> str:
        """Unique identifier for this agent, e.g. 'a2_well_architected'."""

    @abstractmethod
    def run(self, model: CanonicalModel, ctx: Dict[str, Any]) -> List[Finding]:
        """Execute the agent's analysis.

        Args:
            model: The canonical model to analyse.
            ctx: Shared context dict (may include llm_client, config, etc.)

        Returns:
            A list of Findings. Must be empty if no issues detected.
            Every Finding must cite at least one control (rule_id or controls list).
        """
