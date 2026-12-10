"""Interactive CLI (SPEC §3). Input/output only — no review logic lives here.

Loads the environment in ``main()`` (never at import), shows a banner, and runs
the command loop: ``review``, ``help``/``?``, ``models``, ``summary``, ``exit``.
It streams node-entry lines, drives HITL prompts, prints a per-node cost table,
and turns every failure into one readable ``[ERROR] …`` line (full traceback
only with ``--debug``). All user-facing output is in English; a Hebrew task
description is still accepted as input.
"""

from __future__ import annotations

import os
import shlex
import sys
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from agent import config, prompts
from agent.errors import InputError, ReviewerError
from agent.pr import run_pr_review
from agent.runner import run_review, run_scope_check

BANNER = (
    "Reviewer Agent — Python code reviewer (review only; does not write the code for you).\n"
    "Type 'help' for the list of commands. MCP is not used in this version."
)

PROMPT = "reviewer> "

MISSING_KEY_MSG = "[ERROR] OPENROUTER_API_KEY is missing — add it to .env (see .env.example)."

INPUT_ENDED_MSG = "[INFO] Input ended — exiting."

HELP_TEXT = """Available commands:
  review <path> [--task "<text>" | --task-file <path>] [--model <id>] [--lang he|en]
                                     Full review of a Python file/folder
  pr [--base <ref>] [--task "<text>" | --task-file <path>] [--model <id>] [--lang he|en] [--yes]
                                     Review the current branch's changes vs its base
  help | ?                           This help
  models                             The configured models (default / paid / judge)
  summary [path]                     Export a session summary (to a file if a path is given)
  exit | quit                        Leave

Examples:
  review C:\\code\\app.py --task "check the validation is correct"
  review ./src --task-file task.txt --model openai/gpt-4o-mini
  pr                                 (run from inside a git repo) review your branch
  pr --base develop --yes            review vs develop, skip the approval prompts
  pr --lang en                       write the report in English (default is Hebrew)
  Free text (e.g. just a path) is treated as a review request; an out-of-scope request is refused.

The report is written in Hebrew by default (--lang en for English); the CLI itself stays English.
For juniors: cd into your repo and run one command — `reviewer pr` — to get a review
of exactly what your branch changes, before you open the pull request.

Note: MCP is not used in this version."""


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``python -m agent.cli`` and for the packaged exe.

    With no arguments it starts the interactive REPL. ``reviewer pr [...]`` runs a
    one-shot PR review of the current directory's branch and exits.
    """
    # Force UTF-8 on the console streams so a cp1252 Windows console (the default,
    # especially when piped or inside the packaged exe) does not crash on non-ASCII
    # output or misread a non-ASCII path (e.g. a Hebrew task) on stdin.
    for _stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    argv = list(sys.argv[1:] if argv is None else argv)
    debug = "--debug" in argv
    load_dotenv()
    # When packaged (PyInstaller --onefile), also read a .env placed NEXT TO the exe,
    # regardless of the current working directory. sys.frozen is set only in the exe.
    if getattr(sys, "frozen", False):
        load_dotenv(Path(sys.executable).with_name(".env"))

    # One-shot subcommand: `reviewer pr [...]` reviews the current branch and exits.
    if argv and argv[0].lower() == "pr":
        return _pr_oneshot(" ".join(argv[1:]), debug)

    print(BANNER)
    if not os.environ.get("OPENROUTER_API_KEY"):
        print(MISSING_KEY_MSG)

    session: list[dict[str, Any]] = []
    while True:
        try:
            line = input(PROMPT)
            keep_going = _dispatch(line.strip(), session, debug)
        except EOFError:
            # stdin exhausted — at the prompt or mid-HITL. Exit cleanly (SPEC §10).
            print("\n" + INPUT_ENDED_MSG)
            break
        except KeyboardInterrupt:
            print()
            break
        if not keep_going:
            break
    return 0


def _dispatch(line: str, session: list[dict[str, Any]], debug: bool) -> bool:
    """Handle one input line. Returns False when the REPL should stop."""
    if not line:
        return True
    command, rest = _split_command(line)
    if command in ("exit", "quit"):
        return False
    if command in ("help", "?"):
        print(HELP_TEXT)
    elif command == "models":
        print(_models_text())
    elif command == "summary":
        _run_summary(rest.strip() or None, session)
    elif command == "review":
        _run_review_command(rest, session, debug)
    elif command == "pr":
        _run_pr_command(rest, debug)
    else:
        # Free text is treated as a review request (scope gate refuses off-topic).
        _run_review_command(line, session, debug, free_text=True)
    return True


def _split_command(line: str) -> tuple[str, str]:
    """Split the first whitespace-delimited word (lowercased) from the rest."""
    parts = line.split(None, 1)
    command = parts[0].lower()
    rest = parts[1] if len(parts) > 1 else ""
    return command, rest


# ── review command ──────────────────────────────────────────────────────


def _run_review_command(
    rest: str,
    session: list[dict[str, Any]],
    debug: bool,
    free_text: bool = False,
) -> None:
    """Parse arguments, run a review, and print the result — never crash the REPL.

    Free text that is not an existing path is NOT a review target: it is a general
    request, so it goes through the scope gate and is refused politely (SPEC §3),
    rather than being treated as a path (which produced a confusing "does not exist").
    """
    try:
        if free_text:
            candidate = rest.strip().strip("\"'")
            if not _is_existing_path(candidate):
                _refuse_free_text(candidate, debug)
                return
            path, task, model, lang = candidate, "", None, "he"
        else:
            path, task, model, lang = parse_review_args(rest)
        result = run_review(path, task, model=model, lang=lang, on_event=make_on_event())
    except EOFError:
        # stdin ended while answering a HITL prompt — handled by the REPL loop, not here.
        raise
    except ReviewerError as exc:
        print(format_error(exc))
        if debug:
            traceback.print_exc()
        return
    except Exception as exc:  # noqa: BLE001 - the REPL must survive any single failure
        print(format_error(exc))
        if debug:
            traceback.print_exc()
        return
    _render_result(result)
    session.append(_session_entry(path, result))


def _is_existing_path(text: str) -> bool:
    """True if ``text`` resolves to a file/folder that exists (so it can be reviewed)."""
    if not text:
        return False
    try:
        return os.path.exists(os.path.abspath(os.path.expanduser(text)))
    except (OSError, ValueError):
        return False


def _refuse_free_text(text: str, debug: bool) -> None:
    """Classify free-text input via the scope gate and print a polite refusal (SPEC §3)."""
    try:
        in_scope, reason = run_scope_check(text)
    except EOFError:
        raise
    except Exception as exc:  # noqa: BLE001 - the REPL must survive a failed classification
        print(format_error(exc))
        if debug:
            traceback.print_exc()
        return
    if in_scope:
        # A review-ish request, but no file path was given.
        reason = "No path to a .py file was provided for review."
    fallback = "The request is not a Python code review."
    print(prompts.REFUSE_MESSAGE.format(reason=reason or fallback))


def parse_review_args(rest: str) -> tuple[str, str, str | None, str]:
    """Parse ``<path> [--task .. | --task-file ..] [--model ..] [--lang ..]``.

    Returns ``(path, task, model, lang)``. Uses non-POSIX tokenising so Windows
    backslash paths survive, then strips the surrounding quotes a quoted ``--task`` keeps.
    """
    tokens = [_unquote(tok) for tok in shlex.split(rest, posix=False)]
    path: str | None = None
    task: str | None = None
    task_file: str | None = None
    model: str | None = None
    lang = "he"

    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token in ("--task", "--task-file", "--model", "--lang"):
            value = _flag_value(tokens, i, token)
            if token == "--task":
                task = value
            elif token == "--task-file":
                task_file = value
            elif token == "--model":
                model = value
            else:
                lang = value
            i += 2
        elif token == "--debug":
            i += 1
        elif path is None:
            path = token
            i += 1
        else:
            i += 1  # ignore stray extra tokens

    if path is None:
        raise InputError("Missing path to a file/folder — use: review <path> [--task ...]")
    if task is None and task_file is not None:
        task = _read_task_file(task_file)
    return path, task or "", model, lang


def _flag_value(tokens: list[str], i: int, flag: str) -> str:
    if i + 1 >= len(tokens):
        raise InputError(f"Missing value for {flag} — provide a value after the flag")
    return tokens[i + 1]


def _read_task_file(task_file: str) -> str:
    try:
        return Path(task_file).read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise InputError(
            f"Cannot read task file '{task_file}' — make sure the path exists"
        ) from exc


def _unquote(token: str) -> str:
    """Strip one layer of matching surrounding quotes (non-POSIX tokens keep them)."""
    if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
        return token[1:-1]
    return token


# ── pr command ────────────────────────────────────────────────────────────


def _pr_oneshot(rest: str, debug: bool) -> int:
    """Run `reviewer pr` once (from the exe/CLI args) and exit, instead of the REPL."""
    if not os.environ.get("OPENROUTER_API_KEY"):
        print(MISSING_KEY_MSG)
        return 1
    try:
        _run_pr_command(rest, debug)
    except EOFError:
        print("\n" + INPUT_ENDED_MSG)
        return 1
    return 0


def _run_pr_command(rest: str, debug: bool) -> None:
    """Parse arguments, review the current branch's diff, and print the result."""
    try:
        opts = parse_pr_args(rest)
        result = run_pr_review(
            os.getcwd(),
            task=opts["task"],
            task_file=opts["task_file"],
            model=opts["model"],
            base=opts["base"],
            lang=opts["lang"],
            auto_approve=opts["yes"],
            on_event=make_on_event(),
            ask_task=None if opts["yes"] else input,
        )
    except EOFError:
        raise  # stdin ended during a prompt — handled by the caller/REPL loop
    except ReviewerError as exc:
        print(format_error(exc))
        if debug:
            traceback.print_exc()
        return
    except Exception as exc:  # noqa: BLE001 - the REPL must survive any single failure
        print(format_error(exc))
        if debug:
            traceback.print_exc()
        return
    _render_pr_result(result)


