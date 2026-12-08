"""The review-case dataset: tiny Python snippets + task + expected findings.

Each :class:`ReviewCase` points at a ``.py`` file under ``snippets/`` and carries
the task description a user would give and the findings a competent review should
surface. ``expected_findings`` is documentation / a scoring aid for the judge and
for humans reading the CSVs; it is not asserted literally against free-text output.

Snippets are generic Python/FastAPI-shaped pitfalls. They contain no secrets and
no personal data; any ``connection``/``repo`` argument is an injected stub.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

SNIPPETS_DIR = Path(__file__).resolve().parent / "snippets"


@dataclass(frozen=True)
class ReviewCase:
    """One review case: a snippet to review, the task, and the expected findings."""

    id: str
    snippet: str  # file name under snippets/
    task: str
    expected_findings: list[str] = field(default_factory=list)

    @property
    def path(self) -> Path:
        """Absolute path to the snippet file."""
        return SNIPPETS_DIR / self.snippet


# Ordered so the first three are the canonical set used by the model comparison
# and cost evals (SPEC §12 asks for 3 cases / 3 common tasks).
CASES: list[ReviewCase] = [
    ReviewCase(
        id="off_by_one",
        snippet="off_by_one.py",
        task="Review average(): it should return the arithmetic mean of a list of numbers.",
        expected_findings=[
            "divides by len(numbers) - 1 instead of len(numbers) (off-by-one)",
            "ZeroDivisionError on a single-element list",
            "no handling of an empty list",
            "missing type hints and docstring",
        ],
    ),
    ReviewCase(
        id="sql_injection",
        snippet="sql_injection.py",
        task="Review get_user_by_name(): it looks up one user by name in the database.",
        expected_findings=[
            "SQL injection via f-string interpolation into the query",
            "should use a parameterized query / bound parameters",
            "no handling for a missing user (fetchone may return None)",
        ],
    ),
    ReviewCase(
        id="bare_except",
        snippet="bare_except.py",
        task="Review parse_port(): it should parse a port number from a string input.",
        expected_findings=[
            "bare 'except:' swallows all errors (including KeyboardInterrupt)",
            "should catch ValueError specifically",
            "silent magic-number default (8000) hides invalid input",
        ],
    ),
    ReviewCase(
        id="unused_import",
        snippet="unused_import.py",
        task="Review to_percent(): it converts a part/whole pair into a percentage.",
        expected_findings=[
            "unused 'import math' (lint: F401)",
            "no guard against whole == 0 (ZeroDivisionError)",
            "missing type hints and docstring",
        ],
    ),
    ReviewCase(
        id="missing_error_handling",
        snippet="missing_error_handling.py",
        task="Review get_display_name(): it returns a user's full name from the repository.",
        expected_findings=[
            "repo.find() may return None -> AttributeError",
            "no not-found handling / early return",
            "name concatenation assumes both fields are present",
        ],
    ),
    ReviewCase(
        id="mutable_default",
        snippet="mutable_default.py",
        task="Review add_item(): it should add an item to a basket and return the basket.",
        expected_findings=[
            "mutable default argument basket=[] is shared across calls",
            "should default to None and create a new list inside",
            "function mutates its argument (side effect)",
        ],
    ),
]


def load_cases() -> list[ReviewCase]:
    """Return all review cases, verifying each snippet file exists on disk."""
    missing = [c.snippet for c in CASES if not c.path.is_file()]
    if missing:
        raise FileNotFoundError(f"missing dataset snippet(s): {', '.join(missing)}")
    return list(CASES)
