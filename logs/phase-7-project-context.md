# logs/phase-7-project-context.md — הקשר מלא של הפרויקט (feat/project-context)

תאריך: 2026-12-10 · ענף: `feat/project-context` · מבוסס על `main` אחרי מיזוג PR #1–#9.

## מה נעשה
הרחבת יכולת הסקירה כך שהסוקר יראה את **ההקשר המלא** של הפרויקט שבו נמצא הקוד הנסקר —
גם מסמכי הכללים וגם הקוד המקומי שהקובץ הנסקר מייבא — ולא רק את הקובץ הבודד.

1. **איסוף מסמכים רקורסיבי** (`tools.find_rule_docs`): נאספים כל קובצי `.md`/`.txt`
   בשורש הריפו, כל מה שתחת `docs/` (רקורסיבי), וכל `README.*` בתתי-תיקיות. מוחרגות
   `node_modules`, `.venv`, `venv`, `.git`, `build`, `dist`, `__pycache__` ועוד caches.
   תקרה ב-`config.RULE_DOCS_MAX_FILES`.
2. **שאילתת RAG מועשרת** (`tools.build_rag_query` + `extract_symbols`): השאילתה היא
   המשימה + שמות המודולים המיובאים + שמות המחלקות והפונקציות מהקוד הנסקר. `top-k=8`
   (`config.RAG_TOP_K`). השליפה (`retrieve_rules`) **מגוּונת בין מסמכים**: כל מסמך כללים
   עם chunk רלוונטי תורם תחילה את ה-chunk הטוב שלו, ורק אז ממלאים לפי דירוג כללי — כדי
   שמסמך ארוך (README) לא "ישתלט" וידחוף החוצה את ה-SPEC/CHECKLIST.
3. **נוד חדש `related_code`** (אחרי `project_rules`, לפני `task_fit`): בונה *מפת ריפו*
   (נתיבי כל קובצי ה-`.py`, נתיבים בלבד) ומפענח את ה-imports של הקבצים הנסקרים (AST) →
   קבצים מקומיים בריפו, עד עומק 2, עם תקרת קובץ/תווים/מספר קבצים (`config.RELATED_CODE_*`).
   עובר ל-`task_fit` ו-`draft_report` תחת תווית מפורשת "CONTEXT — not under review".
