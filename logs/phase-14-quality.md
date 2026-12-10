# phase 14 — evaluator/rubric + גילוי pytest ב-venv (v1.1, שלב 1.1d)

תאריך: 2026-12-10 · ענף: `feat/v1.1-quality`

## המטרה
(1) שה-evaluator וה-rubric ינקדו גם עמידה בשלד, כיסוי AC וערך לימודי (scope_gate ללא שינוי).
(2) שהרצת הטסטים ב-`reviewer pr` תמצא pytest ב-venv של הריפו הנסקר לפני ה-Python של המערכת, ואם אין : הודעה
ברורה איך להתקין (עובד גם ב-exe).

## מה נעשה
- **`agent/prompts.py` `EVALUATOR_SYSTEM`**: ארבעת הצירים הוגדרו מחדש לפי תקן הבית:
  (1) role + **ערך לימודי** (איכות נקודות הלמידה), (2) דיוק, (3) שלמות + **כיסוי AC** (כל AC עם תווית),
  (4) **עמידה בשלד** (פתיחה, סדר סעיפים, כרטיסי ממצא, verdict, אפס אמוג'י). מחזיר ציון ממוצע יחיד.
- **`evals/rubric.md`**: עודכנו צירים 1/3/4 בהתאם (ערך לימודי בציר 1, כיסוי AC בציר 3, עמידה בשלד בציר 4),
  עם שמירה על 4 עמודות ה-CSV כפי ש-SPEC §12 דורש.
- **`agent/pr.py`**: `_repo_pytest_python(repo)` : בודק `.venv/venv` של הריפו (Scripts/bin) ומעדיף interpreter
  שיש בו pytest (כי שם מותקנות התלויות של הריפו), אחרת נופל ל-`tools._resolve_system_python`. אם אין pytest
  בכלל : `status=skipped` עם `_NO_PYTEST_REASON` (איך להתקין). `_has_pytest(argv)` : probe מהיר ובטוח.
- **`docs/SPEC.md` §5.2**: תועד הגילוי venv-first ודילוג-עם-הסבר.
- טסטים: ב-`tests/test_pr.py` שלושה חדשים (העדפת venv, fallback למערכת, skip עם הסבר); ב-`tests/test_graph.py`
  עודכן הניתוב של ה-fake (ה-evaluator מזוהה כעת לפי "judge", ה-draft לפי "house standard").

## בדיקה (בפועל)
- `ruff check .` → All checks passed.
- `pytest -m "not llm" -q` → **177 passed** (היה 174; +3).

## החלטות
- נשמרו 4 עמודות ה-CSV (relevance/accuracy/completeness/format) לתאימות SPEC §12; שלושת הדגשים החדשים
  (שלד, כיסוי AC, ערך לימודי) שולבו בתוך הצירים הקיימים במקום לפוצץ את ה-schema.
- העדפת venv של הריפו הנסקר כי שם מותקנות התלויות שלו, כך שהטסטים מצליחים לייבא את הפרויקט.

## נשאר
שלב 1.1e: הרצות דגימה על Donations PR #31 ו-#21, build מחדש (כולל `dist/.env`), שמירת דוחות ב-`logs/v1.1-samples/`.
Release v1.1.0 רק באישור.
