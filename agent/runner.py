"""Single entry point for running a review (SPEC §14).

``run_review`` is the only entry used by both the CLI and the evals. It compiles
the graph with an ``InMemorySaver`` checkpointer, drives the HITL interrupts
(or auto-approves them in evals), collects usage, and returns a ``ReviewResult``.
Implemented in phase 2c (``feat/cli``).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from typing import Any

from agent import config
from agent.errors import ConfigError, LLMError, ReviewerError
from agent.state import ReviewResult

# ── Local constants (config.py is frozen for this phase) ───────────────
# ⚠️ DISCREPANCY: these are runner-local because config.py must not be edited
# in phase 2c. If reused elsewhere they should move to config.py.
_VERDICT_HEADING = re.compile(r"^#{1,6}\s*verdict\b", re.IGNORECASE)
_PROVIDER_STATUS = re.compile(r"\b(401|402|429)\b")
# Shown to intake (phase 2b) as the canonical message body; see _build_input().
_NO_TASK_PLACEHOLDER = "(no specific task was provided)"


def run_review(
    path: str,
    task: str,
    model: str | None = None,
    auto_approve: bool = False,
    on_event: Callable[[str, Any], None] | None = None,
) -> ReviewResult:
    """Run a full review of ``path`` for ``task`` and return a ``ReviewResult``.

    ``auto_approve`` answers every HITL interrupt with "yes" (evals only).
    ``on_event(kind, payload)`` receives streaming events: ``("node", name)`` on
    every node update and ``("hitl", payload)`` on each interrupt — the latter's
    return value is the decision dict used to resume the graph.
    """
    graph = _compile_graph()
    run_config = {
        "configurable": {
            "thread_id": uuid.uuid4().hex,
            "model": model or config.DEFAULT_MODEL,
        }
    }

    stream_input: Any = _build_input(path, task)
    try:
        # Drive the graph, pausing on each interrupt to resolve the HITL decision
        # and resuming until the stream ends without another interrupt.
        while True:
            interrupted = False
            for chunk in graph.stream(stream_input, config=run_config, stream_mode="updates"):
                if "__interrupt__" in chunk:
                    payload = chunk["__interrupt__"][0].value
                    decision = _resolve_hitl(payload, auto_approve, on_event)
                    stream_input = _resume_command(decision)
                    interrupted = True
                    break
                _emit_node_events(chunk, on_event)
            if not interrupted:
                break
    except (ReviewerError, NotImplementedError):
        # Our own errors (and not-yet-built nodes) pass through untouched.
        raise
    except EOFError:
        # stdin ran out while answering a HITL prompt — not an LLM failure. Let the
        # caller (the CLI) report "input ended" and exit cleanly (SPEC §10).
        raise
    except KeyError as exc:
        raise _map_key_error(exc) from exc
    except Exception as exc:  # noqa: BLE001 - map any provider/runtime error to a readable one
        raise _map_provider_error(exc) from exc

    return _build_result(_final_values(graph, run_config))


def run_scope_check(request: str, model: str | None = None) -> tuple[bool, str]:
    """Classify a free-text request with the scope gate only (one LLM call).

    Used by the CLI when the user types free text that is not a path: a general
    question or a "write it for me" request is out of scope, so the CLI refuses
    politely instead of treating the text as a file path (SPEC §3). Returns
    ``(in_scope, reason)``; provider/key errors are mapped like a normal review.
    """
    from langchain_core.messages import HumanMessage

    from agent import nodes

    state = {"messages": [HumanMessage(content=request)], "task": ""}
    run_config = {"configurable": {"model": model or config.DEFAULT_MODEL}}
    try:
        result = nodes.scope_gate(state, run_config)
    except (ReviewerError, NotImplementedError):
        raise
    except KeyError as exc:
        raise _map_key_error(exc) from exc
    except Exception as exc:  # noqa: BLE001
        raise _map_provider_error(exc) from exc
    return bool(result.get("in_scope", False)), str(result.get("scope_reason", ""))


# ── Graph wiring (patched in tests to avoid a real LLM) ────────────────


def _compile_graph():
    """Compile the shared ``builder`` with an in-memory checkpointer (SPEC §9).

    Kept as a tiny seam so tests can monkeypatch it with a fake compiled graph.
    """
    from langgraph.checkpoint.memory import InMemorySaver

    from agent.graph import builder

    return builder.compile(checkpointer=InMemorySaver())


def _resume_command(decision: dict[str, Any]):
    """Wrap a HITL decision in a ``Command(resume=...)`` for the next stream call."""
    from langgraph.types import Command

    return Command(resume=decision)


def _build_input(path: str, task: str) -> dict[str, Any]:
    """Build the initial graph input: a user message carrying the absolute path.

    Uses explicit ``PATH:``/``TASK:`` markers that intake's parser recognises
    (intake reads the path from the message). ``target_path``/``task`` are also
    seeded as a fallback; intake overwrites them from the parsed message.
    """
    from langchain_core.messages import HumanMessage

    body = task.strip() if task and task.strip() else _NO_TASK_PLACEHOLDER
    content = (
        "Please review the Python code at this path (review only — do not rewrite it).\n"
        f"PATH: {path}\n"
        f"TASK: {body}"
    )
    return {"messages": [HumanMessage(content=content)], "target_path": path, "task": task or ""}


# ── HITL resolution ────────────────────────────────────────────────────


def _resolve_hitl(
    payload: Any,
    auto_approve: bool,
    on_event: Callable[[str, Any], None] | None,
) -> dict[str, Any]:
    """Turn an interrupt payload into a resume decision dict ``{"approved": bool}``."""
    if auto_approve:
        return {"approved": True}
    if on_event is None:
        # No handler to ask: decline is the safe default (never runs code / saves).
        return {"approved": False}
    decision = on_event("hitl", payload)
    if isinstance(decision, dict):
        return decision
    return {"approved": bool(decision)}


def _emit_node_events(chunk: dict[str, Any], on_event: Callable[[str, Any], None] | None) -> None:
    """Emit a ``("node", name)`` event for each real node update in ``chunk``."""
    if on_event is None:
        return
    for node_name in chunk:
        if not node_name.startswith("__"):
            on_event("node", node_name)


# ── Result assembly ─────────────────────────────────────────────────────


def _final_values(graph, run_config) -> dict[str, Any]:
    """Read the final merged state values from the checkpointer."""
    snapshot = graph.get_state(run_config)
    values = getattr(snapshot, "values", None)
    return dict(values) if values else {}


def _build_result(final: dict[str, Any]) -> ReviewResult:
    """Assemble a ``ReviewResult`` from the final graph state."""
    report = final.get("report") or ""
    in_scope = bool(final.get("in_scope", True))
    # ``saved_path`` is a ReviewState channel (added in integration); save_report
    # writes it and we read it here (None when the user declined saving).
    saved_path = final.get("saved_path")

    return ReviewResult(
        report=report,
        score=_coerce_score(final.get("score")),
        verdict=_parse_verdict(report),
        saved_path=saved_path,
        in_scope=in_scope,
        refused_reason=("" if in_scope else _refusal_text(final)),
        usage=list(final.get("usage") or []),
    )


def _coerce_score(value: Any) -> float | None:
    """Return a float score, or None when the evaluator did not set one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _parse_verdict(report: str) -> str:
    """Extract the verdict: the first non-empty line under the ``## Verdict`` heading."""
    lines = report.splitlines()
    for i, line in enumerate(lines):
        if _VERDICT_HEADING.match(line.strip()):
            for nxt in lines[i + 1 :]:
                text = nxt.strip()
                if text:
                    return text.lstrip("*-# ").strip()
            return ""
    return ""


