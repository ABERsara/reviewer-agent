"""Review a pull request / branch diff (SPEC §5.2) — the ``reviewer pr`` command.

One command a junior can run from inside their repo: it finds what the current
branch changes against its base, reviews only the changed lines (with the rest of
the repo as context), runs the Python changes, and writes a report.

Unlike ``runner.run_review`` (which drives the LangGraph graph over a single path),
this is a focused, procedural flow that reuses the same *tools* (security scan, lint,
tests, rule-doc RAG, related-code) and the same cost accounting. It deliberately does
not run the evaluator rewrite loop — a diff review is a single draft (a documented
limitation, SPEC §16).

Streaming/HITL mirror the graph runner: ``on_event("node", name)`` is emitted as each
step starts, and ``on_event("hitl", payload)`` asks for approval before running tests
and before saving — so the CLI's existing callback works unchanged.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from agent import config, nodes, prompts, report_format, requirements, tools
from agent.errors import InputError, ReviewerError
from agent.llm import get_llm, record_call
from agent.runner import _map_key_error, _map_provider_error

_HIGH_RISK_KINDS = frozenset({"os_command", "subprocess", "eval_exec", "file_delete"})
_NO_TASK = "(no specific task was provided — do a general PR review)"


@dataclass
class PRResult:
    """What ``run_pr_review`` returns to the CLI (mirrors ``ReviewResult``)."""

    branch: str = ""
    base: str = ""
    changed_files: list[str] = field(default_factory=list)
    task: str = ""
    report: str = ""
    verdict: str = ""
    saved_path: str | None = None
    message: str = ""  # set instead of a report when there is nothing to review
    usage: list[dict[str, Any]] = field(default_factory=list)

    @property
    def total_cost_usd(self) -> float:
        return sum(float(u.get("cost_usd", 0.0)) for u in self.usage)

    @property
    def total_theoretical_cost_usd(self) -> float:
        return sum(float(u.get("theoretical_cost_usd", 0.0)) for u in self.usage)


# ── Public entry point ───────────────────────────────────────────────────


def run_pr_review(
    repo_dir: str,
    *,
    task: str | None = None,
    task_file: str | None = None,
    model: str | None = None,
    base: str | None = None,
    lang: str = "he",
    auto_approve: bool = False,
    on_event: Callable[[str, Any], Any] | None = None,
    ask_task: Callable[[str], str] | None = None,
) -> PRResult:
    """Review the current branch's diff against its base and return a ``PRResult``.

    ``task``/``task_file`` override the PR task; otherwise it is taken from
    ``gh pr view`` (if available), a previously saved task, or ``ask_task`` (asked
    once and saved). ``base`` overrides base-branch detection. ``auto_approve``
    answers both HITL prompts "yes" (used by tests).
    """
    _node(on_event, "detect_pr")
    root = _repo_root(repo_dir)
    _ensure_excluded(root)  # keep .reviewer/ out of git before writing anything there

    branch = _current_branch(root)
    base_ref = _detect_base(root, base)
    merge_base = _merge_base(root, base_ref) if base_ref else None

    _node(on_event, "collect_diff")
    untracked = set(_git(root, ["ls-files", "--others", "--exclude-standard"]).splitlines())
    changed = _changed_files(root, merge_base, untracked)
    if not changed:
        return PRResult(
            branch=branch,
            base=base_ref or "(uncommitted only)",
            message="No reviewable changes found on this branch versus its base.",
        )

    resolved_task = _resolve_task(root, branch, task, task_file, ask_task)

    _node(on_event, "requirements")
    reqs = requirements.gather(root, branch, title_hint=resolved_task)
    _emit_requirements_status(on_event, reqs, lang)

    py_abs = [c["abs"] for c in changed if c["ext"] == ".py" and os.path.isfile(c["abs"])]

    _node(on_event, "security_scan")
    findings = tools.security_scan(py_abs)
    risk = _risk_level(findings)
    static = {c["rel"]: _static_checks(c["abs"]) for c in changed if c["ext"] == ".py"}

    test_result = _maybe_run_tests(root, py_abs, changed, findings, risk, auto_approve, on_event)

    _node(on_event, "project_rules")
    docs = tools.find_rule_docs(root)
    query = tools.build_rag_query(resolved_task, py_abs) or "python code review conventions"
    rules = tools.retrieve_rules(query, docs, k=config.RAG_TOP_K) if docs else []

    _node(on_event, "related_code")
    repo_map = tools.list_repo_py_files(root)
    related = tools.collect_related_code(py_abs, repo_map)

    _node(on_event, "pr_review")
    diff_text = _combined_diff(root, merge_base, changed)
    merge_safety = _merge_safety(root, reqs.pr_base, base_ref, lang)
    header = _header_block(lang, resolved_task, reqs, branch)
    report, usage = _draft(
        resolved_task,
        branch,
        base_ref,
        changed,
        static,
        findings,
        risk,
        test_result,
        rules,
        related,
        repo_map,
        diff_text,
        merge_safety,
        reqs.as_prompt_block(),
        header,
        lang,
        model,
    )

    saved_path = _maybe_save(root, branch, report, auto_approve, on_event)

    return PRResult(
        branch=branch,
        base=base_ref or "(uncommitted only)",
        changed_files=[c["rel"] for c in changed],
        task=resolved_task,
        report=report,
        verdict=report_format.parse_verdict(report),
        saved_path=saved_path,
        usage=usage,
    )


# ── Streaming / HITL ───────────────────────────────────────────────────


def _node(on_event: Callable[[str, Any], Any] | None, name: str) -> None:
    if on_event is not None:
        on_event("node", name)


def _ask(on_event: Callable[[str, Any], Any] | None, auto_approve: bool, payload: dict) -> bool:
    """Ask a HITL approval. Auto-approve for tests; decline if there is no handler."""
    if auto_approve:
        return True
    if on_event is None:
        return False
    decision = on_event("hitl", payload)
    if isinstance(decision, dict):
        return bool(decision.get("approved", False))
    return bool(decision)


# ── Git plumbing ─────────────────────────────────────────────────────────


def _git(repo: str, args: list[str], check: bool = True) -> str:
    """Run a git command in ``repo`` and return stdout (raises ``InputError`` on failure)."""
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:  # git not installed / not on PATH
        raise InputError("git was not found on PATH — install Git to use 'reviewer pr'") from exc
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise InputError(f"git {' '.join(args)} failed — {detail}")
    return proc.stdout


def _repo_root(repo_dir: str) -> str:
    out = _git(repo_dir, ["rev-parse", "--show-toplevel"], check=False).strip()
    if not out:
        raise InputError(f"Not a git repository: {os.path.abspath(repo_dir)}")
    return os.path.abspath(out)


def _current_branch(repo: str) -> str:
    return _git(repo, ["rev-parse", "--abbrev-ref", "HEAD"]).strip() or "HEAD"


def _ref_exists(repo: str, ref: str) -> bool:
    proc = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0


def _detect_base(repo: str, explicit: str | None) -> str | None:
    """Resolve the base ref: an explicit --base, else origin/HEAD, else main/master/develop."""
    if explicit:
        if not _ref_exists(repo, explicit):
            raise InputError(f"Base ref not found: {explicit}")
        return explicit
    origin_head = _git(repo, ["rev-parse", "--abbrev-ref", "origin/HEAD"], check=False).strip()
    candidates = []
    if origin_head and origin_head != "origin/HEAD":
        candidates.append(origin_head)
    candidates.extend(config.PR_BASE_CANDIDATES)
    for ref in candidates:
        if _ref_exists(repo, ref):
            return ref
    return None


def _merge_base(repo: str, base_ref: str) -> str | None:
    return _git(repo, ["merge-base", base_ref, "HEAD"], check=False).strip() or None


def _changed_files(repo: str, merge_base: str | None, untracked: set[str]) -> list[dict[str, Any]]:
    """Reviewable changed files: committed (vs base) + uncommitted + untracked, filtered."""
    names: set[str] = set()
    base = merge_base or "HEAD"
    names.update(n for n in _git(repo, ["diff", "--name-only", base]).splitlines() if n.strip())
    names.update(n for n in untracked if n.strip())
    out: list[dict[str, Any]] = []
    for rel in sorted(names):
        if not _is_reviewable(rel):
            continue
        out.append(
            {
                "rel": rel,
                "abs": os.path.join(repo, rel),
                "ext": Path(rel).suffix.lower(),
                "untracked": rel in untracked,
            }
        )
    return out


def _is_reviewable(rel_path: str) -> bool:
    parts = Path(rel_path).parts
    if any(p in config.CONTEXT_EXCLUDE_DIRS for p in parts):
        return False
    if Path(rel_path).name.lower() in config.PR_SKIP_FILENAMES:
        return False
    return Path(rel_path).suffix.lower() in config.PR_REVIEWABLE_EXTS


def _combined_diff(repo: str, merge_base: str | None, changed: list[dict[str, Any]]) -> str:
    """Build the unified diff (hunks + context) for all changed files, within budgets."""
    base = merge_base or "HEAD"
    blocks: list[str] = []
    total = 0
    for c in changed:
        text = _one_file_diff(repo, base, c)
        if not text.strip():
            continue
        if len(text) > config.PR_DIFF_MAX_FILE_CHARS:
            text = text[: config.PR_DIFF_MAX_FILE_CHARS] + "\n...[file diff truncated]...\n"
        if total + len(text) > config.PR_DIFF_MAX_CHARS:
            text = text[: max(0, config.PR_DIFF_MAX_CHARS - total)] + "\n...[diff truncated]...\n"
        blocks.append(text)
        total += len(text)
        if total >= config.PR_DIFF_MAX_CHARS:
            break
    return "\n\n".join(blocks)


def _one_file_diff(repo: str, base: str, c: dict[str, Any]) -> str:
    """Unified diff for one file; an untracked file is shown as an added block."""
    if c["untracked"]:
        try:
            content = Path(c["abs"]).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return f"### NEW FILE {c['rel']} (could not read: {exc})\n"
        body = "\n".join(f"+{line}" for line in content.splitlines())
        return f"### NEW FILE: {c['rel']}\n{body}"
    return _git(repo, ["diff", base, "--", c["rel"]], check=False)


# ── Analysis helpers ─────────────────────────────────────────────────────


def _static_checks(abs_path: str) -> dict[str, Any]:
    """In-process syntax + lint (safe, no execution) for a changed Python file."""
    try:
        return {"syntax": tools.run_syntax_check(abs_path), "lint": tools.run_lint(abs_path)}
    except OSError as exc:
        return {"syntax": {"ok": False, "errors": [str(exc)]}, "lint": {"ok": True, "warnings": []}}


def _risk_level(findings: list[dict[str, Any]]) -> str:
    kinds = {str(f.get("kind", "")) for f in findings}
    if kinds & _HIGH_RISK_KINDS:
        return "high"
    return "medium" if findings else "low"


def _maybe_run_tests(
    repo: str,
    py_abs: list[str],
    changed: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    risk: str,
    auto_approve: bool,
    on_event: Callable[[str, Any], Any] | None,
) -> dict[str, Any]:
    """HITL-gate, then run the repo's pytest in place (Python changes only)."""
    if not py_abs:
        return {"status": "skipped", "reason": "no Python files changed"}
    payload = {
        "type": "approval",
        "action": "run_tests",
        "details": {
            "risk_level": risk,
            "python_files": [c["rel"] for c in changed if c["ext"] == ".py"],
            "security_findings": findings,
        },
    }
    if not _ask(on_event, auto_approve, payload):
        return {"status": "skipped", "reason": "declined by user"}
    _node(on_event, "code_exec")
    return _run_pytest_in_place(repo, config.EXEC_TIMEOUT_S)


