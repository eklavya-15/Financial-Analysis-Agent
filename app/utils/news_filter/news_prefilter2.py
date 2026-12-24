"""Recall-oriented company news prefilter for the existing JEV pipeline.

Deterministic only: no LLM, embedding API or new dependencies. Fetches Finnhub
company news, validates and ranks candidates, conservatively clusters coverage,
then allocates a bounded classification budget across relevance channels.
Preserves the existing public entry points and JEV-compatible article fields.
"""
from __future__ import annotations

import asyncio
import math
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import aiohttp
from dotenv import load_dotenv

load_dotenv()

FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY")
FINNHUB_URL = "https://finnhub.io/api/v1/company-news"
WINDOW_DAYS = 180  # preserve the uploaded version's default
RECENT_DAYS = 7
MAX_FETCH = 400
MAX_CLUSTERS_TO_JEV = 40
MAX_CLUSTERS_PER_DAY = 12
SUMMARY_MAX_CHARS = 800
REQUEST_TIMEOUT_SECONDS = 20
FETCH_RETRIES = 2

# Conservative pre-JEV matching; tune on labelled news, not on one company.
CLUSTER_JACCARD = 0.72
CLUSTER_CONTAINMENT = 0.90
CLUSTER_MIN_SHARED = 4
CLUSTER_DAY_WINDOW = 3
EXACT_DAY_WINDOW = 2
SOFT_JUNK_PENALTY = 0.30
ROUNDUP_PENALTY = 0.18
CHANNEL_WEIGHTS = {
    "direct": 0.80,
    "indirect": 0.15,
    "sector": 0.05,
}
SOURCE_WEIGHTS = {
    "reuters": 1.0, "bloomberg": 1.0, "wallstreetjournal": 0.90,
    "financialtimes": 0.90, "cnbc": 0.80, "barrons": 0.75,
    "marketwatch": 0.60, "businesswire": 0.55, "prnewswire": 0.55,
    "globenewswire": 0.55, "seekingalpha": 0.45, "yahoo": 0.40,
    "yahoofinance": 0.40,
}
DEFAULT_SOURCE_WEIGHT = 0.30
BLOCKED_SOURCES: Set[str] = set()

