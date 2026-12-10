# phase 12 — פורמט הדוח לפי התקן (v1.1, שלב 1.1b)

תאריך: 2026-12-10 · ענף: `feat/v1.1-report`

## המטרה
להחליף את פורמט הדוח הישן (`## Summary / ## Verdict / ## Findings ...` באנגלית) בדוח לפי תקן הבית
(`docs/REVIEW_STANDARD.md`): עברית כברירת מחדל, אנגלית עם `--lang en`, שלד קבוע, כרטיסי ממצא, תוויות כיסוי,
שורת verdict מעוגנת, עטיפת RTL, ואפס אמוג'י. חל גם על `draft_report` בגרף וגם על `agent/pr.py`.

## מה נעשה
- **`agent/resources.py`** (חדש): רשימת קישורים מאוצרת לפי נושא (36 URL תחת 10 הדומיינים המאושרים), כולל
  עמודי נושא ספציפיים (Pydantic config/aliases/validators/models, FastAPI response_model/dependencies/security,
  SQLAlchemy session/querying, pytest fixtures/parametrize, Python exceptions/context-managers/dataclasses).
  `is_allowed(url)`, `allowed_urls()`, `resources_block()`. **כל 36 ה-URL אומתו 200** (`scripts/check_resources.py`).
- **`agent/report_format.py`** (חדש): פוסט-פרוססינג דטרמיניסטי: הסרת אמוג'י, הסרת קישורים שלא ברשימה (שומר טקסט),
  תיקון em/en dash ו-` - ` לנקודתיים בעברית (מחוץ ל-backticks), הבטחת שורת הפתיחה, הוספת הטריילר, ועטיפת
  `<div dir="rtl">`. גם `parse_verdict` (משותף ל-runner ו-pr) שמזהה את אסימוני ה-verdict בשתי השפות + fallback
  לכותרת `## Verdict` הישנה.
- **`agent/prompts.py`**: אסימוני הדוח (he/en) כמקור אמת אחד + `standard_report_system(lang, is_pr)` שבונה את
  ה-system prompt. הוסרו `DRAFT_REPORT_SYSTEM` ו-`PR_REVIEW_SYSTEM` הישנים. `EVALUATOR_SYSTEM` עודכן לציון מול
  השלד החדש (הרחבת ציר הפורמט נשארת ל-1.1d).
- **`agent/nodes.py`**: `draft_report` משתמש בבונה החדש + `report_format.finalize_report`; `_lang(config)` חדש;
  `_format_context_used` מתורגם לפי שפה (כותרת `## הקשר שנקרא`).
- **`agent/pr.py`**: `_draft` עם הבונה + finalize; פרמטר `lang`; `parse_verdict` מ-report_format; עובדות
  **בטיחות מיזוג** (`_merge_safety`: קונפליקט מול הבסיס עם `git merge-tree`, סטטוס CI מ-`gh pr checks`) שמוזרקות
  לדוח.
- **`agent/runner.py`**: `run_review(..., lang="he")` מזרים את השפה ל-`configurable`; `_parse_verdict` מאציל ל-report_format.
- **`agent/cli.py`**: `--lang he|en` ל-review ול-pr; chrome נשאר אנגלית; עודכן HELP.
- **`scripts/check_resources.py`** (חדש): בדיקת 200 לכל URL.
- טסטים: `tests/test_report_format.py` (10) ו-`tests/test_resources.py` (4) חדשים; עודכנו
  `test_cli/test_graph/test_pr/test_project_context` לפורמט החדש.

## בדיקה (בפועל)
- `ruff check .` → All checks passed · `ruff format .` נקי.
- `pytest -m "not llm" -q` → **168 passed**.
- `python scripts/check_resources.py` → **checked 36 URLs, 0 not 200** (exit 0).
- הרצה חיה: `python -m agent.cli pr --lang he --model openai/gpt-4o-mini` על הענף הזה החזירה דוח עברי מלא
  לפי השלד (כיסוי, כרטיסי ממצא עם `file:`, בטיחות מיזוג מהעובדות, "לשאול את ראש הצוות", קישור מאושר, verdict
  `[דרושים תיקונים]`, טריילר הקשר, סגירת `</div>`). עלות $0.0043. ה-`.reviewer/` שנוצר בריפו שלנו נמחק
  (ממילא מוחרג ב-`.git/info/exclude`).

## החלטות
- אסימוני הדוח חיים ב-`prompts.py` (מתחת ל-nodes/pr/runner/report_format בשרשרת), כך שאין import כלפי מעלה.
- עובדות בטיחות המיזוג מחושבות בקוד ומוזרקות לדוח; ה-LLM לא ממציא תוצאת CI.
- הלינק-אלאוליסט נאכף בפוסט-פרוססינג: קישור שלא ברשימה נמחק והטקסט נשמר.

## נשאר לשלבים הבאים
מקורות דרישות (PR body + Jira) והוצאת AC/שאלות מובנית (1.1c); evaluator/rubric על שלד+AC+ערך לימודי וגילוי
pytest ב-venv של הריפו הנסקר (1.1d); דגימות על Donations ו-build (1.1e). Release רק באישור.
