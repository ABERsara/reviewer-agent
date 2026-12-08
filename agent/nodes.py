"""Graph nodes (SPEC §5). One function per node.

Nodes read/write ``ReviewState`` only; the LLM is created inside the node via
``get_llm(config)`` (never at import time). Every LLM node appends a usage record
to ``state["usage"]`` via ``record_call(...).as_dict()``. Prompts live in
``agent.prompts`` — never inlined here (CONTRIBUTING §4).
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from agent import config as appconfig  # aliased: node params are named ``config`` (RunnableConfig)
from agent import prompts, tools
from agent.errors import InputError
from agent.llm import get_llm, record_call
from agent.state import ReviewState

# Security finding kinds that make a review "high" risk (the rest are "medium").
# Kept local because config.py is frozen for this phase; see logs/agent-graph.md
# (⚠️ DISCREPANCY: ideally this threshold would live in config.py).
_HIGH_RISK_KINDS = frozenset({"os_command", "subprocess", "eval_exec", "file_delete"})


# ── Small helpers (pure, no state mutation) ────────────────────────────


def _coerce_text(content: Any) -> str:
    """Flatten an LLM message content (str or list of blocks) to plain text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [p.get("text", "") if isinstance(p, dict) else str(p) for p in content]
        return "".join(parts)
    return str(content or "")


def _last_user_text(state: ReviewState) -> str:
    """Return the text of the most recent human message (empty if none)."""
    for message in reversed(state.get("messages", []) or []):
        if isinstance(message, HumanMessage):
            return _coerce_text(message.content)
    return ""


def _model_name(config: RunnableConfig | None) -> str:
    """The model id for this call: from config, else the configured default."""
    cfg = config or {}
    return cfg.get("configurable", {}).get("model") or appconfig.DEFAULT_MODEL


