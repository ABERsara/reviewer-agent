# Contributing — Reviewer Agent

> **TL;DR:** `ruff` + CI enforce style. This file covers what tools can't catch — that's what PR review checks.
> Source of truth for behavior: [docs/SPEC.md](SPEC.md). Course requirements: [CHECKLIST.md](../CHECKLIST.md).

## 1. Tooling
| Tool | Purpose | Run |
|---|---|---|
| ruff | lint + format | `ruff check .` · `ruff format .` |
| pytest | tests (`-m "not llm"` in CI) | `pytest` |
| GitHub Actions | ruff + pytest on every PR | `.github/workflows/ci.yml` |

## 2. Naming
| Kind | Convention | Example |
|---|---|---|
| modules, functions, variables | `snake_case` | `run_lint`, `security_scan` |
| classes, TypedDicts | `PascalCase` | `ReviewState`, `ConfigError` |
| constants | `UPPER_SNAKE_CASE` | `EXEC_TIMEOUT_S`, `JUDGE_MODEL` |
| graph node names | `snake_case`, verb or noun of the step | `scope_gate`, `draft_report` |
| branches | `feat/` `fix/` `docs/` `chore/` `test/` + kebab-case | `feat/project-rules-rag` |
| commits | Conventional Commits, English | `feat(tools): add BM25 rule retrieval` |

A function name describes **everything** it does, including side effects (`scan_and_save` — not `scan` that also writes a file).

## 3. Single Responsibility & layering
```
config → errors → llm → tools → state → prompts → nodes → graph → runner → cli
```
- `tools.py`: pure functions, no LLM calls, no prints.
- `nodes.py`: one function per node; reads/writes state only; LLM via `get_llm(config)`.
- `graph.py`: wiring only — no business logic.
- `runner.py`: the single entry for CLI and evals.
- `cli.py`: input/output only — no review logic.

## 4. Rules tools can't catch
- **No side effects at import** — no `load_dotenv()`, no LLM client, no network in module bodies. Load env in `cli.main()`.
- **No magic numbers/strings** — thresholds, timeouts, model IDs live in `config.py`.
- **Prompts live in `prompts.py`** — never inline in nodes.
- **Comments explain *why*, not *what*.** Remove TODOs that this PR completed.
- **New code needs a real consumer.** A tool/function that nothing calls isn't done. A test is not a consumer.
- **Never execute reviewed code before `security_scan` + HITL approval**, and only in a temp copy with a timeout.
- **Secrets only in `.env`** (git-ignored). New env var → add it to `.env.example` in the same PR.

## 5. Before opening a PR
- [ ] `ruff check .` and `ruff format --check .` clean
- [ ] `pytest` green
- [ ] SPEC section implemented / discrepancy flagged
- [ ] `CHECKLIST.md` lines ticked with evidence, `logs/<name>.md` written
- [ ] PR description filled from the template (English), every tick has evidence
