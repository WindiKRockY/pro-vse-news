
import feedparser
import requests
import json
import re
import html
import time

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import urlparse

# =====================================
# ПРО ВСЕ — NEWS COLLECTOR V3
# =====================================

MAX_DAILY = 20
MAX_PER_RUN = 1
MAX_AGE_HOURS = 72

HISTORY_FILE = "history.json"
OUTPUT_FILE = "news.json"

TZ = ZoneInfo("Europe/Kyiv")

# Кількість новин на день
QUOTAS = {
    "Спорт": 7,
    "Україна та світ": 5,
    "Технології та ШІ": 5,
    "Кіберспорт": 3,
}

# Джерела новин
SOURCES = {
    "Спорт": [
        "https://www.espn.com/espn/rss/soccer/news",
        "https://www.espn.com/espn/rss/boxing/news",
        "https://www.espn.com/espn/rss/mma/news",
        "https://www.espn.com/espn/rss/tennis/news",
        "https://www.espn.com/espn/rss/nba/news",
    ],

    "Кіберспорт": [
        "https://www.hltv.org/rss/news",
    ],

    "Технології та ШІ": [
        "https://feeds.arstechnica.com/arstechnica/technology-lab",
        "https://www.theverge.com/rss/index.xml",
    ],

    "Україна та світ": [
        "https://www.pravda.com.ua/rss/",
        "https://www.ukrinform.ua/rss",
    ],
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 PRO-VSE-News-Bot/3.0"
}


# =====================================
# ОЧИЩЕННЯ ТЕКСТУ
# =====================================

def clean_text(value):
    value = html.unescape(str(value or ""))
    value = re.sub(r"<[^>]+>", "", value)
    return re.sub(r"\s+", " ", value).strip()


# =====================================
# ПОШУК ФОТОГРАФІЇ
# =====================================

def get_image(entry):

    for field in ("media_content", "media_thumbnail"):

        media = entry.get(field, [])

        if isinstance(media, dict):
            media = [media]

        for item in media:
            if item.get("url"):
                return item["url"]

    for item in entry.get("enclosures", []):

        if item.get("href"):
            return item["href"]

        if item.get("url"):
            return item["url"]

    content = entry.get("summary", "")

    match = re.search(
        r'<img[^>]+src=["\']([^"\']+)',
        content
    )

    if match:
        return html.unescape(match.group(1))

    return None


# =====================================
# ДАТА ПУБЛІКАЦІЇ
# =====================================

def get_published(entry):

    parsed = (
        entry.get("published_parsed")
        or entry.get("updated_parsed")
    )

    if not parsed:
        return None

    return datetime.fromtimestamp(
        time.mktime(parsed),
        tz=TZ
    )


# =====================================
# ІСТОРІЯ НОВИН
# =====================================

def load_history():

    try:

        with open(
            HISTORY_FILE,
            "r",
            encoding="utf-8"
        ) as file:

            history = json.load(file)

            if not isinstance(history, dict):
                raise ValueError("Invalid history")

            return history

    except (FileNotFoundError, json.JSONDecodeError, ValueError):

        return {
            "date": "",
            "counts": {},
            "seen": [],
            "today_news": []
        }


# =====================================
# ЗБІР НОВИН
# =====================================

def collect_news():

    news = []
    seen_now = set()

    now = datetime.now(TZ)

    oldest = now - timedelta(
        hours=MAX_AGE_HOURS
    )

    for category, feeds in SOURCES.items():

        print(f"\nЗбираємо: {category}")

        for feed_url in feeds:

            try:

                response = requests.get(
                    feed_url,
                    headers=HEADERS,
                    timeout=20
                )

                response.raise_for_status()

                feed = feedparser.parse(
                    response.content
                )

                for entry in feed.entries:

                    title = clean_text(
                        entry.get("title")
                    )

                    link = entry.get(
                        "link",
                        ""
                    ).strip()

                    published = get_published(entry)

                    if not title or not link or not published:
                        continue

                    if published < oldest:
                        continue

                    if published > now + timedelta(hours=1):
                        continue

                    if link in seen_now:
                        continue

                    seen_now.add(link)

                    news.append({

                        "category": category,

                        "title": title,

                        "description": clean_text(
                            entry.get("summary", "")
                        )[:700],

                        "link": link,

                        "image": get_image(entry),

                        "source": urlparse(link).netloc,

                        "published": published.isoformat(),

                    })

                print(f"OK: {feed_url}")

            except Exception as error:

                print(f"Помилка: {feed_url}")
                print(error)

    news.sort(
        key=lambda item: item["published"],
        reverse=True
    )

    return news


# =====================================
# ВІДБІР НОВИН
# =====================================

def select_news(candidates, history):

    today = datetime.now(TZ).date().isoformat()

    if history.get("date") != today:

        history = {
            "date": today,
            "counts": {},
            "seen": history.get("seen", []),
            "today_news": []
        }

    counts = history.setdefault(
        "counts",
        {}
    )

    seen = set(
        history.get("seen", [])
    )

    today_news = history.setdefault(
        "today_news",
        []
    )

    # Не перевищуємо денний ліміт
    if len(today_news) >= MAX_DAILY:
        return [], history

    selected = []

    for _ in range(MAX_PER_RUN):

        if len(today_news) >= MAX_DAILY:
            break

        available = [

            item for item in candidates

            if item["link"] not in seen

            and item["category"] in QUOTAS

            and counts.get(
                item["category"],
                0
            ) < QUOTAS[item["category"]]

        ]

        if not available:
            break

        # Спочатку категорії з найменшим
        # заповненням денної квоти.
        available.sort(
            key=lambda item: (

                counts.get(
                    item["category"],
                    0
                ) / QUOTAS[item["category"]],

                -datetime.fromisoformat(
                    item["published"]
                ).timestamp()

            )
        )

        item = available[0]

        selected.append(item)

        today_news.append(item)

        seen.add(item["link"])

        category = item["category"]

        counts[category] = (
            counts.get(category, 0) + 1
        )

    history["seen"] = list(seen)[-1000:]

    return selected, history


# =====================================
# ЗБЕРЕЖЕННЯ РЕЗУЛЬТАТІВ
# =====================================

def save_results(
    selected,
    history,
    candidates_count
):

    with open(
        HISTORY_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            history,
            file,
            ensure_ascii=False,
            indent=2
        )

    result = {

        "updated_at": datetime.now(
            TZ
        ).isoformat(),

        "total_found": candidates_count,

        "total_today": len(
            history.get("today_news", [])
        ),

        "daily_limit": MAX_DAILY,

        "selected_this_run": len(selected),

        "categories": history.get(
            "counts",
            {}
        ),

        "news": history.get(
            "today_news",
            []
        )

    }

    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            result,
            file,
            ensure_ascii=False,
            indent=2
        )

    print("\n============================")

    print(f"Знайдено: {candidates_count}")

    print(f"Відібрано зараз: {len(selected)}")

    print(
        f"Всього сьогодні: {result['total_today']}"
    )

    print("============================")

    for item in selected:

        print(f"\n[{item['category']}]")

        print(item["title"])

        print(
            f"Фото: {item['image'] or 'Немає'}"
        )

        print(item["link"])


# =====================================
# ЗАПУСК
# =====================================

if __name__ == "__main__":

    history = load_history()

    candidates = collect_news()

    selected, history = select_news(
        candidates,
        history
    )

    save_results(
        selected,
        history,
        len(candidates)
    )

