"""Skeleton tests: modules import with no API key, the graph compiles, state is complete.

These run offline and guard the store contract ("import works without .env").
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

AGENT_MODULES = [
    "agent",
    "agent.config",
    "agent.errors",
    "agent.llm",
    "agent.state",
    "agent.tools",
    "agent.prompts",
    "agent.nodes",
    "agent.graph",
    "agent.runner",
    "agent.cli",
]

EXPECTED_NODES = {
    "intake",
    "scope_gate",
    "refuse",
    "security_scan",
    "approve_exec",
    "code_exec",
    "project_rules",
    "task_fit",
    "draft_report",
    "evaluator",
    "approve_save",
    "save_report",
}

STATE_FIELDS = {
    "target_path",
    "task",
    "files",
    "in_scope",
    "scope_reason",
    "security_findings",
    "risk_level",
    "exec_approved",
    "exec_results",
    "rules",
    "analysis",
    "report",
    "score",
    "eval_feedback",
    "attempts",
    "save_approved",
    "usage",
}


@pytest.mark.parametrize("name", AGENT_MODULES)
def test_modules_import_without_api_key(name, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    importlib.import_module(name)  # must not raise / must not need a key


def test_graph_compiles_and_has_all_nodes():
    from agent.graph import graph

    assert graph is not None
    assert EXPECTED_NODES.issubset(set(graph.get_graph().nodes))


def test_state_has_all_spec_fields():
    from agent.state import ReviewState

    assert STATE_FIELDS.issubset(set(ReviewState.__annotations__))


def test_fixtures_exist():
    fixtures = Path(__file__).parent / "fixtures"
    for name in ("good.py", "buggy.py", "dangerous.py"):
        assert (fixtures / name).is_file()


def test_result_cost_aggregation():
    from agent.state import ReviewResult

    r = ReviewResult(usage=[{"cost_usd": 0.0, "theoretical_cost_usd": 0.001}])
    assert r.total_cost_usd == 0.0
    assert r.total_theoretical_cost_usd == pytest.approx(0.001)


def test_intake_validates_input():
    # Phase 2b (feat/graph) implements the nodes; intake now validates its input
    # (an empty request raises InputError) instead of the phase-1 NotImplementedError.
    from agent import nodes
    from agent.errors import InputError

    with pytest.raises(InputError):
        nodes.intake({})
