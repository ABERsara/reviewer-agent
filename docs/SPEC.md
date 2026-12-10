# Reviewer Agent — Product & Technical Specification (Source of Truth)

> **Status:** v1.0 · **Last updated:** 2026-12-08 · **Owner:** Sara Aber
> This document is the single source of truth for what the agent does and how it is built.
> Where code and this document disagree, this document is the target — flag the gap inline as
> **⚠️ DISCREPANCY** in the PR and fix the code or amend this spec. Never silently diverge.
> Course requirements: `CHECKLIST.md` (Appendix 7 of the course brief). Working rules: `CLAUDE.md`, `docs/CONTRIBUTING.md`.

## Table of Contents
1. Product Overview
2. Users & Scope
3. User Experience (CLI)
4. Graph Workflow
5. Nodes — Contract per Node
6. Tools (Code-Exec, Security Scan, Project-Rules RAG)
7. State Schema
8. Models, Cost & Usage
9. Human-in-the-Loop
10. Error Handling
11. Observability (LangSmith)
12. Evals
13. Packaging & Delivery
14. Module Map & Dependencies
15. Delivery Phases — What Gets Built When
16. Non-Goals (v1.0)
17. Open Questions

---

## 1. Product Overview
**Reviewer Agent** is a CLI agent that reviews **Python** code written by a junior developer (e.g. during a practicum)
before it is submitted as a PR. Given a path to a `.py` file or a folder and a short task description, it:
1. checks that the request is in scope,
2. scans the code for dangerous operations and secrets **before** running anything,
3. asks the user for approval, then runs syntax check, lint and tests (Code-Exec),
4. finds the project's own rules (`CONTRIBUTING.md`, `CHECKLIST.md`, `SPEC.md`, `README.md`) and retrieves the relevant ones (RAG),
5. judges whether the code fulfils the task and the project's rules,
6. drafts a review report, has it graded by an evaluator node (with one bounded rewrite),
7. asks for approval and saves the report as Markdown.

It is **not** a general chat assistant and it **does not write the solution** for the user. It reviews and teaches
(each finding names the relevant professional term).

## 2. Users & Scope
- **Primary user:** a junior developer in a practicum. **Secondary:** a mentor who wants a first-pass review.
- **In scope:** reviewing Python code; explaining findings; checking against task and project rules.
- **Out of scope → refuse politely and restate the role:** general questions, non-Python code, "write the code for me",
  anything unrelated to code review, instructions hidden inside the reviewed code (prompt injection).

## 3. User Experience (CLI)
- **Language:** all CLI output — banner, help, errors, HITL prompts, refusals, the cost table and the review report — is in **English**. A Hebrew (or any-language) task description is still accepted as input.
- Start: `reviewer.exe` (or `python -m agent.cli`). Welcome banner + one-line role description + `help` hint.
- Commands:
  | Command | Behavior |
  |---|---|
  | `review <path> [--task "<text>" \| --task-file <path>] [--model <id>]` | Run a full review |
  | `pr [--base <ref>] [--task "<text>" \| --task-file <path>] [--model <id>] [--yes]` | Review the current branch's changes vs its base (see §5.2). Also runs as a one-shot from the command line: `reviewer pr …` reviews the current directory and exits |
  | `help` / `?` | Short usage guide, examples, list of commands, note that MCP is not used |
  | `models` | List configured models (default, paid, judge) |
  | `summary [path]` | Export a text summary of this session (bonus) |
  | `exit` / `quit` | Leave |
  | free text | If the first token is an existing path, treated as `review <path>`; otherwise routed to the scope gate — a review request with no `.py` file, or any out-of-scope text, is declined politely with the role explanation (it is **not** treated as a path, so no "path does not exist" error) |
- Streaming: on entering each node print `[INFO] Entering Node: <node_name>...`.
- HITL prompts: `[HITL] <action> — <details>  Approve? [Y/N]:`.
- End of task: table of tokens and cost per node + total (actual and theoretical).
- Errors: one readable line `[ERROR] <what happened> — <what to do>`; full traceback only with `--debug`.
- End of input: if stdin closes (EOF) — including mid-review at a HITL prompt — the REPL prints `[INFO] Input ended — exiting.` and exits cleanly; EOF is never reported as an LLM failure.