DEFAULT_ALIASES: Dict[str, List[str]] = {
    "META": ["meta platforms", "zuckerberg", "facebook", "instagram", "whatsapp",
             "llama", "reality labs", "meta ai", "muse ai", "muse assistant",
             "meta superintelligence", "mark zuckerberg"],
    "AAPL": ["tim cook", "iphone", "ipad", "macbook", "app store", "apple inc"],
    "MSFT": ["satya nadella", "azure", "microsoft", "copilot", "github"],
    "GOOG": ["google", "sundar pichai", "alphabet", "youtube", "waymo", "gemini"],
    "GOOGL": ["google", "sundar pichai", "alphabet", "youtube", "waymo", "gemini"],
    "AMZN": ["amazon", "andy jassy", "aws", "amazon web services", "prime video"],
    "NVDA": ["nvidia", "jensen huang", "cuda", "blackwell"],
    "TSLA": ["tesla", "elon musk", "cybertruck", "robotaxi"],
}
# Ambiguous product/ordinary words need additional context, not just a boundary.
AMBIGUOUS_ALIASES = {
    "llama": ("ai", "model", "language model", "open source", "meta", "inference", "llm"),
    "gemini": ("ai", "model", "google", "alphabet", "chatbot", "llm"),
    "apple": ("iphone", "ipad", "macbook", "tim cook", "stock", "shares", "earnings", "technology", "app store", "apple inc"),
    "amazon": ("aws", "ecommerce", "e-commerce", "retail", "cloud", "stock", "shares", "earnings", "andy jassy", "prime"),
    "alphabet": ("google", "youtube", "search", "earnings", "shares", "stock", "waymo", "ai"),
    "blackwell": ("nvidia", "gpu", "chip", "semiconductor", "ai"),
    "copilot": ("microsoft", "github", "azure", "ai", "software"),
    "azure": ("microsoft", "cloud", "software", "data center"),
    "meta": ("ai", "facebook", "instagram", "whatsapp", "stock", "shares", "earnings", "platforms", "advertising", "data center", "antitrust"),
}
# These are contextual retrieval hints, NOT classifications or claims of impact.
SECTOR_TERMS: Dict[str, Tuple[str, ...]] = {
    "META": ("digital advertising", "social media", "online advertising", "ad targeting",
             "online safety", "data center", "datacenter", "ai infrastructure",
             "ai agents", "artificial intelligence", "frontier model", "ai regulation",
             "app messaging", "social media platforms", "ai capex"),
    "AAPL": ("smartphone", "app store regulation", "consumer electronics", "mobile devices", "chip supply", "smartphone shipments"),
    "MSFT": ("cloud computing", "enterprise software", "ai infrastructure", "data center", "cybersecurity"),
    "GOOG": ("digital advertising", "online advertising", "search engines", "ai infrastructure", "cloud computing", "search advertising"),
    "GOOGL": ("digital advertising", "online advertising", "search engines", "ai infrastructure", "cloud computing", "search advertising"),
    "AMZN": ("cloud computing", "ecommerce", "e-commerce", "online retail", "logistics", "warehouse automation"),
    "NVDA": ("semiconductor", "gpu", "ai accelerator", "chip export", "ai infrastructure", "data center"),
    "TSLA": ("electric vehicles", "ev sales", "autonomous driving", "battery supply", "charging infrastructure", "robotaxi"),
}
PEER_TERMS: Dict[str, Tuple[str, ...]] = {
    "META": ("alphabet", "google", "tiktok", "snapchat", "anthropic", "openai", "microsoft", "nvidia"),
    "AAPL": ("samsung", "google", "qualcomm"),
    "MSFT": ("amazon", "aws", "google", "openai", "oracle"),
    "GOOG": ("meta", "microsoft", "openai", "amazon"),
    "GOOGL": ("meta", "microsoft", "openai", "amazon"),
    "AMZN": ("microsoft", "google", "walmart", "alibaba"),
    "NVDA": ("amd", "broadcom", "intel", "tsmc"),
    "TSLA": ("byd", "ford", "rivian", "general motors"),
}
FINANCIAL_TERMS = (
    "earnings", "revenue", "profit", "margin", "cash flow", "capex",
    "capital expenditure", "investment", "invested", "funding", "financing",
    "debt", "bond", "bonds", "guidance", "growth", "cost", "settlement",
    "lawsuit", "regulation", "regulators", "antitrust", "court", "fine",
    "penalty", "partnership", "acquisition", "merger", "layoffs", "supply",
    "capacity", "lease", "contract", "pricing", "tariffs", "export restrictions",
    "rules", "rules on", "approves", "approval", "launch", "launches",
    "users", "sales", "spending", "credit", "demand", "outlook",
)
# Only high-confidence generic marketing prompts are hard exclusions.
HARD_JUNK_PATTERNS = (
    "sign up for our newsletter",
    "subscribe to our newsletter",
    "if you had invested",
    "if you had bought",
    "how much would you have",
    "here's how much",
)
SOFT_JUNK_PATTERNS = (
    "bull of the day", "bear of the day", "stock of the day", "buy of the day",
    "pick of the day", "top stock pick", "stocks to watch", "stocks to buy",
    "stocks to sell", "best stocks to", "motley fool", "zacks rank",
    "should you buy", "should you sell", "is it too late to buy",
    "trending stock", "price prediction",
)
JUNK_PATTERNS = list(HARD_JUNK_PATTERNS)  # compatibility
ROUNDUP_PATTERNS = (
    "magnificent seven", "mag 7", "stocks making the biggest moves",
    "stocks moving", "biggest movers", "premarket movers", "after-hours movers",
    "what to watch", "market snapshot", "market wrap", "market recap",
)
STOPWORDS = frozenset("""a an and are as at be but by for from has have he her his
how in into is it its just more most of on or our out over than that the their
them there these they this to up was were what when which who why will with
would you your after amid says said new now could may might inc corp corporation
plc ltd co company stock stocks shares share report reports reportedly here
heres today week year about all also""".split())  # keep negation and action terms
_WS = re.compile(r"\s+")
_NON_ALNUM = re.compile(r"[^\w\s$€£%.]", re.UNICODE)
_NUMBER = re.compile(r"\d")
_AMOUNT = re.compile(
    r"(?<!\w)(?P<currency>[$€£])?\s*(?P<value>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>trillion|billion|million|thousand|tn|bn|[tbmk]|%|bps)(?!\w)",
    re.I,
)
# Opposing directions and stages must not be merged simply because they share a topic.
_ACTION_GROUPS = (
    (("raise", "raises", "raised", "increase", "increases", "increased", "hike", "boost", "upgraded"),
     ("lower", "lowers", "lowered", "cut", "cuts", "reduce", "reduces", "reduced", "downgraded")),
    (("approve", "approves", "approved", "greenlight", "greenlights", "cleared"),
     ("block", "blocks", "blocked", "reject", "rejects", "rejected", "denies", "denied")),
    (("complete", "completes", "completed", "closes", "closed", "finalizes"),
     ("plans", "proposes", "proposed", "seeks", "considers", "potential")),
)

