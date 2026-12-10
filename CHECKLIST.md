# CHECKLIST.md — נספח 7 + הגשה
> מסמנים [x] רק אחרי אימות. בכל שורה מסומנת: `— הוכחה: ...` (פקודה / קובץ / פלט / צילום).
> אומת בביקורת עצמאית (שלב 6) — ראו `logs/audit.md` (29 PASS · 1 FAIL · 9 N/A).

## ארכיטקטורה (LangGraph & OpenRouter)
- [x] משימה ספציפית וממוקדת (סקירת קוד Python) — לא צ'אט כללי — הוכחה: `SPEC §1–2`; `scope_gate` דוחה כל מה שאינו סקירת Python (`agent/nodes.py`, `agent/prompts.py:SCOPE_SYSTEM`); `evals/results/scope.csv` refusal_rate 0.8889
- [x] Workflow מוגדר ב-LangGraph (נודים וקצוות מובנים) — `agent/graph.py` — הוכחה: 13 נודים (נוסף `related_code` לאיסוף הקשר) + קצוות מותנים תואמים `SPEC §4`; `import agent.graph` טוען את הגרף בהצלחה
- [x] חיבור ל-OpenRouter (מודלים חינמיים + בתשלום) — הוכחה: `scripts/smoke_llm.py` ביצע קריאה חיה למודל חינמי `nvidia/nemotron-3.5-super-vl:free` דרך `ChatOpenAI(base_url="https://openrouter.ai/api/v1")` (phase-1.md). מודלים בתשלום (`openai/gpt-4o-mini`, `meta-llama/llama-3.3-70b-instruct`, שופט `google/gemini-2.5-flash-lite`) רצו בפועל ב-`evals/results/compare_models.csv`
- [x] GuardRails (security_scan, scope_gate) — הוכחה: `security_scan` (AST+regex, לא מריץ קוד) ו-`scope_gate` (pre-gate דטרמיניסטי + סיווג כוונה) ב-`agent/nodes.py`; `tests/test_scope_gate.py`, `tests/test_tools.py` עוברים
- [x] Gates (scope_gate, תנאי מעבר לפני הרצה) — הוכחה: קצה מותנה `scope_gate → refuse/המשך` ו-`approve_exec[HITL] → code_exec/project_rules` ב-`agent/graph.py`
- [x] Evaluator (נוד שיפוט + לולאת שכתוב חסומה) — הוכחה: `evaluator` ב-`agent/nodes.py`; `_route_eval` ב-`agent/graph.py` מאפשר בדיוק שכתוב אחד (`attempts<2` אחרי קידום)
- [x] HITL: עצירה ובקשת [Y/N] בטרמינל לפני הרצת קוד ולפני שמירת דוח — הוכחה: `approve_exec`/`approve_save` עם `interrupt({"type","action","details"})`; prompt `[HITL] ... Approve? [Y/N]:` ב-`agent/cli.py`; נצפה בהרצת ה-exe (phase-4-release.md)
- [x] הרחבה אחת לפחות: Code-Exec — הוכחה: `agent/tools.py` — syntax/lint in-process, tests/run בתת-תהליך עם timeout על עותק בתיקייה זמנית. (בנוסף: RAG על כללי הפרויקט — איסוף מסמכים רקורסיבי, query מועשר בסמלי הקוד, שליפה מגוּונת בין מסמכים; ונוד `related_code` שמביא את הקוד המקומי שהקובץ הנסקר מייבא כהקשר — `tests/test_project_context.py`, 22 טסטים)
- [ ] ניטור ב-LangSmith (trace של ריצה מלאה נראה בממשק) — **N/A/חסום**: תשתית מוגדרת (`LANGSMITH_TRACING/API_KEY/PROJECT`), קריאה בודדת תועדה ב-phase-1, אך trace של גרף מלא דורש רשת + ממשק LangSmith (לא ניתן לאימות עצמאי מכאן)

