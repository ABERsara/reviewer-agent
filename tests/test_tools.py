"""Tests for agent/tools.py — pure, offline, CI-safe (no network, no LLM, no key).

run_tests/run_code resolve a real interpreter via tools._resolve_system_python. Tests
monkeypatch that resolver so both the "it ran" and the "skipped" branches are exercised
deterministically on any machine (CI included).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from agent import config, tools

FIXTURES = Path(__file__).parent / "fixtures"
GOOD = str(FIXTURES / "good.py")
BUGGY = str(FIXTURES / "buggy.py")
DANGEROUS = str(FIXTURES / "dangerous.py")


# ── security_scan ─────────────────────────────────────────────────────
def test_security_scan_flags_many_kinds_in_dangerous():
    findings = tools.security_scan([DANGEROUS])
    kinds = {f["kind"] for f in findings}
    assert kinds == {"secret", "os_command", "subprocess", "eval_exec", "file_delete", "network"}
    # Each finding carries the required shape.
    for f in findings:
        assert set(f) == {"file", "line", "kind", "snippet"}
        assert f["file"] == DANGEROUS
        assert f["line"] >= 1
        assert f["snippet"]  # non-empty source line


def test_security_scan_clean_file_has_zero_findings():
    assert tools.security_scan([GOOD]) == []


def test_security_scan_detects_secret_assignment_line():
    findings = tools.security_scan([DANGEROUS])
    secrets = [f for f in findings if f["kind"] == "secret"]
    assert len(secrets) == 1
    assert "SECRET_TOKEN" in secrets[0]["snippet"]


def test_security_scan_detects_provider_token_without_parsing(tmp_path):
    # Provider pattern on a line; file need not even parse as Python.
    bad = tmp_path / "leak.py"
    bad.write_text('api = "sk-or-abcdef123456789"\nthis is not python\n', encoding="utf-8")
    findings = tools.security_scan([str(bad)])
    assert any(f["kind"] == "secret" and f["line"] == 1 for f in findings)


def test_security_scan_multiple_files():
    findings = tools.security_scan([GOOD, BUGGY, DANGEROUS])
    files = {f["file"] for f in findings}
    assert files == {DANGEROUS}  # only dangerous.py has findings


# ── run_syntax_check ──────────────────────────────────────────────────
def test_syntax_check_ok_on_good():
    result = tools.run_syntax_check(GOOD)
    assert result == {"ok": True, "errors": []}


def test_syntax_check_reports_error(tmp_path):
    broken = tmp_path / "broken.py"
    broken.write_text("def f(:\n    pass\n", encoding="utf-8")
    result = tools.run_syntax_check(str(broken))
    assert result["ok"] is False
    assert result["errors"]


# ── run_lint ──────────────────────────────────────────────────────────
def test_lint_flags_unused_import_in_buggy():
    result = tools.run_lint(BUGGY)
    assert result["ok"] is False
    assert any("math" in w and "unused" in w.lower() for w in result["warnings"])


def test_lint_clean_on_good():
    result = tools.run_lint(GOOD)
    assert result == {"ok": True, "warnings": []}


# ── run_tests / run_code (subprocess) ─────────────────────────────────
@pytest.fixture
def real_python(monkeypatch):
    """Force the tool to use this test session's interpreter (deterministic)."""
    monkeypatch.setattr(tools, "_resolve_system_python", lambda: [sys.executable])


@pytest.fixture
def no_python(monkeypatch):
    """Simulate a machine with no usable interpreter."""
    monkeypatch.setattr(tools, "_resolve_system_python", lambda: None)


def test_run_code_ok_on_good(real_python):
    result = tools.run_code(GOOD, config.EXEC_TIMEOUT_S)
    assert result["status"] == "ok"
    assert result["returncode"] == 0
    assert "12" in result["stdout"]  # sum of even numbers 2+4+6


def test_run_code_failed_on_runtime_error(real_python, tmp_path):
    boom = tmp_path / "boom.py"
    boom.write_text("raise ValueError('nope')\n", encoding="utf-8")
    result = tools.run_code(str(boom), config.EXEC_TIMEOUT_S)
    assert result["status"] == "failed"
    assert result["returncode"] != 0
    assert "ValueError" in result["stderr"]


def test_run_code_timeout(real_python, tmp_path):
    slow = tmp_path / "slow.py"
    slow.write_text("import time\ntime.sleep(5)\n", encoding="utf-8")
    result = tools.run_code(str(slow), 1)
    assert result["status"] == "timeout"
    assert result["returncode"] is None


def test_run_code_skipped_without_python(no_python):
    result = tools.run_code(GOOD, config.EXEC_TIMEOUT_S)
    assert result["status"] == "skipped"
    assert result["reason"]


def test_run_code_skipped_on_directory(real_python, tmp_path):
    result = tools.run_code(str(tmp_path), config.EXEC_TIMEOUT_S)
    assert result["status"] == "skipped"


def test_run_tests_on_passing_suite(real_python, tmp_path):
    suite = tmp_path / "test_sample.py"
    suite.write_text("def test_ok():\n    assert 1 + 1 == 2\n", encoding="utf-8")
    result = tools.run_tests(str(suite), config.EXEC_TIMEOUT_S)
    assert result["status"] in {"ok", "failed"}  # pytest present -> ok; absent -> failed
    if result["status"] == "ok":
        assert result["returncode"] == 0


