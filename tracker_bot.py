import datetime
import json
import os
import sqlite3
import statistics
import urllib.parse
import urllib.request

TOKEN = os.environ["9040380851:AAFlZ7gIt-E4qPh0RGEAUWzZP3sis8sB1P8"]
CHAT_ID = os.environ["6141873063"]
DB_PATH = "prices.db"

MIN_PRICE = 28000
MIN_DIFF = 1000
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


def fetch_feed(env_name: str) -> list[dict]:
    feed_url = os.environ.get(env_name, "").strip()
    if not feed_url:
        return []
    with urllib.request.urlopen(feed_url, timeout=20) as resp:
        data = json.loads(resp.read().decode())
    return data if isinstance(data, list) else []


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

    raw = fetch_feed("AVITO_FEED_URL") + fetch_feed("STORES_FEED_URL")
    ads = filter_ads(raw)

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
    last_week = conn.execute("SELECT value FROM meta WHERE key = 'weekly_report'").fetchone()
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