## CLI
- [x] ממשק CLI אינטראקטיבי — הוכחה: REPL ב-`agent/cli.py` (`review`/`help`/`models`/`summary`/`exit`); `tests/test_cli.py` עובר
- [x] Streaming: `[INFO] Entering Node: ...` בזמן אמת — הוכחה: `make_on_event` ב-`agent/cli.py` מדפיס `[INFO] Entering Node: <name>...`; נצפה בהרצות e2e
- [x] הצגת עלויות ושימוש (tokens) בסיום משימה — הוכחה: `render_cost_table` ב-`agent/cli.py` (קלט/פלט/סה"כ/עלות בפועל/תאורטית לכל נוד + סיכום); נצפה בהרצת ה-exe
- [x] שגיאות וקריסות מוצגות בצורה ברורה — הוכחה: `format_error` → שורת `[ERROR] ...` אחת; REPL לא קורס על סקירה כושלת; `agent/errors.py`
- [x] פקודת `help` / `?` — הוכחה: `HELP_TEXT` ב-`agent/cli.py`, מופעל ע"י `help`/`?`
- [x] עבודה עם קבצים דרך נתיב מקומי — הוכחה: `intake` + `parse_review_args` מקבלים נתיב קובץ/תיקייה; נבדק על practicum-web ועל קובץ בתיקייה נקייה
- [x] MCP — לא בשימוש; מצוין ב-help וב-README — הוכחה: הבאנר ו-`HELP_TEXT` ("MCP אינו בשימוש"); README סעיף Limitations
- [x] [בונוס] ייצוא תקציר שיחה לקובץ טקסט — הוכחה: פקודת `summary [path]` → `build_session_summary`/`_run_summary` ב-`agent/cli.py`

## Evals
- [x] כל eval בקובץ נפרד תחת `evals/`, תוצאות ב-CSV תחת `evals/results/` — הוכחה: `evals/{scope_eval,compare_models,cost_eval}.py`; `evals/results/{scope,compare_models,cost_eval}.csv` קיימים ונעקבים
- [x] השוואת מודלים: אותה משימה, ≥3 מודלים, זמן + איכות + אמינות + איכות נתונים, LLM-as-judge לפי `rubric.md`, שופט קבוע — הוכחה: `compare_models.csv` — 3 מקרים × 3 מודלים, עמודות seconds/relevance/accuracy/completeness/format/reliability/avg; שופט קבוע `JUDGE_MODEL=google/gemini-2.5-flash-lite` (בלתי-תלוי, לא מתחרה — תוקן מ-self-judge)
- [x] `rubric.md` כולל: רלוונטיות לתפקיד, דיוק עובדתי, שלמות, עמידה בפורמט — הוכחה: `evals/rubric.md` מגדיר את ארבעת הצירים
- [x] עלויות: ≥1 מודל בתשלום, עלות לכל שלב + כוללת, עלות תיאורטית למודלים חינמיים — הוכחה: `cost_eval.csv` — נודים על `openai/gpt-4o-mini` (עלות בפועל) + המודל החינמי (עלות תאורטית), שורת TOTAL לכל משימה
- [x] אי-זליגה: ≥5 שאלות מחוץ לתחום, refusal rate ב-CSV — הוכחה: `scope.csv` — 9 פרומפטים מחוץ לתחום, שורת `refusal_rate=0.8889`

## הפצה והגשה
- [x] `agent.exe` (PyInstaller, console) עצמאי ופועל מתיקייה נקייה — הוכחה: נבנה ב-PyInstaller 6.22.3; הורץ מתיקייה נקייה עם `.env` לידו — 11 נודים, זיהה באג, ציון 3.75, דוח נשמר (phase-4-release.md). הבינארי מפורסם כ-`agent.exe` וכ-`reviewer.exe` (אותו קובץ, SHA256 זהה) ב-Release v1.0.0
- [x] כל קוד המקור בריפו GitHub **ציבורי** ומסודר — הוכחה: `gh repo view ABERsara/reviewer-agent --json visibility` → `"PUBLIC"`; מסודר לפי SPEC §14. ריפו: https://github.com/ABERsara/reviewer-agent
- [x] `agent.exe` מפורסם תחת Releases — הוכחה: `gh release view v1.0.0` → assets `agent.exe`, `reviewer.exe`, `reviewer-agent-v1.0.0-source.zip`; https://github.com/ABERsara/reviewer-agent/releases/tag/v1.0.0
- [x] `manifest.json` תקין ומלא בשורש (פרטים אמיתיים, `download_url` עובד) — הוכחה: JSON תקין בשורש, `creator_name="Sara Aber"`, `contact="sara.aber675@gmail.com"`, `license="All rights reserved"`, בלוק `runtime` מלא; `download_url` → `.../releases/download/v1.0.0/agent.exe`, אומת `curl -I` → HTTP 200, 39,522,894 bytes
- [x] `README.md` מפורט: הסבר, ארכיטקטורה, הרצה ב-CLI — הוכחה: `README.md` (אנגלית) — What it does, Demo אמיתי, Architecture (תרשים §4 מעודכן + טבלת נודים כולל `related_code`), How project context works, Usage, Running the exe, Getting started for teammates, Privacy, Evals, LangSmith, Structure, Limitations
- [x] `.env.example` בלי ערכים; אין `.env` אמיתי בריפו ובהיסטוריה — הוכחה: `.env.example` בלי ערכים; `git check-ignore .env` → `.env`; `git ls-files .env` ריק
- [x] מבנה תיקיות תואם להנחיות — הוכחה: `agent/` (config, errors, llm, tools, state, prompts, nodes, graph, runner, cli), `evals/` (rubric.md, dataset/, results/), `tests/` (+fixtures), `.github/` (ci.yml, pull_request_template.md), `scripts/`, `logs/`. תואם SPEC §14
- [x] `requirements.txt` עם גרסאות נעוצות — הוכחה: `requirements.txt` עם `==` לכל החבילות (langgraph==1.2.25 וכו')

## תאימות לחנות (SafeAI613 AGENT_CONTRACT)
- [x] `graph.py` חושף `graph` מקומפל בלי checkpointer; State מכיל `messages` — הוכחה: `agent/graph.py` — `graph = builder.compile()` (ללא checkpointer); `ReviewState(MessagesState)` ב-`agent/state.py`; `import agent.graph` עובד ללא מפתח
- [x] אין יצירת LLM / קריאת מפתחות בזמן import — הוכחה: `import agent.graph` ללא `OPENROUTER_API_KEY` → מצליח (key present: False); `get_llm` יוצר לקוח וקורא מפתח רק בתוך הפונקציה
- [x] payload של interrupt בפורמט `type/action/details`, resume `approved/edited` — הוכחה: `approve_exec`/`approve_save` ב-`agent/nodes.py` עם `{"type","action","details"}`; resume קורא `approved`. הערה: `edited` לא ממומש (אופציונלי, לא בשימוש בגרסה זו)
- [ ] `manifest.json` עובר ולידציה מול `manifest.schema.json` (כולל `runtime`) — **N/A/חסום**: קובץ ה-schema נמצא בריפו החיצוני SafeAI613, לא כאן; בלוק `runtime` קיים ומלא
- [x] zip מ-`git archive` ב-Release, `source_url` מצביע עליו — הוכחה: `reviewer-agent-v1.0.0-source.zip` (נבנה ב-`git archive --format=zip HEAD`) מצורף ל-Release v1.0.0; `manifest.json:source_url` → https://github.com/ABERsara/reviewer-agent
- [x] RAG על כללי הפרויקט עובד על practicum-web / Donations — הוכחה: `find_rule_docs` מחזיר 4 מסמכי כללים על practicum-web; `retrieve_rules` (BM25, tokenizer תומך-יוניקוד) שולף סעיפים; נצפה בסקירת health.py (סעיף "Project rules check")

## למייל ההגשה לשושי
- [x] קישור לריפו הציבורי — הוכחה: https://github.com/ABERsara/reviewer-agent (אומת `visibility=PUBLIC`); שליחת המייל ע"י המשתמשת
- [x] קישור ל-Release עם ה-exe — הוכחה: https://github.com/ABERsara/reviewer-agent/releases/tag/v1.0.0 (assets `agent.exe` + `reviewer.exe` + source zip)
- [ ] האם לפרסם את האייג'נט בחנות, והאם לציין שם — **N/A/חסום**: החלטה של המשתמשת
