import aiohttp, asyncio, os
from datetime import datetime, timedelta
from typing import List, Dict
from dotenv import load_dotenv

load_dotenv()

FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY")
FINNHUB_URL = "https://finnhub.io/api/v1/company-news"

MAX_DAYS = 180

IMPORTANT_KEYWORDS = [
    "earnings", "revenue", "profit", "loss", "margin",
    "guidance", "forecast", "outlook",
    "acquisition", "merger", "buyback", "dividend",
    "layoffs", "restructuring",
    "sec", "regulatory", "investigation",
    "debt", "cash flow", "free cash flow"
]

ALLOWED_CATEGORIES = {"company", "earnings", "merger"}

TRUSTED_SOURCES = {
    "Reuters",
    "Bloomberg",
    "Wall Street Journal",
    "CNBC",
    "Financial Times"
}

# ===============================
# FETCH (ASYNC)
# ===============================

async def fetch_finnhub_news(
    session: aiohttp.ClientSession,
    ticker: str
) -> List[Dict]:
    to_date = datetime.utcnow().date()
    from_date = to_date - timedelta(days=MAX_DAYS)

    params = {
        "symbol": ticker,
        "from": from_date.isoformat(),
        "to": to_date.isoformat(),
        "token": FINNHUB_API_KEY
    }

    async with session.get(FINNHUB_URL, params=params, timeout=20) as resp:
        resp.raise_for_status()
        return await resp.json()

# ===============================
# FILTER LAYERS
# ===============================

def filter_by_time(news: List[Dict]) -> List[Dict]:
    cutoff = datetime.utcnow() - timedelta(days=MAX_DAYS)
    return [
        item for item in news
        if datetime.utcfromtimestamp(item["datetime"]) >= cutoff
    ]


def filter_by_category(news: List[Dict]) -> List[Dict]:
    return [
        item for item in news
        if item.get("category") in ALLOWED_CATEGORIES
    ]


def filter_by_keywords(news: List[Dict]) -> List[Dict]:
    filtered = []

    for item in news:
        text = (
            (item.get("headline") or "") + " " +
            (item.get("summary") or "")
        ).lower()

        if any(k in text for k in IMPORTANT_KEYWORDS):
            filtered.append(item)

    return filtered


def filter_by_source(news: List[Dict]) -> List[Dict]:
    return [
        item for item in news
        if item.get("source") in TRUSTED_SOURCES
    ]


def deduplicate(news: List[Dict]) -> List[Dict]:
    seen = set()
    unique = []

    for item in news:
        key = item.get("headline", "").lower().strip()
        if key and key not in seen:
            seen.add(key)
            unique.append(item)

    return unique


def classify_event(item: Dict) -> str:
    text = (
        (item.get("headline") or "") + " " +
        (item.get("summary") or "")
    ).lower()

    if "earnings" in text:
        return "earnings"
    if any(k in text for k in ["acquisition", "merger"]):
        return "m&a"
    if any(k in text for k in ["guidance", "outlook", "forecast"]):
        return "guidance"
    if any(k in text for k in ["sec", "investigation", "regulatory"]):
        return "regulatory"

    return "other"

# ===============================
# PIPELINE (ASYNC)
# ===============================

async def get_filtered_company_events(
    ticker: str,
    *,
    keep_alive_delay: float | None = None
) -> List[Dict]:
    async with aiohttp.ClientSession() as session:
        raw_news = await fetch_finnhub_news(session, ticker)

        # Optional delay to keep websocket alive
        if keep_alive_delay:
            await asyncio.sleep(keep_alive_delay)

    # Filtering pipeline
    news = filter_by_time(raw_news)
    news = filter_by_category(news)
    news = filter_by_keywords(news)
    # news = filter_by_source(news)   # enable if you want stricter filtering
    news = deduplicate(news)

    events = []

    for item in news:
        event_type = classify_event(item)
        if event_type == "other":
            continue

        events.append({
            "date": datetime.utcfromtimestamp(item["datetime"]).strftime("%Y-%m-%d"),
            "headline": item["headline"],
            "summary": item.get("summary"),
        })

    return events

# ===============================
# MANUAL TEST
# ===============================

async def _test():
    events = await get_filtered_company_events(
        "AAPL",
        keep_alive_delay=1.0
    )

    for e in events[:5]:
        print("\n---")
        for k, v in e.items():
            print(f"{k}: {v}")

if __name__ == "__main__":
    asyncio.run(_test())
