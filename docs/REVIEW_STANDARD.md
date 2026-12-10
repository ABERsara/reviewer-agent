# REVIEW_STANDARD.md — Review Report Standard

The contract for how the Reviewer Agent writes a review report. It is the generalized,
project-neutral form of a house review standard: it keeps the **report shape, finding card,
severities, coverage labels, the anchored decision scale, the Hebrew/RTL rules, the praise
rules, and the zero-emoji rule**, and drops every site-specific detail (no people, no ticket
keys, no company tools, no one project's source-of-truth files).

`agent/pr.py` and the graph's `draft_report` build the report to this standard; the evaluator
(`evals/rubric.md`) scores against it. Output language is **Hebrew by default**; `--lang en`
produces the same report in English. The terminal/CLI chrome stays English regardless.

---

## 1. Operating principles (these shape the whole report)

- **Zero emoji, anywhere.** Severity and status are bracketed text keywords only, never a glyph.
- **The report never decides in someone else's name and never over-reaches.** It rules only from
  a documented anchor it can cite; where it cannot, it refers the question to a human (the team
  lead) rather than inventing a ruling. See §6 (ruling ladder) and §8 (verdict).
- **The agent never approves what it cannot itself verify.** Anything whose correctness it cannot
  check from the diff and the text — a screen's visual fidelity (an image it cannot truly see),
  an external system's behavior, a value it was given only as a redacted/opaque token — is **not**
  approved on the agent's own reading. It is handed to a human check and caps the verdict below
  "ready" until a person confirms. Fail toward the human eye.
- **Cheap gates before expensive work.** Merge-safety (conflicts, CI) is objective branch state and
  is reported even on a clean diff; a branch that cannot be merged is not "ready" however clean the
  code reads.
- **Junior-clarity bar.** The reader is a junior developer. Every finding is plain: *what* is wrong,
  *where* (a `file:` line), and *what to do*. No jargon, no rewritten code — a direction, not a patch.

## 2. Requirements sources (what the review is judged against)

Gather the task/acceptance criteria from these, in priority order; a later source overrides an
earlier one only when it is an explicit per-run override:

1. **`--task` / `--task-file`** — an explicit per-run override (not saved).
2. **The PR description** (via `gh pr view --json title,body,comments,commits` when a PR exists).
3. **An issue tracker (optional).** If tracker credentials and a ticket key are available, fetch the
   ticket description + comments. This is best-effort: absence is never an error, it just means the
   PR body / task is the sole source.
4. **A saved task** for the branch, from a previous run.

From these, extract: **explicit acceptance criteria (AC)**, **out-of-scope** items, **edge cases**,
and any **design/API contract**. Then scan the PR body, comments and commit messages for the
developer's **open questions**, **independent decisions**, and a **Follow-ups** section (see §6).

## 3. Report language & formatting rules (Hebrew default path)

- Wrap the whole report in `<div dir="rtl"> … </div>` so it right-aligns and bidi-orders correctly.
- **Open with exactly:** `### דוח סקירת קוד`.
- **No em dash (`—`) and no ` - ` separator in Hebrew prose.** Use a colon (`:`) between Hebrew
  clauses instead. The em dash must not appear anywhere in the Hebrew output.
- **Bidi safety:** keep Hebrew prose lines pure Hebrew. A short English technical term needed
  mid-sentence (`state`, `hook`, `props`) is wrapped in single backticks and kept to **one token**;
  never an English phrase mid-sentence. Longer English goes on its own line.
- **Paths/identifiers go on their own line** — the `file:` line (see §4), never inside Hebrew prose.
- Status/coverage labels use the Hebrew forms in §5; severities use the forms in §4.
- **English path (`--lang en`):** same skeleton and card shape, neutral "you", English labels
  (`[READY]` / `[NEEDS CHANGES]` / `[BLOCKED]`, `[COVERED]` / `[PARTIAL]` / `[MISSING]` / `[N/A]`),
  no RTL wrapper, open with `### Code Review Report`.

## 4. Finding card (every finding — never a paragraph, never inside a ``` code fence)

A fenced block forces LTR monospace and breaks the RTL report, so a card is **a bold severity line
followed by a short bullet list**. Consecutive cards are separated by a blank line.

```
**[חסימה | נכונות לוגית]**   (optional tag, e.g. "(נמצא מחדש מאז הסקירה הקודמת)")
- **מה קורה:** one sentence — exactly what the code does.
- **למה זה בעיה:** one sentence — the real risk/impact if left unfixed.
- **איך לתקן:** one sentence — the direction, no code, just the idea.
- file: `path/to/file.py:42`
```

- The first line is **always bracketed and pipe-separated**: `[severity | category]`. No leading glyph.
- Only inline identifiers and the `file:` path use single backticks; never fence the whole card.
- **The `file:` line is mandatory on every card** — path and line only, in backticks, no Hebrew, no
  glyph. Approximate line still gets the nearest number. Cross-file → exactly `` file: `(cross-file — see diff)` ``.
- English card uses the English category (`[BLOCKING | Correctness]`) and labels `מה קורה/למה זה בעיה/איך לתקן`
  become `What happens / Why it is a problem / How to fix`.

### Severity labels

| Hebrew | English | Meaning |
|---|---|---|
| `[חסימה]` | `[BLOCKING]` | Must be fixed before merge. |
| `[חשוב]` | `[IMPORTANT]` | A real problem that does not break the experience for anyone. |
| `[שיפור]` | `[MINOR]` | Polish. |

**Severity calibration (mandatory):** if a problem **breaks rendering or functionality for any real
user** — even "only CSS" — it is `[חסימה]`, not `[חשוב]`. Ask: "does this break for any user in
production?" If yes → blocking. Findings are grouped **blocking → important → minor**.

## 5. Report skeleton (fixed order, every run — each section always appears, empty-state line when empty)

1. **כותרת / Header** — Task / Assignee (writer) / PR, one line each.
2. **כיסוי דרישות / Requirements Coverage** — one line per AC with a coverage label:
   `[מולא]` / `[חלקי]` / `[חסר]` / `[לא רלוונטי]` (English `[COVERED]` / `[PARTIAL]` / `[MISSING]` / `[N/A]`).
3. **בעיות מפרט / Spec Issues** — only when an AC contradicts the architecture; stated as a ticket
   problem, not a code bug. Empty-state line otherwise.
4. **ממצאי סקירת קוד / Code Review Findings** — finding cards (§4), grouped blocking → important → minor.
   Empty-state line `לא נמצאו ממצאים` when there are none.
5. **שינויים מחוץ לסקופ / Out-of-scope Changes** — or `אין`.
6. **בטיחות מיזוג / Merge Safety** — one line for the conflict check against the base, one line for CI
   status (lint / build / tests) from `gh pr checks` when available. Always present, even when green
   (`CI ירוק: לינט, בילד וכל הטסטים עברו · אין קונפליקטים עם <base>`). When CI status is unavailable,
   say so (`לא נמצאו בדיקות CI על ה-PR הזה`) rather than implying green.
7. **שאלות פתוחות והכרעות / Open Questions & Rulings** — one line per item (see §6). Empty-state line
   `אין שאלות פתוחות בטיקט/PR`.
8. **נקודות למידה / Learning Points** — 3 to 5 items, each: a short explanation, a small *general*
   example (not the user's code rewritten), and one link from the curated allowlist (`agent/resources.py`).
9. **לפני שאת פותחת PR / Before You Open a PR** — a short checklist for a junior (run the tests, check
   the lint, re-read the diff for leftover debug, confirm each AC). General, not a re-listing of findings.
10. **הערכה כוללת / Overall Assessment** — optional one-line praise (§7), then the verdict line (§8).

Never open in free-form prose and never let a section degrade into a paragraph.

## 6. Open questions, independent decisions, follow-ups — and the ruling ladder

Scan the PR body, comments and commits (and the tracker ticket when present) and pull out:

- **A — the developer's open questions.** Anything phrased as a question or marked for approval.
- **B — independent decisions** the developer took between alternatives without prior approval.
- **C — documented decisions/recommendations** confronted against (1) the code and (2) the project's
  own documented rules, each given one verdict: `תואם` / `מומש אחרת` / `לא מומש` / `סותר הכרעה <מקור:סעיף>`.
- **D — a "Follow-ups" (`המשך`) section** the developer wrote: enumerate **every** item and give each an
  explicit disposition (approved as-is / folded into a named change / needs a tracked follow-up / not
  needed with a one-line reason). Never silently drop a Follow-up because the PR is otherwise fine.

Each item lands on **its own line** in section 7 as `<the question/decision> ← <the ruling/disposition>`.

**The ruling ladder (how the report is allowed to answer):** the agent may state a ruling **only** when
it rests on a citable anchor, in this order:
1. a **documented ruling** in the reviewed repo's own rule docs (`SPEC.md` / `CHECKLIST.md` /
   `CONTRIBUTING.md` / a linked prior decision), or
2. a **source of truth** in the repo (a schema, a shared constants file, a plan document), or
3. an **architecture fact from the code** itself.

Cite the anchor in the ruling line as `file:§`. **A ruling with no citable anchor is not the agent's
to make:** write `לשאול את ראש הצוות` (English: `ask the team lead`) and name the exact question. The
report never invents a preference-based ruling and never writes in the team lead's name. An item that
truly has no answer anywhere is marked `דורש פעולה` and made to stand out.

## 7. Praise rules

Praise is **optional**, at most **one short line** at the start of the Overall Assessment, and **never a
softener** for the verdict (a `[חסום]`/`[דרושים תיקונים]` PR may still name one real thing done well).

- Praise **only a specific, concrete technical thing in this diff/PR**: a precise choice, a careful edge
  case handled, a prior comment taken in, a clean minimal diff, a well-written PR body.
- **Character/trait/level praise is forbidden** — never `מקצועי`, `מרשים`, `כל הכבוד`, `בוגרת`, "good
  job", or any generic adjective about the person or her general level.
- If there is no specific concrete thing to name, write **no** praise at all. An empty praise slot is
  correct; a generic compliment is not. Do not praise the very thing being corrected in this review.

## 8. The anchored decision scale (verdict)

One bracketed verdict line: `[מוכן למיזוג]` / `[דרושים תיקונים]` / `[חסום]`
(English `[READY]` / `[NEEDS CHANGES]` / `[BLOCKED]`). The verdict is **anchored**, not a vibe:

**`[חסום]` / BLOCKED when any holds** (state which):
- any unresolved `[חסימה]` finding (a blocking code bug included);
- a merge conflict with the base;
- a red or incomplete CI run — any failed check, any pending check, or no checks reported at all;
- a `[חסימה]`-level spec issue (an architecturally impossible AC).

**Caps below `[מוכן למיזוג]` (→ at best `[דרושים תיקונים]`):**
- an open question needing a decision that got no answer, until it is ruled or routed to an owner;
- an independent decision the review rejects, until fixed;
- **anything the agent cannot verify itself** (an image it cannot see, an external fidelity claim,
  an opaque/redacted value) — until a human confirms it by eye/out-of-band.

**`[מוכן למיזוג]` / READY requires all of:** no blocking finding, no conflict, a fully-green CI run,
every open question resolved, and no rejected independent decision left unfixed. "Clean code" alone
is never enough — the merge-safety gate (section 6 of the skeleton) must be green too.

## 9. Voice, tone & address

- **First person for the reviewer, never third person; never write the team lead's name.** Prior
  reviewer remarks are `אמרתי` / `כתבתי` / `ציינתי` / `ביקשתי`.
- **Feminine address to the developer** in Hebrew (`כתבת`, `שמת לב`, `תתקני`, `ראי`, `בדקי`). English
  report uses a neutral "you".
- The report speaks *to the developer*. Checks that are the team lead's own (a human eye on an image, a
  product decision routed to an owner) are raised to the lead separately, not buried in the report body.

## 10. Final pass before printing

1. Strip **any** emoji that slipped in — the report must contain zero emoji.
2. Confirm the section order matches §5 and no section degraded into prose.
3. In Hebrew output, confirm no `—` and no ` - ` separator remain, and every English term is a single
   backticked token on an otherwise-Hebrew line (or moved to its own line).
4. Confirm every finding card ends with a `file:` line.
5. Confirm every link is from the `agent/resources.py` allowlist; a non-allowlisted link is removed.
