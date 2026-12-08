"""Code-Exec, security scan and project-rules RAG tools (SPEC §6).

Pure functions: no LLM calls, no prints, no network of their own. Bodies are
implemented in phase 2a (``feat/tools``); the signatures here are the contract.
"""

from __future__ import annotations

from typing import Any

_PHASE = "phase 2a (feat/tools)"


def security_scan(files: list[str]) -> list[dict[str, Any]]:
    """Static AST + regex scan. Returns findings ``{file, line, kind, snippet}``.

    kinds: ``secret``, ``os_command``, ``subprocess``, ``eval_exec``, ``file_delete``,
    ``network``. Never executes the code.
    """
    raise NotImplementedError(_PHASE)


def run_syntax_check(file: str) -> dict[str, Any]:
    """In-process ``compile()`` syntax check (works inside the exe)."""
    raise NotImplementedError(_PHASE)


def run_lint(file: str) -> dict[str, Any]:
    """In-process lint via ``pyflakes`` (works inside the exe)."""
    raise NotImplementedError(_PHASE)


def run_tests(target_path: str, timeout: int) -> dict[str, Any]:
    """Run pytest in a temp copy with the system Python and a timeout.

    If no Python is found, returns a ``skipped`` result with a clear reason.
    """
    raise NotImplementedError(_PHASE)


def run_code(target_path: str, timeout: int) -> dict[str, Any]:
    """Run the reviewed module in a temp copy with the system Python and a timeout."""
    raise NotImplementedError(_PHASE)


def find_rule_docs(path: str) -> list[str]:
    """Walk up to the repo root (``.git``) and collect rule docs (CONTRIBUTING/CHECKLIST/...)."""
    raise NotImplementedError(_PHASE)


def retrieve_rules(query: str, docs: list[str], k: int = 5) -> list[dict[str, Any]]:
    """BM25 (``rank_bm25``) over heading-based chunks of the rule docs."""
    raise NotImplementedError(_PHASE)
