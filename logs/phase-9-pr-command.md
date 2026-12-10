# שלב 9 — פקודת `reviewer pr` + שינוי שם ה-exe (חלק B)

## מה נעשה
חלק B של בקשת ההגשה: (1) כל פלט ה-CLI הוסב לאנגלית (שלב קודם, PR #13), ו-(2) נוספה
פקודת `reviewer pr` לסקירת ה-diff של הענף הנוכחי מול הבסיס. שם ה-exe שונה ל-`reviewer.exe`.

### פקודת `pr` (`agent/pr.py`)
זרימה פרוצדורלית ממוקדת (לא דרך הגרף), שמשתמשת מחדש באותם כלים וחישוב עלויות:
- **ריפו ובסיס:** שורש הריפו מ-`git rev-parse --show-toplevel`; בסיס מ-`--base`, אחרת
  `origin/HEAD`, אחרת `main`/`master`/`develop`. ה-diff: `merge-base(base,HEAD)…working tree`
  בתוספת שינויים לא מקומיטים וקבצים חדשים.
- **קבצים:** רק סיומות מתוך `config.PR_REVIEWABLE_EXTS`; דילוג על lockfiles, תיקיות מוחרגות
  ובינאריים (לפי סיומת).
- **ממוקד-diff:** ל-LLM נשלח ה-diff המאוחד (hunks + הקשר), עם הוראה לסמן ממצאים רק בשורות
  שהשתנו. תקרות: `PR_DIFF_MAX_FILE_CHARS` לקובץ, `PR_DIFF_MAX_CHARS` סה"כ.
- **Code-Exec — פייתון בלבד:** על קובצי `.py` שהשתנו: security_scan + syntax/lint סטטי (תמיד,
  בתהליך). טסטים (`pytest -q` במקום, לא בעותק זמני) מאחורי אישור HITL. שפות אחרות — סקירה מה-diff.
- **משימה:** `--task`/`--task-file` גוברים (לא נשמרים). אחרת מ-`gh pr view`, אחרת משימה שמורה,
  אחרת נשאלת פעם אחת ונשמרת ב-`.reviewer/tasks/<branch>.md`.
- **הקשר:** אותו RAG על קובצי כללים + related_code כמו בגרף.
- **HITL:** שני אישורים (לפני טסטים, לפני שמירה), דילוג עם `--yes`. דוחות ב-`.reviewer/reports/`.
  `.reviewer/` מתווסף ל-`.git/info/exclude` (תמיכה ב-worktree דרך `git rev-parse --git-path`).
- **ללא לולאת evaluator** — סקירת diff היא טיוטה אחת (מתועד ב-SPEC §16).

### הרצה גם כפקודת exe
`reviewer pr [...]` (או `python -m agent.cli pr`) מריץ סקירת PR חד-פעמית ויוצא, במקום REPL.

## אימות בפועל
- `ruff check` + `ruff format --check` → נקי. `pytest -m "not llm"` → **154 passed** (9 חדשים ל-pr).
- הרצה חיה אמיתית של `python -m agent.cli pr --yes --model openai/gpt-4o-mini` על ענף זה מול `main`:
  זיהה ענף `feat/pr-command` ובסיס `origin/main`, 6 קבצים, דוח ממוקד-diff עם ממצאים על הקבצים
  שהשתנו, כללים נשלפו מ-CHECKLIST.md ו-SPEC.md, הדוח נשמר תחת `.reviewer/reports/`, ו-`.reviewer/`
  נוסף ל-`.git/info/exclude` (לא מופיע ב-`git status`).
- נבנה מחדש `dist/reviewer.exe` (PyInstaller) — עולה, מציג את פקודת `pr` ב-help.

## קבצים
חדשים: `agent/pr.py`, `tests/test_pr.py`, `logs/phase-9-pr-command.md`.
שונו: `agent/cli.py` (wiring + one-shot), `agent/config.py` (קבועי PR), `agent/prompts.py`
(`PR_REVIEW_SYSTEM`), `docs/SPEC.md` (§3, §5.2, §16, שם exe), `README.md` ("For juniors: one
command" + שם exe), `manifest.json` (reviewer.exe, ui_language=en), `scripts/agent_entry.py`,
`scripts/manual_matrix.py`, `requirements-dev.txt` (שם exe).

## הבא בתור
חלק C: הרצת מטריצת הבדיקות מחדש מול `reviewer.exe` כולל בדיקה 19 (`reviewer pr` על ענף בדיקה
ב-practicum-web, ב-worktree זמני), עדכון SUMMARY.md. עצירה לפני Release.
