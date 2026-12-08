"""Graph nodes (SPEC §5). One function per node.

Nodes read/write ``ReviewState`` only; the LLM is created inside the node via
``get_llm(config)`` (never at import time). Bodies are implemented in phase 2b
(``feat/graph``); signatures and the read/write contract are fixed here.
"""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableConfig

from agent.state import ReviewState

_PHASE = "phase 2b (feat/graph)"


def intake(state: ReviewState) -> dict[str, Any]:
    """Parse path + task from the last user message; validate exists/.py/size."""
    raise NotImplementedError(_PHASE)


def scope_gate(state: ReviewState, config: RunnableConfig) -> dict[str, Any]:
    """LLM classifier (GuardRail + Gate): writes ``in_scope`` + ``scope_reason``."""
    raise NotImplementedError(_PHASE)


def refuse(state: ReviewState) -> dict[str, Any]:
    """Polite refusal + role statement for out-of-scope requests."""
    raise NotImplementedError(_PHASE)


def security_scan(state: ReviewState) -> dict[str, Any]:
    """Static scan tool: writes ``security_findings`` + ``risk_level``."""
    raise NotImplementedError(_PHASE)


def approve_exec(state: ReviewState) -> dict[str, Any]:
    """HITL: ask whether to run the code; writes ``exec_approved``."""
    raise NotImplementedError(_PHASE)


def code_exec(state: ReviewState) -> dict[str, Any]:
    """Run syntax/lint/tests in a temp copy with a timeout; writes ``exec_results``."""
    raise NotImplementedError(_PHASE)


def project_rules(state: ReviewState) -> dict[str, Any]:
    """RAG over the reviewed repo's rule docs; writes ``rules`` (empty if none)."""
    raise NotImplementedError(_PHASE)


def task_fit(state: ReviewState, config: RunnableConfig) -> dict[str, Any]:
    """LLM: logic bugs, gaps vs task, rule violations; writes ``analysis``."""
    raise NotImplementedError(_PHASE)


def draft_report(state: ReviewState, config: RunnableConfig) -> dict[str, Any]:
    """LLM: write the report in the fixed Markdown format (SPEC §5.1); writes ``report``."""
    raise NotImplementedError(_PHASE)


def evaluator(state: ReviewState, config: RunnableConfig) -> dict[str, Any]:
    """LLM-as-judge: writes ``score``, ``eval_feedback``, increments ``attempts``."""
    raise NotImplementedError(_PHASE)


def approve_save(state: ReviewState) -> dict[str, Any]:
    """HITL: ask whether to save the report; writes ``save_approved``."""
    raise NotImplementedError(_PHASE)


def save_report(state: ReviewState) -> dict[str, Any]:
    """Save the report to ``reports/<name>-<timestamp>.md``."""
    raise NotImplementedError(_PHASE)
