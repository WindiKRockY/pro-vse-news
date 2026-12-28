
import feedparser
import requests
import json
import re
import os
import html

from datetime import datetime, timezone
from urllib.parse import urlparse

# =====================================
# ПРО ВСЕ — NEWS COLLECTOR
# =====================================

MAX_NEWS = 20
OUTPUT_FILE = "news.json"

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

    "Наука та відкриття": [
        "https://www.sciencedaily.com/rss/top/science.xml",
        "https://www.nasa.gov/feed/",
    ],

    "Економіка та бізнес": [
        "https://feeds.bbci.co.uk/news/business/rss.xml",
        "https://www.cnbc.com/id/10001147/device/rss/rss.html",
    ],
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ProVseNewsBot/1.0)"
}

def clean_text(value):
    value = html.unescape(str(value or ""))
    value = re.sub(r"<[^>]+>", "", value)
    return re.sub(r"\s+", " ", value).strip()


def get_image(entry):
    # Фото з media:content або media:thumbnail
    for field in ("media_content", "media_thumbnail"):
        media = entry.get(field, [])
        if isinstance(media, dict):
            media = [media]

        for item in media:
            if item.get("url"):
                return item["url"]

    # Фото з enclosure
    for item in entry.get("enclosures", []):
        if item.get("href"):
            return item["href"]
        if item.get("url"):
            return item["url"]

    # Фото з HTML опису
    content = entry.get("summary", "")
    match = re.search(r'<img[^>]+src=["\']([^"\']+)', content)

    if match:
        return html.unescape(match.group(1))

    return None


def collect_news():
    news = []
    seen = set()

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

                feed = feedparser.parse(response.content)

                for entry in feed.entries[:15]:
                    title = clean_text(entry.get("title"))
                    link = entry.get("link", "").strip()
                    description = clean_text(
                        entry.get("summary", "")
                    )

                    if not title or not link:
                        continue

                    if link in seen:
                        continue

                    seen.add(link)

                    news.append({
                        "category": category,
                        "title": title,
                        "description": description[:700],
                        "link": link,
                        "image": get_image(entry),
                        "source": urlparse(link).netloc,
                        "published": entry.get(
                            "published",
                            entry.get("updated", "")
                        ),
                    })

                print(f"  OK: {feed_url}")

            except Exception as error:
                print(f"  Помилка: {feed_url}")
                print(f"  {error}")

    return news


def save_news(news):
    # Поки що зберігаємо до 20 матеріалів.
    # Надалі тут додамо ШІ-відбір і перевірку повторів.

    selected = news[:MAX_NEWS]

    result = {
        "updated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "total_found": len(news),
        "total_selected": len(selected),
        "news": selected,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(
            result,
            file,
            ensure_ascii=False,
            indent=2
        )

    print("\n============================")
    print(f"Знайдено новин: {len(news)}")
    print(f"Відібрано: {len(selected)}")
    print(f"Збережено у {OUTPUT_FILE}")
    print("============================")

    for item in selected:
        print(f"\n[{item['category']}]")
        print(item["title"])
        print(f"Фото: {item['image'] or 'Немає'}")
        print(item["link"])


if __name__ == "__main__":
    articles = collect_news()
    save_news(articles)
