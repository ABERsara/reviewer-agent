"""Curated, allowlisted documentation links for the report's Learning Points (SPEC §5.1).

The review report's "learning points" section may cite **only** a URL from this list. A
link the LLM emits that is not here is stripped in post-processing (``agent.report_format``),
so a hallucinated or off-list URL never reaches the reader. Keeping the list curated and
small means every link is an official, stable source.

Each URL is verified to return HTTP 200 before it is committed (see
``tests/test_resources.py`` / the check script). No key or network call at import time.
"""

from __future__ import annotations

# Topic -> official documentation URL. The LLM is shown this map and picks by relevance;
# the key is a hint, the value is the only thing that may appear in the report.
RESOURCES: dict[str, str] = {
    # Python language & stdlib
    "python": "https://docs.python.org/3/",
    "python-errors": "https://docs.python.org/3/tutorial/errors.html",
    "python-exceptions": "https://docs.python.org/3/library/exceptions.html",
    "python-context-managers": "https://docs.python.org/3/reference/datamodel.html#context-managers",
    "python-data-structures": "https://docs.python.org/3/tutorial/datastructures.html",
    "python-logging": "https://docs.python.org/3/howto/logging.html",
    "python-typing": "https://docs.python.org/3/library/typing.html",
    "python-dataclasses": "https://docs.python.org/3/library/dataclasses.html",
    "python-venv": "https://docs.python.org/3/library/venv.html",
    # Style / conventions
    "pep8-style": "https://peps.python.org/pep-0008/",
    "pep20-zen": "https://peps.python.org/pep-0020/",
    "pep257-docstrings": "https://peps.python.org/pep-0257/",
    # Validation / models (Pydantic)
    "pydantic": "https://docs.pydantic.dev/latest/",
    "pydantic-config": "https://docs.pydantic.dev/latest/concepts/config/",
    "pydantic-aliases": "https://docs.pydantic.dev/latest/concepts/alias/",
    "pydantic-validators": "https://docs.pydantic.dev/latest/concepts/validators/",
    "pydantic-models": "https://docs.pydantic.dev/latest/concepts/models/",
    # Web frameworks (FastAPI)
    "fastapi": "https://fastapi.tiangolo.com/",
    "fastapi-errors": "https://fastapi.tiangolo.com/tutorial/handling-errors/",
    "fastapi-sql": "https://fastapi.tiangolo.com/tutorial/sql-databases/",
    "fastapi-response-model": "https://fastapi.tiangolo.com/tutorial/response-model/",
    "fastapi-dependencies": "https://fastapi.tiangolo.com/tutorial/dependencies/",
    "fastapi-security": "https://fastapi.tiangolo.com/tutorial/security/",
    # Database (SQLAlchemy)
    "sqlalchemy": "https://docs.sqlalchemy.org/en/20/",
    "sqlalchemy-session": "https://docs.sqlalchemy.org/en/20/orm/session_basics.html",
    "sqlalchemy-querying": "https://docs.sqlalchemy.org/en/20/orm/queryguide/select.html",
    # Testing (pytest)
    "pytest": "https://docs.pytest.org/en/stable/",
    "pytest-fixtures": "https://docs.pytest.org/en/stable/how-to/fixtures.html",
    "pytest-parametrize": "https://docs.pytest.org/en/stable/how-to/parametrize.html",
    # Payments (Stripe)
    "stripe": "https://docs.stripe.com/",
    "stripe-api": "https://docs.stripe.com/api",
    # Security
    "owasp-top-ten": "https://owasp.org/www-project-top-ten/",
    # Front-end
    "react": "https://react.dev/learn",
    "react-useeffect": "https://react.dev/reference/react/useEffect",
    "mdn-javascript": "https://developer.mozilla.org/en-US/docs/Web/JavaScript",
    "mdn-css": "https://developer.mozilla.org/en-US/docs/Web/CSS",
}


def allowed_urls() -> frozenset[str]:
    """The exact set of URLs a report is allowed to cite."""
    return frozenset(RESOURCES.values())


def is_allowed(url: str) -> bool:
    """True if ``url`` (ignoring a trailing slash) is on the allowlist."""
    return url.rstrip("/") in {u.rstrip("/") for u in RESOURCES.values()}


def resources_block() -> str:
    """A compact, newline-joined ``topic: url`` block to embed in the LLM prompt."""
    return "\n".join(f"- {topic}: {url}" for topic, url in RESOURCES.items())
