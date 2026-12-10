"""Tests for agent/runner.py — offline, with a fake compiled graph (no LLM, no network).

The real graph nodes are still stubs on this branch, so these tests monkeypatch
``agent.runner._compile_graph`` with a scripted fake graph to exercise the
runner's streaming, HITL resume, error mapping and result assembly.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent import runner
from agent.errors import ConfigError, LLMError


class _FakeInterrupt:
    """Mimics langgraph's Interrupt: only ``.value`` is read by the runner."""

    def __init__(self, value):
        self.value = value


class _FakeGraph:
    """A scripted compiled-graph double.

    ``scripts`` is a list of chunk-lists: one per ``stream()`` call (the first for
    the initial input, the next ones for each resume). ``final`` is what
    ``get_state(...).values`` returns.
    """

    def __init__(self, scripts, final):
        self._scripts = [list(s) for s in scripts]
        self._final = final
        self.stream_inputs = []

    def stream(self, inp, config=None, stream_mode=None):
        self.stream_inputs.append(inp)
        yield from self._scripts.pop(0)

    def get_state(self, config=None):
        return SimpleNamespace(values=self._final)


class _RaisingGraph:
    """A graph whose stream raises a given exception (to test error mapping)."""

    def __init__(self, exc):
        self._exc = exc

    def stream(self, inp, config=None, stream_mode=None):
        raise self._exc
        yield  # pragma: no cover - makes this a generator

    def get_state(self, config=None):
        return SimpleNamespace(values={})


def _patch_graph(monkeypatch, graph):
    monkeypatch.setattr(runner, "_compile_graph", lambda: graph)
    return graph


def test_emits_node_events_and_builds_result(monkeypatch):
    report = (
        "## Summary\nok\n\n## Verdict (Ready for PR / Needs changes)\nReady for PR\n\n"
        "## Findings\nnone\n"
    )
    final = {"report": report, "score": 4.0, "in_scope": True, "usage": []}
    _patch_graph(
        monkeypatch,
        _FakeGraph([[{"intake": {"files": ["a.py"]}}, {"scope_gate": {"in_scope": True}}]], final),
    )

    events = []
    result = runner.run_review("a.py", "do x", on_event=lambda k, p: events.append((k, p)))

    assert ("node", "intake") in events
    assert ("node", "scope_gate") in events
    assert result.in_scope is True
    assert result.report == report
    assert result.score == 4.0
    assert result.verdict == "Ready for PR"


def test_interrupt_chunk_does_not_emit_a_node_event(monkeypatch):
    final = {"report": "", "in_scope": True, "usage": []}
    graph = _patch_graph(
        monkeypatch,
        _FakeGraph(
            [
                [
                    {"security_scan": {"risk_level": "low"}},
                    {"__interrupt__": (_FakeInterrupt({"type": "approval", "action": "run"}),)},
                ],
                [{"project_rules": {"rules": []}}],
            ],
            final,
        ),
    )

    events = []
    runner.run_review("a.py", "t", auto_approve=True, on_event=lambda k, p: events.append((k, p)))

    node_names = [p for k, p in events if k == "node"]
    assert "security_scan" in node_names
    assert "project_rules" in node_names
    assert "__interrupt__" not in node_names
    # Two stream calls: initial input + one resume.
    assert len(graph.stream_inputs) == 2


def test_auto_approve_resumes_with_yes(monkeypatch):
    from langgraph.types import Command

    graph = _patch_graph(
        monkeypatch,
        _FakeGraph(
            [
                [{"__interrupt__": (_FakeInterrupt({"type": "approval", "action": "run"}),)}],
                [{"code_exec": {"exec_results": {}}}],
            ],
            {"in_scope": True, "report": "", "usage": []},
        ),
    )

    runner.run_review("a.py", "t", auto_approve=True)

    resume = graph.stream_inputs[1]
    assert isinstance(resume, Command)
    assert resume.resume == {"approved": True}


def test_hitl_decision_from_on_event_is_used_to_resume(monkeypatch):
    from langgraph.types import Command

    payloads = []

    def on_event(kind, payload):
        if kind == "hitl":
            payloads.append(payload)
            return {"approved": False}
        return None

    graph = _patch_graph(
        monkeypatch,
        _FakeGraph(
            [
                [
                    {
                        "__interrupt__": (
                            _FakeInterrupt(
                                {"type": "approval", "action": "run", "details": {"risk": "high"}}
                            ),
                        )
                    }
                ],
                [{"project_rules": {"rules": []}}],
            ],
            {"in_scope": True, "report": "", "usage": []},
        ),
    )

    runner.run_review("a.py", "t", on_event=on_event)

    assert payloads == [{"type": "approval", "action": "run", "details": {"risk": "high"}}]
    resume = graph.stream_inputs[1]
    assert isinstance(resume, Command)
    assert resume.resume == {"approved": False}


