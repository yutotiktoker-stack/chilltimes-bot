import datetime
import json
import os
import sqlite3
import statistics
import urllib.parse
import urllib.request

TOKEN = os.environ["TG_TOKEN"]
CHAT_ID = os.environ["TG_CHAT_ID"]
DB_PATH = "prices.db"

MIN_PRICE = 28000
MIN_DIFF = 1000
MAX_NEW_PER_RUN = 10
STOP_WORDS = (
    "аренда",
    "коробка",
    "геймпад",
    "ремонт",
    "подписка",
    "запчасти",
    "дисковод",
)

def send_tg(text: str) -> None:
    url = "https://" + "api.telegram.org" + f"/bot{TOKEN}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": text}).encode()
    urllib.request.urlopen(url, data=data, timeout=15)

def send_tg_photo(photo_url: str, caption: str) -> None:
    url = "https://" + "api.telegram.org" + f"/bot{TOKEN}/sendPhoto"
    data = urllib.parse.urlencode(
        {"chat_id": CHAT_ID, "photo": photo_url, "caption": caption[:1024]}
    ).encode()
    urllib.request.urlopen(url, data=data, timeout=15)

def init_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ads (
            id TEXT PRIMARY KEY,
            source TEXT,
            title TEXT,
            url TEXT,
            price INTEGER,
            updated_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS history (
            price INTEGER,
            source TEXT,
            recorded_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """
    )
    return conn

def fetch_feed(env_name: str, local_file: str = "") -> list[dict]:
    feed_url = os.environ.get(env_name, "").strip()
    if feed_url:
        with urllib.request.urlopen(feed_url, timeout=20) as resp:
            data = json.loads(resp.read().decode())
        return data if isinstance(data, list) else []
    if local_file and os.path.exists(local_file):
        with open(local_file, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    return []

def filter_ads(ads: list[dict]) -> list[dict]:
    clean = [
        a
        for a in ads
        if int(a["price"]) >= MIN_PRICE
        and not any(w in a["title"].lower() for w in STOP_WORDS)
    ]
    if not clean:
        return []
    median = statistics.median(int(a["price"]) for a in clean)
    floor = median * 0.7
    return [a for a in clean if int(a["price"]) >= floor]

def main() -> None:
    conn = init_db()
    now = datetime.datetime.now(datetime.timezone.utc)
    now_iso = now.isoformat()

    raw = fetch_feed("AVITO_FEED_URL", "avito.json") + fetch_feed(
        "STORES_FEED_URL", "stores.json"
    )
    ads = filter_ads(raw)
    sent_new = 0

    for ad in ads:
        ad_id = str(ad["id"])
        price = int(ad["price"])
        row = conn.execute("SELECT price FROM ads WHERE id = ?", (ad_id,)).fetchone()
        conn.execute(
            "INSERT INTO history (price, source, recorded_at) VALUES (?, ?, ?)",
            (price, ad["source"], now_iso),
        )
        if row is None:
            conn.execute(
                "INSERT INTO ads VALUES (?, ?, ?, ?, ?, ?)",
                (ad_id, ad["source"], ad["title"], ad["url"], price, now_iso),
            )
            if sent_new < MAX_NEW_PER_RUN:
                text = (
                    f"{ad['source']}: {ad['title']}\n"
                    f"Цена: {price:,} ₽\n"
                    f"Где: {ad.get('location', 'не указано')}\n"
                    f"Описание: {ad.get('description', 'без описания')[:400]}\n"
                    f"{ad['url']}"
                )
                if ad.get("image"):
                    try:
                        send_tg_photo(ad["image"], text)
                    except Exception:
                        send_tg(text)
                else:
                    send_tg(text)
                sent_new += 1
            continue

        old_price = row[0]
        diff = price - old_price
        if abs(diff) >= MIN_DIFF:
            word = "подорожала" if diff > 0 else "подешевела"
            send_tg(
                f"{ad['source']}: PS5 без дисковода {word}\n"
                f"{ad['title']}\n"
                f"Было: {old_price:,} ₽ -> Стало: {price:,} ₽ ({diff:+,} ₽)\n"
                f"{ad['url']}"
            )
            conn.execute(
                "UPDATE ads SET price = ?, updated_at = ? WHERE id = ?",
                (price, now_iso, ad_id),
            )

    week_key = now.strftime("%G-W%V")
    last_week = conn.execute(
        "SELECT value FROM meta WHERE key = 'weekly_report'"
    ).fetchone()
    if now.weekday() == 6 and (last_week is None or last_week[0] != week_key):
        since = (now - datetime.timedelta(days=7)).isoformat()
        prices = [
            r[0]
            for r in conn.execute(
                "SELECT price FROM history WHERE recorded_at >= ?", (since,)
            ).fetchall()
        ]
        if prices:
            med = round(statistics.median(prices))
            send_tg(
                f"Недельная сводка PS5 без дисковода (край + магазины)\n"
                f"Рыночная медиана: {med:,} ₽\n"
                f"Минимум: {min(prices):,} ₽ | Максимум: {max(prices):,} ₽\n"
                f"Замеров: {len(prices)}"
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta VALUES ('weekly_report', ?)",
                (week_key,),
            )

    conn.commit()
    conn.close()

if __name__ == "__main__":
    main()