def normalize_source(source: Optional[str]) -> str:
    return "".join(ch for ch in str(source or "").strip().lower() if ch.isalnum())


def normalize_text(text: Optional[str]) -> str:
    return _WS.sub(" ", str(text or "").lower()).strip()


def normalize_headline(headline: Optional[str]) -> str:
    # Replace punctuation with spaces to avoid concatenating words.
    return _WS.sub(" ", _NON_ALNUM.sub(" ", normalize_text(headline))).strip()


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def headline_tokens(headline: Optional[str]) -> frozenset:
    return frozenset(
        _stem(word) for raw in normalize_headline(headline).split()
        if (word := raw.strip(".")) and word not in STOPWORDS
        and (len(word) > 2 or any(c.isdigit() for c in word))
    )


@lru_cache(maxsize=4096)
def _term_pattern(term: str) -> re.Pattern:
    return re.compile(rf"(?<!\w){re.escape(term.strip().lower())}(?!\w)")


def has_term(normalized_text: str, term: str) -> bool:
    return bool(term and normalized_text and _term_pattern(term).search(normalized_text))


def has_any(normalized_text: str, terms: Iterable[str]) -> bool:
    return any(has_term(normalized_text, term) for term in terms)


def has_any_substring(text: str, patterns: Iterable[str]) -> bool:
    return any(pattern in text for pattern in patterns)


@dataclass
class Article:
    raw: Dict
    headline: str
    summary: str
    source: str
    source_key: str
    url: Optional[str]
    published: datetime
    text: str
    headline_norm: str
    tokens: frozenset
    mention: str = "none"
    score: float = 0.0
    cluster_members: List["Article"] = field(default_factory=list)
    channel: str = "direct"
    soft_junk: bool = False
    roundup: bool = False
    financial_hits: int = 0
    relevance_reason: str = ""

    @property
    def age_days(self) -> float:
        return max(0.0, (datetime.now(timezone.utc) - self.published).total_seconds() / 86400)

    @property
    def cluster_size(self) -> int:
        return 1 + len(self.cluster_members)


def _to_article(item: Dict) -> Optional[Article]:
    if not isinstance(item, dict):
        return None
    headline = item.get("headline")
    if not isinstance(headline, str) or not headline.strip():
        return None
    headline = headline.strip()
    try:
        timestamp = item["datetime"]
        if isinstance(timestamp, bool):
            return None
        timestamp = float(timestamp)
        if not math.isfinite(timestamp):
            return None
        published = datetime.fromtimestamp(timestamp, tz=timezone.utc)
    except (KeyError, TypeError, ValueError, OSError, OverflowError):
        return None
    summary = str(item.get("summary") or "").strip()
    source = str(item.get("source") or "").strip()
    return Article(
        raw=item, headline=headline, summary=summary, source=source,
        source_key=normalize_source(source), url=item.get("url") if isinstance(item.get("url"), str) else None,
        published=published, text=normalize_text(f"{headline} {summary}"),
        headline_norm=normalize_headline(headline), tokens=headline_tokens(headline),
    )


