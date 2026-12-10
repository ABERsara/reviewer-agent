"""State schema and result type (SPEC §7, §14).

``ReviewState`` extends ``MessagesState`` so the generic UI can show the
conversation. All non-message fields are optional at runtime (nodes fill them
in as the review progresses); ``total=False`` keeps partial updates valid.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from langgraph.graph import MessagesState


class ReviewState(MessagesState, total=False):
    """The review graph's working state. See SPEC §5 for which node writes what."""

    target_path: str
    task: str
    files: list[str]
    in_scope: bool
    scope_reason: str
    security_findings: list[dict[str, Any]]
    risk_level: str
    exec_approved: bool
    exec_results: dict[str, Any]
    rules: list[dict[str, Any]]
    repo_map: list[str]
    related_code: list[dict[str, Any]]
    analysis: str
    report: str
    score: float
    eval_feedback: str
    attempts: int
    save_approved: bool
    saved_path: str
    usage: list[dict[str, Any]]


@dataclass
class ReviewResult:
    """What ``runner.run_review`` returns to the CLI and the evals (SPEC §14)."""

    report: str = ""
    score: float | None = None
    verdict: str = ""
    saved_path: str | None = None
    in_scope: bool = True
    refused_reason: str = ""
    usage: list[dict[str, Any]] = field(default_factory=list)

    @property
    def total_cost_usd(self) -> float:
        return sum(float(u.get("cost_usd", 0.0)) for u in self.usage)

    @property
    def total_theoretical_cost_usd(self) -> float:
        return sum(float(u.get("theoretical_cost_usd", 0.0)) for u in self.usage)
