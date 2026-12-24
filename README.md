# Domino Online (MVP)

## التشغيل
    pip install -r requirements.txt
    uvicorn backend.server:app --host 0.0.0.0 --port 8000
افتح http://localhost:8000 — وللتجربة لوحدك افتح نافذتين **جنب بعض** (تبديل التاب يتحسب خروج).

## الاختبارات
    pip install -r requirements-dev.txt
    python -m pytest

## النشر
GitHub بيخزن الكود بس (GitHub Pages لا يشغّل Python). اربط الريبو بخدمة تدعم Docker وWebSocket مثل Render أو Railway. شغّل نسخة واحدة فقط لأن حالة الغرف في الذاكرة.

## الجاهز
محرك اللعبة على السيرفر، 1v1 و2v2، غرف بكود، شات، إعادة اتصال، مهلة خلفية 7ث، عقوبة 51 (أو في ثالث خروج)، سجل أحداث.
انقطاع النت أكثر من 30ث يلغي الجولة بدون عقوبة. الهدف 101.

## لسه
Flutter، PostgreSQL، Redis، تسجيل الدخول، الصوت (LiveKit)، مؤقت الدور، Casual/التصويت، الغرف العامة والطرد.