4. **סעיף דוח חדש "Project context used"**: נבנה דטרמיניסטית ב-`draft_report` (לא ע"י ה-LLM)
   ומפרט אילו מסמכים+כותרות נשלפו ואילו קובצי קוד נכנסו כהקשר.

פענוח imports אבסולוטיים נעשה ב-**התאמת סיומת נתיב מול מפת הריפו**, כך שגם ריפו בפריסת
`backend/`/`src/` עובד (למשל `from app.schemas.forum import ...` → `<repo>/backend/app/schemas/forum.py`).

## קבצים שנוצרו/שונו
- `agent/config.py` — קבועים חדשים: `RAG_TOP_K`, `RULE_DOCS_MAX_FILES/BYTES`,
  `CONTEXT_EXCLUDE_DIRS`, `REPO_MAP_MAX_FILES`, `RELATED_CODE_MAX_DEPTH/FILES/CHARS/FILE_CHARS`.
- `agent/tools.py` — שכתוב `find_rule_docs` (רקורסיבי); חדשים: `list_repo_py_files`,
  `extract_symbols`, `build_rag_query`, `collect_related_code` (+ עוזרי התאמת import);
  `retrieve_rules` כעת מגוּון בין מסמכים.
- `agent/nodes.py` — `project_rules` משתמש ב-query מועשר ו-`RAG_TOP_K`; נוד `related_code`;
  עוזרים `_format_related_code`, `_format_context_used`; `task_fit`/`draft_report` מקבלים הקשר;
  `draft_report` מוסיף סעיף "Project context used".
- `agent/graph.py` — נוד `related_code` וקצוות `project_rules → related_code → task_fit`.
- `agent/state.py` — ערוצים `repo_map`, `related_code`.
- `agent/prompts.py` — הנחיה ב-`DRAFT_REPORT_SYSTEM` לא לדווח על קוד ההקשר ולא לכתוב את הסעיף.
- `docs/SPEC.md` (§4–§7, §5.1), `PLAN.md`, `CHECKLIST.md` — עודכנו.
- `tests/test_project_context.py` — 22 טסטים חדשים (offline, CI-safe).

## פקודות ופלט
- `ruff check .` → All checks passed!
- `ruff format --check .` → 50 files already formatted
- `pytest -m "not llm" -q` → **137 passed** (115 קודמים + 22 חדשים).

## בדיקת אימות על ריפו אמיתי (practicum-web)
`tests/test_project_context.py::test_practicum_forum_context_and_rules` רץ על
`practicum-web/backend/app/api/v1/endpoints/forum.py` (מדולג אוטומטית אם הנתיב לא קיים, לכן CI ירוק):
- **ה-schema וה-service שהקובץ מייבא נכנסו כהקשר**: `app/schemas/forum.py` ו-`app/services/forum_service.py`
  מופיעים ב-`related_code` (עומק 1); `app/models/user.py` מגיע בעומק 2 (דרך ה-service).
- **כללים מ-`docs/SPEC.md` ו-`CHECKLIST.md` נשלפו**: עבור משימה אמיתית בעברית
  ("סקור את ה-endpoints של הפורום: סכימות Pydantic, הרשאות גישה, סינון לפי קבוצה ומגזר, ובדיקות"),
  top-8 כולל `SPEC.md › 4.2 לוגיקת סינון תוכן` ו-`CHECKLIST.md › Backend (FastAPI)` —
  בזכות השליפה המגוּונת (לפני כן שניהם נדחקו החוצה ע"י README/CONTRIBUTING).

## הרצה אמיתית מקצה-לקצה (LLM חי)
הורצה סקירה אמיתית (OpenRouter, `auto_approve=True`) על `forum.py` עם המשימה בעברית לעיל:
- **כל 13 הנודים רצו** בסדר הנכון, כולל `related_code` בין `project_rules` ל-`task_fit`:
  `intake, scope_gate, security_scan, approve_exec, code_exec, project_rules, related_code,
  task_fit, draft_report, evaluator, approve_save, save_report`.
- `IN_SCOPE=True · SCORE=4.0 · VERDICT="Needs changes"` · הדוח נשמר ל-`reports/forum-20261210-144908.md`.
- **עלות כוללת: $0.000584** (מודל חינמי ל-task_fit/draft; `gpt-4o-mini` ל-scope/evaluator).
- **סעיף "Project context used" בדוח בפועל** כלל:
  - מסמכי כללים: `SPEC.md › 4.2 לוגיקת סינון תוכן`, `CHECKLIST.md › Backend (FastAPI)`,
    `CONTRIBUTING.md` (×3), `README.md`, `SPRINTS.md`, `FINDINGS.md` — 8 chunks מ-6 מסמכים.
  - קובצי קוד כהקשר (עומק 1): `schemas/forum.py` (ה-schema), `services/forum_service.py` (ה-service),
    `models/user.py`, `core/{constants,dependencies,i18n}.py`, ושאר ה-schemas/services שהקובץ מייבא.

כלומר האימות של דרישה #5 מתקיים גם בהרצה חיה: ה-service וה-schema נכנסו כהקשר, וכללים מ-SPEC.md ו-CHECKLIST.md נשלפו.

## החלטות ולמה
- **שליפה מגוּונת בין מסמכים**: BM25 גולמי נתן עדיפות למסמכים ארוכים (README/CONTRIBUTING)
  ודחף החוצה את ה-SPEC וה-CHECKLIST, שהם המקורות הסמכותיים ביותר לסקירה. לכן כל מסמך כללים
  עם chunk רלוונטי (ציון חיובי) תורם תחילה את ה-chunk הטוב שלו. למסמך יחיד ההתנהגות זהה ל-top-k רגיל.
- **תקרת-קובץ בנוסף לתקרת-סך**: בקבצי backend אמיתיים (למשל `forum_service.py` ~46K תווים)
  קובץ ענק אחד היה "אוכל" את כל התקציב. תקרת-קובף (`RELATED_CODE_MAX_FILE_CHARS`) מבטיחה רוחב
  על פני כמה קבצים מיובאים.
- **הסעיף "Project context used" נבנה בקוד ולא ע"י ה-LLM** — כדי שישקף תמיד בדיוק מה נכנס להקשר.