_NO_PYTEST_REASON = (
    "No pytest found in the repo's .venv/venv or on PATH. Create a virtualenv and install the "
    "dev dependencies, e.g. `python -m venv .venv` then `.venv/Scripts/pip install -r "
    "requirements.txt` (or `pip install pytest`), and re-run."
)


def _run_pytest_in_place(repo: str, timeout: int) -> dict[str, Any]:
    """Run ``pytest -q`` in the repo itself (not a temp copy) with a timeout.

    A PR review runs in the user's own repo, so running in place avoids copying a
    whole repository (``.git``, ``node_modules``) and tests the real tree. Gated by HITL.
    Prefers the reviewed repo's own virtualenv (where its deps are installed) over the
    system Python; if no interpreter with pytest is found, skips with a clear how-to.
    """
    python = _repo_pytest_python(repo)
    if python is None:
        return {"status": "skipped", "reason": _NO_PYTEST_REASON}
    return tools._run_in_subprocess([*python, "-m", "pytest", "-q"], cwd=repo, timeout=timeout)


def _repo_pytest_python(repo: str) -> list[str] | None:
    """Find a Python that has pytest: the repo's .venv/venv first, then the system Python.

    The reviewed repo's own virtualenv is preferred because it has the project's
    dependencies installed, so its tests can import the project — the system Python
    usually cannot. Returns the interpreter argv, or ``None`` if none has pytest.
    """
    candidates = [
        Path(repo) / ".venv" / "Scripts" / "python.exe",
        Path(repo) / ".venv" / "bin" / "python",
        Path(repo) / "venv" / "Scripts" / "python.exe",
        Path(repo) / "venv" / "bin" / "python",
    ]
    for cand in candidates:
        if cand.is_file() and _has_pytest([str(cand)]):
            return [str(cand)]
    system = tools._resolve_system_python()
    if system is not None and _has_pytest(system):
        return system
    return None