def parse_pr_args(rest: str) -> dict[str, Any]:
    """Parse ``[--base ref] [--task .. | --task-file ..] [--model ..] [--lang ..] [--yes]``."""
    tokens = [_unquote(tok) for tok in shlex.split(rest, posix=False)]
    opts: dict[str, Any] = {
        "base": None,
        "task": None,
        "task_file": None,
        "model": None,
        "lang": "he",
        "yes": False,
    }
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token in ("--base", "--task", "--task-file", "--model", "--lang"):
            value = _flag_value(tokens, i, token)
            key = {
                "--base": "base",
                "--task": "task",
                "--task-file": "task_file",
                "--model": "model",
                "--lang": "lang",
            }[token]
            opts[key] = value
            i += 2
        elif token in ("--yes", "-y"):
            opts["yes"] = True
            i += 1
        elif token == "--debug":
            i += 1
        else:
            i += 1  # ignore stray tokens (pr takes no positional path)
    return opts


def _render_pr_result(result: Any) -> None:
    """Print the PR header, the report (or the 'nothing to review' message), and costs."""
    print(f"\n[PR] branch: {result.branch}  base: {result.base}")
    if result.message:
        print(result.message)
        return
    print(f"[PR] changed files reviewed: {len(result.changed_files)}")
    if result.report:
        print(result.report)
    if result.verdict:
        print(f"\nVerdict: {result.verdict}")
    if result.saved_path:
        print(f"Report saved to: {result.saved_path}")
    if result.usage:
        print(render_cost_table(result.usage))