def parse_articles(raw_news: Sequence[Dict]) -> List[Article]:
    return [article for item in raw_news if (article := _to_article(item)) is not None]


def filter_by_time(articles: List[Article], days: int = WINDOW_DAYS,
                   *, now: Optional[datetime] = None) -> List[Article]:
    reference = now or datetime.now(timezone.utc)
    cutoff = reference - timedelta(days=days)
    return [a for a in articles if cutoff <= a.published <= reference]


def filter_by_source(articles: List[Article]) -> List[Article]:
    return [a for a in articles if a.source_key not in BLOCKED_SOURCES]


def filter_junk(articles: List[Article]) -> List[Article]:
    kept = []
    for a in articles:
        if has_any_substring(a.headline_norm, HARD_JUNK_PATTERNS):
            continue
        a.soft_junk = has_any_substring(a.headline_norm, SOFT_JUNK_PATTERNS)
        kept.append(a)
    return kept


def build_name_variants(ticker: str, company_name: Optional[str],
                        aliases: Sequence[str] = ()) -> List[str]:
    variants = [ticker, company_name or "", *DEFAULT_ALIASES.get(ticker.upper().strip(), []), *aliases]
    return sorted({v.strip().lower() for v in variants if isinstance(v, str) and v.strip()})


def _match_variant(text: str, full_text: str, term: str, *, raw_text: str = "") -> bool:
    if not has_term(text, term):
        return False
    context = AMBIGUOUS_ALIASES.get(term)
    # Preserve explicit ticker / named-company spelling for META, while guarding
    # lower-case generic "meta" and ambiguous product terms like "llama".
    if term == "meta" and re.search(r"(?<!\w)(?:META|Meta)(?!\w)", raw_text):
        return True
    return context is None or has_any(full_text, context)


def detect_mention(article: Article, variants: Sequence[str]) -> str:
    for name, raw in (("headline", article.headline), ("summary", article.summary)):
        if any(_match_variant(normalize_text(raw), article.text, term, raw_text=raw) for term in variants):
            return name
    return "none"


def _related_to(article: Article, ticker: str) -> bool:
    raw = str(article.raw.get("related") or "")
    return ticker.upper() in {t.upper() for t in re.split(r"[,;\s]+", raw) if t}


def filter_by_relevance(articles: List[Article], ticker: str,
                        company_name: Optional[str] = None, aliases: Sequence[str] = (),
                        *, sector_terms: Sequence[str] = (), peer_terms: Sequence[str] = ()) -> List[Article]:
    variants = build_name_variants(ticker, company_name, aliases)
    sectors = (*SECTOR_TERMS.get(ticker.upper(), ()), *sector_terms)
    peers = (*PEER_TERMS.get(ticker.upper(), ()), *peer_terms)
    kept = []
    for article in articles:
        article.mention = detect_mention(article, variants)
        article.financial_hits = sum(has_term(article.text, term) for term in FINANCIAL_TERMS)
        sector_match = has_any(article.text, sectors)
        peer_match = has_any(article.text, peers)
        if article.mention != "none":
            article.channel = "direct"
            article.relevance_reason = f"company_{article.mention}_mention"
        elif peer_match and (sector_match or article.financial_hits > 0):
            article.channel = "indirect"
            article.relevance_reason = "peer_and_business_signal"
        elif sector_match and article.financial_hits > 0:
            article.channel = "sector"
            article.relevance_reason = "sector_and_business_signal"
        elif _related_to(article, ticker) and sector_match and article.financial_hits >= 2:
            # Finnhub's related field is weak; use only as a budget-limited fallback.
            article.channel = "indirect"
            article.relevance_reason = "provider_tag_and_multiple_business_signals"
        else:
            continue
        kept.append(article)
    return kept


def filter_roundups(articles: List[Article]) -> List[Article]:
    # A roundup can contain material guidance; mark, don't delete.
    for a in articles:
        a.roundup = has_any_substring(a.headline_norm, ROUNDUP_PATTERNS)
    return articles


def _source_weight(article: Article) -> float:
    return SOURCE_WEIGHTS.get(article.source_key, DEFAULT_SOURCE_WEIGHT)