def test_run_tests_skipped_without_python(no_python):
    result = tools.run_tests(GOOD, config.EXEC_TIMEOUT_S)
    assert result["status"] == "skipped"
    assert result["reason"]


def test_resolver_returns_argv_without_store_alias():
    # On the test machine an interpreter exists; not frozen -> prefer sys.executable.
    resolved = tools._resolve_system_python()
    assert isinstance(resolved, list) and resolved
    assert all("WindowsApps" not in part for part in resolved)  # never the Store stub
    # When not frozen the current interpreter is used, so run_code actually runs.
    assert resolved[0] == sys.executable


# ── find_rule_docs ────────────────────────────────────────────────────
def test_find_rule_docs_in_this_repo():
    # This test file lives inside the reviewer-agent repo; docs/ holds SPEC & CONTRIBUTING.
    docs = tools.find_rule_docs(__file__)
    names = {Path(d).name for d in docs}
    assert "SPEC.md" in names
    assert "CONTRIBUTING.md" in names
    for d in docs:
        assert Path(d).is_absolute()
        assert Path(d).is_file()


def test_find_rule_docs_walks_up_to_git_root(tmp_path):
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    (root / "README.md").write_text("# Root readme\n", encoding="utf-8")
    docs_dir = root / "docs"
    docs_dir.mkdir()
    (docs_dir / "CONTRIBUTING.md").write_text("# Contributing\n", encoding="utf-8")
    nested = root / "src" / "pkg"
    nested.mkdir(parents=True)
    target = nested / "mod.py"
    target.write_text("x = 1\n", encoding="utf-8")

    docs = tools.find_rule_docs(str(target))
    names = {Path(d).name for d in docs}
    assert names == {"README.md", "CONTRIBUTING.md"}


def test_find_rule_docs_none_found(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    assert tools.find_rule_docs(str(tmp_path / "mod.py")) == []


# ── retrieve_rules ────────────────────────────────────────────────────
def _write_doc(tmp_path, name, body):
    p = tmp_path / name
    p.write_text(body, encoding="utf-8")
    return str(p)


def test_retrieve_rules_ranks_relevant_chunk_first(tmp_path):
    doc = _write_doc(
        tmp_path,
        "CHECKLIST.md",
        "# Routing\nRoutes live in the router layer.\n\n"
        "# Business logic\nBusiness logic belongs in the service layer, not the router.\n\n"
        "# Styling\nUse black for formatting.\n",
    )
    results = tools.retrieve_rules("where should business logic live", [doc], k=3)
    assert results
    assert results[0]["heading"] == "Business logic"
    assert "service" in results[0]["text"].lower()
    for r in results:
        assert set(r) == {"doc", "heading", "text", "score"}
        assert r["doc"] == doc
        assert isinstance(r["score"], float)


def test_retrieve_rules_respects_k(tmp_path):
    doc = _write_doc(
        tmp_path,
        "SPEC.md",
        "# A\naaa alpha\n# B\nbbb beta\n# C\nccc gamma\n# D\nddd delta\n",
    )
    results = tools.retrieve_rules("alpha beta gamma delta", [doc], k=2)
    assert len(results) == 2


def test_retrieve_rules_empty_inputs():
    assert tools.retrieve_rules("anything", []) == []
    assert tools.retrieve_rules("anything", ["/no/such/file.md"]) == []


def test_retrieve_rules_zero_k(tmp_path):
    doc = _write_doc(tmp_path, "README.md", "# H\nsome text\n")
    assert tools.retrieve_rules("text", [doc], k=0) == []


def test_retrieve_rules_bilingual_query_matches_hebrew_layer_rule(tmp_path):
    # A bilingual query ("router service") must retrieve the Hebrew layer-separation
    # rule — proving the tokenizer keeps Hebrew tokens, not only ASCII.
    doc = _write_doc(
        tmp_path,
        "CONTRIBUTING.md",
        "# כללי הפרדת שכבות\n"
        "לוגיקה עסקית צריכה לשבת ב-service ולא ב-router.\n\n"
        "# עיצוב\nשימוש ב-black לפורמט הקוד.\n",
    )
    results = tools.retrieve_rules("router service", [doc], k=2)
    assert results
    assert "service" in results[0]["text"]
    assert "לוגיקה עסקית" in results[0]["text"]
    assert "router" in results[0]["text"]


def test_retrieve_rules_finds_hebrew_chunk_in_real_repo_doc():
    # Index the repo's real CHECKLIST.md (Hebrew) and retrieve the Evals section
    # with a bilingual query. Guards Hebrew tokenization end-to-end on a real file.
    docs = tools.find_rule_docs(__file__)
    checklist = [d for d in docs if Path(d).name == "CHECKLIST.md"]
    assert checklist, "CHECKLIST.md should be discoverable in this repo"
    results = tools.retrieve_rules("refusal rate אי זליגה שאלות מחוץ לתחום", checklist, k=3)
    assert results
    top = results[0]
    assert "refusal" in top["text"].lower()
    assert "זליגה" in top["text"]
