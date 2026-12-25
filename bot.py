"""
ربات خبر تلگرام

هر بار که اجرا می‌شود:
  ۱) لیست منابع را از sources.txt می‌خواند
  ۲) خبرهای هر منبع را می‌گیرد
  ۳) خبرهایی را که قبلاً نفرستاده به تلگرام می‌فرستد
  ۴) خبرهای فرستاده‌شده را در state.json یادداشت می‌کند تا تکراری نفرستد

برای کم و زیاد کردن منابع فقط sources.txt را عوض کن؛ به این فایل کاری نداشته باش.
"""

import calendar
import hashlib
import html
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import feedparser
import requests

# ---------- تنظیمات (اگر خواستی این چند خط را عوض کن) ----------
SILENT = True            # True یعنی پیام‌ها بی‌صدا می‌رسند
MAX_PER_RUN = 25         # حداکثر پیام در هر اجرا؛ بقیه در اجرای بعدی می‌آید
MAX_AGE_DAYS = 7         # خبر قدیمی‌تر از این فرستاده نمی‌شود
DESCRIPTION_LENGTH = 200 # حداکثر طول توضیح زیر تیتر
SKIP_CATEGORIES = {"sponsored"}  # خبرهایی با این برچسب (تبلیغ) رد می‌شوند
DOWN_ALERT_HOURS = 24    # اگر منبعی این مدت قطع باشد، ربات خبر می‌دهد
# ---------------------------------------------------------------

