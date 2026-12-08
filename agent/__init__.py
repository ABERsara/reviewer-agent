"""Reviewer Agent — a Python code reviewer built on LangGraph + OpenRouter.

Reviews Python code: runs lint/tests, checks safety, task fit and project rules,
and produces a report with a score and feedback. It never writes the code for the
user — it only reviews.
"""

__version__ = "1.0.0"