def _has_pytest(python_argv: list[str]) -> bool:
    """True if ``python_argv`` can import pytest (quick probe, never raises)."""
    try:
        proc = subprocess.run(
            [*python_argv, "-c", "import pytest"],
            capture_output=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


# ── Task resolution ──────────────────────────────────────────────────────


def _resolve_task(
    repo: str,
    branch: str,
    task: str | None,
    task_file: str | None,
    ask_task: Callable[[str], str] | None,
) -> str:
    """Resolve the PR task: --task-file / --task override, else gh, saved file, or ask once."""
    if task_file:
        try:
            return Path(task_file).read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise InputError(f"Cannot read task file '{task_file}' — {exc}") from exc
    if task and task.strip():
        return task.strip()

    saved = _task_path(repo, branch)
    if saved.is_file():
        text = saved.read_text(encoding="utf-8").strip()
        if text:
            return text

    gh_task = _gh_pr_task(repo)
    if gh_task:
        _save_task(repo, branch, gh_task)
        return gh_task

    if ask_task is not None:
        answer = ask_task(
            "Describe what this PR should accomplish (one line), or press Enter to skip: "
        ).strip()
        if answer:
            _save_task(repo, branch, answer)
            return answer
    return _NO_TASK


def _gh_pr_task(repo: str) -> str | None:
    """PR title + body from the GitHub CLI, if gh is installed and a PR exists."""
    try:
        proc = subprocess.run(
            ["gh", "pr", "view", "--json", "title,body", "-q", '.title + "\\n\\n" + .body'],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        return None
    if proc.returncode != 0:
        return None
    text = (proc.stdout or "").strip()
    return text or None


def _task_path(repo: str, branch: str) -> Path:
    return Path(repo) / ".reviewer" / "tasks" / f"{_safe(branch)}.md"


def _save_task(repo: str, branch: str, text: str) -> None:
    path = _task_path(repo, branch)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.strip() + "\n", encoding="utf-8")


# ── Draft report ─────────────────────────────────────────────────────────


def _draft(
    task: str,
    branch: str,
    base: str | None,
    changed: list[dict[str, Any]],
    static: dict[str, Any],
    findings: list[dict[str, Any]],
    risk: str,
    test_result: dict[str, Any],
    rules: list[dict[str, Any]],
    related: list[dict[str, Any]],
    repo_map: list[str],
    diff_text: str,
    merge_safety: str,
    requirements_block: str,
    header: str,
    lang: str,
    model: str | None,
) -> tuple[str, list[dict[str, Any]]]:
    """Call the LLM once to produce the diff-focused report; return (report, usage)."""
    lang = report_format.normalize_lang(lang)
    non_py = [c["rel"] for c in changed if c["ext"] != ".py"]
    files_listing = "\n".join(
        f"- {c['rel']} ({'python' if c['ext'] == '.py' else 'other: ' + c['ext']}"
        f"{', untracked' if c['untracked'] else ''})"
        for c in changed
    )
    human = (
        f"Task: {task}\n\n"
        f"Branch: {branch}\nBase: {base or '(uncommitted changes only)'}\n\n"
        f"=== REQUIREMENTS SOURCES (extract acceptance criteria, out-of-scope items, edge "
        f"cases, and the developer's open questions/decisions/follow-ups from here) ===\n"
        f"{requirements_block}\n\n"
        f"Merge safety facts (render these verbatim in the merge-safety section):\n"
        f"{merge_safety}\n\n"
        f"Changed files:\n{files_listing}\n\n"
        f"Non-Python changed files (review by reading the diff only): "
        f"{', '.join(non_py) if non_py else 'none'}\n\n"
        f"Static analysis of changed Python files (syntax/lint):\n{nodes._dump(static)}\n\n"
        f"Security risk level: {risk}\nSecurity findings:\n{nodes._dump(findings)}\n\n"
        f"Test run:\n{nodes._dump(test_result)}\n\n"
        f"Project rules:\n{nodes._dump(rules)}\n\n"
        f"{nodes._format_related_code(related, repo_map)}\n\n"
        f"=== DIFF (review only the changed lines) ===\n{diff_text}"
    )
    model_id = model or config.DEFAULT_MODEL
    try:
        llm = get_llm(model=model_id)
        from langchain_core.messages import HumanMessage, SystemMessage

        system = prompts.standard_report_system(lang, is_pr=True)
        ai = llm.invoke([SystemMessage(content=system), HumanMessage(content=human)])
    except (ReviewerError, NotImplementedError):
        raise
    except KeyError as exc:
        raise _map_key_error(exc) from exc
    except Exception as exc:  # noqa: BLE001 - map any provider/runtime error to a readable one
        raise _map_provider_error(exc) from exc

    body = nodes._coerce_text(ai.content).rstrip()
    trailer = nodes._format_context_used(rules, related, lang)
    report = report_format.finalize_report(body, lang, trailer, header=header)
    usage = [record_call("pr_review", model_id, ai).as_dict()]
    return report, usage


# ── Deterministic header + requirements-source status ───────────────────────


def _header_block(lang: str, task: str, reqs: requirements.Requirements, branch: str) -> str:
    """Build the report header (task / author / PR / requirements source) from gh facts.

    All four lines are deterministic — the LLM is told not to write a header — so the author
    and PR identity come from ``gh``, never from the model.
    """
    t = prompts.tokens(lang)
    author = reqs.pr_author.strip() or str(t["not_specified"])
    if reqs.pr_number and reqs.pr_url:
        title = reqs.pr_title.strip() or branch
        base = reqs.pr_base.strip() or "?"
        pr_line = f"[#{reqs.pr_number}]({reqs.pr_url}) — {title} → {base}"
    else:
        pr_line = branch
    lines = [
        f"{t['label_task']} {_one_line(task)}",
        f"{t['label_author']} {author}",
        f"{t['label_pr']} {pr_line}",
        f"{t['label_req_source']} {_requirements_source(lang, reqs)}",
    ]
    return "  \n".join(lines)  # two trailing spaces = markdown hard line break


def _one_line(text: str, limit: int = 160) -> str:
    """First non-empty line of ``text``, trimmed — the task body (with its own markdown
    headings) belongs in the requirements block for the model, never in the header label."""
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), text.strip())
    return first if len(first) <= limit else first[: limit - 1] + "…"