BASE = Path(__file__).resolve().parent
SOURCES_FILE = Path(os.environ.get("SOURCES_FILE", BASE / "sources.txt"))
STATE_FILE = Path(os.environ.get("STATE_FILE", BASE / "state.json"))
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
API = os.environ.get("TELEGRAM_API", "https://api.telegram.org").rstrip("/")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; personal-news-bot/1.0; RSS reader)",
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/html;q=0.8, */*;q=0.5",
}
ICONS = {"dental": "🦷", "ai": "🤖", "medtech": "🩺", "health": "🏥"}


class Fatal(Exception):
    """خطایی که با تکرار درست نمی‌شود (توکن یا شناسهٔ چت غلط)."""


# ---------- خواندن و نوشتن فایل‌ها ----------

def load_sources():
    sources = []
    for line in SOURCES_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|", 3)]
        if len(parts) < 2 or not parts[1].startswith("http"):
            print(f"این خط از sources.txt خوانده نشد: {line}")
            continue
        sources.append({
            "name": parts[0],
            "url": parts[1],
            "topic": parts[2] if len(parts) > 2 else "",
            "pattern": parts[3] if len(parts) > 3 else "",
        })
    return sources


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {}


def save_state(state):
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )


# ---------- گرفتن خبرها ----------

def fetch(url):
    response = requests.get(url, headers=HEADERS, timeout=25)
    response.raise_for_status()
    return response


def clean(text):
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", text or "", flags=re.S | re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s*The post .{0,300}? appeared first on .*$", "", text)
    return re.sub(r"\s*\[\s*(…|\.\.\.)\s*\]\s*$", "…", text)


def shorten(text, limit):
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:-–—") + "…"


def normalize(link):
    """لینک را بدون دنبالهٔ تبلیغاتی (utm) برمی‌گرداند تا تکراری‌ها شناخته شوند."""
    p = urlsplit(link.strip())
    query = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith("utm_")]
    return urlunsplit((p.scheme, p.netloc.lower(), p.path, urlencode(query), ""))


def key(text):
    return hashlib.sha256(text.rstrip("/").encode("utf-8")).hexdigest()[:12]


def read_feed(source):
    feed = feedparser.parse(fetch(source["url"]).content)
    items = []
    for e in feed.entries:
        link, title = e.get("link", ""), clean(e.get("title", ""))
        if not link.startswith("http") or not title:
            continue
        when = e.get("published_parsed") or e.get("updated_parsed")
        link = normalize(link)
        items.append({
            "title": title,
            "text": clean(e.get("summary", "")),
            "link": link,
            "time": calendar.timegm(when) if when else None,
            "keys": sorted({key(link), key(e.get("id") or link)}),
            "tags": {t.get("term", "").strip().lower() for t in e.get("tags", []) if t.get("term")},
        })
    return items


def read_page(source):
    """برای سایتی که فید ندارد: لینک‌های شماره‌دار را از خود صفحه پیدا می‌کند."""
    page = fetch(source["url"]).text
    found = {}
    for m in re.finditer(source["pattern"], page):
        found[int(m.group(1))] = normalize(urljoin(source["url"], m.group(0)))
    return [
        {"title": "", "text": "", "link": link, "time": None, "number": number,
         "keys": [key(link)], "tags": set()}
        for number, link in sorted(found.items(), reverse=True)
    ]


def read_source(source):
    try:
        items = read_page(source) if source["pattern"] else read_feed(source)
        if not items:
            return None, "هیچ خبری در آن پیدا نشد"
        return items, None
    except requests.HTTPError as e:
        return None, f"خطای {e.response.status_code}"
    except Exception as e:  # یک منبع خراب نباید بقیه را متوقف کند
        return None, type(e).__name__


def fill_from_page(item, source):
    """تیتر و توضیح خبری را که از صفحه پیدا شده، از صفحهٔ خودش می‌خواند."""
    try:
        page = fetch(item["link"]).text
        meta = {}
        for tag in re.findall(r"<meta\b[^>]*>", page, flags=re.I):
            attrs = {k.lower(): a or b for k, a, b in
                     re.findall(r"([\w:-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", tag)}
            meta.setdefault(attrs.get("property") or attrs.get("name"), attrs.get("content"))
        item["title"] = clean(meta.get("og:title"))
        item["text"] = clean(meta.get("og:description"))
    except Exception as e:
        print(f"تیتر {item['link']} خوانده نشد: {type(e).__name__}")
    if not item["title"]:
        item["title"] = f"{source['name']} #{item['number']}"


# ---------- تلگرام ----------

def telegram(method, **payload):
    """پیام خطا عمداً آدرس را چاپ نمی‌کند، چون توکن داخل آدرس است."""
    for attempt in range(4):
        try:
            r = requests.post(f"{API}/bot{TOKEN}/{method}", json=payload, timeout=30)
            body = r.json()
        except (requests.RequestException, ValueError) as e:
            print(f"تلگرام جواب نداد ({type(e).__name__})؛ تلاش {attempt + 1}")
            time.sleep(2 ** attempt)
            continue
        if body.get("ok"):
            return body["result"]
        reason = body.get("description", "")
        if r.status_code == 429:
            time.sleep(min(body.get("parameters", {}).get("retry_after", 5), 60) + 1)
            continue
        if r.status_code in (401, 404):
            raise Fatal("توکن ربات درست نیست. مقدار TELEGRAM_BOT_TOKEN را چک کن.")
        if r.status_code == 403 or "chat not found" in reason:
            raise Fatal("ربات اجازهٔ پیام دادن به تو را ندارد. در تلگرام ربات را باز کن، "
                        "Start را بزن و مقدار TELEGRAM_CHAT_ID را چک کن.")
        if r.status_code < 500:
            print(f"تلگرام پیام را قبول نکرد: {reason}")
            return None
        time.sleep(2 ** attempt)
    raise Fatal("تلگرام بعد از چند بار تلاش جواب نداد؛ اجرای بعدی دوباره امتحان می‌کند.")


def send(text):
    result = telegram("sendMessage", chat_id=CHAT_ID, text=text, parse_mode="HTML",
                      disable_notification=SILENT, link_preview_options={"is_disabled": True})
    time.sleep(float(os.environ.get("SEND_DELAY", "1.1")))  # سقف تلگرام: حدود یک پیام در ثانیه
    return result


def format_item(item, source):
    title = item["title"]
    if title.startswith("STAT+:"):  # خبرهای STAT+ فقط برای مشترک‌های پولی باز می‌شوند
        title = "🔒 " + title[6:].strip()
    lines = [f"<b>{html.escape(shorten(title, 300))}</b>"]
    if item["text"] and item["text"] != item["title"]:
        lines.append(html.escape(shorten(item["text"], DESCRIPTION_LENGTH)))
    topic = re.sub(r"\W", "", source["topic"])
    footer = f"{ICONS.get(topic, '📰')} {html.escape(source['name'])}"
    if topic:
        footer += f" #{topic}"
    lines += ["", footer, f'🔗 <a href="{html.escape(item["link"])}">باز کردن خبر</a>']
    return "\n".join(lines)


def tell_chat_ids():
    """وقتی هنوز TELEGRAM_CHAT_ID تنظیم نشده: به هر کس Start زده شناسهٔ خودش را می‌گوید."""
    chats = {u["message"]["chat"]["id"] for u in telegram("getUpdates") or [] if "message" in u}
    if not chats:
        raise Fatal("هنوز به ربات پیام نداده‌ای. در تلگرام ربات را باز کن، Start را بزن و دوباره اجرا کن.")
    for chat in chats:
        telegram("sendMessage", chat_id=chat, parse_mode="HTML",
                 text=f"شناسهٔ چت تو:\n<code>{chat}</code>\n\n"
                      "این عدد را در گیت‌هاب با نام TELEGRAM_CHAT_ID ذخیره کن و ربات را دوباره اجرا کن.")
    print("شناسهٔ چت را در تلگرام فرستادم. آن را با نام TELEGRAM_CHAT_ID ذخیره کن و دوباره اجرا کن.")


# ---------- اجرای اصلی ----------

def main():
    if not TOKEN:
        raise Fatal("TELEGRAM_BOT_TOKEN تنظیم نشده.")
    if not CHAT_ID:
        tell_chat_ids()
        return

    now = int(time.time())
    sources, state = load_sources(), load_state()
    first_run = not state
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(read_source, sources))

    seen = {k for s in state.values() for k in s.get("seen", [])}
    queue, working, broken, long_down = [], [], [], []

    for source, (items, error) in zip(sources, results):
        memory = state.setdefault(source["url"], {})
        if error:
            print(f"✗ {source['name']}: {error}")
            broken.append(f"{source['name']} ({error})")
            memory.setdefault("down_since", now)
            if now - memory["down_since"] > DOWN_ALERT_HOURS * 3600 and not memory.get("alerted"):
                long_down.append((source, memory, error))
            continue

        working.append(source["name"])
        memory.pop("down_since", None)
        memory.pop("alerted", None)
        is_new_source = "seen" not in memory
        old = memory.get("seen", [])

        fresh = [i for i in items if not seen.intersection(i["keys"])]
        if source["pattern"]:
            memory.setdefault("last_number", items[0]["number"] - 1)
            fresh = [i for i in fresh if i["number"] > memory["last_number"]]
        fresh = [i for i in fresh if not SKIP_CATEGORIES & i["tags"]
                 and (i["time"] is None or now - i["time"] < MAX_AGE_DAYS * 86400)]
        if is_new_source:  # بار اول فقط تازه‌ترین خبر، تا یک‌باره ده‌ها پیام نیاید
            fresh = sorted(fresh, key=lambda i: i["time"] or 0, reverse=True)[:1]

        waiting = {k for i in fresh for k in i["keys"]}
        current = [k for i in items for k in i["keys"] if k not in waiting]
        kept = [k for k in old if k not in current][-300:]
        memory["seen"] = kept + list(dict.fromkeys(current))
        queue += [((i["time"] or now, i.get("number", 0)), source, memory, i) for i in fresh]
        print(f"✓ {source['name']}: {len(items)} خبر، {len(fresh)} تازه")

    queue.sort(key=lambda q: q[0])
    sent = 0
    try:
        if first_run:
            report = f"✅ ربات روشن شد. {len(working)} منبع وصل است."
            if broken:
                report += "\n\n⚠️ این‌ها وصل نشدند:\n" + "\n".join(f"• {html.escape(b)}" for b in broken)
            send(report)
        for source, memory, error in long_down:
            send(f"⚠️ {html.escape(source['name'])} بیشتر از {DOWN_ALERT_HOURS} ساعت است جواب نمی‌دهد ({error}).")
            memory["alerted"] = True
        for _, source, memory, item in queue:
            if sent >= MAX_PER_RUN:
                break  # بقیه یادداشت نمی‌شوند، پس اجرای بعدی دوباره پیدایشان می‌کند
            if not seen.intersection(item["keys"]):  # شاید همین الان از منبع دیگری فرستاده شده
                if source["pattern"]:
                    fill_from_page(item, source)
                send(format_item(item, source))
                sent += 1
            seen.update(item["keys"])
            memory["seen"] += item["keys"]
            if source["pattern"]:
                memory["last_number"] = item["number"]
    except Fatal:
        if first_run:  # هیچ چیز را «فرستاده‌شده» حساب نکن تا بعد از رفع مشکل از اول شروع شود
            state.clear()
        raise
    finally:
        if state:
            save_state(state)
    print(f"{sent} خبر فرستاده شد.")


if __name__ == "__main__":
    try:
        main()
    except Fatal as problem:
        sys.exit(f"خطا: {problem}")
