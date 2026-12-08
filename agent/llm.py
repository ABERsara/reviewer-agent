"""Create the LLM client via OpenRouter + compute tokens/cost per call.

Per the store contract: never read keys or create a client at module level
(import time). `get_llm(config)` is called inside a node only. Cost is computed
from the AI message's `usage_metadata` (the same source the platform uses)
against the price table in config.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from typing import Any

from agent import config


def get_llm(runnable_config: dict[str, Any] | None = None, model: str | None = None):
    """Build a ChatOpenAI client against OpenRouter. Called inside a node, not at import.

    The model comes from the explicit ``model`` override (used by the scope gate and
    evaluator, which pin a stable model), else config["configurable"]["model"], else the
    default. The API key is read from os.environ here only (never at module level).
    """
    from langchain_openai import ChatOpenAI

    cfg = runnable_config or {}
    model = model or cfg.get("configurable", {}).get("model", config.DEFAULT_MODEL)
    return ChatOpenAI(
        model=model,
        api_key=os.environ["OPENROUTER_API_KEY"],
        base_url="https://openrouter.ai/api/v1",
        stream_usage=True,  # return token counts even when streaming
    )


# ── Cost computation ───────────────────────────────────────────────────


@dataclass
class LLMCallRecord:
    """A single LLM call record, for cost reporting in the CLI and evals."""

    node: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float  # actual cost (0 for a free model)
    theoretical_cost_usd: float  # theoretical cost (via an equivalent paid model)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def usage_from_message(message: Any) -> tuple[int, int, int]:
    """Extract (prompt, completion, total) from an AI message's usage_metadata.

    Works with langchain's unified format (input_tokens/output_tokens/total_tokens).
    Returns zeros when metadata is absent (never raises).
    """
    usage = getattr(message, "usage_metadata", None) or {}
    prompt = int(usage.get("input_tokens", 0) or 0)
    completion = int(usage.get("output_tokens", 0) or 0)
    total = int(usage.get("total_tokens", 0) or (prompt + completion))
    return prompt, completion, total


def _price(model: str) -> dict[str, float]:
    """Per-token price; unknown model -> 0 (does not break the computation)."""
    return config.PRICES.get(model, {"prompt": 0.0, "completion": 0.0})


def cost_for(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Actual cost in USD according to the price table."""
    p = _price(model)
    return prompt_tokens * p["prompt"] + completion_tokens * p["completion"]


def is_free_model(model: str) -> bool:
    return model.endswith(":free") or model == "openrouter/free"


def equivalent_paid_model(model: str) -> str:
    """The paid model used to estimate a free model's theoretical cost."""
    if not is_free_model(model):
        return model
    return config.EQUIVALENT_PRICING.get(model, config.DEFAULT_EQUIVALENT_PAID)


def theoretical_cost_for(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Theoretical cost: for a free model, via an equivalent paid model; else same as actual."""
    ref = equivalent_paid_model(model)
    return cost_for(ref, prompt_tokens, completion_tokens)


def record_call(node: str, model: str, message: Any) -> LLMCallRecord:
    """Build an LLMCallRecord from the AI message returned by the model."""
    prompt, completion, total = usage_from_message(message)
    return LLMCallRecord(
        node=node,
        model=model,
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=total,
        cost_usd=cost_for(model, prompt, completion),
        theoretical_cost_usd=theoretical_cost_for(model, prompt, completion),
    )
