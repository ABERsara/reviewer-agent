<div dir="rtl">

### דוח סקירת קוד

**משימה:** feat(webhooks): handle customer.subscription.deleted event to deactiv…  
**כותבת:** Tehila-Ashkenazi  
**PR:** [#21](https://github.com/ABERsara/Donations-Anu-Banayich/pull/21) — feat(webhooks): handle customer.subscription.deleted event to deactiv… → main  
**מקור הדרישות:** Jira ABD-66, תיאור PR, הגדרת המשימה

## כיסוי דרישות
- ה-endpoint מאמת את חתימת Stripe לפני כל עיבוד: [מולא]
- payment_intent.succeeded מעדכן donations.status ל-success: [מולא]
- payment_intent.payment_failed מעדכן donations.status ל-failed: [מולא]
- customer.subscription.deleted מעדכן recurring_donations.is_active ל-False: [מולא]

## בעיות מפרט
אין

## ממצאי סקירת קוד
לא נמצאו ממצאים.

## שינויים מחוץ לסקופ
אין

## בטיחות מיזוג
קונפליקטים: אין מול main.
CI: ירוק: כל הבדיקות עברו.
המיזוג בטוח לפי העובדות שסופקו.

## שאלות פתוחות והכרעות
מהו "השינוי הקטנטן" שצוין בתגובת ה-PR שיש להשלים לפני המיזוג  לשאול את ראש הצוות: יש לפרט את השינוי הנדרש בתגובת ה-PR לפני המיזוג.

## נקודות למידה
עדכון רשומה לפי מזהה חיצוני וטיפול באי-הימצאות: כאשר מעדכנים רשומה לפי מזהה חיצוני (כגון `stripe_subscription_id`), יש קודם לאתר את השורה עם `.first()` ולהחזיר `HTTPException(status_code=404, ...)` אם לא נמצאה, במקום לאפשר שגיאת מאפיין על `None`.
דוגמה כללית: `item = session.query(Model).filter(Model.external_id == external_id).first(); if item is None: raise HTTPException(status_code=404, detail="Not found")`.
https://docs.sqlalchemy.org/en/20/orm/session_basics.html

קליטת חריגה מסוג מסוים והחלטה בהתאם לקוד המצב: ב-`except HTTPException as e:` יש לבדוק את `e.status_code` לפני שמחליטים אם לרשום אזהרה ולהמשיך או לשוב ולהעלות את החריגה עם `raise`; כך אירוע שנרשם כלא נמצא לא יגרום לניסיון מסירה חוזר של Stripe.
דוגמה כללית: `except HTTPException as e: if e.status_code == 404: logger.warning("...") else: raise`.
https://docs.python.org/3/tutorial/errors.html

פונקציה `async` ללא `await`: פונקציה שהוגדרה כ-`async` אך אינה מכילה ביטוי `await` ורצה קריאות מסד סינכרוניות חוסמת את לולאת האירועים ופוגעת בביצועי בקשות אחרות; יש להסיר את `async` או להוסיף פעולת המתנה אמיתית.
דוגמה כללית: `async def update(): session.commit()` (אין כאן `await`).
https://docs.python.org/3/

איפוטנטיות של Webhook: החזרת `{"received": True}` גם כאשר הרשומה לא נמצאה (לאחר רישום אזהרה) מונעת מ-Stripe לשלוח את האירוע שוב ושוב, מכיוון שהנקודה החזירה הצלחה HTTP.
דוגמה כללית: נקודת סיום שמחזירה `200` גם כשמזהה האירוע אינו מוכר במערכת, לאחר רישום בלוג.
https://docs.stripe.com/

## לפני שאת פותחת PR
- ודאי ש-`STRIPE_WEBHOOK_SECRET` מוגדר במשתני הסביבה בסביבת הריצה לפני בדיקת הוובהק.
- הוסיפי בדיקה אוטומטית (`pytest`) לאירוע `customer.subscription.deleted` כדי לאמת את ההיפוך של `is_active` ל-`False` ללא תלות בהפעלה ידנית של Stripe.
- הריצי את הלינטר ובדיקות הסינטקס על שני הקבצים ששינית לפני המיזוג.

## הערכה כוללת
תיאור ה-PR מלא ומדויק: הוא מתאר את הקיים כבר, את שלושת השינויים הנדרשים ואת אופן האימות מול Stripe, והוא עקבי עם הדיף.
רצוי לציין לטובה את עדכון הדוקסטרינג ב-webhooks.py מתוך TODO לתיאור מדויק של שלושת סוגי האירועים.
[מוכן למיזוג]


## הקשר שנקרא
מסמכי כללים וכותרות שנשלפו (RAG):
- SPEC.md › Backend — פיצ'ר 2: Stripe Webhook
- TICKETS.md › Sprint 3 (SCRUM Sprint 3)
- README.md › סדר מימוש מומלץ
- FINDINGS.md › S-6 | Backend — donation_service.py
- QUESTIONS.md › Q-3 | תרומות חוזרות (RecurringDonation)
- CHECKLIST.md › 6. תשלומים / Stripe / Firebase
- CONTRIBUTING.md › 5. מקורות מומלצים
- README.md › מבנה תיקיות

קבצי קוד קשורים (הקשר, לא נסקרו):
- C:\Users\User\Desktop\פרקטיקום סניף\pr-review-Donations-21\backend\app\database.py (depth 1)
- C:\Users\User\Desktop\פרקטיקום סניף\pr-review-Donations-21\backend\app\services\__init__.py (depth 1)
- C:\Users\User\Desktop\פרקטיקום סניף\pr-review-Donations-21\backend\app\services\stripe_service.py (depth 1)
- C:\Users\User\Desktop\פרקטיקום סניף\pr-review-Donations-21\backend\app\core\constants.py (depth 1)
- C:\Users\User\Desktop\פרקטיקום סניף\pr-review-Donations-21\backend\app\models\models.py (depth 1)
- C:\Users\User\Desktop\פרקטיקום סניף\pr-review-Donations-21\backend\app\schemas\schemas.py (depth 1)
- C:\Users\User\Desktop\פרקטיקום סניף\pr-review-Donations-21\backend\app\core\config.py (depth 2)

</div>