def score_article(article: Article, *, window_days: int = WINDOW_DAYS,
                  now: Optional[datetime] = None) -> float:
    age = max(0.0, ((now or datetime.now(timezone.utc)) - article.published).total_seconds() / 86400)
    # 30-day decay even for a 180-day retrieval window, plus a window-relative component.
    recency = 0.65 * 2 ** (-age / 30) + 0.35 * max(0.0, 1 - age / max(window_days, 1))
    mention = {"headline": 0.45, "summary": 0.15}.get(article.mention, 0.0)
    concrete = 0.08 if _NUMBER.search(article.headline) else 0.0
    financial_hint = min(article.financial_hits, 4) * 0.10
    summary_bonus = min(len(article.summary), 400) / 400 * 0.10
    return (
        recency + (0.20 if age <= RECENT_DAYS else 0.0) + _source_weight(article) * 0.45
        + mention + concrete + financial_hint + summary_bonus
        - (SOFT_JUNK_PENALTY if article.soft_junk else 0.0)
        - (ROUNDUP_PENALTY if article.roundup and article.mention != "headline" else 0.0)
    )


def attach_scores(articles: List[Article], *, window_days: int = WINDOW_DAYS,
                  now: Optional[datetime] = None) -> List[Article]:
    for a in articles:
        a.score = score_article(a, window_days=window_days, now=now)
    return sorted(articles, key=lambda a: (a.score, a.published, a.headline), reverse=True)


def _amounts(headline: str) -> dict[str, set[float]]:
    result: dict[str, set[float]] = {}
    units = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6,
             "b": 1e9, "bn": 1e9, "billion": 1e9, "t": 1e12, "tn": 1e12, "trillion": 1e12}
    for match in _AMOUNT.finditer(headline):
        unit = match["unit"].lower()
        value = float(match["value"].replace(",", ""))
        if unit in ("%", "bps"):
            key = unit
        else:
            key = match["currency"] or "scaled_amount"
            value *= units[unit]
        result.setdefault(key, set()).add(round(value, 4))
    return result


def _event_conflict(a: Article, b: Article) -> bool:
    amounts_a, amounts_b = _amounts(a.headline), _amounts(b.headline)
    if any(amounts_a[k] != amounts_b[k] for k in amounts_a.keys() & amounts_b.keys()):
        return True
    for positive, negative in _ACTION_GROUPS:
        if ((has_any(a.headline_norm, positive) and has_any(b.headline_norm, negative))
                or (has_any(b.headline_norm, positive) and has_any(a.headline_norm, negative))):
            return True
    # Explicit negation difference can change an event's meaning.
    return has_any(a.headline_norm, ("not", "never", "no")) != has_any(b.headline_norm, ("not", "never", "no"))


def _flatten(article: Article) -> List[Article]:
    # All members are maintained flat; no recursive cluster loss.
    return [article, *article.cluster_members]


def dedupe_exact(articles: List[Article]) -> List[Article]:
    groups: dict[str, list[Article]] = {}
    for a in articles:
        groups.setdefault(a.headline_norm or a.headline, []).append(a)
    kept = []
    for group in groups.values():
        buckets: list[list[Article]] = []
        for a in sorted(group, key=lambda item: item.published):
            # Anchor the window to first item, not previous item (no date chaining).
            if buckets and (a.published - buckets[-1][0].published).total_seconds() <= EXACT_DAY_WINDOW * 86400:
                buckets[-1].append(a)
            else:
                buckets.append([a])
        for bucket in buckets:
            rep = max(bucket, key=lambda a: (a.score, _source_weight(a), len(a.summary), a.published))
            rep.cluster_members.extend(member for a in bucket if a is not rep for member in _flatten(a))
            kept.append(rep)
    return kept


def _similarity(a: frozenset, b: frozenset) -> Tuple[float, float, int]:
    if not a or not b:
        return 0.0, 0.0, 0
    shared = len(a & b)
    return shared / len(a | b), shared / min(len(a), len(b)), shared


