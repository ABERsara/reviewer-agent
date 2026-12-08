"""Cost eval (SPEC §12).

Runs a few common review tasks and reports token usage and cost **per node** plus
a per-task total, with both the actual cost (0 for a free model) and the
theoretical cost (a free model priced via its equivalent paid model).

CSV columns (SPEC §12):
    task, model, node, prompt_tokens, completion_tokens, cost_actual, cost_theoretical

Run (real LLM calls, needs OPENROUTER_API_KEY):
    PYTHONUTF8=1 python evals/cost_eval.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Any

# ── Path bootstrap: make `agent` and the `dataset` package importable ──────────
_EVALS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _EVALS_DIR.parent
for _p in (_REPO_ROOT, _EVALS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from dataset.cases import ReviewCase, load_cases  # noqa: E402

from agent import config, runner  # noqa: E402  (after sys.path bootstrap)
from agent.state import ReviewResult  # noqa: E402

RESULTS_CSV = _EVALS_DIR / "results" / "cost_eval.csv"

CSV_COLUMNS = [
    "task",
    "model",
    "node",
    "prompt_tokens",
    "completion_tokens",
    "cost_actual",
    "cost_theoretical",
]

# Model used for the cost runs. The default is a free model, which makes the
# actual-vs-theoretical distinction meaningful (actual ~ 0, theoretical > 0).
COST_MODEL = config.DEFAULT_MODEL

# Number of common tasks to price (SPEC §12 asks for 3).
N_TASKS = 3

# Label for the per-task aggregate row.
TOTAL_NODE = "TOTAL"


def _num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def rows_for_result(task_label: str, model: str, result: ReviewResult) -> list[dict[str, Any]]:
    """Turn one ReviewResult's usage into per-node rows plus a TOTAL row."""
    rows: list[dict[str, Any]] = []
    sum_prompt = sum_completion = 0
    sum_actual = sum_theoretical = 0.0
    for rec in result.usage:
        prompt = int(_num(rec.get("prompt_tokens")))
        completion = int(_num(rec.get("completion_tokens")))
        # llm.LLMCallRecord stores cost under cost_usd / theoretical_cost_usd.
        actual = _num(rec.get("cost_actual", rec.get("cost_usd")))
        theoretical = _num(rec.get("cost_theoretical", rec.get("theoretical_cost_usd")))
        rows.append(
            {
                "task": task_label,
                "model": rec.get("model", model),
                "node": rec.get("node", ""),
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "cost_actual": actual,
                "cost_theoretical": theoretical,
            }
        )
        sum_prompt += prompt
        sum_completion += completion
        sum_actual += actual
        sum_theoretical += theoretical

    rows.append(
        {
            "task": task_label,
            "model": model,
            "node": TOTAL_NODE,
            "prompt_tokens": sum_prompt,
            "completion_tokens": sum_completion,
            "cost_actual": round(sum_actual, 8),
            "cost_theoretical": round(sum_theoretical, 8),
        }
    )
    return rows


def build_rows(cases: list[ReviewCase], model: str = COST_MODEL) -> list[dict[str, Any]]:
    """Run each case through run_review and collect per-node + total cost rows."""
    rows: list[dict[str, Any]] = []
    for case in cases:
        result = runner.run_review(str(case.path), case.task, model=model, auto_approve=True)
        rows.extend(rows_for_result(case.id, model, result))
    return rows


def write_csv(rows: list[dict[str, Any]], path: Path = RESULTS_CSV) -> Path:
    """Write ``rows`` to ``path`` with the exact SPEC §12 header."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in CSV_COLUMNS})
    return path


def main() -> None:
    cases = load_cases()[:N_TASKS]
    rows = build_rows(cases, COST_MODEL)
    out = write_csv(rows)
    print(f"[INFO] priced {len(cases)} tasks on {COST_MODEL}; {len(rows)} rows (incl. totals)")
    print(f"[INFO] -> {out}")


if __name__ == "__main__":
    main()
