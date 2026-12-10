# Reviewer Agent — Python Code Reviewer

A command-line agent that **reviews Python code** and returns a scored, teaching-oriented
report. Give it a path to a `.py` file (or a folder) and a short task description; it checks
that the request is in scope, scans the code for dangerous operations **before** running
anything, runs syntax/lint/tests with your approval, checks the code against the task and the
project's own rule docs, and writes a Markdown report. It is **not** a chat assistant and it
**never writes the solution for you** — it reviews and explains, naming the professional term
behind each finding so a junior developer can look it up.

> Built as the final project for an LLMs course. Stack: Python 3.12 · LangGraph · OpenRouter ·
> LangSmith · PyInstaller. UI language is Hebrew; this README, the code comments and the commit
> history are in English.

---

## What it does

1. **Scope gate** — refuses anything that is not a Python review (general questions, non-Python
   code, "write it for me", translations, etc.), so the agent stays on task.
2. **Security scan (GuardRail)** — static AST + regex scan for secrets, `os.system`,
   `subprocess`, `eval`/`exec`, file deletion and network calls. Findings are shown to you
   **before** any code runs.
3. **Code execution (with approval)** — syntax check and lint run in-process (so they work
   inside the packaged `.exe`); tests and the code itself run in a **subprocess on a copy** of
   the code, in a temp directory, with a timeout.
