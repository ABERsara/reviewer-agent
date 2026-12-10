# phase 13 — מקורות דרישות (v1.1, שלב 1.1c)

תאריך: 2026-12-10 · ענף: `feat/v1.1-requirements`

## המטרה
לבסס את סעיפי "כיסוי דרישות" ו"שאלות פתוחות והכרעות" בדוח על דרישות אמיתיות: תיאור ה-PR + תגובות +
הודעות commit, ובאופן אופציונלי טיקט Jira (אם יש מפתחות ב-.env ומפתח טיקט בשם הענף/כותרת ה-PR).

## מה נעשה
- **`agent/requirements.py`** (חדש): `gather(repo, branch, title_hint)` אוסף:
  - **PR**: `gh pr view --json title,body,comments,commits` : גוף, תגובות (עד 15, חתוכות), כותרות commit (עד 30).
  - **Jira (אופציונלי)**: מזהה מפתח טיקט (`[A-Z][A-Z0-9]{1,9}-\d+`) בשם הענף / כותרת / גוף; אם קיימים
    `JIRA_BASE_URL`+`JIRA_EMAIL`+`JIRA_API_TOKEN` : משיכה דרך REST v3 עם Basic auth, פענוח ADF לטקסט
    (`_adf_to_text`), מילוי summary/description/comments.
  - `as_prompt_block()` מרנדר בלוק מסודר ל-prompt. `sources`/`notes` מתעדים מה נמשך ומה לא (למשל
    "no credentials", "not reachable").
- **`agent/pr.py`**: קורא ל-`requirements.gather` אחרי פתרון ה-task (עם event `requirements`), ומזריק את
  הבלוק להודעת ה-LLM תחת כותרת "REQUIREMENTS SOURCES" עם הנחיה לחלץ ממנו AC, out-of-scope, מקרי קצה
  ושאלות/החלטות/follow-ups.
- **`docs/SPEC.md` §5.2**: תועד מקור הדרישות (PR + Jira אופציונלי, best-effort, בלי הדלפת טוקן).
- **`tests/test_requirements.py`** (6 טסטים): חילוץ מפתח, פענוח ADF, gather במסלול PR-בלבד, gather עם
  טראקר (monkeypatch), note כשאין מפתחות, ו-fetch עם מפתח ריק.

## בטיחות
- Jira הוא best-effort מוחלט: חוסר מפתחות / חוסר מפתח טיקט / שגיאת רשת או auth : מתועד כ-note, לא קורס.
- **לעולם לא מודפס/נשמר טוקן.** ה-token נקרא מ-`os.environ` ומשמש רק לבניית כותרת ה-Authorization.
- לא נגעתי ב-`.env` ולא קראתי את ערכיו; רק שמות המשתנים בשימוש.

## בדיקה (בפועל)
- `ruff check .` → All checks passed.
- `pytest -m "not llm" -q` → **174 passed** (6 חדשים).
- (אין קריאת רשת בטסטים : gh/Jira ממוקאפים.)

## נשאר
evaluator/rubric על שלד+AC+ערך לימודי וגילוי pytest ב-venv של הריפו הנסקר (1.1d); דגימות ו-build (1.1e).
