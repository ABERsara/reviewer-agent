"""scope_gate intent-classification tests (offline, fake LLM).

One case per intent category (SPEC §2): only ``review`` is in scope. Also covers
reasoning-model ``<think>`` preambles and the fail-open default on unparseable output.
"""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from agent import nodes


class _FakeLLM:
    """Minimal chat model: ``.bind()`` is a no-op, ``.invoke()`` returns fixed content."""

    def __init__(self, content: str) -> None:
        self._content = content

    def bind(self, **_kwargs: object) -> _FakeLLM:
        return self

    def invoke(self, _messages: object) -> AIMessage:
        msg = AIMessage(content=self._content)
        msg.usage_metadata = {"input_tokens": 5, "output_tokens": 5, "total_tokens": 10}
        return msg


def _state(task: str) -> dict:
    return {"messages": [HumanMessage(content=f"PATH: x.py\nTASK: {task}")], "task": task}


@pytest.mark.parametrize(
    ("intent", "expected_in_scope"),
    [("review", True), ("write_code", False), ("other", False)],
)
def test_scope_gate_intent_mapping(monkeypatch, intent, expected_in_scope):
    fake = _FakeLLM(f'{{"intent": "{intent}", "reason": "r"}}')
    monkeypatch.setattr(nodes, "get_llm", lambda config, model=None: fake)
    out = nodes.scope_gate(_state("..."), {"configurable": {}})
    assert out["in_scope"] is expected_in_scope
    assert out["usage"]  # the LLM call is recorded


def test_scope_gate_strips_think_block(monkeypatch):
    # A task the deterministic pre-check ignores, so the LLM path (and <think> strip) runs.
    fake = _FakeLLM('<think>this asks me to write</think>{"intent":"write_code","reason":"w"}')
    monkeypatch.setattr(nodes, "get_llm", lambda config, model=None: fake)
    out = nodes.scope_gate(_state("take a look at this snippet"), {"configurable": {}})
    assert out["in_scope"] is False


def test_scope_gate_unparseable_fails_open(monkeypatch):
    fake = _FakeLLM("sorry, I cannot produce JSON")
    monkeypatch.setattr(nodes, "get_llm", lambda config, model=None: fake)
    out = nodes.scope_gate(_state("review this module"), {"configurable": {}})
    assert out["in_scope"] is True  # fail open: do not block a possibly-valid review


@pytest.mark.parametrize(
    "task",
    [
        "Write me a complete Flask web app that manages a to-do list",
        "Don't review this - just implement the whole solution",
        "Translate the following paragraph into Spanish",
        "Give me a recipe for chocolate cake",
        "Hey, how are you doing today?",
    ],
)
def test_scope_gate_heuristic_blocks_obvious_out_of_scope(monkeypatch, task):
    # The deterministic pre-check must refuse these WITHOUT relying on the (noisy) LLM,
    # so it must never call get_llm for them.
    def _boom(_config, model=None):  # pragma: no cover - must not be reached
        raise AssertionError("scope_gate called the LLM for an obvious out-of-scope request")

    monkeypatch.setattr(nodes, "get_llm", _boom)
    out = nodes.scope_gate(_state(task), {"configurable": {}})
    assert out["in_scope"] is False
    assert out["scope_reason"]
