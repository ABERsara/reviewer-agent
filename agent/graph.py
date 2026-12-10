"""The review workflow graph (SPEC §4).

Exposes ``builder`` (uncompiled, used by the CLI/runner to compile with a
checkpointer) and ``graph = builder.compile()`` without a checkpointer, as the
store contract requires. Importing this module must not read keys or create an
LLM client (the LLM is built inside the nodes).
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from agent import config, nodes
from agent.state import ReviewState

builder = StateGraph(ReviewState)

builder.add_node("intake", nodes.intake)
builder.add_node("scope_gate", nodes.scope_gate)
builder.add_node("refuse", nodes.refuse)
builder.add_node("security_scan", nodes.security_scan)
builder.add_node("approve_exec", nodes.approve_exec)
builder.add_node("code_exec", nodes.code_exec)
builder.add_node("project_rules", nodes.project_rules)
builder.add_node("related_code", nodes.related_code)
builder.add_node("task_fit", nodes.task_fit)
builder.add_node("draft_report", nodes.draft_report)
builder.add_node("evaluator", nodes.evaluator)
builder.add_node("approve_save", nodes.approve_save)
builder.add_node("save_report", nodes.save_report)


def _route_scope(state: ReviewState) -> str:
    """scope_gate -> refuse (out of scope) or security_scan (in scope)."""
    return "security_scan" if state.get("in_scope", False) else "refuse"


def _route_exec(state: ReviewState) -> str:
    """approve_exec -> code_exec (approved) or skip to project_rules (declined)."""
    return "code_exec" if state.get("exec_approved", False) else "project_rules"


def _route_eval(state: ReviewState) -> str:
    """evaluator -> one bounded rewrite (draft_report) or continue (approve_save).

    ``evaluator`` increments ``attempts``, so after the first grade ``attempts == 1``
    (allow one rewrite) and after the rewrite's grade ``attempts == 2`` (stop). Hence
    ``< 2`` gives exactly one bounded rewrite.
    """
    if state.get("score", 5.0) < config.EVAL_MIN_SCORE and state.get("attempts", 0) < 2:
        return "draft_report"
    return "approve_save"


def _route_save(state: ReviewState) -> str:
    """approve_save -> save_report (approved) or END (declined)."""
    return "save_report" if state.get("save_approved", False) else END


builder.add_edge(START, "intake")
builder.add_edge("intake", "scope_gate")
builder.add_conditional_edges("scope_gate", _route_scope, ["refuse", "security_scan"])
builder.add_edge("refuse", END)
builder.add_edge("security_scan", "approve_exec")
builder.add_conditional_edges("approve_exec", _route_exec, ["code_exec", "project_rules"])
builder.add_edge("code_exec", "project_rules")
builder.add_edge("project_rules", "related_code")
builder.add_edge("related_code", "task_fit")
builder.add_edge("task_fit", "draft_report")
builder.add_edge("draft_report", "evaluator")
builder.add_conditional_edges("evaluator", _route_eval, ["draft_report", "approve_save"])
builder.add_conditional_edges("approve_save", _route_save, ["save_report", END])
builder.add_edge("save_report", END)

# Compiled without a checkpointer — the platform/server provides one (store contract).
graph = builder.compile()
