"""LLM client — the ONLY place in ArchGuard that makes LLM API calls.

All other modules must call this client; they must not import anthropic directly.
The client is designed to be easily mockable for tests.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

_ANTHROPIC_AVAILABLE = False
try:
    import anthropic as _anthropic_lib  # type: ignore[import]
    _ANTHROPIC_AVAILABLE = True
except ImportError:
    _anthropic_lib = None  # type: ignore[assignment]


class LLMClient:
    """Thin wrapper around the Anthropic Messages API.

    Designed so tests can call LLMClient.create_mock() to get a client
    that never touches the network.
    """

    def __init__(
        self,
        api_key: str = "",
        model: str = "claude-sonnet-4-6",
        temperature: float = 0.0,
    ) -> None:
        self._model = model
        self._temperature = temperature
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self._client: Optional[object] = None
        self._mock_response: Optional[str] = None

        if _ANTHROPIC_AVAILABLE and self._api_key:
            self._client = _anthropic_lib.Anthropic(api_key=self._api_key)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def complete_vision(
        self,
        image_path: str,
        prompt: str,
        max_tokens: int = 2000,
        system: str = "",
    ) -> str:
        """Send an image + text prompt and return the text response.

        Args:
            image_path: Absolute path to a JPEG or PNG file.
            prompt: Text prompt to accompany the image.
            max_tokens: Maximum tokens to generate.
            system: Optional system prompt override.

        Returns:
            The model's text response.
        """
        if self._mock_response is not None:
            logger.debug("LLMClient [mock]: returning canned vision response")
            return self._mock_response

        if not _ANTHROPIC_AVAILABLE:
            raise RuntimeError("anthropic package is not installed.")

        if not self._client:
            raise RuntimeError(
                "No Anthropic API key configured. Set ANTHROPIC_API_KEY env var."
            )

        import base64
        from pathlib import Path

        suffix = Path(image_path).suffix.lower()
        media_type = "image/png" if suffix == ".png" else "image/jpeg"

        with open(image_path, "rb") as f:
            image_data = base64.standard_b64encode(f.read()).decode("utf-8")

        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": image_data,
                        },
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        ]
        kwargs: dict = {
            "model": self._model,
            "max_tokens": max_tokens,
            "messages": messages,
        }
        if system:
            kwargs["system"] = system

        logger.debug("LLMClient vision: calling %s max_tokens=%d", self._model, max_tokens)
        response = self._client.messages.create(**kwargs)  # type: ignore[union-attr]
        text = response.content[0].text
        logger.debug("LLMClient vision: received %d chars", len(text))
        return text

    def complete(self, prompt: str, max_tokens: int = 1000, system: str = "") -> str:
        """Send a completion request and return the text response.

        Args:
            prompt: The user message to send.
            max_tokens: Maximum tokens to generate.
            system: Optional system prompt override.

        Returns:
            The model's text response.
        """
        if self._mock_response is not None:
            logger.debug("LLMClient [mock]: returning canned response")
            return self._mock_response

        if not _ANTHROPIC_AVAILABLE:
            raise RuntimeError(
                "anthropic package is not installed. "
                "Run: pip install anthropic"
            )

        if not self._client:
            raise RuntimeError(
                "No Anthropic API key configured. "
                "Set ANTHROPIC_API_KEY env var or pass api_key= to LLMClient."
            )

        messages = [{"role": "user", "content": prompt}]
        kwargs: dict = {
            "model": self._model,
            "max_tokens": max_tokens,
            "messages": messages,
        }
        if system:
            kwargs["system"] = system

        logger.debug("LLMClient: calling %s max_tokens=%d", self._model, max_tokens)
        response = self._client.messages.create(**kwargs)  # type: ignore[union-attr]
        text = response.content[0].text
        logger.debug("LLMClient: received %d chars", len(text))
        return text

    def set_mock_response(self, response: str) -> None:
        """Override all future calls with a canned response (for tests)."""
        self._mock_response = response

    # ------------------------------------------------------------------
    # Factory helpers
    # ------------------------------------------------------------------

    @classmethod
    def create_mock(cls, response: str = "[]") -> "LLMClient":
        """Return a client that returns `response` without network calls."""
        instance = cls.__new__(cls)
        instance._model = "mock"
        instance._temperature = 0.0
        instance._api_key = ""
        instance._client = None
        instance._mock_response = response
        return instance

    @classmethod
    def from_env(cls, model: str = "claude-sonnet-4-6") -> "LLMClient":
        """Create a client using ANTHROPIC_API_KEY from the environment."""
        return cls(api_key=os.environ.get("ANTHROPIC_API_KEY", ""), model=model)

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def model(self) -> str:
        return self._model

    @property
    def is_mock(self) -> bool:
        return self._mock_response is not None
