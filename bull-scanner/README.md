# اسكانر BULL — أسهم أمريكا (فريم ساعة)

بيفحص S&P 500 + S&P 400 + Nasdaq-100 + ETFs (من `tickers.txt`) ويطلّع الأسهم اللي مؤشر
Trend Volume Profile & Rolling POC [BigBeluga] ادّى عليها إشارة **BULL** على آخر شمعة ساعة مكتملة.

## تشغيل على جهازك (ويندوز)
```
pip install -r requirements.txt
python scanner.py
cd docs
python -m http.server 8000
```
افتح http://localhost:8000

## تشغيل أونلاين مجاني (GitHub)
1. اعمل Repository جديد وارفع كل الملفات دي (بنفس الفولدرات).
2. Settings → Pages → Source: `Deploy from a branch` → Branch: `main` / فولدر `/docs`.
3. Actions → `scan` → Run workflow (أول مرة يدوي)، وبعدها بيشتغل لوحده كل ساعة وقت السوق.
4. الرابط: `https://USERNAME.github.io/REPO/`

ملحوظة: GitHub أحياناً بيتأخر في الجدولة 5–20 دقيقة.

## التعديل
كل الإعدادات في أول `scanner.py` (نوع المتوسط، الأطوال، فلاتر السيولة، مصادر الأسهم).
