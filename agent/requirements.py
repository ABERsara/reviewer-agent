"""Gather the requirements a PR is judged against (SPEC §5.2, docs/REVIEW_STANDARD.md §2).

Sources, best-effort: the PR description + comments + commit messages (via ``gh``), and an
OPTIONAL issue tracker (Jira) when credentials and a ticket key are available. An explicit
``--task``/``--task-file`` is resolved by the caller (``pr._resolve_task``) and passed in.

The tracker is strictly optional: missing credentials, a missing ticket key, or any network
error is never an error — the PR body / task simply becomes the sole source. No secret is ever
logged: only the ticket key and the fetched text are kept, never the token.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

# Jira issue keys look like ABC-123 / ABD-107. Require 2+ leading letters to avoid matching
# things like "UTF-8" is still possible, so we only trust a key that the tracker confirms.
_TICKET_KEY = re.compile(r"\b([A-Z][A-Z0-9]{1,9}-\d+)\b")
_JIRA_TIMEOUT = 15
_MAX_COMMENTS = 15
_MAX_COMMITS = 30
_MAX_COMMENT_CHARS = 600
_MAX_DESC_CHARS = 4000


@dataclass
class Requirements:
    """What the PR is judged against, assembled from the available sources."""

    pr_title: str = ""
    pr_body: str = ""
    pr_comments: list[str] = field(default_factory=list)
    commit_subjects: list[str] = field(default_factory=list)
    ticket_key: str | None = None
    jira_summary: str = ""
    jira_description: str = ""
    jira_comments: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def as_prompt_block(self) -> str:
        """Render the gathered requirements as one labelled block for the LLM prompt."""
        lines = [f"Requirements sources used: {', '.join(self.sources) or 'none'}"]
        if self.notes:
            lines.append("Notes: " + "; ".join(self.notes))
        if self.pr_body.strip():
            lines.append(f"\n[PR description]\n{self.pr_body.strip()[:_MAX_DESC_CHARS]}")
        if self.pr_comments:
            lines.append("\n[PR comments]")
            lines.extend(f"- {c}" for c in self.pr_comments)
        if self.commit_subjects:
            lines.append("\n[Commit messages]")
            lines.extend(f"- {c}" for c in self.commit_subjects)
        if self.ticket_key:
            lines.append(f"\n[Issue tracker: {self.ticket_key}]")
            if self.jira_summary:
                lines.append(f"Summary: {self.jira_summary}")
            if self.jira_description:
                lines.append(f"Description:\n{self.jira_description[:_MAX_DESC_CHARS]}")
            if self.jira_comments:
                lines.append("Ticket comments:")
                lines.extend(f"- {c}" for c in self.jira_comments)
        return "\n".join(lines)


def gather(repo: str, branch: str, title_hint: str = "") -> Requirements:
    """Collect requirements from the PR (gh) and, optionally, the issue tracker."""
    req = Requirements()
    pr = _gh_pr_json(repo)
    if pr:
        req.sources.append("pr")
        req.pr_title = str(pr.get("title", "") or "")
        req.pr_body = str(pr.get("body", "") or "")
        req.pr_comments = _comment_texts(pr.get("comments", []))
        req.commit_subjects = _commit_subjects(pr.get("commits", []))

    haystack = " ".join([branch or "", req.pr_title, title_hint, req.pr_body])
    req.ticket_key = _find_ticket_key(haystack)
    if req.ticket_key:
        _add_jira(req)
    return req


# ── GitHub PR metadata ─────────────────────────────────────────────────────


def _gh_pr_json(repo: str) -> dict[str, Any] | None:
    """PR title/body/comments/commits via ``gh`` (None if gh missing or no PR)."""
    try:
        proc = subprocess.run(
            ["gh", "pr", "view", "--json", "title,body,comments,commits"],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        return None
    if proc.returncode != 0 or not (proc.stdout or "").strip():
        return None
    try:
        data = json.loads(proc.stdout)
        return data if isinstance(data, dict) else None
    except (json.JSONDecodeError, ValueError):
        return None


def _comment_texts(comments: Any) -> list[str]:
    out: list[str] = []
    for c in comments or []:
        body = str((c or {}).get("body", "")).strip()
        if body:
            out.append(body.replace("\n", " ")[:_MAX_COMMENT_CHARS])
        if len(out) >= _MAX_COMMENTS:
            break
    return out


def _commit_subjects(commits: Any) -> list[str]:
    out: list[str] = []
    for c in commits or []:
        head = str((c or {}).get("messageHeadline", "")).strip()
        if head:
            out.append(head[:_MAX_COMMENT_CHARS])
        if len(out) >= _MAX_COMMITS:
            break
    return out


# ── Issue tracker (Jira) — optional, best-effort ───────────────────────────


def _find_ticket_key(text: str) -> str | None:
    match = _TICKET_KEY.search(text or "")
    return match.group(1) if match else None


def _jira_creds() -> tuple[str, str, str] | None:
    """(base_url, email, token) from the environment, or None if any is missing."""
    base = os.environ.get("JIRA_BASE_URL") or os.environ.get("JIRA_URL")
    email = os.environ.get("JIRA_EMAIL")
    token = os.environ.get("JIRA_API_TOKEN")
    if base and email and token:
        return base.rstrip("/"), email, token
    return None


def _add_jira(req: Requirements) -> None:
    """Fill the Jira fields on ``req`` from the ticket; record a note on any failure."""
    creds = _jira_creds()
    if creds is None:
        req.notes.append(f"issue tracker not queried for {req.ticket_key} (no credentials in .env)")
        return
    base, email, token = creds
    issue = fetch_jira_issue(base, email, token, req.ticket_key or "")
    if issue is None:
        req.notes.append(f"issue tracker {req.ticket_key}: not reachable or not found")
        return
    fields = issue.get("fields", {}) if isinstance(issue, dict) else {}
    req.jira_summary = str(fields.get("summary", "") or "")
    req.jira_description = _adf_to_text(fields.get("description"))
    comments = (fields.get("comment", {}) or {}).get("comments", []) or []
    for c in comments[:_MAX_COMMENTS]:
        text = _adf_to_text((c or {}).get("body")).replace("\n", " ").strip()
        if text:
            req.jira_comments.append(text[:_MAX_COMMENT_CHARS])
    req.sources.append("jira")


def fetch_jira_issue(base: str, email: str, token: str, key: str) -> dict[str, Any] | None:
    """Fetch one Jira issue via REST v3 with Basic auth. None on any failure (never raises)."""
    if not key:
        return None
    url = f"{base}/rest/api/3/issue/{key}"
    auth = base64.b64encode(f"{email}:{token}".encode()).decode("ascii")
    req = urllib.request.Request(  # noqa: S310 - base URL comes from the user's own .env
        url, headers={"Authorization": f"Basic {auth}", "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=_JIRA_TIMEOUT) as resp:
            if int(resp.status) != 200:
                return None
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return data if isinstance(data, dict) else None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def _adf_to_text(node: Any) -> str:
    """Flatten an Atlassian Document Format node (or plain string) to text."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(_adf_to_text(n) for n in node)
    if isinstance(node, dict):
        if node.get("type") == "text":
            return str(node.get("text", ""))
        inner = _adf_to_text(node.get("content"))
        # Block-level nodes get a trailing newline so paragraphs/list items separate.
        if node.get("type") in {"paragraph", "listItem", "heading", "blockquote"}:
            return inner + "\n"
        return inner
    return str(node)
