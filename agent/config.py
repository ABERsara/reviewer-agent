"""Central configuration: models, pricing, thresholds.

Constant names follow docs/SPEC.md §5, §8 (source of truth).
All model IDs were verified against https://openrouter.ai/api/v1/models (2026-12-08).
Never read keys or create an LLM client here — static data only (see docs/CONTRIBUTING.md §4).
"""

from __future__ import annotations

# ── Models (OpenRouter) ───────────────────────────────────────────────
# Default: a free model. Chosen among free models that actually responded
# (2026-12-08); google/gemma-4-31b-it:free was rate-limited (429) so it is not the default.
DEFAULT_MODEL = "nvidia/nemotron-3.5-super-vl:free"

# Paid model — used by the evals (model comparison, cost). At least one is required.
PAID_MODEL = "openai/gpt-4o-mini"

# A single fixed judge for all comparisons (LLM-as-judge), deliberately a paid model
# that is NOT among the compared models (DEFAULT_MODEL, PAID_MODEL, the third model in
# evals/compare_models.py). An earlier run used gpt-4o-mini, which is itself a contestant
# and scored itself 5.0 across the board — self-judge bias. gemini-2.5-flash-lite is a
# cheap, capable model from a third provider (neither NVIDIA, OpenAI nor Meta), so the
# judge is independent of every contestant. Verified on openrouter.ai/models (2026-12-09).
JUDGE_MODEL = "google/gemini-2.5-flash-lite"

# The GuardRail/judge model used INSIDE the graph for scope_gate and the evaluator,
# regardless of the review model under test. The free default model is too noisy for
# reliable intent classification and rubric grading (it flip-flopped on obvious cases),
# so these two deterministic (temperature 0) decisions use a stable paid model.
GATE_MODEL = PAID_MODEL

# ── Price table (USD per single token) ────────────────────────────────
# prompt = input, completion = output. Source: openrouter.ai/api/v1/models (2026-12-08).
# The platform computes cost itself; this is a fallback table for the CLI and evals.
PRICES: dict[str, dict[str, float]] = {
    "nvidia/nemotron-3.5-super-vl:free": {"prompt": 0.0, "completion": 0.0},
    "google/gemma-4-31b-it:free": {"prompt": 0.0, "completion": 0.0},
    "openai/gpt-4o-mini": {"prompt": 0.00000015, "completion": 0.0000006},
    "meta-llama/llama-3.3-70b-instruct": {"prompt": 0.00000059, "completion": 0.00000079},
    "google/gemini-2.5-flash-lite": {"prompt": 0.0000001, "completion": 0.0000004},
}

# A free model has no actual cost; its theoretical cost is computed from an
# equivalent paid model. Mapping: free model ID -> paid model ID used for the estimate.
EQUIVALENT_PRICING: dict[str, str] = {
    "nvidia/nemotron-3.5-super-vl:free": "openai/gpt-4o-mini",
    "google/gemma-4-31b-it:free": "openai/gpt-4o-mini",
}
# Fallback for any free model not listed above.
DEFAULT_EQUIVALENT_PAID = "openai/gpt-4o-mini"

# ── Thresholds & limits ───────────────────────────────────────────────
# Minimum evaluator score; below it -> one rewrite (bounded loop, max 1). SPEC §4.
EVAL_MIN_SCORE = 3.5

# Timeout (seconds) for running code/tests in a subprocess. SPEC §6.
EXEC_TIMEOUT_S = 30

# intake validation (SPEC §5): max number of files and max file size (bytes).
MAX_FILES = 50
MAX_BYTES = 1_000_000
