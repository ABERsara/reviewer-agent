"""Tests for agent/resources.py — the curated link allowlist (offline).

The live HTTP-200 check for every URL is in ``scripts/check_resources.py`` (run before
committing a change to the list); these tests cover the offline allowlist logic.
"""

from __future__ import annotations

from agent import resources


def test_is_allowed_accepts_listed_urls():
    assert resources.is_allowed("https://docs.python.org/3/")
    assert resources.is_allowed("https://docs.pytest.org/en/stable/how-to/fixtures.html")
    # A trailing-slash difference is tolerated.
    assert resources.is_allowed("https://peps.python.org/pep-0008")


def test_is_allowed_rejects_off_list_urls():
    assert not resources.is_allowed("https://evil.example.com/")
    assert not resources.is_allowed("https://docs.python.org/3/library/os.html")  # not listed


def test_resources_block_lists_topic_and_url():
    block = resources.resources_block()
    assert "pydantic-validators: https://docs.pydantic.dev/latest/concepts/validators/" in block


def test_allowed_urls_covers_requested_topic_pages():
    urls = resources.allowed_urls()
    # Specific topic pages the review standard asks for (not just doc homepages).
    assert "https://docs.pydantic.dev/latest/concepts/config/" in urls
    assert "https://fastapi.tiangolo.com/tutorial/response-model/" in urls
    assert "https://docs.sqlalchemy.org/en/20/orm/session_basics.html" in urls
    assert "https://docs.pytest.org/en/stable/how-to/parametrize.html" in urls