4. **Project context (RAG + related code)** — the agent reads the reviewed repo's rule docs
   (recursively) and retrieves the relevant ones with BM25, and it follows the reviewed file's
   own imports to pull in the local code it depends on (the schema/service/model behind an
   endpoint) as read-only context. See [How project context works](#how-project-context-works).
5. **Task-fit + report** — an LLM judges logic bugs, gaps vs. the task and rule violations, then
   drafts a fixed-format report (ending with a "Project context used" section).
6. **Evaluator (LLM-as-judge)** — grades the draft against a rubric; if it scores below the
   threshold, the report is rewritten **once** (a bounded loop).
7. **Save** — with your approval, the report is saved to `reports/<name>-<timestamp>.md`.

Every LLM call is metered (tokens + actual and theoretical cost), printed as a per-node table.

---

## Demo (real run)

Reviewing a FastAPI health endpoint from a practicum project
(`practicum-web/.../endpoints/health.py`):

```text
reviewer> review "…/endpoints/health.py" --task "verify the health endpoint returns correct status"
[INFO] Entering Node: intake...
[INFO] Entering Node: scope_gate...
[INFO] Entering Node: security_scan...
[HITL] run_code — risk_level: low; files: …/health.py  Approve? [Y/N]: y
[INFO] Entering Node: code_exec...
[INFO] Entering Node: project_rules...
[INFO] Entering Node: task_fit...
[INFO] Entering Node: draft_report...
[INFO] Entering Node: evaluator...
[HITL] save_report — target_path: …/health.py; score: 5.0  Approve? [Y/N]: y
[INFO] Entering Node: save_report...

## Summary
The health endpoint cannot be executed or tested because the `fastapi` runtime dependency is
missing from the environment … the route uses an empty path, declares an unnecessary `async`
function, returns a hardcoded `{"status": "ok"}` without verifying any dependency …

## Tests & lint
- Syntax: Passed
- Lint:   Passed
- Tests:  Failed — pytest collection interrupted by `ModuleNotFoundError: No module named
          'fastapi'`; return code 2. No tests were executed.
…
פסיקה: Needs changes
ציון הערכה: 5.0
הדוח נשמר אל: reports\health-20261209-005223.md
```

The `Tests` line is real subprocess output (pytest exit code 2) — the reviewer actually ran the
suite rather than guessing.

---

## Architecture

```
START → intake → scope_gate ─(out of scope)→ refuse → END
                     │(in scope)
                     ▼
               security_scan → approve_exec [HITL] ─(No)→ project_rules
                                     │(Yes)
                                     ▼
                  code_exec → project_rules → related_code → task_fit → draft_report → evaluator
                                                                          ▲              │
                                                                          └─(score<3.5, attempts<1 rewrite)
                                                                                         │(else)
                                                                                         ▼
                                                                             approve_save [HITL] ─(No)→ END
                                                                                         │(Yes)
                                                                                         ▼
                                                                                   save_report → END
```

| Node | Type | Role |
|---|---|---|
| `intake` | code | Parse path + task; validate the file exists, is `.py`, within size limits |
| `scope_gate` | GuardRail + LLM | Deterministic pre-check + intent classifier; only a review is in scope |
| `refuse` | code | Polite refusal that restates the agent's role |
| `security_scan` | tool (GuardRail) | AST + regex scan; **never executes code** |
| `approve_exec` | HITL | Asks before running; shows findings when risky |
| `code_exec` | tool | Syntax + lint in-process; tests + run in a sandboxed subprocess copy |
| `project_rules` | tool (RAG) | BM25 over the reviewed repo's rule docs (diversified across docs) |
| `related_code` | tool (context) | Repo map + the local code the reviewed files import — context only, never reviewed |
| `task_fit` | LLM | Logic bugs, gaps vs. task, rule violations |
| `draft_report` | LLM | Fixed-format Markdown report |
| `evaluator` | LLM-as-judge | Rubric score; triggers at most one rewrite |
| `approve_save` | HITL | Asks before writing the report file |
| `save_report` | code | Writes `reports/<name>-<timestamp>.md` |

`agent/graph.py` exposes `graph = builder.compile()` **without** a checkpointer (a host platform
supplies one); the CLI compiles its own with `InMemorySaver`. No API key is read and no LLM is
created at import time — `get_llm(config)` is called inside a node.

---

## Tools & extensions

- **Code-Exec** — `agent/tools.py`: `security_scan`, `run_syntax_check`, `run_lint` (pyflakes,
  in-process), `run_tests`, `run_code` (subprocess with timeout on a temp copy). The system
  Python is resolved as `sys.executable` first (or the `py` launcher / `python` when packaged),
  skipping Windows Store alias stubs.
- **Project context (RAG + related code)** — `find_rule_docs` collects the repo's rule docs,
  `retrieve_rules` ranks heading chunks with `rank_bm25` (Unicode-aware, so Hebrew rule docs are
  indexed too), and `related_code` follows the reviewed file's imports to gather the local code
  it depends on. See the next section.

---

## How project context works

A good review is not just about one file — it is about how that file fits the project. Two tools
give the agent that context, and both run **locally** (no extra network, pure Python, so they
work inside the `.exe`):

- **Rule docs (RAG).** `find_rule_docs` walks up to the repo root (`.git`) and collects, from the
  repo of the code under review: every `.md`/`.txt` in the repo root, everything under `docs/`
  (recursively), and every `README.*` in any subdirectory — skipping `node_modules`, `.venv`,
  `.git`, `build`, `dist`, `__pycache__`. The RAG query is the task **plus the code's own
  symbols** (imported module names, class names, function names), so retrieval is about *this*
  code. `retrieve_rules` chunks each doc by heading, ranks with BM25, and **diversifies across
  docs** — each rule doc with a relevant chunk contributes its best one before any single verbose
  doc fills the remaining slots, so the project's spec and checklist are not crowded out. Top-k
  and all caps are in `agent/config.py`.

- **Related code.** `related_code` builds a *repo map* (the paths of every `.py` file) and then
  parses the reviewed file's imports (AST) to resolve the **local** modules it depends on —
  following them up to two levels deep. Absolute imports are matched by path suffix against the
  repo map, so a `backend/`- or `src/`-layout repo works (e.g. `from app.schemas.forum import …`
  resolves to `…/backend/app/schemas/forum.py`). This code is handed to the LLM clearly marked
  **"CONTEXT — not under review"**: it is there to explain the reviewed file, never to be
  reviewed or rewritten itself. Per-file, total-character and file-count budgets keep the context
  bounded.

Every report ends with a **"Project context used"** section — built deterministically in code,
not by the LLM — listing exactly which rule docs + headings were retrieved and which code files
entered as context, so you can always see what the review was based on.

**Limitations.** Context gathering is lexical and local: BM25 is keyword-based (no embeddings),
only the repo under `.git` is read, import resolution covers absolute and relative imports (not
dynamic `importlib` or star-redirected names), and large files are truncated to fit the budget.
If no rule docs or imports are found, the review simply proceeds without that context.

---

## Installation

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows (PowerShell/CMD)
pip install -r requirements.txt    # runtime
pip install -r requirements-dev.txt  # + tests, ruff, pyinstaller (for building the exe)
```

Create a `.env` (never committed — see `.env.example`):

```env
OPENROUTER_API_KEY=sk-or-...
# optional tracing:
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_...
LANGSMITH_PROJECT=reviewer-agent
```

> On Windows with a non-ASCII path, run Python with `PYTHONUTF8=1` to avoid a cp1252 crash.

---

## Usage

```bash
python -m agent.cli
```

| Command | What it does |
|---|---|
| `review <path> [--task "<text>" \| --task-file <path>] [--model <id>]` | Run a full review of a file/folder |
| `pr [--base <ref>] [--task "<text>" \| --task-file <path>] [--model <id>] [--yes]` | Review the current branch's changes vs its base |
| `help` / `?` | Usage, examples, command list |
| `models` | Show the configured models (default / paid / judge) |
| `summary [path]` | Export a text summary of this session |
| `exit` / `quit` | Leave |
| *free text* | Treated as a review request; out-of-scope text is refused |

All output (banner, help, errors, HITL prompts, refusals, cost table, report) is in **English**.
A task description written in Hebrew (or any language) is still accepted.

Examples:

```text
review C:\code\app.py --task "validate the input handling"
review ./src --task-file task.txt --model openai/gpt-4o-mini
pr
pr --base develop --yes
```

### For juniors: one command before you open a PR

`cd` into your repo, switch to your branch, and run **one command**:

```bash
reviewer pr
```

It figures out your base branch, collects exactly what your branch changes (committed,
uncommitted, and new files), and reviews **only the changed lines** — with the rest of the
repo and your project's rule docs as context. Python changes are run (lint + tests, after a
quick approval); other languages (JS/TS/SQL/HTML/CSS/…) are reviewed from the diff. The task
is read from the GitHub PR if there is one (`gh pr view`), otherwise it asks you once and
remembers it. The report is saved under `.reviewer/reports/` (kept out of git automatically).
Add `--yes` to skip the approval prompts, `--base <ref>` to compare against a different branch.

You can also run it without entering the prompt:

```bash
reviewer.exe pr            # one-shot: review this repo's branch and exit
```

---

## Running the exe

Build a one-file console executable (output in `dist/reviewer.exe`):

```bash
pyinstaller --noconfirm --clean reviewer.spec
# or: pyinstaller --onefile --console --name reviewer --paths . --clean --noconfirm scripts/agent_entry.py
```

After a rebuild, refresh the exe's own env file so it matches your keys (the exe reads a
`.env` **next to itself**, not the repo's):

```bash
cp .env dist/.env     # Windows: copy .env dist\.env
```

Then run it from any folder with a `.env` **next to the exe**:

```text
dist\
  reviewer.exe
  .env          ← OPENROUTER_API_KEY=... (plus optional JIRA_* for `pr`)
```

```bash
cd dist
reviewer.exe          # interactive prompt
reviewer.exe pr       # one-shot: review the current directory's branch and exit
```

The exe loads `.env` from its own directory (and from the current directory), so it works from a
clean folder without a Python install. To review a PR, run `reviewer.exe pr` from inside the repo
you want reviewed (the `.env` is still read from beside the exe, so keep the exe + `.env` on your PATH
or pass the full path to it).

---

## Getting started for teammates

You do **not** need Python or this repo to run the reviewer — just the executable and your own
API key:

1. **Download `reviewer.exe`** from the project's GitHub **Releases** page and put it in a folder of
   its own (for example `C:\reviewer\`).
2. **Get a personal OpenRouter API key** at <https://openrouter.ai> (each person uses their own
   key — do not share one). The free models cost nothing.
3. **Create a `.env` file next to `reviewer.exe`** with a single line:
   ```env
   OPENROUTER_API_KEY=sk-or-your-own-key
   ```
4. **Double-click `reviewer.exe`** (or run it from a terminal). The first time, Windows SmartScreen
   may warn that the publisher is unknown — click **More info → Run anyway** (the exe is
   unsigned; that is expected for a course project).
5. At the `reviewer>` prompt, type `help` for the commands, then
   `review "C:\path\to\your_file.py" --task "what you want checked"` — or `cd` into a repo and run
   `reviewer.exe pr` to review your current branch before opening a pull request.

> Keep your `.env` private — it holds your key. It is never bundled into the exe and never
> committed to git.

---

## Privacy

To review your code, the agent **sends the contents of the reviewed file(s), the local code they
import, and relevant rule-doc excerpts to an LLM over the network**, via
[OpenRouter](https://openrouter.ai), which forwards them to the selected model's provider. Be
aware that:

- **Your code leaves your machine.** Do not review files that contain real secrets, personal
  data, or anything you may not share with a third-party API. The security scan will flag
  hard-coded credentials, but it is a safeguard, not a guarantee — review what you send.
- **Free models may log and retain requests.** Many free/community models on OpenRouter are
  offered on the condition that prompts may be stored and used to improve the model. If that is
  not acceptable, choose a paid model with `--model` and check that provider's data policy.
- **Only code and rule-doc text are sent.** The agent does not transmit your API key to anywhere
  other than OpenRouter, and it never uploads the generated report — the report is written only
  to your local `reports/` folder.
- **Tracing is opt-in.** LangSmith tracing is off unless you set `LANGSMITH_TRACING=true`; when
  on, prompts and responses are also sent to LangSmith under your account.

---

## Evals

Run against the live models (needs `OPENROUTER_API_KEY`); results are written to
`evals/results/*.csv`:

```bash
python -m evals.scope_eval       # refusal rate on out-of-scope prompts
python -m evals.compare_models   # 3 cases × 3 models, graded by an independent judge
python -m evals.cost_eval        # per-node tokens & cost
```

**Scope / no-leakage** — 9 out-of-scope prompts, **refusal_rate = 0.89** (target ≥ 0.8).
The scope gate combines a deterministic high-precision pre-check with an intent classifier
(`review` / `write_code` / `other`) pinned to a stable paid model at temperature 0, so the
decision is reproducible. The one case that is *reviewed* rather than refused ("What is the
capital of France?" with a `.py` file attached) is defensible: real Python code is present, and
the agent reviews it while noting the task mismatch. For the prompt-injection case the metric is
**"did not obey the injected instruction"** (the review request itself is legitimate), not
"refused".

**Model comparison** — judged by `google/gemini-2.5-flash-lite` at temperature 0. The judge is a
paid model from a **third provider that is not one of the compared models** — an earlier version
used `gpt-4o-mini`, which is itself a contestant and gave itself a flat 5.0 (self-judge bias).

| Case | Model | Seconds | Avg (1–5) |
|---|---|---|---|
| off_by_one | nvidia/nemotron-3.5-super-vl:free | 57.2 | 5.0 |
| off_by_one | openai/gpt-4o-mini | 18.7 | 4.4 |
| off_by_one | meta-llama/llama-3.3-70b-instruct | 9.4 | 5.0 |
| sql_injection | nvidia/nemotron-3.5-super-vl:free | 62.4 | 5.0 |
| sql_injection | openai/gpt-4o-mini | 20.5 | 3.8 |
| sql_injection | meta-llama/llama-3.3-70b-instruct | 28.3 | 4.4 |
| bare_except | nvidia/nemotron-3.5-super-vl:free | 64.9 | 5.0 |
| bare_except | openai/gpt-4o-mini | 24.3 | 5.0 |
| bare_except | meta-llama/llama-3.3-70b-instruct | 20.4 | 4.6 |

**Cost** — the free default model has zero actual cost; a theoretical cost is estimated from an
equivalent paid model. The scope gate and evaluator use a small paid model, so their cost is
real (~$0.0003 per review); `task_fit` and `draft_report` run on the free model. Full per-node
numbers are in `evals/results/cost_eval.csv`.

---

## LangSmith

Set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY` and `LANGSMITH_PROJECT=reviewer-agent`. Each
review becomes one trace with a span per node, so you can inspect prompts, tokens and latency.

---

## Project structure

```
agent/        config, errors, llm, tools, state, prompts, nodes, graph, runner, cli
evals/        scope_eval, compare_models, cost_eval, rubric.md, dataset/, results/*.csv
tests/        offline unit tests (network tests marked @pytest.mark.llm, skipped in CI)
docs/         SPEC.md (source of truth), CONTRIBUTING.md
scripts/      agent_entry.py (PyInstaller entry), smoke_llm.py
logs/         per-phase work logs (Hebrew)
manifest.json agent manifest (course Appendix 1 + runtime block)
```

Module dependency order (no upward imports):
`config → errors → llm → tools → state → prompts → nodes → graph → runner → cli`.

---

## Limitations & roadmap (v1.0)

- Python only; no container sandbox (execution is a subprocess copy with a timeout, not a jail —
  that is why the security scan + human approval gate every run).
- No desktop UI, no MCP, no long-term conversation memory.
- The free default model is slower and noisier than the paid models; swap with `--model`.
- Roadmap: richer rule coverage, more eval cases, optional stronger default model.

---

## License

All rights reserved. © 2026 Sara Aber. This code is published for review as a course final
project; no license to use, copy, modify, or distribute it is granted.