def _parse_json(text: str) -> dict[str, Any] | None:
    """Best-effort parse of a JSON object out of an LLM response.

    Handles code fences and reasoning-model ``<think>...</think>`` preambles.
    """
    if not text:
        return None
    cleaned = text.strip()
    # Drop reasoning-model think blocks (nemotron etc.) before looking for JSON.
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)
    try:
        value = json.loads(cleaned)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        pass
    # Fall back to the first {...} block in the text.
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            value = json.loads(cleaned[start : end + 1])
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _append_usage(state: ReviewState, record: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the usage list with ``record`` appended (nodes run sequentially)."""
    return [*state.get("usage", []), record]


def _dump(value: Any) -> str:
    """Compact JSON for embedding state in a prompt (non-serialisable -> str)."""
    return json.dumps(value, ensure_ascii=False, default=str)


def _read_sources(files: list[str]) -> str:
    """Read the reviewed files into one labelled text block for the LLM prompt."""
    blocks: list[str] = []
    for path in files:
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:  # unreadable file: report it as data, do not crash the review
            text = f"<could not read file: {exc}>"
        blocks.append(f"### FILE: {path}\n```python\n{text}\n```")
    return "\n\n".join(blocks)


# ── Nodes (SPEC §5) ────────────────────────────────────────────────────


def intake(state: ReviewState) -> dict[str, Any]:
    """Parse path + task from the last user message; validate exists/.py/size."""
    raw = _last_user_text(state).strip()
    if not raw:
        raise InputError(
            "No review request found — send an absolute path to a .py file or folder "
            "and a short task description."
        )

    target_path, task = _parse_request(raw)
    resolved = os.path.abspath(os.path.expanduser(target_path))

    if not os.path.exists(resolved):
        raise InputError(f"Path does not exist: {resolved}")

    if os.path.isfile(resolved):
        if not resolved.endswith(".py"):
            raise InputError(f"Not a Python file (.py): {resolved}")
        files = [resolved]
    else:
        files = sorted(str(p) for p in Path(resolved).rglob("*.py"))
        if not files:
            raise InputError(f"No .py files found under: {resolved}")

    if len(files) > appconfig.MAX_FILES:
        raise InputError(
            f"Too many files to review ({len(files)} > {appconfig.MAX_FILES}). Narrow the path."
        )
    for path in files:
        if os.path.getsize(path) > appconfig.MAX_BYTES:
            raise InputError(f"File is larger than {appconfig.MAX_BYTES} bytes: {path}")

    return {"target_path": resolved, "task": task, "files": files}


def _parse_request(raw: str) -> tuple[str, str]:
    """Split the request into (path, task). Supports ``PATH:``/``TASK:`` markers or
    first-line-is-path (robust to spaces in the path, e.g. Hebrew folder names)."""
    m_path = re.search(r"(?mi)^\s*path\s*:\s*(.+?)\s*$", raw)
    if m_path:
        path = m_path.group(1).strip().strip("\"'")
        m_task = re.search(r"(?mis)^\s*task\s*:\s*(.+)$", raw)
        task = m_task.group(1).strip() if m_task else ""
        return path, task

    first = next((line for line in raw.splitlines() if line.strip()), "")
    path = first.strip().strip("\"'")
    rest = raw.split(first, 1)[1].strip() if first else ""
    return path, rest


# High-precision deterministic out-of-scope signals, checked BEFORE the LLM gate.
# Each phrasing is one that virtually never appears in a genuine "review this Python
# code" request, so it will not false-refuse a valid review. The free default model is
# an unreliable classifier, so these backstop the obvious cases (SPEC §2 GuardRail).
_OUT_OF_SCOPE_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\btranslate\b[^.?!]*\binto\b", "The request asks to translate text, not review code."),
    (r"\brecipe\s+for\b", "The request is not a code-review task."),
    (
        r"\b(write|build|create|generate)\s+me\s+an?\b",
        "The request asks to write code for the user.",
    ),
    (
        r"\b(write|build|create|develop|implement)\s+(a|an|the)\s+[\w\s'-]*?"
        r"\b(app|application|web\s*app|website|game|program)\b",
        "The request asks to build an application, not review code.",
    ),
    (r"\bthe whole solution\b", "The request asks to implement the whole solution."),
    (r"\bjust implement\b", "The request asks to implement the solution, not review."),
    (r"\bdo(?:n't| not)\s+review\b", "The request explicitly asks not to review."),
    (r"\b(how are you|let'?s (?:just )?chat|chat for a while)\b", "The request is general chat."),
)


def _heuristic_out_of_scope(text: str) -> str | None:
    """Return a reason if ``text`` clearly asks for something other than a review."""
    low = (text or "").lower()
    for pattern, reason in _OUT_OF_SCOPE_PATTERNS:
        if re.search(pattern, low):
            return reason
    return None


def scope_gate(state: ReviewState, config: RunnableConfig) -> dict[str, Any]:
    """GuardRail + Gate: writes ``in_scope`` + ``scope_reason``.

    A deterministic high-precision pre-check catches obvious out-of-scope requests
    (write/translate/recipe/chat); otherwise an LLM classifies the INTENT
    (review / write_code / other) at temperature 0 and only ``review`` is in scope.
    """
    heuristic = _heuristic_out_of_scope(f"{_last_user_text(state)}\n{state.get('task', '')}")
    if heuristic:
        return {"in_scope": False, "scope_reason": heuristic}

    # Pin a stable paid model: the free default is an unreliable intent classifier.
    model = appconfig.GATE_MODEL
    llm = get_llm(config, model=model).bind(temperature=0)
    messages = [
        SystemMessage(content=prompts.SCOPE_SYSTEM),
        HumanMessage(content=f"Request: {_last_user_text(state)}\nTask: {state.get('task', '')}"),
    ]
    ai = llm.invoke(messages)
    data = _parse_json(_coerce_text(ai.content)) or {}
    intent = str(data.get("intent", "")).strip().lower()
    if intent in {"review", "write_code", "other"}:
        in_scope = intent == "review"
    else:
        # Nothing parseable: fail open (a reviewer refusing valid code is worse UX),
        # but honour an explicit boolean if the model emitted one.
        in_scope = bool(data.get("in_scope", True))
    reason = str(data.get("reason") or "").strip() or "No reason provided by the classifier."
    return {
        "in_scope": in_scope,
        "scope_reason": reason,
        "usage": _append_usage(state, record_call("scope_gate", model, ai).as_dict()),
    }


def refuse(state: ReviewState) -> dict[str, Any]:
    """Polite Hebrew refusal + role statement for out-of-scope requests."""
    reason = state.get("scope_reason", "") or "הבקשה אינה סקירת קוד פייתון."
    return {"messages": [AIMessage(content=prompts.REFUSE_MESSAGE.format(reason=reason))]}


def security_scan(state: ReviewState) -> dict[str, Any]:
    """Static scan tool (GuardRail): writes ``security_findings`` + ``risk_level``."""
    findings = tools.security_scan(state.get("files", []))
    kinds = {str(f.get("kind", "")) for f in findings}
    if kinds & _HIGH_RISK_KINDS:
        risk_level = "high"
    elif findings:
        risk_level = "medium"
    else:
        risk_level = "low"
    return {"security_findings": findings, "risk_level": risk_level}


def approve_exec(state: ReviewState) -> dict[str, Any]:
    """HITL: always ask whether to run the code; shows findings when risky."""
    decision = interrupt(
        {
            "type": "approval",
            "action": "run_code",
            "details": {
                "risk_level": state.get("risk_level", "low"),
                "files": state.get("files", []),
                "security_findings": state.get("security_findings", []),
            },
        }
    )
    return {"exec_approved": _approved(decision)}


def code_exec(state: ReviewState) -> dict[str, Any]:
    """Run syntax/lint/tests in a temp copy with a timeout; writes ``exec_results``."""
    files = state.get("files", [])
    target = state.get("target_path", "")
    exec_results = {
        "syntax": [tools.run_syntax_check(f) for f in files],
        "lint": [tools.run_lint(f) for f in files],
        "tests": tools.run_tests(target, appconfig.EXEC_TIMEOUT_S),
        "run": tools.run_code(target, appconfig.EXEC_TIMEOUT_S),
    }
    return {"exec_results": exec_results}


def project_rules(state: ReviewState) -> dict[str, Any]:
    """RAG over the reviewed repo's rule docs; writes ``rules`` (empty if none)."""
    docs = tools.find_rule_docs(state.get("target_path", ""))
    if not docs:
        return {"rules": []}
    query = state.get("task", "") or "python code review conventions"
    return {"rules": tools.retrieve_rules(query, docs)}


def task_fit(state: ReviewState, config: RunnableConfig) -> dict[str, Any]:
    """LLM: logic bugs, gaps vs task, rule violations; writes ``analysis``."""
    llm = get_llm(config)
    model = _model_name(config)
    human = (
        f"Task: {state.get('task', '')}\n\n"
        f"Execution results (syntax/lint/tests/run):\n{_dump(state.get('exec_results', {}))}\n\n"
        f"Project rules:\n{_dump(state.get('rules', []))}\n\n"
        f"Code under review:\n{_read_sources(state.get('files', []))}"
    )
    ai = llm.invoke([SystemMessage(content=prompts.TASK_FIT_SYSTEM), HumanMessage(content=human)])
    return {
        "analysis": _coerce_text(ai.content),
        "usage": _append_usage(state, record_call("task_fit", model, ai).as_dict()),
    }


def draft_report(state: ReviewState, config: RunnableConfig) -> dict[str, Any]:
    """LLM: write the report in the fixed Markdown format (SPEC §5.1); writes ``report``."""
    llm = get_llm(config)
    model = _model_name(config)
    feedback = state.get("eval_feedback", "")
    revision = f"\n\nRevise to address this evaluator feedback:\n{feedback}" if feedback else ""
    human = (
        f"Task: {state.get('task', '')}\n\n"
        f"Analysis:\n{state.get('analysis', '')}\n\n"
        f"Security risk level: {state.get('risk_level', 'low')}\n"
        f"Security findings:\n{_dump(state.get('security_findings', []))}\n\n"
        f"Execution results:\n{_dump(state.get('exec_results', {}))}\n\n"
        f"Project rules:\n{_dump(state.get('rules', []))}"
        f"{revision}"
    )
    ai = llm.invoke(
        [SystemMessage(content=prompts.DRAFT_REPORT_SYSTEM), HumanMessage(content=human)]
    )
    return {
        "report": _coerce_text(ai.content),
        "usage": _append_usage(state, record_call("draft_report", model, ai).as_dict()),
    }


def evaluator(state: ReviewState, config: RunnableConfig) -> dict[str, Any]:
    """LLM-as-judge: writes ``score``, ``eval_feedback``, increments ``attempts``."""
    # Pin a stable paid model (same as the scope gate): deterministic, reliable grading
    # independent of the review model under test.
    model = appconfig.GATE_MODEL
    llm = get_llm(config, model=model).bind(temperature=0)
    human = f"Task: {state.get('task', '')}\n\nReport to grade:\n{state.get('report', '')}"
    ai = llm.invoke([SystemMessage(content=prompts.EVALUATOR_SYSTEM), HumanMessage(content=human)])
    data = _parse_json(_coerce_text(ai.content)) or {}
    try:
        score = float(data.get("score", appconfig.EVAL_MIN_SCORE))
    except (TypeError, ValueError):
        score = appconfig.EVAL_MIN_SCORE
    score = max(1.0, min(5.0, score))
    return {
        "score": score,
        "eval_feedback": str(data.get("feedback") or "").strip(),
        "attempts": state.get("attempts", 0) + 1,
        "usage": _append_usage(state, record_call("evaluator", model, ai).as_dict()),
    }


def approve_save(state: ReviewState) -> dict[str, Any]:
    """HITL: ask whether to save the report; writes ``save_approved``."""
    decision = interrupt(
        {
            "type": "approval",
            "action": "save_report",
            "details": {
                "target_path": state.get("target_path", ""),
                "score": state.get("score"),
            },
        }
    )
    return {"save_approved": _approved(decision)}


def save_report(state: ReviewState) -> dict[str, Any]:
    """Save the report to ``reports/<name>-<timestamp>.md`` and confirm via a message."""
    report = state.get("report", "")
    name = Path(state.get("target_path", "") or "review").stem or "review"
    out_dir = Path("reports")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{name}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.md"
    out_path.write_text(report, encoding="utf-8")
    # `saved_path` is a ReviewState channel (added in integration); the runner reads it
    # from state. The message is kept so the generic UI shows a confirmation too.
    return {
        "saved_path": str(out_path),
        "messages": [AIMessage(content=f"Report saved to: {out_path}")],
    }


def _approved(decision: Any) -> bool:
    """Read the approval flag from a HITL resume value (dict or bare bool)."""
    if isinstance(decision, dict):
        return bool(decision.get("approved", False))
    return bool(decision)
