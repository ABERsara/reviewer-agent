# שלב 10 — הרצת מטריצת הבדיקות מחדש + בדיקה 19 (חלק C)

## מה נעשה
הרצה מחדש של `scripts/manual_matrix.py` מול `reviewer.exe` לאחר חלקים A ו-B, עם בדיקה חדשה (19)
לפקודת `reviewer pr`, ועדכון `logs/manual-tests/SUMMARY.md`.

### בדיקה 19 — `reviewer pr` ב-worktree זמני של practicum-web
- יוצרת ענף זמני ב-`git worktree` נפרד של practicum-web (עותק עבודה נפרד — **לא נוגעת** בעותק
  העבודה הראשי), מבצעת שינוי קטן בקובץ `.py` ומקמיטה אותו, ומריצה את `reviewer.exe pr --yes`
  מתוך ה-worktree (ה-exe + `.env` יושבים בתיקיית כלים נפרדת, כך שהמפתח לא נכנס ל-worktree).
- מאמתת: זוהה ענף/בסיס, נסקר ה-diff, נוצר דוח (`Report saved to`), ו**עותק העבודה של
  practicum-web לא השתנה** (השוואת `git status --porcelain` לפני ואחרי — שכן לריפו היו כבר
  שינויים מקומיים לא קשורים, למשל `docs/sprints/SPRINT7.html`).
- בסיום: הסרת ה-worktree ומחיקת הענף הזמני (אומת שלא נשארו שאריות).

### תיקוני har­ness (לא תיקוני מוצר)
- **בדיקה 19:** בהרצה הראשונה נכשלה כי בדקה `git status == ""` (הניחה ריפו נקי); תוקן להשוות
  מצב לפני/אחרי — העותק נותר ללא שינוי יחסי לנקודת המוצא.
- **בדיקה 17 (LangSmith):** נכשלה כי ה-API הגביל `list_runs` ל-100 ואנחנו ביקשנו 400 (400 Bad
  Request). תוקן ל-100; כעת מאתר את כל 10 נודי הליבה בטרייסים ומסמן PASS.

## תוצאה סופית
`PASS: 19 · FAIL: 0 · OTHER: 0` מתוך 19 שורות (ראו `logs/manual-tests/SUMMARY.md`).
פלט מלא לכל בדיקה: `logs/manual-tests/NN-<name>.txt`.

## אימות
- `ruff check` + `ruff format --check` על הסקריפט → נקי.
- אומת שאין צורות-סוד בתוצרים (`sk-or`/`lsv2`/`ghp_`) לפני ה-commit.
- practicum-web נותר נקי משאריות בדיקה (ללא ענף/worktree זמני).

## עצירה
לפי ההנחיה — **עצירה לפני Release**. ה-Release (`v1.0.0` עם `reviewer.exe`) ייעשה רק באישור מפורש.
