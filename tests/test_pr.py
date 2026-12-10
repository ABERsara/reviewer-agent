"""Tests for the PR-review flow (``agent.pr``, SPEC §5.2).

These build a real temporary git repo (base branch + a feature branch with a
Python and a TypeScript change) and drive ``run_pr_review`` with a fake LLM and a
stubbed test runner, so no network and no real pytest subprocess are needed.
"""

from __future__ import annotations

import subprocess

import pytest

from agent import pr
from agent.errors import InputError

# ── fakes ──────────────────────────────────────────────────────────────


class _FakeMsg:
    def __init__(self, content: str) -> None:
        self.content = content
        self.usage_metadata = {"input_tokens": 12, "output_tokens": 6, "total_tokens": 18}


class _FakeLLM:
    def __init__(self, content: str) -> None:
        self._content = content

    def invoke(self, _messages):
        return _FakeMsg(self._content)


# A new-format (house standard) Hebrew report, as the real LLM would now produce. The PR
# flow injects the header (task/author/PR/source) deterministically, so the model's body
# starts at the opening line and goes straight to the first section (no header lines).
_REPORT = (
    "### דוח סקירת קוד\n\n"
    "## כיסוי דרישות\nאין\n\n"
    "## בעיות מפרט\nאין\n\n"
    "## ממצאי סקירת קוד\n"
    "**[חשוב | נכונות לוגית]**\n"
    "- מה קורה: הפונקציה div מחלקת בלי בדיקת אפס.\n"
    "- למה זה בעיה: חלוקה באפס תזרוק חריגה.\n"
    "- איך לתקן: להוסיף בדיקת מכנה לפני החלוקה.\n"
    "- file: `calc.py:6`\n\n"
    "## שינויים מחוץ לסקופ\nאין\n\n"
    "## בטיחות מיזוג\nאין קונפליקטים עם main. CI: לא זמין.\n\n"
    "## שאלות פתוחות והכרעות\nאין שאלות פתוחות בטיקט/PR\n\n"
    "## נקודות למידה\n- טיפול בחריגות.\n\n"
    "## לפני שאת פותחת PR\n- להריץ את הטסטים.\n\n"
    "## הערכה כוללת\n[דרושים תיקונים]\n"
)


def _patch_llm(monkeypatch):
    monkeypatch.setattr(pr, "get_llm", lambda *a, **k: _FakeLLM(_REPORT))
    # Do not spawn a real pytest subprocess inside the test run.
    monkeypatch.setattr(
        pr, "_run_pytest_in_place", lambda repo, timeout: {"status": "ok", "stdout": "1 passed"}
    )


# ── git fixture ────────────────────────────────────────────────────────


