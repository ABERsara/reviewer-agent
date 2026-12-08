"""Single entry point for running a review (SPEC §14).

``run_review`` is the only entry used by both the CLI and the evals. It compiles
the graph with an ``InMemorySaver`` checkpointer, drives the HITL interrupts
(or auto-approves them in evals), collects usage, and returns a ``ReviewResult``.
Implemented in phase 2c (``feat/cli``).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent.state import ReviewResult


def run_review(
    path: str,
    task: str,
    model: str | None = None,
    auto_approve: bool = False,
    on_event: Callable[[str, Any], None] | None = None,
) -> ReviewResult:
    """Run a full review of ``path`` for ``task`` and return a ``ReviewResult``.

    ``auto_approve`` answers every HITL interrupt with "yes" (evals only).
    ``on_event(kind, payload)`` receives streaming events (node entry, HITL, usage).
    """
    raise NotImplementedError("phase 2c (feat/cli)")
