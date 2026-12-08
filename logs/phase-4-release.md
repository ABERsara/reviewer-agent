# שלב 4 — תיעוד ואריזה (README, manifest, agent.exe)

תאריך: 09.12.2026. ענף: `release/v1.0.0`. (ללא יצירת GitHub Release — נעצר לפני כן.)

## מה נעשה
- **README.md** (אנגלית, לפי מבנה CLAUDE.md): מה האייג'נט עושה · דמו אמיתי (סקירת health.py
  מה-practicum) · ארכיטקטורה (תרשים הגרף §4 + טבלת נודים) · כלים והרחבות (Code-Exec + RAG) ·
  התקנה · שימוש (כל פקודות ה-CLI) · הרצת ה-exe · Evals (טבלאות מהנתונים האמיתיים: scope 0.89,
  compare_models, cost) · LangSmith · מבנה הפרויקט · מגבלות ו-roadmap · License.
- **manifest.json** — לפי נספח 1 של הקורס + בלוק `runtime` של חוזה החנות. `creator_name: Sara
  Aber`. השדות `contact` ו-`download_url` הם placeholders מסומנים (`<<FILL ...>>`) שהמשתמשת
  תמלא (download_url יהיה תקף רק אחרי פרסום ה-Release).
- **scripts/agent_entry.py** — נקודת כניסה זעירה ל-PyInstaller (מפנה ל-`agent.cli.main`).
- **agent/cli.py** — שני תיקונים לאריזה:
  1. כפיית UTF-8 על stdin/stdout/stderr בתחילת `main()` — אחרת console ב-cp1252 (ברירת המחדל
     ב-Windows, במיוחד בתוך ה-exe או עם pipe) קורס על הבאנר העברי.
  2. כשה-exe frozen — טעינת `.env` גם מהתיקייה שליד ה-exe (`sys.executable`), לא רק מה-cwd.
- **requirements-dev.txt** — נוסף `pyinstaller==6.22.3`.
- **.gitignore** — נוספו `.ruff_cache/`, `*.log`, `.vscode/`, `.idea/` (לפי CLAUDE.md).

## פקודות ופלט (מקוצר)
- בנייה: `pyinstaller --onefile --console --name agent --paths . --collect-submodules langgraph
  --collect-submodules langchain_openai --clean --noconfirm scripts/agent_entry.py`
  → `dist/agent.exe` (~40MB). Build complete, exit 0.
- **בדיקת הרצה מתיקייה נקייה** (העתקת `agent.exe` + `.env` + `target.py` עם באג `a - b` לתיקיית
  temp נפרדת, הרצה עם cwd שם): הבאנר העברי הודפס תקין, 11 נודים רצו, הבאג זוהה (verdict
  "Needs changes", ציון 3.75), HITL עבד, הדוח נשמר, טבלת עלויות הודפסה (scope_gate+evaluator על
  gpt-4o-mini, task_fit+draft_report על המודל החינמי). ה-Tests/Run דילגו בחן ("no Python
  interpreter available") — התנהגות ה-fallback המתוכננת של SPEC §6 כשאין פייתון במכונה, לא קריסה.
- `pytest -m "not llm"` → 115 passed. `ruff check`/`format --check` → All checks passed.

## החלטות ולמה
- **כפיית UTF-8 ב-main()** (ולא רק PYTHONUTF8): ה-exe צריך לרוץ אצל המשתמשת בלי להגדיר משתני
  סביבה. הדיווח הראשון של ה-exe קרס על הבאנר העברי עד שהוספתי `reconfigure(encoding="utf-8")`.
- **ה-exe לא עולה לגיט**: `dist/`, `build/`, `*.spec` ב-.gitignore. ה-exe מיועד ל-Release
  (דרישת הקורס), וייבנה/יצורף בעת ה-Release — שעליו נעצרנו לפי ההנחיה.

## מה פתוח
- פרסום Release v1.0.0 עם `agent.exe` + zip מ-`git archive` — **מחכה לאישור מפורש** (נעצר לפני).
- מילוי `contact` ו-`download_url` ב-manifest.json ע"י המשתמשת.
- שלב 6: ביקורת CHECKLIST.md מול הקוד → `logs/audit.md`.