def _same_story(a: Article, b: Article) -> bool:
    if abs((a.published - b.published).total_seconds()) > CLUSTER_DAY_WINDOW * 86400:
        return False
    if _event_conflict(a, b):
        return False
    jaccard, containment, shared = _similarity(a.tokens, b.tokens)
    if shared < CLUSTER_MIN_SHARED:
        return False
    # Containment alone is unsafe unless the evidence also shares substantial vocabulary.
    return jaccard >= CLUSTER_JACCARD or (containment >= CLUSTER_CONTAINMENT and jaccard >= 0.60)


def _compatible_pair(a: Article, b: Article) -> bool:
    if abs((a.published - b.published).total_seconds()) > CLUSTER_DAY_WINDOW * 86400:
        return False
    return not _event_conflict(a, b) and (
        a.headline_norm == b.headline_norm or _same_story(a, b)
    )


def cluster_stories(ranked: List[Article]) -> List[Article]:
    reps: List[Article] = []
    for a in ranked:
        # Complete-link matching avoids transitive A~B~C story drift.
        for rep in reps:
            if all(_compatible_pair(x, y) for x in _flatten(rep) for y in _flatten(a)):
                rep.cluster_members.extend(_flatten(a))
                break
        else:
            reps.append(a)
    return reps


def boost_by_coverage(representatives: List[Article]) -> List[Article]:
    for rep in representatives:
        distinct_sources = {m.source_key for m in _flatten(rep) if m.source_key}
        # Source names are proxies for independent coverage, not proof.
        rep.score += 0.15 * min(math.log2(max(len(distinct_sources), 1)), 3) / 3
    return sorted(representatives, key=lambda a: (a.score, a.published, a.headline), reverse=True)


def cap_per_day(representatives: List[Article], per_day: int = MAX_CLUSTERS_PER_DAY) -> List[Article]:
    counts: dict[str, int] = {}
    kept = []
    for rep in representatives:
        day = rep.published.date().isoformat()
        if counts.get(day, 0) < per_day:
            kept.append(rep)
            counts[day] = counts.get(day, 0) + 1
    return kept


def apply_budget(representatives: List[Article], limit: int = MAX_CLUSTERS_TO_JEV) -> List[Article]:
    """Channel quotas + soft daily cap; unused quota is redistributed."""
    if limit <= 0:
        return []
    direct = round(limit * CHANNEL_WEIGHTS["direct"])
    indirect = min(limit - direct, round(limit * CHANNEL_WEIGHTS["indirect"]))
    quotas = {"direct": direct, "indirect": indirect, "sector": limit - direct - indirect}
    selected: List[Article] = []
    seen: set[int] = set()
    days: dict[str, int] = {}

    def take(article: Article, enforce_daily: bool = True) -> bool:
        day = article.published.date().isoformat()
        if id(article) in seen or len(selected) >= limit:
            return False
        if enforce_daily and days.get(day, 0) >= MAX_CLUSTERS_PER_DAY:
            return False
        selected.append(article)
        seen.add(id(article))
        days[day] = days.get(day, 0) + 1
        return True

    for channel, quota in quotas.items():
        count = 0
        for article in representatives:
            if count >= quota:
                break
            if article.channel == channel and take(article):
                count += 1
    # Reserve channel slots even on a concentrated breaking-news day.
    for channel, quota in quotas.items():
        count = sum(a.channel == channel for a in selected)
        for article in representatives:
            if count >= quota:
                break
            if article.channel == channel and take(article, enforce_daily=False):
                count += 1
    for article in representatives:  # fill unused quotas in rank order
        take(article)
    for article in representatives:  # soft daily cap, only if budget not full
        take(article, enforce_daily=False)
    return sorted(selected, key=lambda a: (a.score, a.published, a.headline), reverse=True)


@dataclass
class PrefilterResult:
    ticker: str
    company_name: Optional[str]
    generated_at: str
    window_days: int
    clusters: List[Article]
    stats: Dict[str, int]