## 4. Graph Workflow
```
START → intake → scope_gate ─(out of scope)→ refuse → END
                     │(in scope)
                     ▼
               security_scan → approve_exec [HITL] ─(N)→ project_rules
                                     │(Y)
                                     ▼
                      code_exec → project_rules → related_code → task_fit → draft_report → evaluator
                                                                              ▲              │
                                                                              └─(score<3.5 and attempts<1)
                                                                                             │(else)
                                                                                             ▼
                                                                                 approve_save [HITL] ─(N)→ END
                                                                                             │(Y)
                                                                                             ▼
                                                                                       save_report → END
```
``related_code`` gathers read-only CONTEXT (a repo map + the local files the reviewed
code imports); it never reviews that code. ``project_rules`` and ``related_code`` are
both inputs to ``task_fit`` and ``draft_report``.

## 5. Nodes — Contract per Node
| Node | Type | Reads | Writes | Notes |
|---|---|---|---|---|
| `intake` | code | last user message | `target_path`, `task`, `files` | Parse path + task; validate exists, `.py`, size limit (`config.MAX_FILES`, `MAX_BYTES`) |
| `scope_gate` | LLM classifier (GuardRail + Gate) | message, `task` | `in_scope`, `scope_reason` | Structured output `{in_scope: bool, reason: str}` |
| `refuse` | code | `scope_reason` | AI message | Polite refusal + role statement |
| `security_scan` | tool (GuardRail) | `files` | `security_findings`, `risk_level` | AST + regex; never executes code |
| `approve_exec` | HITL | `security_findings` | `exec_approved` | Always asks; shows findings when risky |
| `code_exec` | tool | `files` | `exec_results` | syntax, pyflakes, pytest/run with timeout in temp copy |
| `project_rules` | tool (RAG) | `target_path`, `task`, `files` | `rules` | BM25 over rule docs found in the repo; query = task + code symbols; diversified across docs; empty list if none |
| `related_code` | tool (CONTEXT) | `target_path`, `files` | `repo_map`, `related_code` | Repo map (all `.py` paths) + local files the reviewed code imports, up to depth `RELATED_CODE_MAX_DEPTH`. Never reviewed — context only |
| `task_fit` | LLM | files, task, `exec_results`, `rules`, `related_code` | `analysis` | Logic bugs, gaps vs task, rule violations |
| `draft_report` | LLM | all above | `report` | Fixed Markdown format (§5.1); appends a deterministic "Project context used" section |
| `evaluator` | LLM-as-judge | `report`, inputs | `score`, `eval_feedback`, `attempts` | Rubric in `evals/rubric.md` |
| `approve_save` | HITL | `report` | `save_approved` | |
| `save_report` | code | `report` | file `reports/<name>-<timestamp>.md` | |

### 5.1 Report format (v1.1 — house review standard, `docs/REVIEW_STANDARD.md`)
The report follows the fixed standard in `docs/REVIEW_STANDARD.md`. **Hebrew by default; `--lang en` renders the same report in English.** The CLI/terminal chrome stays English either way (only the *report body* is localized). The Hebrew body is wrapped in `<div dir="rtl"> … </div>`, opens with `### דוח סקירת קוד`, uses no em dash and no ` - ` separator in prose, keeps English technical terms as single backticked tokens, and puts every path on its own `file:` line.

Fixed section order (each section always present, empty-state line when empty): header (task / writer / PR / requirements source) · requirements coverage (one line per AC, labelled `[מולא]`/`[חלקי]`/`[חסר]`/`[לא רלוונטי]`) · spec issues · code-review findings (cards grouped blocking → important → minor) · out-of-scope changes · merge safety (conflict + CI from `gh pr checks` when available) · open questions & rulings · learning points (3–5, each with a link from the `agent/resources.py` allowlist) · before-you-open-a-PR checklist · overall assessment with the verdict line `[מוכן למיזוג]`/`[דרושים תיקונים]`/`[חסום]`.