def _requirements_source(lang: str, reqs: requirements.Requirements) -> str:
    """One human line naming where the requirements came from, including Jira fetch status."""
    t = prompts.tokens(lang)
    parts: list[str] = []
    if reqs.ticket_key:
        if reqs.jira_ok:
            parts.append(f"Jira {reqs.ticket_key}")
        else:
            reason = reqs.jira_error or "fetch failed"
            parts.append(f"Jira {reqs.ticket_key} {t['src_jira_missing']}: {reason}")
    if "pr" in reqs.sources:
        parts.append(str(t["src_pr"]))
    parts.append(str(t["src_task"]))
    return ", ".join(parts)


def _emit_requirements_status(
    on_event: Callable[[str, Any], Any] | None,
    reqs: requirements.Requirements,
    lang: str,
) -> None:
    """Print the requirements source to the terminal; a Jira failure is a VISIBLE warning."""
    if on_event is None:
        return
    on_event("info", f"Requirements source: {_requirements_source(lang, reqs)}")
    if reqs.ticket_key and not reqs.jira_ok:
        on_event("warn", f"Jira {reqs.ticket_key} not fetched: {reqs.jira_error or 'unknown'}")


# ── Merge safety (conflict + CI) ───────────────────────────────────────────


def _t(lang: str, he: str, en: str) -> str:
    """Pick the Hebrew or English string for a deterministic (non-LLM) merge-safety line."""
    return he if report_format.normalize_lang(lang) == "he" else en