def test_no_handler_declines_by_default(monkeypatch):
    from langgraph.types import Command

    graph = _patch_graph(
        monkeypatch,
        _FakeGraph(
            [
                [{"__interrupt__": (_FakeInterrupt({"type": "approval", "action": "run"}),)}],
                [{"project_rules": {"rules": []}}],
            ],
            {"in_scope": True, "report": "", "usage": []},
        ),
    )

    runner.run_review("a.py", "t")  # no on_event, not auto_approve

    assert graph.stream_inputs[1].resume == {"approved": False}
    assert isinstance(graph.stream_inputs[1], Command)


def test_refuse_path_sets_in_scope_false_and_reason(monkeypatch):
    refusal = SimpleNamespace(type="ai", content="מצטער, אני סוקר קוד Python בלבד.")
    final = {
        "in_scope": False,
        "scope_reason": "not python",
        "messages": [SimpleNamespace(type="human", content="hi"), refusal],
        "usage": [],
    }
    _patch_graph(monkeypatch, _FakeGraph([[{"refuse": {}}]], final))

    result = runner.run_review("note.txt", "translate this")

    assert result.in_scope is False
    assert result.refused_reason == "מצטער, אני סוקר קוד Python בלבד."
    assert result.report == ""


def test_usage_is_aggregated_from_final_state(monkeypatch):
    usage = [
        {"node": "scope_gate", "cost_usd": 0.0, "theoretical_cost_usd": 0.001},
        {"node": "task_fit", "cost_usd": 0.0, "theoretical_cost_usd": 0.002},
    ]
    _patch_graph(
        monkeypatch,
        _FakeGraph([[{"scope_gate": {}}]], {"in_scope": True, "report": "", "usage": usage}),
    )

    result = runner.run_review("a.py", "t")

    assert result.usage == usage
    assert result.total_cost_usd == 0.0
    assert result.total_theoretical_cost_usd == pytest.approx(0.003)


def test_missing_key_maps_to_config_error(monkeypatch):
    _patch_graph(monkeypatch, _RaisingGraph(KeyError("OPENROUTER_API_KEY")))
    with pytest.raises(ConfigError):
        runner.run_review("a.py", "t")


@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, ConfigError), (402, LLMError), (429, LLMError)],
)
def test_provider_status_errors_are_mapped(monkeypatch, status, expected):
    exc = RuntimeError(f"Error code: {status} - provider said no")
    exc.status_code = status
    _patch_graph(monkeypatch, _RaisingGraph(exc))
    with pytest.raises(expected):
        runner.run_review("a.py", "t")


def test_unknown_error_maps_to_llm_error(monkeypatch):
    _patch_graph(monkeypatch, _RaisingGraph(RuntimeError("socket blew up")))
    with pytest.raises(LLMError):
        runner.run_review("a.py", "t")


def test_not_implemented_propagates(monkeypatch):
    # Real stub nodes raise NotImplementedError; the runner must not hide that.
    _patch_graph(monkeypatch, _RaisingGraph(NotImplementedError("phase 2b")))
    with pytest.raises(NotImplementedError):
        runner.run_review("a.py", "t")


def test_eof_during_review_propagates_not_mapped(monkeypatch):
    # stdin running out mid-HITL raises EOFError; it must NOT be mapped to an LLM error
    # (so the CLI can report "input ended" and exit cleanly, SPEC §10).
    _patch_graph(monkeypatch, _RaisingGraph(EOFError("EOF when reading a line")))
    with pytest.raises(EOFError):
        runner.run_review("a.py", "t")


# ── run_scope_check (free-text classification, SPEC §3) ────────────────


def test_run_scope_check_returns_in_scope_and_reason(monkeypatch):
    from agent import nodes

    monkeypatch.setattr(
        nodes, "scope_gate", lambda state, cfg: {"in_scope": False, "scope_reason": "general chat"}
    )
    in_scope, reason = runner.run_scope_check("what is the capital of France?")
    assert in_scope is False
    assert reason == "general chat"


def test_run_scope_check_maps_missing_key(monkeypatch):
    from agent import nodes

    def boom(state, cfg):
        raise KeyError("OPENROUTER_API_KEY")

    monkeypatch.setattr(nodes, "scope_gate", boom)
    with pytest.raises(ConfigError):
        runner.run_scope_check("hello")