def prefilter_articles(raw_news: Sequence[Dict], ticker: str, company_name: Optional[str] = None,
                       *, aliases: Sequence[str] = (), window_days: int = WINDOW_DAYS,
                       max_clusters: int = MAX_CLUSTERS_TO_JEV,
                       sector_terms: Sequence[str] = (), peer_terms: Sequence[str] = (),
                       now: Optional[datetime] = None) -> PrefilterResult:
    ticker = ticker.upper().strip()
    if not ticker or window_days <= 0 or max_clusters < 0:
        raise ValueError("ticker and positive window_days are required; max_clusters cannot be negative")
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    stats: Dict[str, int] = {"raw": len(raw_news)}
    articles = parse_articles(raw_news)
    stats["parsed"] = len(articles)
    stats["invalid"] = len(raw_news) - len(articles)
    articles = filter_by_time(articles, window_days, now=reference)
    stats["in_window"] = len(articles)
    articles = filter_by_source(articles)
    stats["source_ok"] = len(articles)
    articles = filter_junk(articles)
    stats["not_junk"] = len(articles)
    articles = filter_by_relevance(articles, ticker, company_name, aliases,
                                  sector_terms=sector_terms, peer_terms=peer_terms)
    stats["mentions_company"] = sum(a.channel == "direct" for a in articles)
    stats["relevant_candidates"] = len(articles)
    articles = filter_roundups(articles)
    stats["not_roundup"] = sum(not a.roundup for a in articles)
    stats["soft_junk_retained"] = sum(a.soft_junk for a in articles)
    stats["roundups_retained"] = sum(a.roundup for a in articles)
    ranked = attach_scores(articles, window_days=window_days, now=reference)
    # Collapse identical headlines before the expensive fuzzy-cluster candidate cap.
    deduped = dedupe_exact(ranked)
    stats["after_exact_dedupe"] = len(deduped)
    ranked = sorted(deduped, key=lambda a: (a.score, a.published, a.headline), reverse=True)[:MAX_FETCH]
    stats["after_candidate_cap"] = len(ranked)
    clusters = boost_by_coverage(cluster_stories(ranked))
    stats["clusters"] = len(clusters)
    for channel in CHANNEL_WEIGHTS:
        stats[f"{channel}_clusters"] = sum(a.channel == channel for a in clusters)
    selected = apply_budget(clusters, max_clusters)
    stats["sent_to_jev"] = len(selected)
    stats["budget_excluded"] = len(clusters) - len(selected)
    for channel in CHANNEL_WEIGHTS:
        stats[f"sent_{channel}"] = sum(a.channel == channel for a in selected)
    return PrefilterResult(ticker, company_name, reference.isoformat().replace("+00:00", "Z"),
                           window_days, selected, stats)


async def fetch_finnhub_news(session: aiohttp.ClientSession, ticker: str,
                             days: int = WINDOW_DAYS) -> List[Dict]:
    key = os.getenv("FINNHUB_API_KEY") or FINNHUB_API_KEY
    if not key:
        raise RuntimeError("FINNHUB_API_KEY is not configured.")
    now = datetime.now(timezone.utc)
    params = {"symbol": ticker, "from": (now - timedelta(days=days)).date().isoformat(),
              "to": now.date().isoformat(), "token": key}
    timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_SECONDS)
    for attempt in range(FETCH_RETRIES + 1):
        try:
            async with session.get(FINNHUB_URL, params=params, timeout=timeout) as response:
                response.raise_for_status()
                data = await response.json()
                if not isinstance(data, list):
                    raise RuntimeError("Finnhub returned an unexpected non-list response")
                return data
        except aiohttp.ClientResponseError as exc:
            if exc.status != 429 and exc.status < 500:
                raise RuntimeError(f"Finnhub request failed (HTTP {exc.status})") from None
            if attempt == FETCH_RETRIES:
                raise RuntimeError(f"Finnhub request failed (HTTP {exc.status})") from None
        except (aiohttp.ClientError, asyncio.TimeoutError):
            if attempt == FETCH_RETRIES:
                raise RuntimeError("Finnhub network request failed") from None
        await asyncio.sleep(1.5 * 2 ** attempt)
    raise RuntimeError("Finnhub request failed")


