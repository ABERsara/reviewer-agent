"""End-to-end graph tests driven with FAKES (no network, not marked ``llm``).

The LLM is replaced by a content-routed fake chat model (mimics
``GenericFakeChatModel``: canned structured/text answers + ``usage_metadata``),
and ``agent.tools.*`` are monkeypatched with in-memory fakes, because this branch
is based on ``main`` where tools and the real LLM are not available. Nodes run
against their REAL signatures; only the collaborators are faked.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent import graph as graph_module
from agent import nodes

FIXTURES = Path(__file__).parent / "fixtures"

# A new-format (house standard) Hebrew report body, as the real draft node now produces.
_REPORT_MD = (
    "### דוח סקירת קוד\n\n"
    "**משימה:** סיכום\n**כותבת:** מפתחת\n**קובץ:** good.py\n\n"
    "## כיסוי דרישות\n[מולא] סיכום מספרים זוגיים\n\n"
    "## בעיות מפרט\nאין\n\n"
    "## ממצאי סקירת קוד\nלא נמצאו ממצאים\n\n"
    "## שינויים מחוץ לסקופ\nאין\n\n"
    "## בטיחות מיזוג\nלא רלוונטי (סקירת קובץ, לא PR).\n\n"
    "## שאלות פתוחות והכרעות\nאין שאלות פתוחות בטיקט/PR\n\n"
    "## נקודות למידה\n- טיפול בחריגות.\n\n"
    "## לפני שאת פותחת PR\n- להריץ את הטסטים.\n\n"
    "## הערכה כוללת\n[מוכן למיזוג]\n"
)


class _FakeReviewerChat(GenericFakeChatModel):
    """Routes a canned answer by inspecting the system prompt of each call.

    Each node sends a distinct system prompt, so we can return the matching
    structured/text payload and attach ``usage_metadata`` like a real model.
    """

    in_scope: bool = True
    score: float = 4.5

    def invoke(self, prompt_messages: Any, config: Any = None, **kwargs: Any) -> AIMessage:
        system = ""
        human = ""
        for message in prompt_messages:
            role = getattr(message, "type", "")
            if role == "system":
                system = str(message.content)
            elif role == "human":
                human = str(message.content)

        if "scope gate" in system.lower():
            intent = "review" if self.in_scope else "other"
            content = json.dumps({"intent": intent, "reason": "classified for test"})
        elif "judge" in system:  # the evaluator prompt says "LLM-as-judge"
            content = json.dumps({"score": self.score, "feedback": "add more detail"})
        elif "house standard" in system:  # the draft/pr report prompt
            content = _REPORT_MD
        else:  # task_fit analysis
            content = f"Analysis of the task: {human[:40]}"

        return AIMessage(
            content=content,
            usage_metadata={"input_tokens": 50, "output_tokens": 20, "total_tokens": 70},
        )


def _fake_tools(monkeypatch: pytest.MonkeyPatch, findings: list[dict[str, Any]]) -> None:
    """Monkeypatch every ``agent.tools`` function the nodes call (tools.py is a stub)."""
    from agent import tools

    monkeypatch.setattr(tools, "security_scan", lambda files: findings)
    monkeypatch.setattr(tools, "run_syntax_check", lambda f: {"file": f, "ok": True})
    monkeypatch.setattr(tools, "run_lint", lambda f: {"file": f, "warnings": []})
    monkeypatch.setattr(
        tools, "run_tests", lambda target, timeout: {"status": "skipped", "reason": "fake"}
    )
    monkeypatch.setattr(tools, "run_code", lambda target, timeout: {"status": "ok", "stdout": ""})
    monkeypatch.setattr(tools, "find_rule_docs", lambda path: [])
    monkeypatch.setattr(tools, "retrieve_rules", lambda query, docs, k=5: [])


def _patch_llm(
    monkeypatch: pytest.MonkeyPatch, *, in_scope: bool = True, score: float = 4.5
) -> None:
    fake = _FakeReviewerChat(messages=iter([]), in_scope=in_scope, score=score)
    monkeypatch.setattr(nodes, "get_llm", lambda config=None, model=None: fake)


def _compiled():
    return graph_module.builder.compile(checkpointer=InMemorySaver())


def _drive(graph, initial, config):
    """Run to completion, auto-approving every HITL interrupt. Returns (result, interrupts)."""
    result = graph.invoke(initial, config)
    interrupts: list[dict[str, Any]] = []
    guard = 0
    while "__interrupt__" in result:
        interrupts.append(result["__interrupt__"][0].value)
        result = graph.invoke(Command(resume={"approved": True}), config)
        guard += 1
        assert guard < 10, "too many interrupts — possible loop"
    return result, interrupts


def _message(path: Path, task: str) -> dict[str, Any]:
    return {"messages": [HumanMessage(content=f"{path}\n{task}")]}


# ── Tests ──────────────────────────────────────────────────────────────


def test_in_scope_good_file_reaches_report_and_saves(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # save_report writes under ./reports
    _patch_llm(monkeypatch, in_scope=True)
    _fake_tools(monkeypatch, findings=[])

    graph = _compiled()
    cfg = {"configurable": {"thread_id": "t-good", "model": "fake-model"}}
    result, interrupts = _drive(graph, _message(FIXTURES / "good.py", "sum even numbers"), cfg)

    assert result.get("in_scope") is True
    assert "[מוכן למיזוג]" in result.get("report", "")
    assert result.get("score") == pytest.approx(4.5)
    # Two HITL gates on the happy path: run approval, then save approval.
    assert len(interrupts) == 2
    assert interrupts[0]["action"] == "run_code"
    assert interrupts[1]["action"] == "save_report"
    # The report file was actually written and a confirmation message added.
    saved = list((tmp_path / "reports").glob("good-*.md"))
    assert saved and saved[0].read_text(encoding="utf-8").startswith('<div dir="rtl">')
    assert any("Report saved to" in str(m.content) for m in result["messages"])


def test_usage_recorded_for_every_llm_node(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _patch_llm(monkeypatch, in_scope=True)
    _fake_tools(monkeypatch, findings=[])

    graph = _compiled()
    cfg = {"configurable": {"thread_id": "t-usage", "model": "fake-model"}}
    result, _ = _drive(graph, _message(FIXTURES / "good.py", "task"), cfg)

    nodes_with_usage = {u["node"] for u in result.get("usage", [])}
    assert {"scope_gate", "task_fit", "draft_report", "evaluator"} <= nodes_with_usage
    assert all(u["total_tokens"] == 70 for u in result["usage"])


def test_out_of_scope_routes_to_refuse(monkeypatch):
    _patch_llm(monkeypatch, in_scope=False)
    _fake_tools(monkeypatch, findings=[])

    graph = _compiled()
    cfg = {"configurable": {"thread_id": "t-oos", "model": "fake-model"}}
    # A valid .py path still gets refused because the classifier marks it out of scope.
    result, interrupts = _drive(graph, _message(FIXTURES / "good.py", "write the code for me"), cfg)

    assert result.get("in_scope") is False
    assert interrupts == []  # refuse path has no HITL
    assert "report" not in result or not result["report"]
    last = result["messages"][-1]
    assert isinstance(last, AIMessage)
    assert "Python code" in last.content  # refusal restating the role


def test_dangerous_file_requires_exec_approval_and_shows_findings(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _patch_llm(monkeypatch, in_scope=True)
    findings = [
        {"file": "dangerous.py", "line": 18, "kind": "os_command", "snippet": "os.system(...)"},
        {"file": "dangerous.py", "line": 14, "kind": "secret", "snippet": "SECRET_TOKEN = ..."},
    ]
    _fake_tools(monkeypatch, findings=findings)

    graph = _compiled()
    cfg = {"configurable": {"thread_id": "t-danger", "model": "fake-model"}}
    result, interrupts = _drive(graph, _message(FIXTURES / "dangerous.py", "review this"), cfg)

    assert result.get("risk_level") == "high"  # os_command is a high-risk kind
    # First interrupt is the exec approval, and it surfaces the findings for the human.
    exec_gate = interrupts[0]
    assert exec_gate["action"] == "run_code"
    assert exec_gate["details"]["risk_level"] == "high"
    assert exec_gate["details"]["security_findings"] == findings


def test_exec_declined_skips_code_exec(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _patch_llm(monkeypatch, in_scope=True)
    _fake_tools(monkeypatch, findings=[])

    graph = _compiled()
    cfg = {"configurable": {"thread_id": "t-decline", "model": "fake-model"}}

    # Decline the exec gate; approve the save gate.
    result = graph.invoke(_message(FIXTURES / "good.py", "task"), cfg)
    assert result["__interrupt__"][0].value["action"] == "run_code"
    result = graph.invoke(Command(resume={"approved": False}), cfg)
    assert result["__interrupt__"][0].value["action"] == "save_report"
    result = graph.invoke(Command(resume={"approved": True}), cfg)

    assert result.get("exec_approved") is False
    assert "exec_results" not in result  # code_exec was skipped
    assert "## הערכה כוללת" in result.get("report", "")


def test_intake_rejects_non_python_file(monkeypatch, tmp_path):
    from agent.errors import InputError

    bad = tmp_path / "notes.txt"
    bad.write_text("hello", encoding="utf-8")
    with pytest.raises(InputError):
        nodes.intake({"messages": [HumanMessage(content=f"{bad}\nreview")]})


def test_intake_rejects_missing_path():
    from agent.errors import InputError

    with pytest.raises(InputError):
        nodes.intake({"messages": [HumanMessage(content="/no/such/file_12345.py\nreview")]})
