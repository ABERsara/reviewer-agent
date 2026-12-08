"""Tests for cost/token computation in agent/llm.py — run offline, no network, no key."""

from __future__ import annotations

from types import SimpleNamespace

from agent import config
from agent.llm import (
    cost_for,
    equivalent_paid_model,
    is_free_model,
    record_call,
    theoretical_cost_for,
    usage_from_message,
)


def _msg(prompt: int, completion: int, total: int | None = None):
    """A fake AI message with usage_metadata in langchain's format."""
    return SimpleNamespace(
        usage_metadata={
            "input_tokens": prompt,
            "output_tokens": completion,
            "total_tokens": total if total is not None else prompt + completion,
        }
    )


def test_usage_from_message_reads_metadata():
    assert usage_from_message(_msg(100, 40)) == (100, 40, 140)


def test_usage_from_message_without_metadata_returns_zeros():
    assert usage_from_message(SimpleNamespace()) == (0, 0, 0)


def test_is_free_model():
    assert is_free_model("google/gemma-4-31b-it:free")
    assert is_free_model("openrouter/free")
    assert not is_free_model("openai/gpt-4o-mini")


def test_cost_for_paid_model():
    p = config.PRICES["openai/gpt-4o-mini"]
    expected = 1000 * p["prompt"] + 500 * p["completion"]
    assert cost_for("openai/gpt-4o-mini", 1000, 500) == expected


def test_free_model_actual_cost_is_zero():
    assert cost_for(config.DEFAULT_MODEL, 1000, 500) == 0.0


def test_free_model_theoretical_cost_uses_equivalent_paid():
    ref = equivalent_paid_model(config.DEFAULT_MODEL)
    assert ref in config.PRICES and not is_free_model(ref)  # equivalent is a known paid model
    expected = cost_for(ref, 1000, 500)
    assert theoretical_cost_for(config.DEFAULT_MODEL, 1000, 500) == expected
    assert expected > 0  # there is a real theoretical cost


def test_unknown_model_does_not_crash():
    assert cost_for("no/such-model", 10, 10) == 0.0


def test_record_call_builds_full_record():
    rec = record_call("smoke", config.DEFAULT_MODEL, _msg(120, 30))
    assert rec.node == "smoke"
    assert rec.model == config.DEFAULT_MODEL
    assert rec.prompt_tokens == 120
    assert rec.completion_tokens == 30
    assert rec.total_tokens == 150
    assert rec.cost_usd == 0.0
    assert rec.theoretical_cost_usd > 0
    assert rec.as_dict()["node"] == "smoke"
