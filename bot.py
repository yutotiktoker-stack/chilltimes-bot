from datetime import datetime, timezone
import os
import re
import feedparser
import requests
from bs4 import BeautifulSoup

BOT_TOKEN = os.environ.get("BOT_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")
HISTORY_FILE = "history.txt"
SEEN_FILE = "seen_texts.txt"
WEEKLY_FILE = "weekly.txt"

TG_CHANNELS = {
    "🌍 Новости и сводки": [
        "osvedomitell_alex",
        "bbbreaking",
        "ostorozhno_novosti",
        "bazabazon",
    ],
    "🏰 Silver Palace": ["Silver_Palace_Info", "SilverPalaceNews"],
}

RSS_FEEDS = {
    "🎮 Новые игры и анонсы": "https://" + "dtf.ru/rss/all",
}

NEWS_KEYWORDS = [
    "срочно",
    "главное",
    "саммит",
    "переговоры",
    "санкц",
    "закон",
    "суд",
    "экономик",
    "инфраструктур",
    "итоги",
    "сводка",
]
GAME_KEYWORDS = [
    "silver palace",
    "промокод",
    "код",
    "обновление",
    "баннер",
    "компенсация",
    "анонс",
    "трейлер",
    "патч",
]


def tokenize(text):
  words = re.findall(r"[а-яёa-z0-9]{4,}", text.lower())
  return set(words)


def is_similar(text, seen_sets):
  words = tokenize(text)
  if len(words) < 4:
    return False
  for old in seen_sets:
    overlap = len(words & old) / min(len(words), len(old))
    if overlap >= 0.45:
      return True
  return False


def load_lines(path):
  if not os.path.exists(path):
    return []
  with open(path, "r", encoding="utf-8") as f:
    return [line.strip() for line in f if line.strip()]


def save_lines(path, lines, limit=500):
  with open(path, "w", encoding="utf-8") as f:
    for line in lines[-limit:]:
      f.write(line + "\n")


def send_telegram(text):
  url = "https://" + "api.telegram.org/bot" + str(BOT_TOKEN) + "/sendMessage"
  payload = {
      "chat_id": CHAT_ID,
      "text": text,
      "parse_mode": "HTML",
      "disable_web_page_preview": True,
  }
  requests.post(url, data=payload, timeout=15)


def check_tg_channels(history, seen_lines, seen_sets, weekly_lines, outgoing):
  headers = {"User-Agent": "Mozilla/5.0"}
  for category, channels in TG_CHANNELS.items():
    is_news = "Новости" in category
    keywords = NEWS_KEYWORDS if is_news else GAME_KEYWORDS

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

          post_text = " ".join(text_tag.get_text(separator=" ").split())
          if not any(word in post_text.lower() for word in keywords):
            continue
          if is_similar(post_text, seen_sets):
            history.add(post_link)
            continue

          short_text = post_text[:280] + (
              "..." if len(post_text) > 280 else ""
          )
          msg = (
              f"<b>{category}</b> (@{channel})\n{short_text}\n<a"
              f" href='{post_link}'>Читать оригинал</a>"
          )
          outgoing.append(msg)
          history.add(post_link)
          words = sorted(tokenize(post_text))[:25]
          if words:
            seen_lines.append(" ".join(words))
            seen_sets.append(set(words))
          if is_news:
            headline = post_text[:110].replace("<", "").replace(">", "")
            weekly_lines.append(f"• <a href='{post_link}'>{headline}...</a>")
      except Exception as e:
        print(f"Ошибка при чтении @{channel}: {e}")


def check_rss(history, seen_lines, seen_sets, outgoing):
  for category, url in RSS_FEEDS.items():
    feed = feedparser.parse(url)
    for entry in feed.entries[:15]:
      link = entry.link
      if link in history:
        continue

      title = entry.title
      summary = entry.get("summary", "")
      full_text = f"{title} {summary}"
      if not any(word in full_text.lower() for word in GAME_KEYWORDS):
        continue
      if is_similar(full_text, seen_sets):
        history.add(link)
        continue

      clean_summary = summary.replace("<p>", "").replace("</p>", "")[:150]
      msg = (
          f"<b>{category}</b>\n<a"
          f" href='{link}'>{title}</a>\n<i>{clean_summary}...</i>"
      )
      outgoing.append(msg)
      history.add(link)
      words = sorted(tokenize(full_text))[:25]
      if words:
        seen_lines.append(" ".join(words))
        seen_sets.append(set(words))


def maybe_send_weekly(weekly_lines):
  now = datetime.now(timezone.utc)
  marker = f"SENT:{now.strftime('%Y-%W')}"
  if now.weekday() != 6 or now.hour < 17 or marker in weekly_lines:
    return weekly_lines

  items = [line for line in weekly_lines if line.startswith("• ")][-12:]
  if items:
    digest = "<b>🗞 Краткие итоги недели</b>\n\n" + "\n".join(items)
    send_telegram(digest)
  return [marker]


if __name__ == "__main__":
  history_list = load_lines(HISTORY_FILE)
  history = set(history_list)
  seen_lines = load_lines(SEEN_FILE)
  seen_sets = [set(line.split()) for line in seen_lines]
  weekly_lines = load_lines(WEEKLY_FILE)
  outgoing = []

  check_tg_channels(history, seen_lines, seen_sets, weekly_lines, outgoing)
  check_rss(history, seen_lines, seen_sets, outgoing)

  for msg in outgoing[:12]:
    send_telegram(msg)

  weekly_lines = maybe_send_weekly(weekly_lines)

  save_lines(HISTORY_FILE, list(history), limit=1000)
  save_lines(SEEN_FILE, seen_lines, limit=250)
  save_lines(WEEKLY_FILE, weekly_lines, limit=200)
