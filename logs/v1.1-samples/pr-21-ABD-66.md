<div dir="rtl">

### דוח סקירת קוד

**משימה:** feat(webhooks): handle customer.subscription.deleted event to deactivate recurring donation  
**כותבת:** מפתחת זוטרה  
**PR:** ABD-66-stripe-webhook  

## כיסוי דרישות
הוספת `deactivate_recurring_donation` ל-`donation_service.py`: איתור `RecurringDonation` לפי `stripe_subscription_id`, עדכון `is_active = False`, בדפוס של `fail_donation`: [מולא]  
הוספת `RecurringDonation` לייבוא הקיים ב-`donation_service.py`: [מולא]  
הוספת סניף `elif` ב-`webhooks.py` לאירוע `customer.subscription.deleted`, קריאה ל-`deactivate_recurring_donation` עם טיפול 404 זהה לשני הסניפים הקיימים: [מולא]  
אימות דרך `stripe trigger` ו-`stripe events resend` מול שורה אמיתית של `RecurringDonation`: אושר כי `is_active` עובר ל-`false` ב-Supabase: [מולא] (בהתאם לתיאור ה-PR)

## בעיות מפרט
אין

## ממצאי סקירת קוד

[שיפור | חסימת לולאת אירועים ב-`async`]
מה קורה: הפונקציה החדשה `deactivate_recurring_donation` מסומנת כ-`async` אך מבצעת פעולות חסימות מול מסד הנתונים (`db.query`, `db.commit`) ללא `await`.  
למה זה בעיה: קריאה סינכרונית בתוך פונקציה אסינכרונית חוסמת את לולאת האירועים של FastAPI ועלולה לפגוע בזמן תגובה תחת עומס של בקשות מקבילות.  
איך לתקן: הסירי את `async` מהגדרת הפונקציה אם אין בה פעולות awaiting, או עטפי את הפעולות מול ה-DB ב-`anyio.to_thread.run_sync` כדי למנוע חסימה של הלולאה.  
file: `backend/app/services/donation_service.py:107`

## שינויים מחוץ לסקופ
אין

## בטיחות מיזוג
קונפליקטים: אין נגד HEAD~2.  
CI: ירוק: כל הבדיקות עברו.  
מיזוג בטוח בהתאם לעובדות שסופקו.

## שאלות פתוחות והכרעות
החלטה: השארת הפונקציה כ-`async` עקב הדפוס הקיים של `fail_donation` ב-`donation_service.py`.  
שאלה פתוחה  לשאול את ראש הצוות: האם יש להוסיף בדיקת יחידה אוטומטית לאירוע `customer.subscription.deleted` בנוסף לבדיקה הידנית ב-Stripe?

## נקודות למידה
1. Webhook של Stripe צריך להחזיר `200 OK` גם כאשר המשאב לא נמצא, כדי למנוע ניסיונות משלוח חוזרים מ-Stripe; יש לרשום אזהרה בלבד ולהמשיך. דוגמה כללית: `except HTTPException as e: if e.status_code == 404: logger.warning("not found")`. https://docs.stripe.com/  
2. ב-SQLAlchemy יש לשלוף שורה עם `.first()` ולבדוק `None` לפני מוטציה של שדות, כדי להימנע משגיאת אתרוביקט כשאין שורה מתאימה. דוגמה כללית: `row = db.query(Model).filter(Model.id == id).first(); if row is None: raise NotFound`. https://docs.sqlalchemy.org/en/20/orm/queryguide/select.html  
3. פונקציה מסומנת `async` שמכילה קריאות סינכרוניות חוסמת את לולאת האירועים של FastAPI. דוגמה כללית: `async def handler(): time.sleep(1)` חוסמת; עדיף `await asyncio.sleep(1)` או הסרת `async`. https://fastapi.tiangolo.com/  
4. פייתר מומלץ לסדר ייבואים במודול באופן אלפביתי ולשמור על עקביות עם קבצים קיימים בפרויקט. https://peps.python.org/pep-0008/

## לפני שאת פותחת PR
- הפעלי לינטר ובדיקת תחביר על הקבצים ששינית ווודאי שאין אזהרות חדשות.  
- בדקי שהפונקציה החדשה לא חוסמת את לולאת האירועים (ראו הערה על `async` בממצאים).  
- רשמי את תוצאות הבדיקה הידנית נגד Stripe בתיאור ה-PR או במעקב המשימות.  
- ודאי שאין ייבואים לא בשימוש לאחר הוספת `RecurringDonation`.  
- אם תוספי בדיקות אוטומטיות, הריצי אותן באופן מקומי לפני המיזוג.

## הערכה כוללת
נקודה טובה: מחרוזת המודול המעודכנת ב-`webhooks.py` מסירה את ה-TODO הישן ומתארת במדויק את שלושת האירועים המטופלים, כולל האירוע החדש לסיום מנוי.  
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