def _merge_safety(repo: str, pr_base: str, fallback_base: str | None, lang: str) -> str:
    """Objective merge-safety facts (conflict vs the PR's real target branch + CI status).

    The conflict is checked against the PR's real target branch (``baseRefName`` from gh),
    not the ``--base`` used only to compute the diff. These facts the report renders verbatim;
    the LLM never invents a CI result. Rendered in ``lang``.
    """
    display = (pr_base or fallback_base or "").removeprefix("origin/")
    if not display:
        return _t(
            lang,
            "קונפליקטים: לא רלוונטי (אין ענף יעד). CI: לא רלוונטי.",
            "Conflicts: not applicable (no base branch). CI: not applicable.",
        )
    local_ref = _resolve_base_ref(repo, pr_base, fallback_base)
    return f"{_conflict_line(repo, local_ref, display, lang)}\n{_ci_line(repo, lang)}"


def _resolve_base_ref(repo: str, pr_base: str, fallback_base: str | None) -> str | None:
    """Resolve the PR's target branch name to a local ref for the conflict check."""
    candidates: list[str] = []
    if pr_base:
        candidates += [pr_base, f"origin/{pr_base}"]
    if fallback_base:
        candidates.append(fallback_base)
    for cand in candidates:
        if _ref_exists(repo, cand):
            return cand
    return None


