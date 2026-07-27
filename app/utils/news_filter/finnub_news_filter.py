import asyncio
import os
from datetime import datetime, timedelta
from typing import List, Dict, TYPE_CHECKING
from dotenv import load_dotenv

load_dotenv()

if TYPE_CHECKING:
    import aiohttp
_aiohttp = None

def _load_aiohttp():
    global _aiohttp
    if _aiohttp is None:
        try:
            import aiohttp
        except ImportError as e:
            raise RuntimeError(
                "News agent dependencies are not installed. "
                "Install locally with: pip install aiohttp"
            ) from e
        _aiohttp = aiohttp
    return _aiohttp

FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY")
FINNHUB_URL = "https://finnhub.io/api/v1/company-news"

# Selection and ranking controls
MAX_DAYS = 180
MAX_FETCH = 300   # Hard cap on raw articles pulled into the pipeline
TOP_EVENTS = 15   # Final number of events to return

IMPORTANT_KEYWORDS = [
    # Core financials
    "earnings", "revenue", "profit", "loss", "margin",
    "guidance", "forecast", "outlook",
    # Corporate actions / structure
    "acquisition", "merger", "m&a", "buyback", "dividend",
    "capital allocation", "investment", "partnership",
    # Workforce / operations
    "layoffs", "restructuring", "supply chain",
    # Legal / regulatory
    "sec", "regulatory", "regulation", "investigation", "lawsuit",
    # Balance sheet / cash flow
    "debt", "cash flow", "free cash flow",
    # Product and AI
    "product", "ai", "artificial intelligence", "genai", "gen ai",
    # Security / macro
    "cybersecurity", "macro"
]

ALLOWED_CATEGORIES = {"company", "earnings", "merger"}

TRUSTED_SOURCES = {
    # Core tier
    "Reuters",
    "Bloomberg",
    "Wall Street Journal",
    "CNBC",
    "Financial Times",
    "Apple Investor Relations",
    "BusinessWire",
    "Business Wire",
    "Yahoo",
    "Yahoo Finance",
}

SOURCE_SCORES = {
    "reuters": 40,
    "bloomberg": 40,
    "appleinvestorrelations": 50,
    "businesswire": 20,   
    "yahoo": 10,
    "yahoofinance": 10,
}

def _normalize_source(src: str | None) -> str:
    if not src:
        return ""
    s = str(src).strip().lower()
    # collapse spaces and punctuation variants for robust matching
    return "".join(ch for ch in s if ch.isalnum())

def _source_score(src: str | None) -> int:
    key = _normalize_source(src)
    return SOURCE_SCORES.get(key, 0)


