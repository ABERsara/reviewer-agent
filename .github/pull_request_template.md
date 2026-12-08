<!--
  Fill this in the PR description. Write in ENGLISH.
  For each checklist line: tick [x] AND add one evidence line (command + result / file:line). "N/A" + half a sentence why if it doesn't apply.
  Source of truth: docs/SPEC.md · Conventions: docs/CONTRIBUTING.md · Course requirements: CHECKLIST.md
-->

**Phase / Branch:** <!-- e.g. 2a · feat/tools --> | **SPEC sections:** <!-- e.g. §6 -->

## 📝 Description

**What is the task / problem?**
>

**What did you change?** (key files / modules)
>

**How did you implement it? Decisions & trade-offs** (alternatives rejected, what the reviewer should look at)
>

**How to test it?** (exact commands and expected output)
>

---

## ✅ Self-review checklist

### 1. Spec & structure
- [ ] Matches `docs/SPEC.md`; any gap flagged as **⚠️ DISCREPANCY** below
- [ ] Files live where the module map says; no upward imports (`config → … → cli`)
- [ ] Follows `docs/CONTRIBUTING.md` (naming, SRP, no magic numbers, comments explain *why*)

Evidence:
>

### 2. Graph & LLM
- [ ] No LLM client / env read at import time (`python -c "import agent.graph"` works without `.env`)
- [ ] Every LLM call records usage (tokens + cost) in state
- [ ] HITL uses `interrupt()` with `type/action/details`; evals bypass only via `auto_approve`

Evidence:
>

### 3. Safety
- [ ] Code is scanned before it is executed; execution runs in a temp copy with a timeout
- [ ] Out-of-scope input is refused by `scope_gate`
- [ ] No secrets in code or git (`git diff --cached | findstr /i "sk-or lsv2"` is empty); `.env.example` updated if new vars

Evidence:
>

### 4. Errors
- [ ] Failures produce a readable `[ERROR] … — …` line, not a raw traceback
- [ ] Tested at least one failure path (missing key / bad path / timeout)

What did you check happens on failure?
>

### 5. New code has a real consumer
- [ ] N/A — no new public function/module
- [ ] Consumed in this PR (file + line)
- [ ] Consumer is in a named follow-up PR/branch

>

### 6. Quality & merge-readiness
- [ ] `ruff check .` and `ruff format --check .` pass
- [ ] `pytest` passes (LLM tests marked `@pytest.mark.llm`)
- [ ] Branch up to date with `main`; no conflict markers; no unrelated files
- [ ] `CHECKLIST.md` updated with evidence; `logs/<phase-or-agent>.md` written

Evidence:
>

---

### Systemic view
**a. Data path (CLI input → nodes → output):**
>

**b. What else uses what you changed — and did not break?**
>

**c. What happens when it fails, and what must the agent refuse to do here?**
>

### ⚠️ Discrepancies with SPEC / open items
>
