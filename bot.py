
import os
import json
import html
import hashlib
import argparse
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
CHANNEL_ID = os.environ["CHANNEL_ID"]

API = f"https://api.telegram.org/bot{BOT_TOKEN}"

PENDING_FILE = "pending.json"
STATE_FILE = "bot_state.json"


def load_json(filename, default):
    try:
        with open(filename, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(filename, data):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def telegram(method, data=None):
    response = requests.post(
        f"{API}/{method}",
        json=data or {},
        timeout=30
    )

    try:
        result = response.json()
    except ValueError:
        response.raise_for_status()
        raise RuntimeError("Telegram повернув некоректну відповідь")

    if not result.get("ok"):
        raise RuntimeError(
            f"Telegram API error: {result.get('description')}"
        )

    return result["result"]


def answer_callback(callback_id, text):
    """Відповідає на натискання кнопки без аварійного завершення."""
    try:
        telegram("answerCallbackQuery", {
            "callback_query_id": callback_id,
            "text": text
        })
    except Exception as error:
        print(f"Не вдалося відповісти на callback: {error}")


def make_post(item):
    title = html.escape(item.get("title", ""))
    description = html.escape(item.get("description", ""))

    categories = {
        "Спорт": "#Спорт",
        "Український спорт": "#УкраїнськийСпорт",
        "Технології та ШІ": "#Технології #ШІ",
        "Кіберспорт": "#Кіберспорт"
    }

    hashtag = categories.get(
        item.get("category"),
        "#Новини"
    )

    text = f"<b>{title}</b>"

    if description:
        text += f"\n\n{description}"

    text += f"\n\n{hashtag}"

    return text[:4000]


def send_for_approval():
    news = load_json("news.json", {})
    pending = load_json(PENDING_FILE, {"items": {}})

    if news.get("selected_this_run", 0) <= 0:
        print("Нових новин немає.")
        return

    today_news = news.get("news", [])

    if not today_news:
        return

    item = today_news[-1]
    link = item.get("link", "")

    if not link:
        print("У новини немає посилання.")
        return

    news_id = hashlib.sha256(
        link.encode("utf-8")
    ).hexdigest()[:16]

    if news_id in pending["items"]:
        print("Ця новина вже оброблялася.")
        return

    text = make_post(item)

    keyboard = {
        "inline_keyboard": [[
            {
                "text": "✅ Опублікувати",
                "callback_data": f"approve:{news_id}"
            },
            {
                "text": "❌ Відхилити",
                "callback_data": f"reject:{news_id}"
            }
        ]]
    }

    preview = (
        f"<b>НОВА НОВИНА НА МОДЕРАЦІЮ</b>\n\n"
        f"{text}\n\n"
        f"🔗 <a href=\"{html.escape(link, quote=True)}\">Оригінал</a>"
    )

    image = item.get("image")

    if image:
        try:
            result = telegram("sendPhoto", {
                "chat_id": ADMIN_ID,
                "photo": image,
                "caption": preview[:1000],
                "parse_mode": "HTML",
                "reply_markup": keyboard
            })
        except Exception as error:
            print("Не вдалося надіслати фото:", error)

            result = telegram("sendMessage", {
                "chat_id": ADMIN_ID,
                "text": preview,
                "parse_mode": "HTML",
                "reply_markup": keyboard,
                "disable_web_page_preview": True
            })
    else:
        result = telegram("sendMessage", {
            "chat_id": ADMIN_ID,
            "text": preview,
            "parse_mode": "HTML",
            "reply_markup": keyboard,
            "disable_web_page_preview": True
        })

    pending["items"][news_id] = {
        "item": item,
        "status": "pending",
        "message_id": result["message_id"]
    }

    save_json(PENDING_FILE, pending)

    print("Новину відправлено на модерацію.")


def publish(item):
    text = make_post(item)
    image = item.get("image")

    if image:
        try:
            telegram("sendPhoto", {
                "chat_id": CHANNEL_ID,
                "photo": image,
                "caption": text[:1000],
                "parse_mode": "HTML"
            })

            print("Новину опубліковано з фото.")
            return

        except Exception as error:
            print("Помилка фото, надсилаємо текст:", error)

    telegram("sendMessage", {
        "chat_id": CHANNEL_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    })

    print("Новину опубліковано текстом.")


def remove_buttons(message):
    if not message:
        return

    try:
        telegram("editMessageReplyMarkup", {
            "chat_id": message["chat"]["id"],
            "message_id": message["message_id"],
            "reply_markup": {
                "inline_keyboard": []
            }
        })
    except Exception as error:
        print("Не вдалося прибрати кнопки:", error)


def process_updates():
    state = load_json(STATE_FILE, {"offset": 0})
    pending = load_json(PENDING_FILE, {"items": {}})

    updates = telegram("getUpdates", {
        "offset": state.get("offset", 0),
        "timeout": 0,
        "allowed_updates": ["callback_query"]
    })

    for update in updates:
        update_id = update["update_id"]
        callback = update.get("callback_query")

        if not callback:
            state["offset"] = update_id + 1
            save_json(STATE_FILE, state)
            continue

        callback_id = callback["id"]
        user = callback.get("from", {})
        data = callback.get("data", "")
        message = callback.get("message", {})

        # Перевіряємо адміністратора
        if user.get("id") != ADMIN_ID:
            answer_callback(callback_id, "Немає дозволу.")

            state["offset"] = update_id + 1
            save_json(STATE_FILE, state)
            continue

        try:
            action, news_id = data.split(":", 1)
        except ValueError:
            answer_callback(callback_id, "Невідома команда.")

            state["offset"] = update_id + 1
            save_json(STATE_FILE, state)
            continue

        entry = pending["items"].get(news_id)

        if not entry or entry["status"] != "pending":
            answer_callback(
                callback_id,
                "Цю новину вже оброблено."
            )

            remove_buttons(message)

            state["offset"] = update_id + 1
            save_json(STATE_FILE, state)
            continue

        if action == "approve":
            try:
                publish(entry["item"])

                entry["status"] = "published"
                answer = "Новину опубліковано!"

            except Exception as error:
                print("Помилка публікації:", error)

                answer_callback(
                    callback_id,
                    "Помилка публікації. Спробуй ще раз."
                )
                continue

        elif action == "reject":
            entry["status"] = "rejected"
            answer = "Новину відхилено."

        else:
            answer_callback(callback_id, "Невідома команда.")
            continue

        # Спочатку зберігаємо результат обробки
        save_json(PENDING_FILE, pending)

        state["offset"] = update_id + 1
        save_json(STATE_FILE, state)

        # Потім відповідаємо Telegram
        answer_callback(callback_id, answer)

        # Прибираємо кнопки
        remove_buttons(message)

        print(answer)

    print("Обробку Telegram завершено.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument("--send", action="store_true")
    parser.add_argument("--poll", action="store_true")

    args = parser.parse_args()

    if args.send:
        send_for_approval()

    if args.poll:
        process_updates()
