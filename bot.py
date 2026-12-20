import os
import feedparser
import requests
from bs4 import BeautifulSoup

BOT_TOKEN = os.environ.get("BOT_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")
HISTORY_FILE = "history.txt"

TG_CHANNELS = {
    "🌍 Мировые новости и сводки": ["bbbreaking", "readovkanews", "yurasumy"],
    "✨ Genshin Impact (сливы и коды)": ["vanileaks", "slivu_genshin_impact"],
    "🏰 Silver Palace (новости и коды)": ["Silver_Palace_Info", "SilverPalaceNews"],
}

RSS_FEEDS = {
    "🎮 Новые игры и анонсы": "https://" + "dtf.ru/rss/all",
}

NEWS_KEYWORDS = ["срочно", "главное", "саммит", "переговоры", "удар", "сводка", "поражены", "итоги"]
GAME_KEYWORDS = ["промокод", "код", "слив", "обновление", "баннер", "компенсация", "анонс", "трейлер", "патч", "награды"]

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return set()
    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        return set(line.strip() for line in f)

def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        for item_id in list(history)[-1000:]:
            f.write(item_id + "\n")

def send_telegram(text):
    url = "https://" + "api.telegram.org/bot" + str(BOT_TOKEN) + "/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    requests.post(url, data=payload)

def check_tg_channels(history, new_messages):
    headers = {"User-Agent": "Mozilla/5.0"}
    for category, channels in TG_CHANNELS.items():
        keywords = NEWS_KEYWORDS if "Новости" in category or "новости" in category else GAME_KEYWORDS
        
        for channel in channels:
            url = "https://" + "t.me/s/" + channel
            try:
                resp = requests.get(url, headers=headers, timeout=10)
                soup = BeautifulSoup(resp.text, "html.parser")
                posts = soup.find_all("div", class_="tgme_widget_message_wrap")

                for post in posts[-10:]:
                    link_tag = post.find("a", class_="tgme_widget_message_date")
                    text_tag = post.find("div", class_="tgme_widget_message_text")
                    
                    if not link_tag or not text_tag:
                        continue
                        
                    post_link = link_tag["href"]
                    if post_link in history:
                        continue

                    post_text = text_tag.get_text(separator=" ").strip()
                    if any(word in post_text.lower() for word in keywords):
                        short_text = post_text[:350] + ("..." if len(post_text) > 350 else "")
                        msg = f"<b>{category}</b> (@{channel})\n{short_text}\n<a href='{post_link}'>Читать оригинал</a>"
                        new_messages.append(msg)
                        history.add(post_link)
            except Exception as e:
                print(f"Ошибка при чтении @{channel}: {e}")

def check_rss(history, new_messages):
    for category, url in RSS_FEEDS.items():
        feed = feedparser.parse(url)
        for entry in feed.entries[:15]:
            link = entry.link
            if link in history:
                continue

            title = entry.title
            summary = entry.get("summary", "")
            full_text = f"{title} {summary}".lower()

            if any(word in full_text for word in GAME_KEYWORDS):
                clean_summary = summary.replace("<p>", "").replace("</p>", "")[:150]
                msg = f"<b>{category}</b>\n<a href='{link}'>{title}</a>\n<i>{clean_summary}...</i>"
                new_messages.append(msg)
                history.add(link)

if __name__ == "__main__":
    history = load_history()
    new_messages = []
    
    check_tg_channels(history, new_messages)
    check_rss(history, new_messages)
    
    for msg in new_messages[:15]:
        send_telegram(msg)
        
    save_history(history)
