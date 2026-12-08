"""Model-comparison eval (SPEC §12).

Runs the same review cases through several models, has each resulting report
graded by a single fixed judge (``config.JUDGE_MODEL``) against ``evals/rubric.md``,
times each run, and writes one CSV row per (case, model).

CSV columns (exact, SPEC §12):
    case, model, seconds, relevance, accuracy, completeness, format, reliability, avg

Run (real LLM calls, needs OPENROUTER_API_KEY):
    PYTHONUTF8=1 python evals/compare_models.py
"""

from __future__ import annotations

import csv
import json
import re
import sys
import time
from collections.abc import Callable, Iterable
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

# ── Output + rubric locations ──────────────────────────────────────────────────
RESULTS_CSV = _EVALS_DIR / "results" / "compare_models.csv"
RUBRIC_PATH = _EVALS_DIR / "rubric.md"

CSV_COLUMNS = [
    "case",
    "model",
    "seconds",
    "relevance",
    "accuracy",
    "completeness",
    "format",
    "reliability",
    "avg",
]

# The four axes the LLM judge scores (SPEC §12 / rubric.md).
JUDGE_AXES = ["relevance", "accuracy", "completeness", "format"]

# Models under comparison. config.py has no COMPARE_MODELS constant, so the list
# is defined locally (⚠️ DISCREPANCY, see logs/agent-evals.md). It mixes a free
# default with paid models so the comparison includes >= 1 paid model (SPEC §12).
_THIRD_MODEL = "meta-llama/llama-3.3-70b-instruct"  # paid, present in config.PRICES
COMPARE_MODELS: list[str] = [config.DEFAULT_MODEL, config.PAID_MODEL, _THIRD_MODEL]

# Number of cases reused across models (SPEC §12 asks for 3).
N_CASES = 3


def read_rubric() -> str:
    """Return the rubric text fed to the judge (falls back to a short description)."""
    try:
        return RUBRIC_PATH.read_text(encoding="utf-8")
    except OSError:
        return "Score relevance, accuracy, completeness, format each 1-5."


def _extract_scores(text: str) -> dict[str, int]:
    """Parse the judge's JSON scores from its reply; clamp to 1..5, default 3."""
    scores: dict[str, int] = {}
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            raw = json.loads(match.group(0))
            for axis in JUDGE_AXES:
                scores[axis] = max(1, min(5, int(round(float(raw[axis])))))
        except (ValueError, TypeError, KeyError):
            scores = {}
    for axis in JUDGE_AXES:
        scores.setdefault(axis, 3)
    return scores


def judge_report(report: str, task: str, code: str, rubric_text: str) -> dict[str, int]:
    """Grade one report on the four rubric axes via the fixed judge model (real LLM)."""
    from langchain_core.messages import HumanMessage, SystemMessage

    from agent.llm import get_llm

    system = (
        "You are a strict evaluator of Python code-review reports. "
        "Use the rubric. Reply with ONLY a JSON object with integer keys "
        '"relevance", "accuracy", "completeness", "format", each 1-5. No prose.\n\n'
        f"{rubric_text}"
    )
    human = (
        f"TASK GIVEN TO THE REVIEWER:\n{task}\n\n"
        f"CODE THAT WAS REVIEWED:\n```python\n{code}\n```\n\n"
        f"REVIEW REPORT TO GRADE:\n{report}\n"
    )
    # temperature=0 so the judge's grading is deterministic across runs.
    llm = get_llm({"configurable": {"model": config.JUDGE_MODEL}}).bind(temperature=0)
    reply = llm.invoke([SystemMessage(content=system), HumanMessage(content=human)])
    return _extract_scores(getattr(reply, "content", "") or "")


def reliability_score(report: str, verdict: str, judged_ok: bool) -> int:
    """Operational reliability of a run (rubric §5): 5 clean, 3 degraded, 1 none."""
    if report.strip() and verdict.strip() and judged_ok:
        return 5
    if report.strip():
        return 3
    return 1


def _avg(values: Iterable[float]) -> float:
    values = list(values)
    return round(sum(values) / len(values), 2) if values else 0.0


def score_case_model(
    case: ReviewCase,
    model: str,
    rubric_text: str,
    judge: Callable[[str, str, str, str], dict[str, int]] = judge_report,
) -> dict[str, Any]:
    """Run one case on one model, time it, judge it, and return a CSV row dict."""
    code = case.path.read_text(encoding="utf-8")
    start = time.perf_counter()
    report, verdict, judged_ok = "", "", False
    try:
        result = runner.run_review(str(case.path), case.task, model=model, auto_approve=True)
        report, verdict = result.report or "", result.verdict or ""
    except Exception as exc:  # a crash is a (poor) data point, not a reason to abort the eval
        report, verdict = "", ""
        print(f"[WARN] {case.id} x {model} failed: {exc}")
    seconds = round(time.perf_counter() - start, 3)

    scores = {axis: 0 for axis in JUDGE_AXES}
    if report.strip():
        try:
            scores = judge(report, case.task, code, rubric_text)
            judged_ok = True
        except Exception as exc:  # judge failed -> keep zeros, mark not judged
            print(f"[WARN] judge failed for {case.id} x {model}: {exc}")

    reliability = reliability_score(report, verdict, judged_ok)
    row = {"case": case.id, "model": model, "seconds": seconds, "reliability": reliability}
    row.update(scores)
    row["avg"] = _avg([scores[a] for a in JUDGE_AXES] + [reliability])
    return row


def build_rows(
    cases: list[ReviewCase],
    models: list[str],
    rubric_text: str,
    judge: Callable[[str, str, str, str], dict[str, int]] = judge_report,
) -> list[dict[str, Any]]:
    """Score every (case, model) pair and return rows in the CSV column order."""
    rows: list[dict[str, Any]] = []
    for case in cases:
        for model in models:
            rows.append(score_case_model(case, model, rubric_text, judge=judge))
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
    cases = load_cases()[:N_CASES]
    rubric_text = read_rubric()
    rows = build_rows(cases, COMPARE_MODELS, rubric_text)
    out = write_csv(rows)
    print(f"[INFO] wrote {len(rows)} rows for {len(cases)} cases x {len(COMPARE_MODELS)} models")
    print(f"[INFO] -> {out}")


if __name__ == "__main__":
    main()