# ── streaming / HITL callback ────────────────────────────────────────────


def make_on_event(
    ask: Callable[[str], str] = input,
    emit: Callable[[str], None] = print,
) -> Callable[[str, Any], Any]:
    """Build the ``on_event`` callback: prints node entries and prompts HITL [Y/N]."""

    def on_event(kind: str, payload: Any) -> Any:
        if kind == "node":
            emit(f"[INFO] Entering Node: {payload}...")
            return None
        if kind == "info":
            emit(f"[INFO] {payload}")
            return None
        if kind == "warn":
            emit(f"[WARN] {payload}")
            return None
        if kind == "hitl":
            answer = ask(hitl_prompt_text(payload))
            return {"approved": _is_yes(answer)}
        return None

    return on_event


def hitl_prompt_text(payload: Any) -> str:
    """Build the exact HITL prompt: ``[HITL] <action> — <details>  Approve? [Y/N]:``."""
    data = payload if isinstance(payload, dict) else {}
    action = data.get("action", "")
    details = _format_details(data.get("details", ""))
    return f"[HITL] {action} — {details}  Approve? [Y/N]:"


def _format_details(details: Any) -> str:
    if details is None:
        return ""
    if isinstance(details, str):
        return _shorten(details)
    if isinstance(details, dict):
        return "; ".join(f"{k}: {_shorten(v)}" for k, v in details.items())
    return _shorten(details)


