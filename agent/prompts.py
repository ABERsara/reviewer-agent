"""Prompt templates for the LLM nodes (SPEC §8; CONTRIBUTING §4: prompts live here).

Filled in phase 2b when the nodes are implemented. Kept as named constants so
nodes never inline prompt text.
"""

from __future__ import annotations

# scope_gate: classify whether the request is a Python code review (in scope).
SCOPE_SYSTEM = ""  # TODO(phase 2b)

# task_fit: judge whether the code fulfils the task and the project rules.
TASK_FIT_SYSTEM = ""  # TODO(phase 2b)

# draft_report: write the review report in the fixed Markdown format (SPEC §5.1).
DRAFT_REPORT_SYSTEM = ""  # TODO(phase 2b)

# evaluator: grade the draft report against the rubric (evals/rubric.md).
EVALUATOR_SYSTEM = ""  # TODO(phase 2b)
