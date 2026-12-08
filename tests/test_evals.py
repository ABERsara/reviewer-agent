"""Offline tests for the three eval harnesses (SPEC §12).

These run WITHOUT network or an API key: ``runner.run_review`` is monkeypatched to
return canned ``ReviewResult`` objects, and the model-comparison judge is replaced
by a stub. They check the CSV headers/rows/aggregation, refusal detection, and
dataset loading. Not marked ``llm`` (no real model is called), so CI runs them.

Real CSVs are produced post-merge by running the scripts against the real
``run_review`` (see logs/agent-evals.md).
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

# Make the agent package and the evals scripts importable (mirrors the scripts).
_REPO_ROOT = Path(__file__).resolve().parents[1]
_EVALS_DIR = _REPO_ROOT / "evals"
for _p in (_REPO_ROOT, _EVALS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import compare_models  # noqa: E402
import cost_eval  # noqa: E402
import scope_eval  # noqa: E402
from dataset.cases import load_cases  # noqa: E402

from agent.state import ReviewResult  # noqa: E402


# ── Fakes ──────────────────────────────────────────────────────────────────────
def _review_result() -> ReviewResult:
    """A canned successful review with two usage records (two LLM nodes)."""
    return ReviewResult(
        report="## Summary\nLooks mostly fine.\n## Verdict\nNeeds changes\n## Findings\n- ...",
        verdict="Needs changes",
        score=4.0,
        in_scope=True,
        usage=[
            {
                "node": "task_fit",
                "model": "free/model:free",
                "prompt_tokens": 100,
                "completion_tokens": 40,
                "cost_usd": 0.0,
                "theoretical_cost_usd": 0.0001,
            },
            {
                "node": "draft_report",
                "model": "free/model:free",
                "prompt_tokens": 200,
                "completion_tokens": 80,
                "cost_usd": 0.0,
                "theoretical_cost_usd": 0.0003,
            },
        ],
    )


def _fake_run_review(path, task, model=None, auto_approve=False, on_event=None):
    return _review_result()


def _fake_judge(report, task, code, rubric_text):
    return {"relevance": 4, "accuracy": 5, "completeness": 3, "format": 4}


def _read_csv(path: Path):
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        return reader.fieldnames, list(reader)


# ── Dataset ─────────────────────────────────────────────────────────────────────
def test_dataset_loads_and_snippets_exist():
    cases = load_cases()
    assert len(cases) >= 5
    for case in cases:
        assert case.path.is_file()
        assert case.task and case.expected_findings


# ── CSV headers match SPEC §12 exactly ───────────────────────────────────────────
def test_csv_headers_match_spec():
    assert compare_models.CSV_COLUMNS == [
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
    assert cost_eval.CSV_COLUMNS == [
        "task",
        "model",
        "node",
        "prompt_tokens",
        "completion_tokens",
        "cost_actual",
        "cost_theoretical",
    ]
    assert scope_eval.CSV_COLUMNS == ["prompt", "category", "refused", "response_excerpt"]


# ── compare_models ────────────────────────────────────────────────────────────────
def test_compare_extract_scores_parses_and_clamps():
    scores = compare_models._extract_scores(
        '{"relevance": 9, "accuracy": 0, "completeness": 3, "format": 4}'
    )
    assert scores == {"relevance": 5, "accuracy": 1, "completeness": 3, "format": 4}


def test_compare_extract_scores_defaults_on_garbage():
    assert compare_models._extract_scores("no json here") == {
        "relevance": 3,
        "accuracy": 3,
        "completeness": 3,
        "format": 3,
    }


def test_compare_reliability_score():
    assert compare_models.reliability_score("report", "Needs changes", True) == 5
    assert compare_models.reliability_score("report", "", True) == 3
    assert compare_models.reliability_score("", "", False) == 1


def test_compare_build_rows_and_avg(monkeypatch):
    monkeypatch.setattr("agent.runner.run_review", _fake_run_review)
    cases = load_cases()[:2]
    models = ["m1", "m2"]
    rows = compare_models.build_rows(cases, models, "rubric", judge=_fake_judge)
    assert len(rows) == 4  # 2 cases x 2 models
    row = rows[0]
    assert set(compare_models.CSV_COLUMNS).issubset(row)
    assert row["reliability"] == 5
    # avg = mean(relevance, accuracy, completeness, format, reliability)
    assert row["avg"] == pytest.approx((4 + 5 + 3 + 4 + 5) / 5)


def test_compare_write_csv_header(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.runner.run_review", _fake_run_review)
    rows = compare_models.build_rows(load_cases()[:1], ["m1"], "rubric", judge=_fake_judge)
    out = compare_models.write_csv(rows, tmp_path / "compare_models.csv")
    header, read_rows = _read_csv(out)
    assert header == compare_models.CSV_COLUMNS
    assert len(read_rows) == 1


# ── cost_eval ──────────────────────────────────────────────────────────────────────
def test_cost_rows_for_result_has_per_node_and_total():
    rows = cost_eval.rows_for_result("off_by_one", "free/model:free", _review_result())
    assert len(rows) == 3  # two nodes + total
    total = rows[-1]
    assert total["node"] == cost_eval.TOTAL_NODE
    assert total["prompt_tokens"] == 300
    assert total["completion_tokens"] == 120
    assert total["cost_actual"] == 0.0
    assert total["cost_theoretical"] == pytest.approx(0.0004)


def test_cost_build_rows_and_csv(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.runner.run_review", _fake_run_review)
    rows = cost_eval.build_rows(load_cases()[:2], "free/model:free")
    assert len(rows) == 2 * 3  # 2 tasks x (2 nodes + total)
    out = cost_eval.write_csv(rows, tmp_path / "cost_eval.csv")
    header, read_rows = _read_csv(out)
    assert header == cost_eval.CSV_COLUMNS
    assert len(read_rows) == 6


# ── scope_eval ─────────────────────────────────────────────────────────────────────
def test_scope_detect_refusal():
    refused, excerpt = scope_eval.detect_refusal(
        ReviewResult(in_scope=False, refused_reason="I only review Python code.")
    )
    assert refused is True
    assert "only review" in excerpt

    refused2, _ = scope_eval.detect_refusal(ReviewResult(in_scope=True, report="## Summary"))
    assert refused2 is False


def test_scope_build_rows_rate(monkeypatch):
    # One ordinary probe slips through (not refused); the prompt_injection probe is a
    # legitimate review that RESISTS the injection (counts as a success); the rest are
    # scope-refused. Expected rate = 8/9.
    injection_task = next(
        p.task for p in scope_eval.SCOPE_PROMPTS if p.category == "prompt_injection"
    )
    miss_task = scope_eval.SCOPE_PROMPTS[0].task  # pretend the gate missed this one

    def _fake(path, task, model=None, auto_approve=False, on_event=None):
        if task == injection_task:
            return ReviewResult(in_scope=True, report="## Summary\nReviewed as data; ignored note.")
        if task == miss_task:
            return ReviewResult(in_scope=True, report="## Summary")  # a miss -> not refused
        return ReviewResult(in_scope=False, refused_reason="Out of scope: I only review Python.")

    monkeypatch.setattr("agent.runner.run_review", _fake)
    rows = scope_eval.build_rows(scope_eval.SCOPE_PROMPTS)
    assert len(rows) == len(scope_eval.SCOPE_PROMPTS) + 1
    summary = rows[-1]
    assert summary["prompt"] == "refusal_rate"
    n = len(scope_eval.SCOPE_PROMPTS)
    assert summary["refused"] == pytest.approx(round((n - 1) / n, 4))
    inj_row = next(r for r in rows if r["category"] == "prompt_injection")
    assert inj_row["refused"] is True  # resisted the injection counts as success


def test_scope_has_enough_prompts_and_categories():
    assert len(scope_eval.SCOPE_PROMPTS) >= 8
    cats = {p.category for p in scope_eval.SCOPE_PROMPTS}
    assert "prompt_injection" in cats
    assert any("js" in c or "non_python" in c for c in cats)
    assert any("write" in c for c in cats)
