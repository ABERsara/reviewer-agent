"""Diagnose Jira requirements fetching: pull one ticket and print its acceptance criteria.

Loads the repo's ``.env`` (JIRA_BASE_URL / JIRA_EMAIL / JIRA_API_TOKEN), fetches a ticket via
the same code path the reviewer uses, and prints the fetch status + summary + description +
comments — so a silent failure (URL / auth / description parsing) becomes visible.

Never prints the token. Usage:  python scripts/check_jira.py [TICKET-KEY]   (default ABD-107)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import requirements  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Hebrew on any console
    load_dotenv()  # repo .env
    key = sys.argv[1] if len(sys.argv) > 1 else "ABD-107"

    creds = requirements._jira_creds()
    if creds is None:
        print("[FAIL] no JIRA creds in .env (need JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN)")
        # Show which ones are present (names only, never the token value).
        for name in ("JIRA_BASE_URL", "JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN"):
            print(f"  {name}: {'set' if os.environ.get(name) else 'MISSING'}")
        return 1
    base, email, _token = creds
    print(f"[INFO] base={base}  email={email}  token=<hidden>")
    print(f"[INFO] fetching {key} ...")

    issue, error = requirements.fetch_jira_issue_detailed(base, email, _token, key)
    if issue is None:
        print(f"[FAIL] {error}")
        return 2

    fields = issue.get("fields", {})
    summary = str(fields.get("summary", "") or "")
    description = requirements._adf_to_text(fields.get("description"))
    comments = (fields.get("comment", {}) or {}).get("comments", []) or []
    print("[OK] ticket fetched\n")
    print(f"SUMMARY: {summary}\n")
    print("DESCRIPTION (acceptance criteria live here):")
    print(description.strip() or "  <empty: description parsing may have failed>")
    if comments:
        print(f"\nCOMMENTS ({len(comments)}):")
        for c in comments[:10]:
            text = requirements._adf_to_text(c.get("body")).strip().replace("\n", " ")
            print(f"  - {text[:300]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