def _refusal_text(final: dict[str, Any]) -> str:
    """The refusal to show the user: the last AI message, else the scope reason."""
    for message in reversed(final.get("messages") or []):
        if _is_ai_message(message):
            content = getattr(message, "content", "")
            if content:
                return content if isinstance(content, str) else str(content)
    return final.get("scope_reason") or ""


def _is_ai_message(message: Any) -> bool:
    return getattr(message, "type", None) == "ai" or type(message).__name__ == "AIMessage"


# ── Error mapping (SPEC §10) ─────────────────────────────────────────────


def _map_key_error(exc: KeyError) -> ReviewerError:
    """A missing environment key (e.g. the API key) becomes a ``ConfigError``."""
    if "OPENROUTER_API_KEY" in str(exc):
        return ConfigError(
            "OPENROUTER_API_KEY is missing — add it to your .env file (see .env.example)"
        )
    return LLMError(f"Unexpected error while running the review — {exc}")


def _map_provider_error(exc: Exception) -> ReviewerError:
    """Map an OpenRouter/provider error to a readable ``ConfigError``/``LLMError``."""
    status = _status_code(exc)
    if status == 401:
        return ConfigError(
            "OPENROUTER_API_KEY was rejected (401) — check the key is correct and valid in .env"
        )
    if status == 402:
        return LLMError("No OpenRouter credit (402) — add credit or pick a free model with --model")
    if status == 429:
        return LLMError("OpenRouter rate limit exceeded (429) — wait a moment and try again")
    return LLMError(f"The LLM call failed — {exc}")


def _status_code(exc: Exception) -> int | None:
    """Best-effort HTTP status from a provider exception (attribute, response, or text)."""
    for attr in ("status_code", "http_status", "code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    value = getattr(response, "status_code", None)
    if isinstance(value, int):
        return value
    match = _PROVIDER_STATUS.search(str(exc))
    return int(match.group(1)) if match else None