def _conflict_line(repo: str, local_ref: str | None, display: str, lang: str) -> str:
    """Report whether an in-memory merge of the target into HEAD conflicts (git >= 2.38)."""
    if local_ref is None:
        return _t(
            lang,
            f"קונפליקטים: לא ניתן לקבוע: ענף היעד {display} לא נמצא מקומית.",
            f"Conflicts: could not determine — target branch {display} not found locally.",
        )
    proc = subprocess.run(
        ["git", "merge-tree", "--write-tree", "--name-only", local_ref, "HEAD"],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if "usage: git merge-tree" in (proc.stderr or ""):
        return _t(
            lang,
            f"קונפליקטים: לא ניתן לקבוע (גרסת git ישנה) מול {display}.",
            f"Conflicts: could not determine (git too old) against {display}.",
        )
    if proc.returncode == 0:
        return _t(lang, f"קונפליקטים: אין מול {display}.", f"Conflicts: none against {display}.")
    files = [ln for ln in proc.stdout.splitlines()[1:] if ln.strip()][:10]
    if lang == "he":
        listed = (" בקבצים: " + ", ".join(files)) if files else ""
        return f"קונפליקטים: הענף מתנגש עם {display}{listed}."
    listed = (" in: " + ", ".join(files)) if files else ""
    return f"Conflicts: this branch conflicts with {display}{listed}."


def _ci_line(repo: str, lang: str) -> str:
    """Summarize CI from ``gh pr checks`` (unavailable if gh/PR is absent), in ``lang``."""
    try:
        proc = subprocess.run(
            ["gh", "pr", "checks", "--json", "name,bucket"],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        return _t(
            lang,
            "CI: סטטוס לא זמין (gh לא מותקן).",
            "CI: status unavailable (gh not installed).",
        )
    if proc.returncode != 0 or not (proc.stdout or "").strip():
        return _t(
            lang,
            "CI: סטטוס לא זמין (אין PR או שלא דווחו בדיקות).",
            "CI: status unavailable (no PR or no checks reported).",
        )
    try:
        import json

        checks = json.loads(proc.stdout)
    except (json.JSONDecodeError, ValueError):
        return _t(
            lang,
            "CI: סטטוס לא זמין (לא ניתן לקרוא בדיקות).",
            "CI: status unavailable (could not read checks).",
        )
    if not checks:
        return _t(lang, "CI: לא דווחו בדיקות.", "CI: no checks reported.")
    buckets = [str(c.get("bucket", "")).lower() for c in checks]
    failed = [c.get("name", "") for c in checks if str(c.get("bucket", "")).lower() == "fail"]
    if failed:
        return _t(
            lang,
            f"CI: אדום: בדיקות שנכשלו: {', '.join(failed)}.",
            f"CI: red — failing checks: {', '.join(failed)}.",
        )
    if "pending" in buckets:
        return _t(
            lang,
            "CI: עדיין רץ (לא כל הבדיקות הסתיימו).",
            "CI: still running (not all checks finished).",
        )
    return _t(lang, "CI: ירוק: כל הבדיקות עברו.", "CI: green — all checks passed.")


# ── Saving ───────────────────────────────────────────────────────────────


def _maybe_save(
    repo: str,
    branch: str,
    report: str,
    auto_approve: bool,
    on_event: Callable[[str, Any], Any] | None,
) -> str | None:
    payload = {
        "type": "approval",
        "action": "save_report",
        "details": {"to": ".reviewer/reports/"},
    }
    if not _ask(on_event, auto_approve, payload):
        return None
    _node(on_event, "save_report")
    reports_dir = Path(repo) / ".reviewer" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = reports_dir / f"{_safe(branch)}-{stamp}.md"
    path.write_text(report, encoding="utf-8")
    return str(path)


def _ensure_excluded(repo: str) -> None:
    """Add ``.reviewer/`` to the repo's ``.git/info/exclude`` (worktree-safe) if missing."""
    rel = _git(repo, ["rev-parse", "--git-path", "info/exclude"], check=False).strip()
    if not rel:
        return
    exclude = Path(rel)
    if not exclude.is_absolute():
        exclude = Path(repo) / rel
    try:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        if any(line.strip() == ".reviewer/" for line in existing.splitlines()):
            return
        prefix = "" if existing.endswith("\n") or not existing else "\n"
        with exclude.open("a", encoding="utf-8") as fh:
            fh.write(f"{prefix}.reviewer/\n")
    except OSError:
        return  # never fail the review over a git-exclude write


def _safe(branch: str) -> str:
    """Make a branch name safe for a filename."""
    return "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in branch) or "branch"
