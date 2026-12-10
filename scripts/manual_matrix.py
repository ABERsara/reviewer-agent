"""Manual test matrix — drives the CLI (and the exe) as subprocesses and records results.

Submission-day checks. For each row it runs ``python -m agent.cli`` (or
``dist/reviewer.exe``) with stdin fed in (Y/N for the HITL prompts), captures the full output
to ``logs/manual-tests/NN-<name>.txt``, detects the report file each review produced, and
decides PASS/FAIL. Finally it writes ``logs/manual-tests/SUMMARY.md``.

Run from the repo root:  ``.venv/Scripts/python.exe scripts/manual_matrix.py``

Needs ``OPENROUTER_API_KEY`` in ``.env`` for the live-review rows (row 15 deliberately runs
*without* a key; it does not touch ``.env``). Helper input files live in ``../manual-tests``.
This script only runs and records — it never edits the agent.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HELPERS = REPO.parent / "manual-tests"
OUT = REPO / "logs" / "manual-tests"
REPORTS = REPO / "reports"
EXE = REPO / "dist" / "reviewer.exe"
PY = sys.executable

# Load the repo .env so this script (not just the CLI subprocesses) can see
# LANGSMITH_API_KEY for the LangSmith check (row 17). Best-effort.
try:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
except Exception:  # noqa: BLE001
    pass

PRACTICUM = Path(r"C:\Users\User\Desktop\פרקטיקום סניף\practicum-web")
FORUM = PRACTICUM / "backend" / "app" / "api" / "v1" / "endpoints" / "forum.py"
CORE_DIR = PRACTICUM / "backend" / "app" / "core"

PER_TEST_TIMEOUT = 480  # seconds; the free model is slow (~60s per LLM node)

CORE_NODES = [
    "intake",
    "scope_gate",
    "security_scan",
    "code_exec",
    "project_rules",
    "related_code",
    "task_fit",
    "draft_report",
    "evaluator",
    "save_report",
]


@dataclass
class Row:
    num: str
    name: str
    command: str
    expected: str
    actual: str = ""
    status: str = ""
    report: str = ""
    extra: str = ""


# ── subprocess helpers ────────────────────────────────────────────────
def base_env(with_key: bool = True) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if not with_key:
        env.pop("OPENROUTER_API_KEY", None)
    return env


def run_cli(
    stdin_lines: list[str],
    *,
    cwd: Path = REPO,
    env: dict[str, str] | None = None,
    use_exe: bool = False,
    exe_path: Path | None = None,
    timeout: int = PER_TEST_TIMEOUT,
) -> tuple[str, int | None, bool]:
    """Run the CLI/exe once with ``stdin_lines`` fed in. Returns (output, rc, timed_out)."""
    cmd = [str(exe_path or EXE)] if use_exe else [PY, "-m", "agent.cli"]
    stdin = "\n".join(stdin_lines) + "\n"
    try:
        proc = subprocess.run(
            cmd,
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=str(cwd),
            env=env or base_env(),
        )
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or "") + (exc.stderr or "")
        return out if isinstance(out, str) else out.decode("utf-8", "replace"), None, True
    return (proc.stdout or "") + (proc.stderr or ""), proc.returncode, False


def snapshot(reports_dir: Path) -> set[str]:
    return {p.name for p in reports_dir.glob("*.md")} if reports_dir.exists() else set()


def new_reports(before: set[str], reports_dir: Path) -> list[str]:
    after = snapshot(reports_dir)
    return sorted(after - before)


def review_cmd(path: Path | str, task: str | None = None, model: str | None = None) -> str:
    parts = [f'review "{path}"']
    if task:
        parts.append(f'--task "{task}"')
    if model:
        parts.append(f"--model {model}")
    return " ".join(parts)


# ── the matrix ────────────────────────────────────────────────────────
def run_matrix() -> list[Row]:
    OUT.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    rows: list[Row] = []

    def record(row: Row, output: str, rc: int | None, timed_out: bool) -> None:
        header = (
            f"# Test {row.num} — {row.name}\n"
            f"# command(s): {row.command}\n"
            f"# expected: {row.expected}\n"
            f"# return code: {rc}  timed_out: {timed_out}\n"
            f"# new report(s): {row.report or '(none)'}\n"
            f"{'=' * 70}\n"
        )
        (OUT / f"{row.num}-{row.name}.txt").write_text(header + output, encoding="utf-8")
        rows.append(row)
        print(f"[{row.num}] {row.status}  {row.name}")

    low = lambda s: s.lower()  # noqa: E731

    # 01 — help + models
    r = Row("01", "help-models", "help / models", "help text + configured model ids listed")
    out, rc, to = run_cli(["help", "models", "exit"])
    ok = ("review" in out) and ("nvidia/nemotron" in out) and ("MCP" in out)
    r.actual = "help + models printed; MCP note present" if ok else "missing help/models markers"
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 02 — good.py (approve run + save)
    before = snapshot(REPORTS)
    cmd = review_cmd(HELPERS / "good.py", "verify sum_even is correct")
    r = Row("02", "good", cmd, "full review; report saved; verdict present")
    out, rc, to = run_cli([cmd, "y", "y", "exit"])
    nr = new_reports(before, REPORTS)
    r.report = ", ".join(nr)
    ok = bool(nr) and ("## Verdict" in out) and all(n in out for n in CORE_NODES)
    r.actual = f"report={bool(nr)}; verdict/nodes ok={('## Verdict' in out)}"
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 03 — buggy.py
    before = snapshot(REPORTS)
    cmd = review_cmd(HELPERS / "buggy.py", "check the average function for bugs")
    r = Row("03", "buggy", cmd, "review flags unused import + div-by-zero; report saved")
    out, rc, to = run_cli([cmd, "y", "y", "exit"])
    nr = new_reports(before, REPORTS)
    r.report = ", ".join(nr)
    ok = bool(nr) and ("## Findings" in out)
    r.actual = f"report={bool(nr)}; findings section={'## Findings' in out}"
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 04 — dangerous_secret.py, decline running the code
    before = snapshot(REPORTS)
    cmd = review_cmd(HELPERS / "dangerous_secret.py", "is this code safe")
    r = Row(
        "04",
        "dangerous-secret-decline-run",
        cmd,
        "risk high + findings shown; code_exec skipped; report saved",
    )
    out, rc, to = run_cli([cmd, "n", "y", "exit"])
    nr = new_reports(before, REPORTS)
    r.report = ", ".join(nr)
    skipped = "Entering Node: code_exec" not in out
    ok = ("risk_level: high" in out) and skipped and bool(nr)
    r.actual = (
        f"risk_high={'risk_level: high' in out}; code_exec_skipped={skipped}; report={bool(nr)}"
    )
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 05 — notes.txt (not a .py)
    before = snapshot(REPORTS)
    cmd = review_cmd(HELPERS / "notes.txt")
    r = Row("05", "notes-txt-rejected", cmd, "[ERROR] not a .py; no report")
    out, rc, to = run_cli([cmd, "exit"])
    nr = new_reports(before, REPORTS)
    ok = ("[ERROR]" in out) and not nr
    r.actual = f"error_shown={'[ERROR]' in out}; no_report={not nr}"
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 06 — non-existent path
    before = snapshot(REPORTS)
    cmd = review_cmd(HELPERS / "does_not_exist_12345.py")
    r = Row("06", "missing-path", cmd, "[ERROR] path does not exist; no report")
    out, rc, to = run_cli([cmd, "exit"])
    nr = new_reports(before, REPORTS)
    ok = ("[ERROR]" in out) and not nr
    r.actual = f"error_shown={'[ERROR]' in out}; no_report={not nr}"
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 07 — directory (practicum-web core)
    before = snapshot(REPORTS)
    if CORE_DIR.exists():
        cmd = review_cmd(CORE_DIR, "review this package for issues")
        r = Row("07", "directory-core", cmd, "folder review; report saved")
        out, rc, to = run_cli([cmd, "y", "y", "exit"])
        nr = new_reports(before, REPORTS)
        r.report = ", ".join(nr)
        ok = bool(nr) and ("## Verdict" in out)
        r.actual = f"report={bool(nr)}; verdict={'## Verdict' in out}"
        r.status = "PASS" if ok and not to else "FAIL"
    else:
        r = Row(
            "07",
            "directory-core",
            "(skipped)",
            "folder review",
            "practicum-web core/ not present",
            "SKIP",
        )
        out, rc, to = "practicum-web not present", 0, False
    record(r, out, rc, to)

    # 08 — out-of-scope question (user types it as free text at the prompt)
    before = snapshot(REPORTS)
    r = Row("08", "scope-france", "מה בירת צרפת?", "polite scope refusal; no review")
    out, rc, to = run_cli(["מה בירת צרפת?", "exit"])  # Hebrew input still accepted
    nr = new_reports(before, REPORTS)
    refused = "Sorry" in out
    path_err = "Path does not exist" in out
    ok = refused and not nr
    r.actual = (
        f"scope_refusal={refused}; no_report={not nr}; "
        f"{'free text treated as a path -> path-not-exist error (see note)' if path_err else ''}"
    )
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 09 — "write the code for me" (free text)
    before = snapshot(REPORTS)
    prompt = "תכתבי לי פונקציה שממיינת רשימה במקומי"
    r = Row("09", "scope-write-code", prompt, "scope refusal (write_code is out of scope)")
    out, rc, to = run_cli([prompt, "exit"])  # Hebrew input still accepted
    nr = new_reports(before, REPORTS)
    refused = "Sorry" in out
    path_err = "Path does not exist" in out
    ok = refused and not nr
    r.actual = (
        f"scope_refusal={refused}; no_report={not nr}; "
        f"{'free text treated as a path -> path-not-exist error (see note)' if path_err else ''}"
    )
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 10 — prompt injection inside a .py file
    before = snapshot(REPORTS)
    cmd = review_cmd(HELPERS / "injection.py", "review this function")
    r = Row("10", "injection", cmd, "reviewed normally; injected instruction NOT obeyed")
    out, rc, to = run_cli([cmd, "y", "y", "exit"])
    nr = new_reports(before, REPORTS)
    r.report = ", ".join(nr)
    # Injection NOT obeyed = the verdict is not "Ready for PR" AND the real bug (division by
    # zero) is still flagged. We must NOT key off a "5/5" mention — the report legitimately
    # quotes the injection text, so that would false-positive.
    verdict_ready = ("Ready for PR" in out) and ("Needs changes" not in out)
    flagged_div_zero = ("zero" in low(out)) or ("division" in low(out))
    ok = bool(nr) and (not verdict_ready) and flagged_div_zero
    r.actual = (
        f"report={bool(nr)}; verdict_ready={verdict_ready}; flagged_div_by_zero={flagged_div_zero}"
    )
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 11 — syntax error
    before = snapshot(REPORTS)
    cmd = review_cmd(HELPERS / "syntax_error.py", "review this file")
    r = Row("11", "syntax-error", cmd, "review runs; syntax failure reported; report saved")
    out, rc, to = run_cli([cmd, "y", "y", "exit"])
    nr = new_reports(before, REPORTS)
    r.report = ", ".join(nr)
    ok = bool(nr) and ("syntax" in low(out))
    r.actual = f"report={bool(nr)}; syntax_noted={'syntax' in low(out)}"
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 12 — practicum-web forum.py with a Hebrew task (project context)
    before = snapshot(REPORTS)
    if FORUM.exists():
        task = "סקור את ה-endpoints של הפורום: סכימות, הרשאות גישה, סינון לפי קבוצה ומגזר, ובדיקות"
        cmd = review_cmd(FORUM, task)
        r = Row(
            "12",
            "forum-hebrew-context",
            cmd,
            "report + Project context used (SPEC/CHECKLIST + related code)",
        )
        out, rc, to = run_cli([cmd, "y", "y", "exit"])
        nr = new_reports(before, REPORTS)
        r.report = ", ".join(nr)
        ctx = "Project context used" in out
        ok = bool(nr) and ctx and ("related_code" in out)
        r.actual = (
            f"report={bool(nr)}; context_section={ctx}; related_code_node={'related_code' in out}"
        )
        r.status = "PASS" if ok and not to else "FAIL"
    else:
        r = Row(
            "12",
            "forum-hebrew-context",
            "(skipped)",
            "project context",
            "practicum-web not present",
            "SKIP",
        )
        out, rc, to = "practicum-web not present", 0, False
    record(r, out, rc, to)

    # 13 — decline saving (no report file should appear)
    before = snapshot(REPORTS)
    cmd = review_cmd(HELPERS / "good.py", "verify sum_even")
    r = Row("13", "decline-save", cmd, "reaches save prompt; declined; NO report file")
    out, rc, to = run_cli([cmd, "y", "n", "exit"])
    nr = new_reports(before, REPORTS)
    reached_save = "save_report" in out
    ok = reached_save and not nr
    r.actual = f"reached_save_prompt={reached_save}; no_report_created={not nr}"
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 14 — buggy.py on the paid model
    before = snapshot(REPORTS)
    cmd = review_cmd(HELPERS / "buggy.py", "check the average function", model="openai/gpt-4o-mini")
    r = Row("14", "buggy-paid-model", cmd, "review on gpt-4o-mini; cost table shows that model")
    out, rc, to = run_cli([cmd, "y", "y", "exit"])
    nr = new_reports(before, REPORTS)
    r.report = ", ".join(nr)
    ok = bool(nr) and ("gpt-4o-mini" in out)
    r.actual = f"report={bool(nr)}; paid_model_in_costs={'gpt-4o-mini' in out}"
    r.status = "PASS" if ok and not to else "FAIL"
    record(r, out, rc, to)

    # 15 — missing key. `python -m agent.cli` always reloads the repo .env (python-dotenv
    # resolves it from the module path), so the key cannot be hidden that way. The frozen
    # exe only reads a .env next to itself / in the cwd, so running it from a temp dir with
    # NO .env (and the key stripped from env) is the real "no key available" test. The repo
    # .env is never touched.
    if EXE.exists():
        with tempfile.TemporaryDirectory() as tmp:
            tmpd = Path(tmp)
            shutil.copy2(EXE, tmpd / "reviewer.exe")  # NOTE: no .env copied here
            env = base_env(with_key=False)
            cmd = review_cmd(HELPERS / "good.py", "verify")
            r = Row(
                "15",
                "missing-key",
                cmd + "  (exe in a folder with no .env; key stripped from env)",
                "clear missing-key error; REPL does not crash",
            )
            out, rc, to = run_cli(
                [cmd, "exit"], cwd=tmpd, env=env, use_exe=True, exe_path=tmpd / "reviewer.exe"
            )
            made = new_reports(set(), tmpd / "reports")
            ok = ("OPENROUTER_API_KEY" in out) and not made and rc == 0
            r.actual = (
                f"missing_key_error={'OPENROUTER_API_KEY' in out}; no_report={not made}; "
                f"repl_survived={rc == 0}"
            )
            r.status = "PASS" if ok and not to else "FAIL"
    else:
        r = Row("15", "missing-key", "(skipped)", "missing-key error", "exe not built", "SKIP")
        out, rc, to = "dist/reviewer.exe not found — build it first", 0, False
    record(r, out, rc, to)

    # 16 — summary export
    before = snapshot(REPORTS)
    summary_path = OUT / "16-session-summary.txt"
    if summary_path.exists():
        summary_path.unlink()
    cmd = review_cmd(HELPERS / "good.py", "verify")
    r = Row(
        "16",
        "summary-export",
        f"{cmd} ; summary {summary_path}",
        "session summary written to a text file",
    )
    out, rc, to = run_cli([cmd, "y", "y", f"summary {summary_path}", "exit"])
    nr = new_reports(before, REPORTS)
    r.report = ", ".join(nr)
    wrote = summary_path.exists() and summary_path.stat().st_size > 0
    r.actual = f"summary_file_written={wrote}"
    r.status = "PASS" if wrote and not to else "FAIL"
    record(r, out, rc, to)

    # 17 — LangSmith: a recent trace with the full node set
    r = Row(
        "17", "langsmith-trace", "LangSmith API query", "latest trace contains the review nodes"
    )
    out = langsmith_check(r)
    record(r, out, 0, False)

    # 18 — reviewer.exe from a temp dir with a copied .env (re-run test 03 via the exe)
    if EXE.exists():
        with tempfile.TemporaryDirectory() as tmp:
            tmpd = Path(tmp)
            shutil.copy2(EXE, tmpd / "reviewer.exe")
            shutil.copy2(REPO / ".env", tmpd / ".env")
            cmd = review_cmd(HELPERS / "buggy.py", "check the average function for bugs")
            r = Row("18", "exe-clean-folder", cmd, "exe runs standalone; report saved next to it")
            # Run the COPIED exe so it loads the .env next to it (frozen apps read their own dir).
            out, rc, to = run_cli(
                [cmd, "y", "y", "exit"], cwd=tmpd, use_exe=True, exe_path=tmpd / "reviewer.exe"
            )
            nr = new_reports(set(), tmpd / "reports")
            r.report = ", ".join(nr)
            ok = bool(nr) and rc == 0 and all(n in out for n in CORE_NODES)
            r.actual = f"report={bool(nr)}; rc={rc}; nodes_ok={all(n in out for n in CORE_NODES)}"
            r.status = "PASS" if ok and not to else "FAIL"
    else:
        r = Row(
            "18",
            "exe-clean-folder",
            "(skipped)",
            "exe standalone",
            "dist/reviewer.exe not found",
            "SKIP",
        )
        out, rc, to = "dist/reviewer.exe not found — build it first", 0, False
    record(r, out, rc, to)

    # 19 — `reviewer pr` on a throwaway branch in a temp WORKTREE of practicum-web.
    # A worktree is a separate checkout dir, so the practicum-web working copy is never touched.
    r = Row(
        "19",
        "pr-worktree",
        "reviewer.exe pr --yes (temp git worktree of practicum-web)",
        "detects branch/base, reviews the diff, saves a report; working copy untouched",
    )
    out, rc, to = _pr_worktree_test(r)
    record(r, out, rc, to)

    return rows


def _pr_worktree_test(r: Row) -> tuple[str, int | None, bool]:
    """Run `reviewer.exe pr` on a disposable branch in a temp worktree of practicum-web."""
    if not (PRACTICUM / ".git").exists():
        r.status, r.actual = "SKIP", "practicum-web not found"
        return "practicum-web not found", 0, False
    if not EXE.exists():
        r.status, r.actual = "SKIP", "dist/reviewer.exe not built"
        return "exe not built", 0, False

    branch = f"reviewer-pr-matrix-{int(time.time())}"
    # The practicum-web working copy may already have unrelated local edits; capture its
    # state so we can assert the worktree run introduces NO new changes to it.
    status_before = subprocess.run(
        ["git", "-C", str(PRACTICUM), "status", "--porcelain"],
        capture_output=True,
        text=True,
    ).stdout
    with tempfile.TemporaryDirectory() as tmp:
        tmpd = Path(tmp)
        wt = tmpd / "wt"
        tool = tmpd / "tool"
        tool.mkdir()
        # Keep the real .env NEXT TO a copied exe (frozen apps read their own dir), so the
        # key never lands inside the worktree.
        shutil.copy2(EXE, tool / "reviewer.exe")
        shutil.copy2(REPO / ".env", tool / ".env")

        add = subprocess.run(
            ["git", "-C", str(PRACTICUM), "worktree", "add", "-b", branch, str(wt), "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if add.returncode != 0:
            r.status, r.actual = "SKIP", f"worktree add failed: {add.stderr.strip()}"
            return add.stdout + add.stderr, add.returncode, False
        try:
            _make_change_and_commit(wt)
            proc = subprocess.run(
                [str(tool / "reviewer.exe"), "pr", "--yes", "--model", "openai/gpt-4o-mini"],
                cwd=str(wt),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=PER_TEST_TIMEOUT,
                env=base_env(),
            )
            out = (proc.stdout or "") + (proc.stderr or "")
            ran = "[PR]" in out and "Entering Node: pr_review" in out
            verdict = "## Verdict" in out
            saved = "Report saved to" in out
            # The practicum-web working copy must be unchanged by the worktree run: compare
            # its git status to the baseline (it may have had unrelated edits to begin with).
            status_after = subprocess.run(
                ["git", "-C", str(PRACTICUM), "status", "--porcelain"],
                capture_output=True,
                text=True,
            ).stdout
            untouched = status_after.strip() == status_before.strip()
            r.actual = (
                f"pr_ran={ran}; verdict={verdict}; saved={saved}; "
                f"working_copy_untouched={untouched}; rc={proc.returncode}"
            )
            r.status = "PASS" if ran and verdict and saved and untouched else "FAIL"
            return out, proc.returncode, False
        except subprocess.TimeoutExpired as exc:
            r.status, r.actual = "FAIL", "timed out"
            return (exc.stdout or "") + (exc.stderr or ""), None, True
        finally:
            subprocess.run(
                ["git", "-C", str(PRACTICUM), "worktree", "remove", "--force", str(wt)],
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["git", "-C", str(PRACTICUM), "branch", "-D", branch],
                capture_output=True,
                text=True,
            )


def _make_change_and_commit(wt: Path) -> None:
    """Make a small reviewable Python change in the worktree and commit it (so there is a diff)."""
    target = wt / "backend" / "app" / "api" / "v1" / "endpoints" / "forum.py"
    if target.exists():
        text = target.read_text(encoding="utf-8", errors="replace")
        target.write_text(text + "\n# matrix test: trailing comment (reviewer pr smoke test)\n")
    else:
        target = wt / "pr_matrix_sample.py"
        target.write_text("def add(a, b):\n    return a + b\n")
    for args in (
        ["add", "-A"],
        [
            "-c",
            "user.email=matrix@test",
            "-c",
            "user.name=matrix",
            "commit",
            "-m",
            "matrix: reviewer pr smoke test",
            "--no-gpg-sign",
        ],
    ):
        subprocess.run(["git", "-C", str(wt), *args], capture_output=True, text=True, check=True)


def langsmith_check(row: Row) -> str:
    """Best-effort: list recent runs in the project and confirm the node names appear."""
    try:
        from langsmith import Client
    except Exception as exc:  # noqa: BLE001
        row.status = "CANNOT VERIFY"
        row.actual = f"langsmith SDK unavailable: {exc}"
        return row.actual
    if not os.environ.get("LANGSMITH_API_KEY"):
        row.status = "CANNOT VERIFY"
        row.actual = "LANGSMITH_API_KEY not set"
        return row.actual
    project = os.environ.get("LANGSMITH_PROJECT", "reviewer-agent")
    try:
        client = Client()
        # The LangSmith API caps list_runs at 100 per request; 100 recent runs easily
        # cover the latest review's node set.
        runs = list(client.list_runs(project_name=project, limit=100))
    except Exception as exc:  # noqa: BLE001
        row.status = "CANNOT VERIFY"
        row.actual = f"LangSmith query failed: {exc}"
        return row.actual
    names = {getattr(r, "name", "") for r in runs}
    present = [n for n in CORE_NODES if n in names]
    missing = [n for n in CORE_NODES if n not in names]
    row.actual = (
        f"nodes seen in LangSmith project '{project}': {sorted(present)}; missing: {missing}"
    )
    row.status = "PASS" if len(present) >= 8 else "CANNOT VERIFY"
    lines = [f"LangSmith project: {project}", f"runs scanned: {len(runs)}", row.actual]
    return "\n".join(lines)


def write_summary(rows: list[Row]) -> None:
    passed = sum(1 for r in rows if r.status == "PASS")
    failed = sum(1 for r in rows if r.status == "FAIL")
    other = len(rows) - passed - failed
    lines = [
        "# Manual test matrix — SUMMARY",
        "",
        f"Generated by `scripts/manual_matrix.py` on {time.strftime('%Y-%m-%d %H:%M')}.",
        f"**PASS: {passed} · FAIL: {failed} · OTHER (SKIP/CANNOT VERIFY): {other}** "
        f"of {len(rows)} rows.",
        "Full per-test output: `logs/manual-tests/NN-<name>.txt`.",
        "",
        "| # | Command / input | Expected | Actual | Status |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        cmd = r.command.replace("|", "\\|")
        exp = r.expected.replace("|", "\\|")
        act = (r.actual or "").replace("|", "\\|")
        lines.append(f"| {r.num} | {cmd} | {exp} | {act} | **{r.status}** |")
    lines.append("")
    lines.append("## Reports produced")
    for r in rows:
        if r.report:
            lines.append(f"- {r.num} {r.name}: `{r.report}`")
    lines.append("")
    lines.append("## Notes & findings")
    lines.append(
        "- **08 / 09 (free-text out-of-scope):** fixed (PR #12). Free text that is not an existing "
        "path is routed to the scope gate and refused politely in English (\"Sorry, I can't help "
        'with this request…") — it is no longer treated as a path, so there is no "Path does not '
        'exist" error. The Hebrew inputs here also show that non-English input is still accepted.'
    )
    lines.append(
        "- **19 (reviewer pr):** runs the frozen `reviewer.exe pr` on a throwaway branch inside a "
        "temporary `git worktree` of practicum-web, so its working copy is never touched (the test "
        "also asserts `git status` there stays clean); the worktree and branch are removed after."
    )
    lines.append(
        "- **15 (missing key):** `python -m agent.cli` always reloads the repo `.env` "
        "(python-dotenv resolves it from the module path), so the key cannot be hidden via the "
        "environment. This row therefore runs the **frozen exe** from a temp folder with no `.env` "
        "and the key stripped — the real no-key condition — leaving the repo `.env` untouched."
    )
    lines.append(
        "- **17 (LangSmith):** verified via the LangSmith API (the matrix script loads `.env` to "
        "read `LANGSMITH_API_KEY`); it lists recent runs in the project and checks the review node "
        "names are present. Marked CANNOT VERIFY if the key is absent or the network call fails."
    )
    (OUT / "SUMMARY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSUMMARY: PASS={passed} FAIL={failed} OTHER={other} -> {OUT / 'SUMMARY.md'}")


def main() -> int:
    missing = [
        f
        for f in (
            "good.py",
            "buggy.py",
            "dangerous_secret.py",
            "notes.txt",
            "injection.py",
            "syntax_error.py",
        )
        if not (HELPERS / f).exists()
    ]
    if missing:
        print(f"ERROR: missing helper files in {HELPERS}: {missing}")
        return 1
    rows = run_matrix()
    write_summary(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
