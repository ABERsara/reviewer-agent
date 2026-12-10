"""Tests for agent/requirements.py — PR + optional Jira requirement gathering (offline).

No network: ``_gh_pr_json`` and the Jira fetch are monkeypatched. Confirms the tracker is
strictly optional and that no credential is needed for the PR-only path.
"""

from __future__ import annotations

from agent import requirements as rq


def test_find_ticket_key_from_branch_or_title():
    assert rq._find_ticket_key("feature/ABD-107-add-login") == "ABD-107"
    assert rq._find_ticket_key("fix the SCRUM-42 bug") == "SCRUM-42"
    assert rq._find_ticket_key("no key here") is None


def test_adf_to_text_flattens_document_and_plain_string():
    assert rq._adf_to_text("plain text") == "plain text"
    adf = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Line one"}]},
            {"type": "paragraph", "content": [{"type": "text", "text": "Line two"}]},
        ],
    }
    out = rq._adf_to_text(adf)
    assert "Line one" in out
    assert "Line two" in out
    assert out.count("\n") >= 2  # block nodes separate


def test_gather_pr_only_no_tracker(monkeypatch):
    monkeypatch.setattr(
        rq,
        "_gh_pr_json",
        lambda repo: {
            "title": "Add login",
            "body": "AC: user can log in.\nFollow-up: rate limiting later.",
            "comments": [{"body": "please also handle empty password"}],
            "commits": [{"messageHeadline": "feat: login endpoint"}],
        },
    )
    # No Jira creds in the environment and no ticket key in the text.
    monkeypatch.delenv("JIRA_BASE_URL", raising=False)
    monkeypatch.delenv("JIRA_URL", raising=False)

    req = rq.gather("/repo", "feature/login", title_hint="Add login")

    assert req.sources == ["pr"]
    assert "AC: user can log in." in req.pr_body
    assert req.pr_comments == ["please also handle empty password"]
    assert req.commit_subjects == ["feat: login endpoint"]
    assert req.ticket_key is None
    block = req.as_prompt_block()
    assert "[PR description]" in block
    assert "[Commit messages]" in block


def test_gather_with_tracker_when_key_and_creds_present(monkeypatch):
    monkeypatch.setattr(
        rq, "_gh_pr_json", lambda repo: {"title": "ABD-107 add login", "body": "", "commits": []}
    )
    monkeypatch.setattr(rq, "_jira_creds", lambda: ("https://x.atlassian.net", "e@x", "tok"))
    monkeypatch.setattr(
        rq,
        "fetch_jira_issue_detailed",
        lambda base, email, token, key: (
            {
                "fields": {
                    "summary": "Add login",
                    "description": {
                        "type": "doc",
                        "content": [
                            {
                                "type": "paragraph",
                                "content": [{"type": "text", "text": "AC: login"}],
                            }
                        ],
                    },
                    "comment": {"comments": [{"body": "QA: check empty password"}]},
                }
            },
            "",
        ),
    )

    req = rq.gather("/repo", "feature/ABD-107-login")

    assert req.ticket_key == "ABD-107"
    assert "jira" in req.sources
    assert req.jira_ok is True
    assert req.jira_error == ""
    assert req.jira_summary == "Add login"
    assert "AC: login" in req.jira_description
    assert req.jira_comments == ["QA: check empty password"]
    assert "[Issue tracker: ABD-107]" in req.as_prompt_block()


def test_gather_notes_when_key_but_no_creds(monkeypatch):
    monkeypatch.setattr(
        rq, "_gh_pr_json", lambda repo: {"title": "ABD-107 add login", "body": "", "commits": []}
    )
    monkeypatch.setattr(rq, "_jira_creds", lambda: None)

    req = rq.gather("/repo", "feature/ABD-107-login")

    assert req.ticket_key == "ABD-107"
    assert "jira" not in req.sources
    assert req.jira_ok is False
    assert "JIRA_BASE_URL" in req.jira_error  # visible reason, not silent
    assert any("JIRA_BASE_URL" in n for n in req.notes)


def test_gather_surfaces_jira_fetch_failure_reason(monkeypatch):
    monkeypatch.setattr(
        rq, "_gh_pr_json", lambda repo: {"title": "ABD-107 add login", "body": "", "commits": []}
    )
    monkeypatch.setattr(rq, "_jira_creds", lambda: ("https://x.atlassian.net", "e@x", "tok"))
    monkeypatch.setattr(
        rq,
        "fetch_jira_issue_detailed",
        lambda base, email, token, key: (None, "ticket ABD-107 not found (HTTP 404)"),
    )

    req = rq.gather("/repo", "feature/ABD-107-login")

    assert req.jira_ok is False
    assert "404" in req.jira_error
    assert "jira" not in req.sources


def test_normalize_jira_base_reduces_board_url_to_site_root():
    board = "https://anu.atlassian.net/jira/software/projects/ABD/boards/1"
    assert rq._normalize_jira_base(board) == "https://anu.atlassian.net"
    assert rq._normalize_jira_base("https://anu.atlassian.net/") == "https://anu.atlassian.net"


def test_fetch_jira_issue_empty_key_is_none():
    assert rq.fetch_jira_issue("https://x", "e", "t", "") is None
    issue, error = rq.fetch_jira_issue_detailed("https://x", "e", "t", "")
    assert issue is None and "no ticket key" in error
