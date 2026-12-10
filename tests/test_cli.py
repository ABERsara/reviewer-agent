"""Tests for agent/cli.py — offline; run_review is monkeypatched (no graph, no LLM)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent import cli
from agent.errors import ConfigError, InputError


def _result(**kw):
    """A minimal ReviewResult-like stand-in for rendering tests."""
    defaults = {
        "report": "## Summary\nok",
        "score": 4.0,
        "verdict": "Ready for PR",
        "saved_path": None,
        "in_scope": True,
        "refused_reason": "",
        "usage": [],
        "total_cost_usd": 0.0,
        "total_theoretical_cost_usd": 0.0,
    }
    defaults.update(kw)
    return SimpleNamespace(**defaults)


# ── argument parsing ─────────────────────────────────────────────────────


def test_parse_review_args_basic():
    path, task, model, lang = cli.parse_review_args('"C:\\code\\app.py" --task "fix the bug"')
    assert path == "C:\\code\\app.py"
    assert task == "fix the bug"
    assert model is None
    assert lang == "he"  # Hebrew is the default report language


def test_parse_review_args_keeps_windows_backslashes_unquoted():
    path, task, model, lang = cli.parse_review_args(r"C:\code\app.py --model openai/gpt-4o-mini")
    assert path == r"C:\code\app.py"
    assert model == "openai/gpt-4o-mini"
    assert task == ""


def test_parse_review_args_lang_flag():
    path, task, model, lang = cli.parse_review_args("app.py --lang en")
    assert path == "app.py"
    assert lang == "en"


def test_parse_review_args_task_file(tmp_path):
    f = tmp_path / "task.txt"
    f.write_text("review the validation\n", encoding="utf-8")
    path, task, model, lang = cli.parse_review_args(f'{tmp_path / "src"} --task-file "{f}"')
    assert task == "review the validation"


def test_parse_review_args_missing_path_raises():
    with pytest.raises(InputError):
        cli.parse_review_args("--task 'hello'")


def test_parse_review_args_flag_without_value_raises():
    with pytest.raises(InputError):
        cli.parse_review_args("app.py --model")


def test_parse_review_args_missing_task_file_raises():
    with pytest.raises(InputError):
        cli.parse_review_args("app.py --task-file does_not_exist.txt")


# ── HITL prompt string (exact format) ────────────────────────────────────


def test_hitl_prompt_text_exact_format():
    text = cli.hitl_prompt_text({"type": "approval", "action": "run code", "details": "2 findings"})
    assert text == "[HITL] run code — 2 findings  Approve? [Y/N]:"


def test_hitl_prompt_text_with_dict_details():
    text = cli.hitl_prompt_text(
        {"action": "save report", "details": {"path": "reports/x.md", "risk": "low"}}
    )
    assert text == "[HITL] save report — path: reports/x.md; risk: low  Approve? [Y/N]:"


def test_on_event_hitl_reads_yes_no():
    on_event = cli.make_on_event(ask=lambda _prompt: "y", emit=lambda _s: None)
    assert on_event("hitl", {"action": "run", "details": ""}) == {"approved": True}

    on_event_no = cli.make_on_event(ask=lambda _prompt: "n", emit=lambda _s: None)
    assert on_event_no("hitl", {"action": "run", "details": ""}) == {"approved": False}


def test_on_event_node_prints_entering_line():
    printed = []
    on_event = cli.make_on_event(ask=lambda _p: "n", emit=printed.append)
    on_event("node", "scope_gate")
    assert printed == ["[INFO] Entering Node: scope_gate..."]


# ── error formatting ─────────────────────────────────────────────────────


def test_format_error_reviewer_error_is_one_line():
    line = cli.format_error(ConfigError("key is missing — add it to .env"))
    assert line == "[ERROR] key is missing — add it to .env"
    assert "\n" not in line


def test_format_error_unexpected_error_mentions_debug():
    line = cli.format_error(ValueError("boom"))
    assert line.startswith("[ERROR] ")
    assert "--debug" in line


# ── cost table ───────────────────────────────────────────────────────────


def test_render_cost_table_has_rows_and_total():
    usage = [
        {
            "node": "scope_gate",
            "model": "free",
            "prompt_tokens": 100,
            "completion_tokens": 20,
            "total_tokens": 120,
            "cost_usd": 0.0,
            "theoretical_cost_usd": 0.0001,
        },
        {
            "node": "task_fit",
            "model": "free",
            "prompt_tokens": 200,
            "completion_tokens": 50,
            "total_tokens": 250,
            "cost_usd": 0.0,
            "theoretical_cost_usd": 0.0002,
        },
    ]
    table = cli.render_cost_table(usage)
    assert "scope_gate" in table
    assert "task_fit" in table
    assert "TOTAL" in table
    assert "370" in table  # total tokens
    assert "$0.000300" in table  # total theoretical cost


# ── dispatch loop (command routing) ──────────────────────────────────────


def test_dispatch_help(capsys):
    assert cli._dispatch("help", [], debug=False) is True
    out = capsys.readouterr().out
    assert "review" in out
    assert "MCP is not used" in out


def test_dispatch_models(capsys):
    cli._dispatch("models", [], debug=False)
    out = capsys.readouterr().out
    from agent import config

    assert config.DEFAULT_MODEL in out
    assert config.JUDGE_MODEL in out


def test_dispatch_exit_returns_false():
    assert cli._dispatch("exit", [], debug=False) is False
    assert cli._dispatch("quit", [], debug=False) is False


def test_dispatch_review_calls_run_review(monkeypatch, capsys):
    calls = {}

    def fake_run_review(path, task, model=None, lang="he", on_event=None):
        calls["path"], calls["task"], calls["model"], calls["lang"] = path, task, model, lang
        return _result()

    monkeypatch.setattr(cli, "run_review", fake_run_review)
    session: list = []
    cli._dispatch('review app.py --task "do x"', session, debug=False)

    assert calls == {"path": "app.py", "task": "do x", "model": None, "lang": "he"}
    assert len(session) == 1
    assert "Ready for PR" in capsys.readouterr().out


def test_free_text_existing_path_is_reviewed(monkeypatch, tmp_path):
    # Free text that IS an existing path is treated as a review target.
    f = tmp_path / "app.py"
    f.write_text("x = 1\n", encoding="utf-8")
    seen = {}

    def fake_run_review(path, task, model=None, lang="he", on_event=None):
        seen["path"], seen["task"] = path, task
        return _result()

    monkeypatch.setattr(cli, "run_review", fake_run_review)
    cli._dispatch(str(f), [], debug=False)
    assert seen == {"path": str(f), "task": ""}


def test_is_existing_path():
    assert cli._is_existing_path(__file__) is True
    assert cli._is_existing_path("מה בירת צרפת?") is False
    assert cli._is_existing_path("") is False


def test_free_text_non_path_is_refused_via_scope_gate(monkeypatch, capsys):
    # Free text that is not a path must NOT be treated as a path; it goes through the
    # scope gate and is refused politely (SPEC §3) — never "Path does not exist".
    def fake_run_review(*a, **k):  # must not be called
        raise AssertionError("run_review should not run for out-of-scope free text")

    monkeypatch.setattr(cli, "run_review", fake_run_review)
    monkeypatch.setattr(cli, "run_scope_check", lambda text, model=None: (False, "general chat"))
    cli._dispatch("מה בירת צרפת?", [], debug=False)  # Hebrew input is still accepted
    out = capsys.readouterr().out
    assert "Sorry" in out  # polite refusal (role statement)
    assert "general chat" in out  # the scope reason
    assert "Path does not exist" not in out


def test_free_text_review_request_without_file_refused(monkeypatch, capsys):
    # A review-ish request with no file still gets a polite refusal naming the role.
    monkeypatch.setattr(cli, "run_scope_check", lambda text, model=None: (True, ""))
    cli._dispatch("please review my code", [], debug=False)
    out = capsys.readouterr().out
    assert "Sorry" in out
    assert ".py" in out  # "send a path to a .py file"


def test_run_review_command_reraises_eof(monkeypatch):
    # EOFError (stdin ended during HITL) must propagate, not become an [ERROR] line.
    def eof(*a, **k):
        raise EOFError("EOF when reading a line")

    monkeypatch.setattr(cli, "run_review", eof)
    with pytest.raises(EOFError):
        cli._run_review_command("app.py", [], debug=False)


def test_review_error_does_not_crash_and_prints_error(monkeypatch, capsys):
    def boom(path, task, model=None, on_event=None):
        raise ConfigError("key is missing — add it to .env")

    monkeypatch.setattr(cli, "run_review", boom)
    # The REPL must continue (returns True) even when the review failed.
    assert cli._dispatch("review app.py", [], debug=False) is True
    assert "[ERROR]" in capsys.readouterr().out


def test_refusal_is_rendered(monkeypatch, capsys):
    monkeypatch.setattr(
        cli,
        "run_review",
        lambda *a, **k: _result(in_scope=False, refused_reason="out of scope", report=""),
    )
    cli._dispatch("review note.txt", [], debug=False)
    assert "out of scope" in capsys.readouterr().out


# ── summary (bonus) ──────────────────────────────────────────────────────


def test_build_session_summary_empty():
    assert "No reviews" in cli.build_session_summary([])


def test_summary_writes_file(tmp_path, capsys):
    session = [
        {
            "path": "app.py",
            "in_scope": True,
            "verdict": "Ready for PR",
            "score": 4.0,
            "saved_path": None,
            "cost": 0.0,
            "theoretical": 0.0003,
        }
    ]
    out_file = tmp_path / "summary.txt"
    cli._run_summary(str(out_file), session)
    assert out_file.is_file()
    assert "Ready for PR" in out_file.read_text(encoding="utf-8")
    assert "saved to" in capsys.readouterr().out


def test_main_prints_banner_without_crashing(monkeypatch, capsys):
    # One empty line then EOF ends the loop immediately.
    monkeypatch.setattr("builtins.input", lambda _prompt="": (_ for _ in ()).throw(EOFError()))
    rc = cli.main([])
    assert rc == 0
    assert "Reviewer Agent" in capsys.readouterr().out


def test_main_eof_during_review_exits_cleanly(monkeypatch, capsys):
    # A review command whose HITL input hits EOF (stdin ended) must exit cleanly with
    # the "input ended" message, not a crash or an [ERROR] LLM line.
    lines = iter(["review app.py"])

    def fake_input(_prompt=""):
        try:
            return next(lines)
        except StopIteration as stop:
            raise EOFError from stop

    monkeypatch.setattr("builtins.input", fake_input)
    monkeypatch.setattr(
        cli, "run_review", lambda *a, **k: (_ for _ in ()).throw(EOFError("mid-HITL"))
    )
    monkeypatch.setenv("OPENROUTER_API_KEY", "dummy")
    rc = cli.main([])
    assert rc == 0
    out = capsys.readouterr().out
    assert cli.INPUT_ENDED_MSG in out
    assert "[ERROR]" not in out
