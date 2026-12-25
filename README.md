<div dir="rtl">

# ربات خبر تلگرام

هر ۱۰ دقیقه سایت‌های داخل `sources.txt` را چک می‌کند و خبرهای تازه را به تلگرام می‌فرستد.

## ۱. ساختن ربات در تلگرام

1. در تلگرام به `@BotFather` پیام `/newbot` بده.
2. یک اسم بنویس، بعد یک نام کاربری که آخرش `bot` باشد.
3. توکنی را که می‌دهد نگه دار و برای هیچ‌کس نفرست.
4. ربات خودت را باز کن و **Start** را بزن.

## ۲. گذاشتن فایل‌ها در گیت‌هاب

1. در github.com روی **New repository** بزن، اسمش را `news-bot` بگذار، **Public** را انتخاب کن و **Create repository** را بزن.
2. روی **uploading an existing file** بزن.
3. همهٔ محتویات پوشهٔ باز‌شده (نه خود پوشه) را داخل صفحه بکش و **Commit changes** را بزن.
4. چک کن پوشهٔ `.github` در لیست باشد. اگر نبود: **Add file ← Create new file**، اسم فایل را `.github/workflows/news.yml` بنویس و متن همان فایل را داخلش کپی کن.

## ۳. ذخیرهٔ توکن

مسیر: **Settings ← Secrets and variables ← Actions ← New repository secret**

- Name: `TELEGRAM_BOT_TOKEN`
- Secret: توکنی که BotFather داد

## ۴. روشن کردن ربات

1. تب **Actions ← News bot ← Run workflow**.
2. حدود یک دقیقه بعد، ربات یک عدد برایت می‌فرستد. این شناسهٔ چت توست.
3. مثل مرحلهٔ ۳ یک secret دیگر با نام `TELEGRAM_CHAT_ID` بساز و همان عدد را داخلش بگذار.
4. دوباره **Run workflow** را بزن. پیام «ربات روشن شد» می‌آید و می‌گوید کدام منابع وصل شدند.

از همین‌جا ربات کار می‌کند، ولی زمان‌بند گیت‌هاب نامنظم است. مرحلهٔ ۵ آن را هر ۱۰ دقیقه می‌کند.

## ۵. زمان‌بندی دقیق (هر ۱۰ دقیقه)

**الف) ساختن کلید در گیت‌هاب**

روی عکس پروفایلت بزن، بعد: **Settings ← Developer settings ← Personal access tokens ← Fine-grained tokens ← Generate new token**

- Repository access: **Only select repositories** و فقط `news-bot`
- Permissions: **Actions** روی **Read and write**
- Expiration: هر تاریخی که خواستی. بعد از آن باید کلید جدید بسازی.

این کلید فقط می‌تواند اجراهای همین ربات را کنترل کند و به بقیهٔ حساب دسترسی ندارد.

**ب) ساختن کار در cron-job.org**

حساب رایگان بساز، **Create cronjob** را بزن و این‌ها را وارد کن (`USERNAME` نام کاربری گیت‌هاب توست و `TOKEN` کلید بالا):

</div>

```
URL:       https://api.github.com/repos/USERNAME/news-bot/actions/workflows/news.yml/dispatches
Schedule:  Every 10 minutes

Advanced
  Request method:  POST
  Header:          Authorization   Bearer TOKEN
  Header:          Accept          application/vnd.github+json
  Header:          Content-Type    application/json
  Request body:    {"ref":"main"}
```

<div dir="rtl">

اگر درست باشد، چند ثانیه بعد از هر اجرا یک خط جدید در تب Actions می‌بینی.

## کم و زیاد کردن منابع

`sources.txt` را در گیت‌هاب باز کن، روی مداد بزن و خط را اضافه یا حذف کن:

</div>

```
Name | Feed link | topic
```

<div dir="rtl">

از منبع جدید، بار اول فقط تازه‌ترین خبر می‌آید و بعد از آن همهٔ خبرهای نو.

## اگر خبری نیامد

- تب **Actions** را باز کن. اگر آخرین اجرا قرمز بود، روی آن و بعد روی **Send news** بزن؛ دلیل به فارسی نوشته شده.
- اگر منبعی بیشتر از ۲۴ ساعت قطع باشد، خود ربات در تلگرام خبر می‌دهد.
- برای شروع از صفر، فایل `state.json` را پاک کن.

</div>
