# Stage 1 — نسب الفحص الشرعي (AAOIFI) / Screening ratios

مصدر النسب المالية في الكود: **معيار أيوفي الشرعي رقم (21) — الأوراق المالية (الأسهم والسندات)**  
**AAOIFI Shari'ah Standard No. (21) Financial Papers (Shares and Bonds)**، البنود 3/4/1–3/4/5.

مرجع نصّي مستخدم للتدقيق: مقتطف «Rules for dealing in shares» من المعيار 21  
([نسخة PDF منشورة](https://documents.pse.com.ph/wp-content/uploads/sites/15/2021/04/AAOIFI-Standard-No.-21-Rules-for-dealing-in-shares.pdf)).

## ترتيب الفحص في `aaoifi.py`

1. نشاط الأعمال (qualitative)  
2. النسب المالية بتاريخ `as_of ≤ evaluation_time` (لا نظر مستقبلي)  
3. الحالة: `pass` | `fail` | `pending` (متنازع / ناقص → `pending`)

## النسب المنفَّذة الآن (بعد تصحيح 30٪)

| # | النسبة في الكود | السقف | بند المعيار 21 | نص المعيار (مختصر) |
|---|-----------------|------:|----------------|---------------------|
| 1 | `total_debt / market_cap` | **≤ 30%** (`MAX_DEBT_TO_MARKET_CAP = 0.30`) | **§3/4/2** | مجموع القروض القائمة على الفائدة (قصير/طويل الأجل) لا يتجاوز **30٪ من القيمة السوقية** للشركة |
| 2 | `interest_bearing_securities / market_cap` | **≤ 30%** (`MAX_INTEREST_BEARING_TO_MARKET_CAP = 0.30`) | **§3/4/3** | مجموع الودائع الآخذة للفائدة لا يتجاوز **30٪ من القيمة السوقية لإجمالي حقوق الملكية** |
| 3 | `impermissible_income / total_revenue` | **≤ 5%** (`MAX_IMPERMISSIBLE_INCOME_RATIO = 0.05`) | **§3/4/4** | الدخل من المكوّن المحرّم لا يتجاوز **5٪ من إجمالي دخل** الشركة |
| — | تاريخ الأرقام | آخر ميزانية/مركز مالي محقَّق | **§3/4/5** | تُؤخذ النسب من آخر ميزانية أو مركز مالي موثَّق (`FinancialRatios.as_of`) |

### نشاط الأعمال (قبل النسب)

| فحص | مصدر أيوفي | تطبيقنا |
|-----|------------|---------|
| النشاط الأساسي مباح | **§3/2** + صدر **§3/4** | قطاعات محرّمة صراحة → `fail` |
| لا ينص عقد التأسيس على التعامل بالربا/الخنزير ونحوه | **§3/4/1** | كلمات مفتاحية للنشاط؛ المتنازع (أسلحة، دفاع، …) → `pending` |

### تصحيح مهم

المسودة الأولى استخدمت **33٪** (تقريب شائع ⅓ في بعض المؤشرات).  
**معيار أيوفي 21 يعتمد 30٪** للبندين 3/4/2 و 3/4/3 — الكود محدَّث إلى **0.30**.

### خارج نطاق نسب Stage 1 (للتوضيح فقط)

- **§3/4/6** تطهير الدخل المحرّم على مالك السهم — مسؤولية المستثمر، ليست بوابة إشارة.  
- **§3/13** يمنع عقود الخيارات على الأسهم في المعيار — توتر على مستوى المنتج (خيارات) وليس نسبة فحص السهم في Stage 1.

## Mapping fields → standard

| Field in `FinancialRatios` | Maps to SS 21 |
|----------------------------|---------------|
| `total_debt` | Interest-bearing loans (§3/4/2) |
| `interest_bearing_securities` | Interest-taking deposits / like instruments (§3/4/3) |
| `market_cap` | Market capitalization denominator |
| `impermissible_income` | Prohibited-component income (§3/4/4) |
| `total_revenue` | Total income denominator (§3/4/4) |
| `as_of` | Last verified financial position date (§3/4/5) |