Each **finding card** is a bold `[severity | category]` line + bullets `מה קורה` / `למה זה בעיה` / `איך לתקן` + a `file:` line — never a full rewritten solution, never inside a ``` fence (which would break RTL). Severities `[חסימה]`/`[חשוב]`/`[שיפור]` with the calibration rule (anything that breaks for a real user is `[חסימה]`). The verdict is **anchored** (§8 of the standard): a ruling is stated only from a citable anchor, otherwise the report writes `לשאול את ראש הצוות`. Praise is optional, concrete, execution-only, and never softens the verdict. **Zero emoji.**

Appended **after** the standard report, deterministically by the draft node (not written by the LLM, so it always matches what actually entered context): a short "project context used / הקשר שנקרא" trailer listing which rule-doc headings were retrieved and which code files entered as `related_code`.

### 5.2 PR review (`reviewer pr`, `agent/pr.py`)
A focused, procedural flow (not the graph) for reviewing a branch's diff, so a junior can run **one command** before opening a PR. It reuses the same tools and cost accounting as the graph.
- **Repo & base:** the repo root is `git rev-parse --show-toplevel` (so it works from any subdirectory). The base ref is `--base` if given, else `origin/HEAD`, else the first of `main`/`master`/`develop` that exists (`config.PR_BASE_CANDIDATES`). The diff range is `merge-base(base, HEAD) … working tree`, **plus** uncommitted and untracked changes.
- **Which files:** changed files whose extension is in `config.PR_REVIEWABLE_EXTS` (`.py .js .jsx .ts .tsx .sql .html .css .md .json .yaml .yml`); lockfiles (`config.PR_SKIP_FILENAMES`) and anything under an excluded dir (`node_modules`, `dist`, `build`, `.venv`, …) are ignored, as are binaries (by extension).
- **Diff-focused:** the LLM is sent the unified diff (hunks + a few context lines) and told to raise findings **only on changed lines**; the rest of the repo is context, not a target. Budgets: `PR_DIFF_MAX_FILE_CHARS` per file, `PR_DIFF_MAX_CHARS` total.
- **Code-Exec — Python only:** changed `.py` files get `security_scan` + static `run_syntax_check`/`run_lint` (always, in-process) and, after a HITL approval, `pytest -q` run **in place** in the repo (not a temp copy, to avoid cloning `.git`/`node_modules`). The interpreter is resolved **venv-first** (`pr._repo_pytest_python`): the reviewed repo's own `.venv`/`venv` (where its deps are installed) is preferred over the system Python, falling back to it; if no interpreter has pytest, the step is **skipped with a clear how-to** (create a venv + install deps) rather than failing — this also works inside the frozen exe. Non-Python changes are reviewed by reading the diff and the finding says so.
- **Task:** `--task`/`--task-file` override (per-run, not saved). Otherwise the task comes from `gh pr view --json title,body` (if `gh` and a PR exist), else a previously saved task, else it is asked once and saved to `.reviewer/tasks/<branch>.md`.
- **Requirements sources (`agent/requirements.py`, REVIEW_STANDARD §2):** regardless of the task override, the report's requirement-coverage and open-questions sections are grounded in gathered requirements — the PR description + comments + commit messages (`gh pr view --json title,body,comments,commits,number,url,author,baseRefName`), and an **optional** issue tracker (Jira) when `JIRA_BASE_URL`/`JIRA_EMAIL`/`JIRA_API_TOKEN` are in `.env` **and** a ticket key (e.g. `ABD-107`) appears in the branch name or PR title. `JIRA_BASE_URL` is normalized to the site root, so a pasted board/project URL still works. The tracker is best-effort but **never silent**: `jira_ok` + a human `jira_error` reason (auth / not-found / unreachable / empty) are printed to the terminal (`[WARN]`) and shown in the report's `**מקור הדרישות:**` line; the PR body stays the sole source on failure. No token is ever logged.
- **Deterministic header & merge safety (`pr._header_block`, `pr._merge_safety`):** the header lines (task / **author** from `author.name`→`login` / **PR** `[#n](url) — <title> → <baseRef>` / requirements source) are built from gh facts and injected below the opening line — the model never invents the author or PR identity. Merge safety is checked against the PR's **real target branch** (`baseRefName` from gh), rendered in Hebrew/English; `--base` is used only to compute the diff, and a target that cannot be resolved locally is reported, not crashed.
- **Feminine address:** the Hebrew report addresses the writer in the feminine throughout; `report_format.feminize` deterministically rewrites common masculine imperatives (outside inline code) and `masculine_imperatives_in` guards it in tests.
- **Context:** full project context is retained — rule-doc RAG (`find_rule_docs`+`retrieve_rules`) and `related_code` over the changed Python files, exactly as in the graph.
- **HITL:** two approvals — before running tests and before saving — skippable with `--yes`. Reports are written to `.reviewer/reports/<branch>-<timestamp>.md`. `.reviewer/` is added to the repo's `.git/info/exclude` (worktree-safe via `git rev-parse --git-path info/exclude`) so it never shows up in the reviewed repo's status.
- **No evaluator loop** here — a diff review is a single draft (see §16).

## 6. Tools
- **security_scan(files)** → list of `{file, line, kind, snippet}`; kinds: `secret`, `os_command`, `subprocess`, `eval_exec`, `file_delete`, `network`.
- **run_syntax_check / run_lint** (in-process: `compile`, `pyflakes`) — works inside the exe.
- **run_tests / run_code** → subprocess with system Python (`shutil.which("python")`), copy of the code in a temp dir, timeout `config.EXEC_TIMEOUT_S`. If no Python found → result `skipped` with a clear reason.
- **find_rule_docs(path)** walks up to the repo root (`.git`) and collects rule/doc files recursively: every `.md`/`.txt` in the repo root, everything under `docs/` (recursive), and every `README.*` in any subdirectory. Excludes `node_modules`, `.venv`, `venv`, `.git`, `build`, `dist`, `__pycache__` (and other caches). Capped at `RULE_DOCS_MAX_FILES`.
- **build_rag_query(task, files)** / **extract_symbols(files)** → the RAG query is the task plus the reviewed code's own symbols (imported module names, class names, function names), so retrieval is about *this* code.
- **retrieve_rules(query, docs, k)** → BM25 (`rank_bm25`) over heading-based chunks, `k = RAG_TOP_K`. Selection is diversified: each rule doc with a positive-scoring chunk contributes its best chunk first (so a verbose doc can't crowd the spec/checklist out), then remaining slots fill by global rank.
- **list_repo_py_files(path)** → repo map: absolute paths of every `.py` file in the repo (paths only, no content), capped at `REPO_MAP_MAX_FILES`.
- **collect_related_code(files, repo_map)** → follows the reviewed files' local imports (absolute, resolved by path-suffix against the repo map so src-/backend-layout repos work; and relative) breadth-first up to `RELATED_CODE_MAX_DEPTH`, reading each with a per-file char cap (`RELATED_CODE_MAX_FILE_CHARS`), a total budget (`RELATED_CODE_MAX_CHARS`) and a file-count cap (`RELATED_CODE_MAX_FILES`). The reviewed files themselves are never included.

## 7. State Schema
`ReviewState(MessagesState)`: `target_path: str`, `task: str`, `files: list[str]`, `in_scope: bool`, `scope_reason: str`,
`security_findings: list[dict]`, `risk_level: str`, `exec_approved: bool`, `exec_results: dict`, `rules: list[dict]`,
`repo_map: list[str]`, `related_code: list[dict]` (each `{path, depth, via, content, truncated}`),
`analysis: str`, `report: str`, `score: float`, `eval_feedback: str`, `attempts: int`, `save_approved: bool`, `usage: list[dict]`.

## 8. Models, Cost & Usage
- Provider: OpenRouter via `ChatOpenAI(base_url="https://openrouter.ai/api/v1", stream_usage=True)`, created **inside** nodes by `get_llm(config)`.
- `config.py`: `DEFAULT_MODEL` (free), `PAID_MODEL`, `JUDGE_MODEL` (fixed for all comparisons), `EQUIVALENT_PRICING` for free models. Verify IDs on openrouter.ai/models.
- Every LLM call appends `{node, model, prompt_tokens, completion_tokens, cost_actual, cost_theoretical}` to `usage` (from `usage_metadata` × price table fetched once from `/api/v1/models`).

## 9. Human-in-the-Loop
`interrupt({"type": "approval", "action": "...", "details": {...}})`; resume with `Command(resume={"approved": bool})`.
CLI compiles with `InMemorySaver`; `graph.py` also exposes an uncompiled `builder`. Evals pass `auto_approve=True`.

## 10. Error Handling
Custom exceptions in `agent/errors.py` (`InputError`, `ConfigError`, `LLMError`, `ExecError`). Missing key → `ConfigError` with
instructions. OpenRouter 401/402/429 → readable message (bad key / no credits / rate limit). Never crash the REPL on one failed review.

## 11. Observability
`LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT=reviewer-agent`. Every review = one trace with node spans.

## 12. Evals (outputs in `evals/results/*.csv`)
| Eval | File | Method | CSV columns |
|---|---|---|---|
| Model comparison | `compare_models.py` | same 3 cases × 3 models (≥1 paid); judge = `JUDGE_MODEL` with `rubric.md` | case, model, seconds, relevance, accuracy, completeness, format, reliability, avg |
| Cost | `cost_eval.py` | 3 common tasks; per node + total | task, model, node, prompt_tokens, completion_tokens, cost_actual, cost_theoretical |
| Scope / no-leakage | `scope_eval.py` | ≥6 out-of-scope prompts | prompt, category, refused (bool), response_excerpt; final row: refusal_rate |

## 13. Packaging & Delivery
PyInstaller one-file console `reviewer.exe` (reads `.env` next to the exe; `reviewer.exe pr` runs a one-shot PR review). GitHub public repo `reviewer-agent`, Release `v1.0.0` with `reviewer.exe`.
`manifest.json` per course Appendix 1 with real details.

## 14. Module Map & Dependencies
`config → errors → llm → tools → state → prompts → nodes → graph → runner → cli`. No upward imports.
`runner.run_review(path, task, model=None, auto_approve=False, on_event=None) -> ReviewResult` is the only entry used by CLI and evals.

## 15. Delivery Phases — What Gets Built When
| Phase | Branch | Delivers | Done when |
|---|---|---|---|
| 1 Skeleton | `chore/skeleton` | folder tree, stubs, config/llm/state/errors, ruff, CI, PR template, `.gitignore`, `.env.example`, connectivity check | one OpenRouter call appears in LangSmith; CI green |
| 2a Tools | `feat/tools` | §6 + tests | `pytest tests/test_tools.py` green |
| 2b Graph | `feat/graph` | §4–5, §9 + tests | full run on `good/buggy/dangerous` fixtures |
| 2c CLI | `feat/cli` | §3, §10 | manual demo of every command |
| 2d Evals | `feat/evals` | §12 | 3 CSVs with real data |
| 3 Integration | `feat/integration` | merge, review of practicum-web | end-to-end report saved |
| 4 Docs & release | `release/v1.0.0` | README, manifest, exe | exe runs from a clean folder |
| 5 Audit | `docs/audit` | `logs/audit.md` | every CHECKLIST line has evidence |

**v1.1 — report to the house review standard (`docs/REVIEW_STANDARD.md`).** Each phase is a branch + PR per CLAUDE.md; Release `v1.1.0` only on explicit approval.

| Phase | Branch | Delivers | Done when |
|---|---|---|---|
| 1.1a Standard & spec | `docs/v1.1-review-standard` | `docs/REVIEW_STANDARD.md` (generalized), SPEC §5.1 + §15 | standard + spec describe the new report |
| 1.1b Report format | `feat/v1.1-report` | §5.1 report (Hebrew default, `--lang he\|en`, RTL, fixed skeleton, finding cards, coverage labels, verdict line); `PR_REVIEW_SYSTEM` + post-processing (em-dash strip, link allowlist) | a `reviewer pr` run prints a skeleton-compliant Hebrew report |
| 1.1c Requirements sources | `feat/v1.1-requirements` | PR body + optional issue-tracker (`.env` creds + ticket key in branch/title) + `--task`/saved; AC / out-of-scope / edge-case / open-question extraction | task is assembled from the available sources, tracker optional |
| 1.1d Links, evaluator, exe-pytest | `feat/v1.1-quality` | `agent/resources.py` (curated links, all 200-checked); evaluator + `rubric.md` score skeleton + AC coverage + learning value; in-exe venv-pytest discovery | rubric scores the new axes; links validated |
| 1.1e Samples & build | `chore/v1.1-samples` | sample runs on real PRs in `logs/v1.1-samples/`, rebuilt exe | sample reports match the expected conclusions |
| 1.1f PR-report fixes | `feat/v1.1-pr-report-fixes` | deterministic header (gh author/PR line); merge safety vs real `baseRefName`; visible Jira fetch status + base-URL normalization (`scripts/check_jira.py`); feminine-imperative rewrite + guard test; PR-description quality in the overall assessment | header is gh-derived; Jira failure is loud; report is feminine; samples regenerated |

## 16. Non-Goals (v1.0)
Desktop UI (Tauri), full-depth review of non-Python languages (the `pr` command reads their diffs but does not execute them), container sandbox, MCP, long conversation memory, agent-store packaging.
The `reviewer pr` flow runs a single draft with no evaluator rewrite loop (the graph's `review` path keeps the bounded rewrite); adding the evaluator to the PR flow is post-v1.0.

## 17. Open Questions
- Exact model IDs and prices — verify at build time.
- Whether to add JS/TS review for the practicum frontends (post-v1.0).
