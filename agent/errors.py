"""Custom exceptions for the agent (SPEC §10).

Every expected failure raises one of these so the CLI can turn it into a single
readable ``[ERROR] <what> — <what to do>`` line instead of a raw traceback.
"""

from __future__ import annotations


class ReviewerError(Exception):
    """Base class for all expected agent errors."""


class InputError(ReviewerError):
    """Bad user input: missing/invalid path, not a .py file, size over the limit."""


class ConfigError(ReviewerError):
    """Bad configuration: missing API key, unknown model id."""


class LLMError(ReviewerError):
    """An LLM/provider call failed (OpenRouter 401/402/429, network, bad response)."""


class ExecError(ReviewerError):
    """Running the reviewed code / tests failed to even start (not a test failure)."""