def _git(repo, *args):
    return subprocess.run(
        [
            "git",
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _make_repo(tmp_path):
    """A repo on ``main`` with a feature branch that changes a .py and a .ts file."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "README.md").write_text("# demo\nlogic belongs in service, not router.\n")
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "branch", "-M", "main")

    _git(repo, "checkout", "-qb", "feature/div")
    # Change a Python file (committed) ...
    (repo / "calc.py").write_text(
        "def add(a, b):\n    return a + b\n\n\ndef div(a, b):\n    return a / b\n"
    )
    # ... add a new TypeScript file (committed) ...
    (repo / "util.ts").write_text("export const two = (): number => 2;\n")
    # ... and a lockfile that must be ignored.
    (repo / "package-lock.json").write_text('{"lockfileVersion": 3}\n')
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "add div + ts")
    return str(repo)


# ── pure helpers ─────────────────────────────────────────────────────────


def test_is_reviewable_filters():
    assert pr._is_reviewable("app/calc.py") is True
    assert pr._is_reviewable("web/util.ts") is True
    assert pr._is_reviewable("package-lock.json") is False
    assert pr._is_reviewable("node_modules/x/index.js") is False
    assert pr._is_reviewable("assets/logo.png") is False


def test_safe_branch_name():
    assert pr._safe("feature/div") == "feature-div"
    assert pr._safe("") == "branch"


# ── end to end on a temp repo ──────────────────────────────────────────


def test_pr_review_happy_path(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    _patch_llm(monkeypatch)

    result = pr.run_pr_review(repo, auto_approve=True, model="openai/gpt-4o-mini")

    assert result.branch == "feature/div"
    assert result.base == "main"
    # The changed .py and .ts are reviewed; the lockfile is filtered out.
    assert "calc.py" in result.changed_files
    assert "util.ts" in result.changed_files
    assert "package-lock.json" not in result.changed_files
    assert result.verdict == "[דרושים תיקונים]"
    assert "## ממצאי סקירת קוד" in result.report
    assert '<div dir="rtl">' in result.report  # Hebrew report is RTL-wrapped
    assert "## הקשר שנקרא" in result.report  # context trailer appended deterministically
    # The header is injected deterministically (task/author/PR/requirements source).
    assert "**כותבת:**" in result.report
    assert "**מקור הדרישות:**" in result.report
    # Saved under .reviewer/reports and cost recorded.
    assert result.saved_path and result.saved_path.endswith(".md")
    assert result.usage and result.usage[0]["node"] == "pr_review"


def test_pr_review_writes_git_exclude_and_saves_asked_task(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    _patch_llm(monkeypatch)
    # No gh PR here, so the asked task is used and saved for next time.
    monkeypatch.setattr(pr, "_gh_pr_task", lambda repo: None)

    pr.run_pr_review(repo, auto_approve=True, ask_task=lambda _p: "check the division guard")

    exclude = (tmp_path / "repo" / ".git" / "info" / "exclude").read_text(encoding="utf-8")
    assert ".reviewer/" in exclude
    task_file = tmp_path / "repo" / ".reviewer" / "tasks" / "feature-div.md"
    assert task_file.read_text(encoding="utf-8").strip() == "check the division guard"


def test_pr_review_explicit_task_overrides_and_is_not_saved(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    _patch_llm(monkeypatch)

    result = pr.run_pr_review(repo, task="explicit one-off task", auto_approve=True)

    assert result.task == "explicit one-off task"
    # An explicit --task is a per-run override, not persisted.
    assert not (tmp_path / "repo" / ".reviewer" / "tasks" / "feature-div.md").exists()


def test_pr_review_no_changes_returns_message(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    _patch_llm(monkeypatch)
    # On main itself there is no diff versus the base branch (main) and nothing uncommitted.
    _git(repo, "checkout", "-q", "main")

    result = pr.run_pr_review(repo, auto_approve=True)
    assert result.report == ""
    assert "No reviewable changes" in result.message


def test_pr_review_hitl_decline_skips_tests_and_save(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    _patch_llm(monkeypatch)
    ran = {"tests": False}
    monkeypatch.setattr(
        pr, "_run_pytest_in_place", lambda repo, timeout: ran.__setitem__("tests", True) or {}
    )

    # on_event declines every HITL approval.
    def decline(kind, payload):
        if kind == "hitl":
            return {"approved": False}
        return None

    result = pr.run_pr_review(repo, auto_approve=False, on_event=decline, task="t")
    assert ran["tests"] is False  # tests gated behind HITL, declined
    assert result.saved_path is None  # save gated behind HITL, declined
    assert result.report  # the review itself still ran


def test_repo_pytest_python_prefers_repo_venv(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / ".venv" / "Scripts").mkdir(parents=True)
    (repo / ".venv" / "Scripts" / "python.exe").write_text("")
    (repo / ".venv" / "bin").mkdir(parents=True)
    (repo / ".venv" / "bin" / "python").write_text("")
    # pytest "exists" only in the repo venv.
    monkeypatch.setattr(pr, "_has_pytest", lambda argv: ".venv" in argv[0])

    out = pr._repo_pytest_python(str(repo))
    assert out is not None and ".venv" in out[0]


def test_repo_pytest_python_falls_back_to_system(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()  # no venv in the repo
    monkeypatch.setattr(pr.tools, "_resolve_system_python", lambda: ["sys-python"])
    monkeypatch.setattr(pr, "_has_pytest", lambda argv: True)

    assert pr._repo_pytest_python(str(repo)) == ["sys-python"]


def test_run_pytest_in_place_skips_with_howto_when_no_pytest(tmp_path, monkeypatch):
    monkeypatch.setattr(pr, "_repo_pytest_python", lambda repo: None)
    result = pr._run_pytest_in_place(str(tmp_path), timeout=5)
    assert result["status"] == "skipped"
    assert "pytest" in result["reason"]


def test_pr_review_requires_git_repo(tmp_path):
    with pytest.raises(InputError):
        pr.run_pr_review(str(tmp_path))


def test_pr_review_bad_base_ref_raises(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    _patch_llm(monkeypatch)
    with pytest.raises(InputError):
        pr.run_pr_review(repo, base="origin/does-not-exist", auto_approve=True)


# ── header + merge-safety (deterministic, from gh facts) ──────────────────


def test_header_block_uses_gh_facts_for_author_and_pr_line():
    from agent import requirements

    reqs = requirements.Requirements(
        pr_number="31",
        pr_url="https://github.com/o/r/pull/31",
        pr_title="fix(schemas): remove by_alias",
        pr_base="main",
        pr_author="Sara Aber",
        ticket_key="ABD-107",
        jira_ok=True,
        sources=["pr", "jira"],
    )
    header = pr._header_block("he", "do the thing", reqs, "ABD-107-branch")
    assert "**כותבת:** Sara Aber" in header
    assert "[#31](https://github.com/o/r/pull/31) — fix(schemas): remove by_alias → main" in header
    assert "Jira ABD-107" in header  # requirements source names the fetched ticket


def test_header_block_task_is_first_line_only_not_whole_pr_body():
    from agent import requirements

    # The resolved task is the gh PR title + body; the body has its own markdown headings.
    task = "fix(schemas): remove by_alias\n\n## מה\nדברים\n\n## הערה\nעוד דברים"
    reqs = requirements.Requirements()
    header = pr._header_block("he", task, reqs, "ABD-107")
    assert "**משימה:** fix(schemas): remove by_alias" in header
    assert "## מה" not in header  # PR body headings must not leak into the header
    assert "## הערה" not in header


def test_header_block_author_falls_back_to_not_specified():
    from agent import requirements

    reqs = requirements.Requirements()  # no gh PR → no author, no number
    header = pr._header_block("he", "t", reqs, "feature/div")
    assert "**כותבת:** לא צוין" in header
    assert "**PR:** feature/div" in header  # falls back to the branch name


def test_requirements_source_shows_jira_failure_reason():
    from agent import requirements

    reqs = requirements.Requirements(
        ticket_key="ABD-107", jira_ok=False, jira_error="HTTP 404", sources=["pr"]
    )
    line = pr._requirements_source("he", reqs)
    assert "Jira ABD-107" in line and "HTTP 404" in line  # failure is visible, not hidden


def test_merge_safety_targets_real_base_in_hebrew(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)  # has a local 'main'
    # gh is not available in the test repo, so CI status is unavailable (that is fine).
    text = pr._merge_safety(repo, "main", "main", "he")
    assert "מול main" in text  # Hebrew, against the real target branch — not HEAD~N
    assert "HEAD~" not in text


def test_merge_safety_missing_target_is_reported_not_crashed(tmp_path):
    repo = _make_repo(tmp_path)
    text = pr._merge_safety(repo, "no-such-branch", None, "he")
    assert "לא נמצא מקומית" in text  # target not found locally → stated, not a crash
