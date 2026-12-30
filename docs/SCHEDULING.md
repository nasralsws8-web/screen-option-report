# جدولة التشغيل / Scheduling

## الساعة الوحيدة: cron-job.org

تشغيل أيام الأسبوع يأتي من **cron-job.org**. هذا المجدول هو الساعة الوحيدة.

GitHub `schedule` أُزيل من ملفات التشغيل الخمسة:

- `run_screener.yml`
- `price_update.yml`
- `run_stock_prebreakout.yml`
- `eod_outcome.yml`
- `run_stage_pipeline.yml`

كل مهمة في cron-job.org ترسل `workflow_dispatch` بالقيم التالية:

- `ref`: `main`
- بدون `force` (`force` يبقى `false` أو غير مُرسل)
- المنطقة الزمنية: `America/New_York`
- الأيام: الاثنين–الجمعة (`1-5`)

لا تُعد تفعيل GitHub `schedule` على `run_screener.yml` أو `price_update.yml`.

Weekday runs come from cron-job.org. Each job sends `workflow_dispatch` with `ref` `main` and no `force`, timezone `America/New_York`, Monday–Friday.

## بوابة الجلسة / NYSE session gate

`workflow_dispatch` بدون `force` ما زال يمر على بوابة جلسة NYSE:

- أثناء ساعات السوق: التشغيل يتم
- خارج الساعات، وفي العطل ونهاية الأسبوع: التشغيل يُتخطى
- `force=true` فقط يتجاوز البوابة، وللتشغيل اليدوي المقصود

`workflow_dispatch` without `force` still runs during market hours and skips outside them.

## مهام cron-job.org الحية

| المهمة | ملف الـ workflow | تعبير cron |
|---|---|---|
| Screener - 9am | `run_screener.yml` | `0,15,30,45 9 * * 1-5` |
| Screener - day | `run_screener.yml` | `0,30 10-15 * * 1-5` |
| Screener - close | `run_screener.yml` | `0 16 * * 1-5` |
| Price update | `price_update.yml` | `14,44 10-15 * * 1-5` |
| Pre-Breakout | `run_stock_prebreakout.yml` | `4,19,34,49 8-15 * * 1-5` |
| Pre-Breakout - close | `run_stock_prebreakout.yml` | `4 16 * * 1-5` |
| EOD | `eod_outcome.yml` | `30 16,17 * * 1-5` |
| trading pipeline | `run_stage_pipeline.yml` | `3,18,33,48 9-15 * * 1-5` |
| Stage pipeline - close | `run_stage_pipeline.yml` | `3 16 * * 1-5` |

المنطقة الزمنية لكل مهمة: `America/New_York`. الأيام: الاثنين–الجمعة.

## رمز الإرسال / Dispatch token

رمز إرسال cron-job.org إلى GitHub ينتهي في **2027-03-24**. لا يُكتب الرمز في المستودع.

The dispatch token expires **2027-03-24**. Do not store the token in the repository.

## أسماء ملفات الـ workflow

عنوان cron-job.org يعتمد على **اسم ملف** الـ workflow. إعادة تسمية الملف تكسر الرابط، ويتوقف الإرسال.

Renaming a workflow file breaks the cron-job.org URL. Do not rename these files.