# Fetch News
async def fetch_finnhub_news(
    session,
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

# FILTER LAYERS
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


def filter_by_ticker_relevance(news: List[Dict], ticker: str) -> List[Dict]:
    """Keep items explicitly tied to the ticker.

    Heuristics:
    - Exact symbol match (item.symbol)
    - Related symbols list contains ticker (item.related: "AAPL,MSFT")
    - Fallback: ticker mentioned in headline/summary text
    """
    t = (ticker or "").upper().strip()
    if not t:
        return news

    out: List[Dict] = []
    for item in news:
        try:
            if (item.get("symbol") or "").upper() == t:
                out.append(item)
                continue

            related = item.get("related")
            if isinstance(related, str):
                rel = {s.strip().upper() for s in related.split(",") if s.strip()}
                if t in rel:
                    out.append(item)
                    continue

            text = ((item.get("headline") or "") + " " + (item.get("summary") or "")).upper()
            if t and t in text:
                out.append(item)
                continue
        except Exception:
            # Be conservative and drop problematic items
            continue
    return out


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

    # Order matters: most-specific and most-material first
    if "earnings" in text or "results" in text:
        return "earnings"
    if any(k in text for k in ["guidance", "outlook", "forecast"]):
        return "guidance"
    if any(k in text for k in ["acquisition", "merger", "m&a", "takeover", "buyout"]):
        return "m&a"
    if any(k in text for k in ["buyback", "repurchase", "dividend", "special dividend", "capital allocation", "return of capital"]):
        return "capital allocation"
    if any(k in text for k in ["product", "launch", "rollout", "feature", "service"]):
        return "product"
    if any(k in text for k in ["ai", "artificial intelligence", "genai", "gen ai", "llm"]):
        return "ai"
    if any(k in text for k in ["leadership", "ceo", "cfo", "executive", "management", "board"]):
        return "leadership"
    if any(k in text for k in ["lawsuit", "litigation", "class action"]):
        return "lawsuit"
    if any(k in text for k in ["regulation", "regulatory", "sec", "investigation"]):
        return "regulation"
    if any(k in text for k in ["macro", "inflation", "rates", "recession", "gdp"]):
        return "macro"
    if any(k in text for k in ["supply chain", "shortage", "logistics", "inventory"]):
        return "supply chain"
    if any(k in text for k in ["partnership", "alliance", "collaboration"]):
        return "partnership"
    if any(k in text for k in ["investment", "capex", "capital expenditure"]):
        return "investment"
    if any(k in text for k in ["cybersecurity", "breach", "hack", "ransomware", "data leak"]):
        return "cybersecurity"

    return "other"


def _score_item(item: Dict, ticker: str) -> float:
    """Score a news item for importance and relevance.

    Factors:
    - Recency (newer -> higher)
    - Trusted source boost
    - Keyword hits
    - Explicit ticker mention boost
    - Category importance (earnings/merger boost)
    """
    score = 0.0
    now = datetime.utcnow()

    ts = item.get("datetime", 0)
    try:
        dt = datetime.utcfromtimestamp(ts)
        age_days = (now - dt).days
    except Exception:
        age_days = MAX_DAYS

    # Recency within window
    score += max(0, (MAX_DAYS - age_days))

    # Source score
    score += _source_score(item.get("source"))

    # Keywords
    text = ((item.get("headline") or "") + " " + (item.get("summary") or "")).lower()
    kw_hits = sum(1 for k in IMPORTANT_KEYWORDS if k in text)
    score += kw_hits * 10

    # Explicit ticker in text
    if (ticker or "").lower() in text:
        score += 10

    # Category importance (our classifier if present, else finnhub category)
    etype = item.get("_etype")
    # Event weights (requested):
    # earnings +80, m&a +70, CEO change (leadership) +70, regulatory +70, lawsuit +60, product +50, AI +50
    category_boosts = {
        "earnings": 80,
        "m&a": 70,
        "leadership": 70,  # CEO change / exec moves
        "regulation": 70,
        "lawsuit": 60,
        "product": 50,
        "ai": 50,
        # Other categories keep reasonable defaults
        "guidance": 25,
        "capital allocation": 22,
        "buyback": 22,  # fallback, though folded into capital allocation above
        "dividend": 20,
        "partnership": 12,
        "investment": 12,
        "macro": 10,
        "supply chain": 12,
        "cybersecurity": 18,
    }
    if etype in category_boosts:
        score += category_boosts[etype]
    elif item.get("category") in ("earnings", "merger"):
        score += 20

    return score


def rank_news(news: List[Dict], ticker: str) -> List[Dict]:
    return sorted(news, key=lambda x: _score_item(x, ticker), reverse=True)

# ===============================
# PIPELINE (ASYNC)
# ===============================

async def get_filtered_company_events(
    ticker: str,
    *,
    keep_alive_delay: float | None = None
) -> List[Dict]:
    aiohttp = _load_aiohttp()

    async with aiohttp.ClientSession() as session:
        raw_news = await fetch_finnhub_news(session, ticker)

        if keep_alive_delay:
            await asyncio.sleep(keep_alive_delay)

    # Cap raw feed to most recent MAX_FETCH items
    raw_news_sorted = sorted(raw_news, key=lambda x: x.get("datetime", 0), reverse=True)
    news = raw_news_sorted[:MAX_FETCH]

    # Pipeline:
    # Source filter → Ticker relevance → Time window → Financial importance → Dedup → Classify → Rank → Top 15
    news = filter_by_source(news)
    news = filter_by_ticker_relevance(news, ticker)
    news = filter_by_time(news)
    news = filter_by_keywords(news)
    news = deduplicate(news)

    # Keep only classifiable financial/business events
    classified = []
    for item in news:
        et = classify_event(item)
        if et != "other":
            # retain the classification internally for potential use
            item = dict(item)
            item["_etype"] = et
            classified.append(item)

    # Rank and take top events
    ranked = rank_news(classified, ticker)[:TOP_EVENTS]

    events = [{
        "date": datetime.utcfromtimestamp(item["datetime"]).strftime("%Y-%m-%d"),
        "headline": item.get("headline"),
        "summary": item.get("summary"),
    } for item in ranked]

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