async def prefilter_company_news(ticker: str, company_name: Optional[str] = None,
                                *, aliases: Sequence[str] = (), session: Optional[aiohttp.ClientSession] = None,
                                window_days: int = WINDOW_DAYS, max_clusters: int = MAX_CLUSTERS_TO_JEV,
                                sector_terms: Sequence[str] = (), peer_terms: Sequence[str] = ()) -> PrefilterResult:
    ticker = ticker.upper().strip()
    if session is None:
        async with aiohttp.ClientSession() as owned:
            raw = await fetch_finnhub_news(owned, ticker, window_days)
    else:
        raw = await fetch_finnhub_news(session, ticker, window_days)
    return prefilter_articles(raw, ticker, company_name, aliases=aliases, window_days=window_days,
                              max_clusters=max_clusters, sector_terms=sector_terms, peer_terms=peer_terms)


def _shorten_summary(summary: str, limit: int = SUMMARY_MAX_CHARS) -> str:
    text = _WS.sub(" ", summary).strip()
    if len(text) <= limit:
        return text
    chunk = text[:limit - 1]
    return (chunk.rsplit(" ", 1)[0] if " " in chunk else chunk) + "…"


def to_jev_articles(result: PrefilterResult) -> List[Dict]:
    out = []
    for rep in result.clusters:
        members = _flatten(rep)
        sources = sorted({a.source for a in members if a.source})
        out.append({
            # Existing pipeline expects these exact keys.
            "ticker": result.ticker, "related": result.ticker,
            "headline": rep.headline, "summary": _shorten_summary(rep.summary),
            "source": rep.source, "date": rep.published.date().isoformat(),
            "datetime": int(rep.published.timestamp()), "url": rep.url,
            "mention": rep.mention, "cluster_size": rep.cluster_size,
            "cluster_headlines": [m.headline for m in rep.cluster_members],
            "cluster_sources": sources, "pre_score": round(rep.score, 3),
            # Additional metadata is optional for the existing JEV client.
            "relevance_channel": rep.channel, "relevance_reason": rep.relevance_reason,
            "financial_keyword_hits": rep.financial_hits, "soft_junk": rep.soft_junk,
            "roundup": rep.roundup, "cluster_source_count": len({m.source_key for m in members if m.source_key}),
            "cluster_evidence": [
                {"headline": m.headline, "source": m.source, "url": m.url,
                 "date": m.published.date().isoformat(), "summary": _shorten_summary(m.summary)}
                for m in members
            ],
        })
    return out


def write_jev_input(result: PrefilterResult, path: str) -> str:
    import json
    articles = to_jev_articles(result)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(articles, file, indent=2, ensure_ascii=False, allow_nan=False)
    print(f"Wrote {len(articles)} JEV articles to {path}")
    return path


def call_client_jev(json_path: str) -> None:
    import sys
    original = sys.argv[:]
    try:
        sys.argv = ["client_jev.py", json_path]
        from app.utils.news_filter.client_jev2 import main as jev_main
        jev_main()
    finally:
        sys.argv = original


async def run_fetch_to_jev(ticker: str, company_name: Optional[str] = None,
                           out_path: Optional[str] = None, *, run_jev: bool = True,
                           window_days: int = WINDOW_DAYS, max_clusters: int = MAX_CLUSTERS_TO_JEV) -> str:
    result = await prefilter_company_news(ticker, company_name, window_days=window_days, max_clusters=max_clusters)
    print("stats:", result.stats)
    path = out_path or f"jev_input_{ticker.upper().strip()}_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.json"
    write_jev_input(result, path)
    if run_jev:
        await asyncio.to_thread(call_client_jev, path)
    return path


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticker")
    parser.add_argument("company_name", nargs="?")
    parser.add_argument("--no-jev", action="store_true", help="Only write prefiltered news JSON")
    parser.add_argument("--window-days", type=int, default=WINDOW_DAYS)
    parser.add_argument("--max-clusters", type=int, default=MAX_CLUSTERS_TO_JEV)
    parser.add_argument("--save", help="Optional output JSON path")
    args = parser.parse_args()
    asyncio.run(run_fetch_to_jev(args.ticker, args.company_name, args.save, run_jev=not args.no_jev,
                                 window_days=args.window_days, max_clusters=args.max_clusters))