def _shorten(value: Any, limit: int = 120) -> str:
    text = value if isinstance(value, str) else str(value)
    text = text.replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _is_yes(answer: str) -> bool:
    return answer.strip().lower() in ("y", "yes")


# ── output rendering ─────────────────────────────────────────────────────


def _render_result(result: Any) -> None:
    """Print a refusal or the full report, then the per-node cost table."""
    if not result.in_scope:
        print(result.refused_reason or "The request is out of scope (Python code review only).")
    else:
        if result.report:
            print(result.report)
        if result.verdict:
            print(f"\nVerdict: {result.verdict}")
        if result.score is not None:
            print(f"Evaluation score: {result.score}")
        if result.saved_path:
            print(f"Report saved to: {result.saved_path}")
    if result.usage:
        print(render_cost_table(result.usage))


def render_cost_table(usage: list[dict[str, Any]]) -> str:
    """Render tokens and cost per node plus a total row (actual and theoretical)."""
    header = ["node", "model", "in", "out", "total", "actual cost", "theoretical cost"]
    rows = [" | ".join(header)]
    tot_p = tot_c = tot_t = 0
    tot_cost = tot_theo = 0.0
    for rec in usage:
        prompt = int(rec.get("prompt_tokens", 0) or 0)
        completion = int(rec.get("completion_tokens", 0) or 0)
        total = int(rec.get("total_tokens", 0) or (prompt + completion))
        cost = float(rec.get("cost_usd", 0.0) or 0.0)
        theo = float(rec.get("theoretical_cost_usd", 0.0) or 0.0)
        tot_p += prompt
        tot_c += completion
        tot_t += total
        tot_cost += cost
        tot_theo += theo
        rows.append(
            " | ".join(
                [
                    str(rec.get("node", "")),
                    str(rec.get("model", "")),
                    str(prompt),
                    str(completion),
                    str(total),
                    f"${cost:.6f}",
                    f"${theo:.6f}",
                ]
            )
        )
    rows.append(
        " | ".join(
            [
                "TOTAL",
                "",
                str(tot_p),
                str(tot_c),
                str(tot_t),
                f"${tot_cost:.6f}",
                f"${tot_theo:.6f}",
            ]
        )
    )
    return "[COST] tokens and cost per node:\n" + "\n".join(rows)


def _models_text() -> str:
    return (
        "Configured models:\n"
        f"  default (free): {config.DEFAULT_MODEL}\n"
        f"  paid (evals):   {config.PAID_MODEL}\n"
        f"  judge (fixed):  {config.JUDGE_MODEL}"
    )


def format_error(exc: Exception) -> str:
    """One readable line. Our own errors already say what + what-to-do."""
    if isinstance(exc, ReviewerError):
        return f"[ERROR] {exc}"
    return (
        f"[ERROR] An unexpected error occurred — {type(exc).__name__}: {exc} "
        "(run with --debug for details)"
    )


# ── summary (bonus) ──────────────────────────────────────────────────────


def _session_entry(path: str, result: Any) -> dict[str, Any]:
    return {
        "path": path,
        "in_scope": result.in_scope,
        "verdict": result.verdict,
        "score": result.score,
        "saved_path": result.saved_path,
        "cost": result.total_cost_usd,
        "theoretical": result.total_theoretical_cost_usd,
    }


def build_session_summary(session: list[dict[str, Any]]) -> str:
    """Build a plain-text summary of every review run this session."""
    if not session:
        return "No reviews in this session yet."
    lines = [f"Session summary ({len(session)} reviews):"]
    for idx, entry in enumerate(session, start=1):
        if not entry["in_scope"]:
            lines.append(f"{idx}. {entry['path']} — refused (out of scope)")
            continue
        lines.append(
            f"{idx}. {entry['path']} — verdict: {entry['verdict'] or 'n/a'}, "
            f"score: {entry['score'] if entry['score'] is not None else 'n/a'}, "
            f"theoretical cost: ${entry['theoretical']:.6f}"
        )
    return "\n".join(lines)


def _run_summary(path: str | None, session: list[dict[str, Any]]) -> None:
    text = build_session_summary(session)
    if path is None:
        print(text)
        return
    try:
        Path(path).write_text(text + "\n", encoding="utf-8")
    except OSError as exc:
        print(format_error(InputError(f"Cannot write the summary to '{path}' — {exc}")))
        return
    print(f"Summary saved to: {path}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
