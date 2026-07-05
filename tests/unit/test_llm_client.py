"""Unit tests for the LLM client (mock only — no network calls)."""
from __future__ import annotations

import pytest

from llm.client import LLMClient
from llm.budget import TokenBudget
from common.errors import BudgetExceededError


class TestLLMClientMock:
    def test_create_mock_returns_canned_response(self):
        client = LLMClient.create_mock(response='[{"title": "test"}]')
        result = client.complete("any prompt")
        assert result == '[{"title": "test"}]'

    def test_mock_default_response_is_empty_array(self):
        client = LLMClient.create_mock()
        result = client.complete("any prompt")
        assert result == "[]"

    def test_is_mock_property(self):
        mock = LLMClient.create_mock()
        assert mock.is_mock is True

    def test_real_client_not_mock(self):
        real = LLMClient(api_key="", model="claude-sonnet-4-6")
        assert real.is_mock is False

    def test_set_mock_response(self):
        client = LLMClient(api_key="", model="test")
        client.set_mock_response("hello world")
        assert client.complete("prompt") == "hello world"
        assert client.is_mock is True

    def test_model_property(self):
        client = LLMClient.create_mock()
        assert client.model == "mock"

    def test_real_client_without_key_raises_on_complete(self):
        client = LLMClient(api_key="", model="claude-sonnet-4-6")
        # No mock response set, no API key (or anthropic package) — should raise RuntimeError
        with pytest.raises(RuntimeError):
            client.complete("test")


class TestTokenBudget:
    def test_initial_state(self):
        budget = TokenBudget(limit=1000)
        assert budget.limit == 1000
        assert budget.used == 0
        assert budget.remaining == 1000

    def test_consume_tracks_usage(self):
        budget = TokenBudget(limit=1000)
        budget.consume(300)
        assert budget.used == 300
        assert budget.remaining == 700

    def test_budget_exceeded_raises(self):
        budget = TokenBudget(limit=100)
        with pytest.raises(BudgetExceededError):
            budget.consume(101)

    def test_check_does_not_consume(self):
        budget = TokenBudget(limit=1000)
        budget.check(500)
        assert budget.used == 0

    def test_check_raises_on_would_exceed(self):
        budget = TokenBudget(limit=100)
        budget.consume(80)
        with pytest.raises(BudgetExceededError):
            budget.check(30)

    def test_summary(self):
        budget = TokenBudget(limit=1000)
        budget.consume(250)
        s = budget.summary()
        assert s["used"] == 250
        assert s["remaining"] == 750
        assert s["pct_used"] == 25.0
