"""End-to-end company news pipeline, fully in memory.

    Finnhub fetch
      -> news_prefilter        (cheap deterministic filters + story clustering)
      -> client_jev            (per-article LLM classification, called directly)
      -> postfilter            (gate on JEV labels, rank, diversify, render)

No intermediate JSON is written or re-read. The prefilter's output list is
handed to JEV as a Python object, and JEV's result dicts are handed straight
to the postfilter.

Entry points:
    run_pipeline(ticker, company_name)      -> PipelineResult      (async)
    run_pipeline_from_raw(raw, ticker, ...) -> PipelineResult      (sync; no fetch)
    render_context_block(result)            -> str   for the analysis agent
    result.to_dict()                        -> JSON-safe dict

Run:
    python news_pipeline.py META Meta
    python news_pipeline.py META Meta --save out.json      (optional debug dump)
"""

from __future__ import annotations

import asyncio
import math
import re
import threading
import importlib
from collections import Counter
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

from app.utils.news_filter import news_prefilter2 as pre


# ============================================================
# POSTFILTER CONFIG
# ============================================================

# --- Hard exclusions -----------------------------------------------------
# JEV's Noul answers are normalised to a float in [0, 1] by _prob(), whether
# the SDK returns a bool or a probability. These thresholds only bite when
# the SDK returns real probabilities; for a bool they reduce to True/False.
PROMOTIONAL_THRESHOLD = 0.70
MIN_MATERIALITY = 1.0
PRIMARY_SUBJECT_THRESHOLD = 3.0
CONTEXT_SUBJECT_THRESHOLD = 2.0
TOP_PRIMARY = 10
TOP_CONTEXT = 4
PER_EVENT_CAP = 3  # soft cap
HALF_LIFE_DAYS = 14
MMR_LAMBDA = 0.75
DUPLICATE_THRESHOLD = 0.85
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
CONTENT_TYPE_ADJUST = {"news": 0.03, "analysis": 0.01, "analyst_note": 0, "opinion": -0.05}
STORY_NOVELTY = {"new_development": 1, "follow_up": .65, "analysis": .4, "reaction": .2}


# --- JEV execution -------------------------------------------------------
JEV_CONCURRENCY = 6
JEV_RETRIES = 2
JEV_RETRY_BACKOFF_S = 1.5


# ============================================================
# ANSWER NORMALISATION
# ============================================================
#
# The SDK types are unavailable here, so every accessor is defensive.
# client_jev stores `.noul` / `.choice` / `.score` into a plain dict, and
# that is what reaches the postfilter.

def _num(value: Any, maximum: float = 4.0) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) and 0 <= n <= maximum else None
    except (ValueError, TypeError, OverflowError):
        return None


def _prob(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, str) and value.lower().strip() in ("true", "false", "yes", "no"):
        return float(value.lower().strip() in ("true", "yes"))
    return _num(value, 1.0)

def _label(value: Any, default: str = "other") -> str:
    if value is None:
        return default
    text = str(value).strip().lower()
    return text or default


# ============================================================
# JEV CALLING (in memory)
# ============================================================
#
# Imported lazily so the postfilter can be tested without the SDK
# installed, and so a missing SDK produces one clear error.

def _load_jev():
    # Prefer the user's renamed v2 module; otherwise use client_jev.py.
    try:
        return importlib.import_module("app.utils.news_filter.client_jev2")
    except ModuleNotFoundError:
        return importlib.import_module("client_jev")


def _transient(exc):
    status = getattr(exc, "status_code", None)
    return isinstance(exc, (TimeoutError, ConnectionError)) or status in (408, 429, 500, 502, 503, 504)

def _classify_one(
    jev: Any,
    company: str,
    article: Dict,
    retries: int = JEV_RETRIES,
) -> Dict:
    """One JEV call with retry. Never raises: failures become an `error` entry."""
    last: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            response, elapsed_ms = jev.analyze_article(company, article)
            return {
                "company": company,
                "article": article,
                "answers": jev.extract_answers(response),
                "request_time_ms": round(elapsed_ms, 2),
            }
        except Exception as exc:  # noqa: BLE001 - one bad article must not kill the run
            last = exc
            if attempt < retries and _transient(exc):
                time.sleep(JEV_RETRY_BACKOFF_S * (2 ** attempt))
            else:
                break
    return {"company": company, "article": article, "error": repr(last)}


def classify_with_jev(
    articles: List[Dict],
    ticker: str,
    *,
    concurrency: int = JEV_CONCURRENCY,
    jev: Any = None,
) -> Dict:
    """Classify articles in memory and return the same shape client_jev.main()
    would have saved to news_classification_results.json.

    Reuses client_jev.extract_articles() so any input shape it accepts still
    works, and client_jev.analyze_article() so the questions stay defined in
    exactly one place.
    """
    jev = jev or _load_jev()
    items = jev.extract_articles(articles, ticker=ticker)

    start = time.perf_counter()
    results: List[Optional[Dict]] = [None] * len(items)

    def work(idx: int) -> None:
        item = items[idx]
        results[idx] = _classify_one(
            jev, item.get("company") or ticker, item["article"]
        )

    if concurrency <= 1 or len(items) <= 1:
        for i in range(len(items)):
            work(i)
    else:
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            list(pool.map(work, range(len(items))))

    ok = [r for r in results if r and "error" not in r]
    failed = [r for r in results if r and "error" in r]
    times = [r["request_time_ms"] for r in ok]

    return {
        "total_articles": len(items),
        "successful": len(ok),
        "failed": len(failed),
        "total_elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        "average_request_ms": round(sum(times) / len(times), 2) if times else None,
        "results": [r for r in results if r],
    }




# ============================================================
# POSTFILTER
# ============================================================

@dataclass
class Scored:
    """One classified article with everything the ranker needs."""

    company: str
    article: Dict
    answers: Dict
    subject: float                  # 0-4
    financial_relevance: float
    promotional: float              # 0-1
    materiality: float              # 0-4
    sentiment: Optional[float]      # 0-4, None if JEV omitted it
    event_type: str
    content_type: str
    story_type: str
    cluster_size: int = 1
    cluster_headlines: List[str] = field(default_factory=list)
    age_days: float = 0.0
    source_weight: float = pre.DEFAULT_SOURCE_WEIGHT
    rank_score: float = 0.0
    tier: str = ""                  # "primary" | "context"
    exclusion_reason: str = ""
    evidence: List[Dict] = field(default_factory=list)
    vector: Any = None
    mmr_score: Optional[float] = None


def _published(article):
    try:
        ts = article.get("datetime")
        if isinstance(ts, (int, float)) and not isinstance(ts, bool):
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        d = datetime.fromisoformat(str(article.get("date") or article.get("published_at")).replace("Z", "+00:00"))
        return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)
    except (ValueError, TypeError, OSError, OverflowError):
        return None


def _evidence(article):
    base = {k: article.get(k) for k in ("headline", "summary", "source", "url", "date")}
    return _unique_evidence([base] + [e for e in article.get("cluster_evidence", []) or [] if isinstance(e, dict)])


def _unique_evidence(items):
    seen = set(); out = []
    for e in items:
        key = e.get("url") or (e.get("headline"), e.get("source"))
        if key not in seen:
            seen.add(key); out.append(e)
    return out


def _to_scored(entry, now=None):
    a = entry.get("answers")
    article = entry.get("article")
    if not isinstance(a, dict) or not isinstance(article, dict):
        return None
    subject, financial, materiality = (_num(a.get(k)) for k in ("subject_relevance", "financial_relevance", "materiality"))
    promo = _prob(a.get("is_promotional"))
    if any(v is None for v in (subject, financial, materiality, promo)):
        return None
    now = now or datetime.now(timezone.utc)
    published = _published(article)
    if published is None or published > now:
        return None
    evidence = _evidence(article)
    return Scored(company=entry.get("company", ""), article=article, answers=a,
        subject=subject, financial_relevance=financial, promotional=promo, materiality=materiality,
        sentiment=_num(a.get("sentiment")), event_type=_label(a.get("event_type")),
        content_type=_label(a.get("content_type"), "unknown"), story_type=_label(a.get("story_type"), "unknown"),
        cluster_size=max(1, len(evidence)), cluster_headlines=[e.get("headline") for e in evidence[1:] if e.get("headline")],
        age_days=(now-published).total_seconds()/86400, evidence=evidence,
        source_weight=pre.SOURCE_WEIGHTS.get(pre.normalize_source(article.get("source")), pre.DEFAULT_SOURCE_WEIGHT))


def rank_score(s):
    # Publisher diversity is a proxy, not verified independent confirmation.
    sources = {pre.normalize_source(e.get("source")) for e in s.evidence if e.get("source")}
    coverage = min(1, math.log2(max(1, len(sources)))/math.log2(10))
    score = (.30*s.materiality/4 + .25*s.financial_relevance/4 + .15*s.subject/4
             + .10*STORY_NOVELTY.get(s.story_type, .4) + .10*2**(-s.age_days/HALF_LIFE_DAYS)
             + .05*max(0,min(1,s.source_weight)) + .05*coverage
             + CONTENT_TYPE_ADJUST.get(s.content_type, 0))
    return max(0,min(1,score))


_model = None
_model_lock = threading.Lock()

def _text(s):
    return str(s.article.get("headline") or "") + "\n" + str(s.article.get("summary") or "")

def _tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.lower())) - {"the","a","an","of","to","in","and","for","on","is","as","with","stock","shares"}

def _similarity(a,b):
    if a.vector is not None and b.vector is not None:
        return max(0,min(1,sum(x*y for x,y in zip(a.vector,b.vector))))
    x,y = _tokens(_text(a)), _tokens(_text(b))
    return len(x&y)/max(1,len(x|y))

def _embed(items, embedder=None, semantic=True):
    global _model
    if not items or not semantic:
        return "lexical"
    try:
        with _model_lock:
            if embedder is None:
                if _model is None:
                    from sentence_transformers import SentenceTransformer
                    _model = SentenceTransformer(EMBEDDING_MODEL)
                embedder = _model
            vectors = embedder.encode([_text(s) for s in items], normalize_embeddings=True)
        if len(vectors) != len(items):
            raise ValueError("embedding count mismatch")
        prepared = []
        for v in vectors:
            v = [float(x) for x in v]; norm = math.sqrt(sum(x*x for x in v))
            if not norm or not math.isfinite(norm):
                raise ValueError("invalid embedding")
            prepared.append([x/norm for x in v])
        if len({len(v) for v in prepared}) != 1:
            raise ValueError("embedding dimension mismatch")
        for s,v in zip(items,prepared): s.vector = v
        return "semantic"
    except Exception as exc:
        import warnings
        warnings.warn(f"Embeddings unavailable; lexical fallback: {exc}", RuntimeWarning)
        return "lexical_fallback"


def _compatible(a,b):
    if a.company != b.company or a.event_type != b.event_type or abs(a.age_days-b.age_days)>4:
        return False
    # Conservative headline amount/action guards; not full event verification.
    ha,hb = (str(s.article.get("headline") or "").lower() for s in (a,b))
    amounts = lambda h: set(re.findall(r"[$€£]\s*\d[\d,.]*(?:\s*(?:billion|million|trillion|bn|[bmk]))?|\d+(?:\.\d+)?%",h))
    x,y = amounts(ha),amounts(hb)
    if x and y and not x&y: return False
    for left,right in [(r"\b(raises?|increases?|hikes?)\b",r"\b(cuts?|lowers?|reduces?)\b"),(r"\b(approves?|approved|wins?|won)\b",r"\b(blocks?|blocked|rejects?|rejected|loses?|lost)\b")]:
        if (re.search(left,ha) and re.search(right,hb)) or (re.search(right,ha) and re.search(left,hb)): return False
    return True


def _dedup(items):
    groups=[]; removed=[]
    for s in sorted(items,key=lambda x:x.rank_score,reverse=True):
        group=next((g for g in groups if all(_compatible(s,m) and _similarity(s,m)>=DUPLICATE_THRESHOLD for m in g)),None)
        if group is None: groups.append([s]); continue
        group.append(s); s.exclusion_reason="duplicate_event"; removed.append(s)
    reps=[]
    for g in groups:
        rep=g[0]
        rep.evidence=_unique_evidence([e for m in g for e in m.evidence])
        rep.cluster_size=len(rep.evidence)
        rep.cluster_headlines=[e.get("headline") for e in rep.evidence[1:] if e.get("headline")]
        rep.rank_score=rank_score(rep); reps.append(rep)
    return reps,removed


def _diversify(ranked, limit, per_type, previous=()):
    chosen=[]; remaining=list(ranked); counts=Counter()
    while remaining and len(chosen)<limit:
        pool=[s for s in remaining if counts[s.event_type]<per_type] or remaining
        def mmr(s):
            similarity=max((_similarity(s,x) for x in [*previous,*chosen]),default=0)
            return MMR_LAMBDA*s.rank_score-(1-MMR_LAMBDA)*similarity
        best=max(pool,key=lambda s:(mmr(s),s.rank_score)); best.mmr_score=mmr(best)
        chosen.append(best); counts[best.event_type]+=1
        remaining=[s for s in remaining if s is not best]
    return chosen

@dataclass
class PostfilterResult:
    primary: List[Scored]
    context: List[Scored]
    excluded: List[Scored]
    failed: List[Dict]
    funnel: Dict[str, int]
    status: str = "ok"
    similarity_mode: str = "lexical"


def postfilter(classified, *, top_primary=TOP_PRIMARY, top_context=TOP_CONTEXT,
               per_event_cap=PER_EVENT_CAP, embedder=None, semantic=True, now=None):
    if min(top_primary,top_context)<0 or per_event_cap<1: raise ValueError("Invalid selection limits")
    entries=classified.get("results") or []
    failed=[]; excluded=[]; candidates=[]
    now=now or datetime.now(timezone.utc)
    for entry in entries:
        if "error" in entry: failed.append(entry); continue
        s=_to_scored(entry,now)
        if s is None:
            failed.append({**entry,"error":"invalid required classification or publication date"}); continue
        if s.promotional>=PROMOTIONAL_THRESHOLD: s.exclusion_reason="promotional"
        elif s.materiality<MIN_MATERIALITY: s.exclusion_reason="low_materiality"
        elif s.subject<CONTEXT_SUBJECT_THRESHOLD: s.exclusion_reason="low_subject_relevance"
        if s.exclusion_reason: excluded.append(s); continue
        s.tier="primary" if s.subject>=PRIMARY_SUBJECT_THRESHOLD else "context"
        s.rank_score=rank_score(s); candidates.append(s)
    mode=_embed(candidates,embedder,semantic)
    # Dedup within tiers; cross-tier repeats are penalized by MMR.
    primary_pool,dups1=_dedup([s for s in candidates if s.tier=="primary"])
    context_pool,dups2=_dedup([s for s in candidates if s.tier=="context"])
    excluded.extend(dups1+dups2)
    primary=_diversify(primary_pool,top_primary,per_event_cap)
    context=_diversify(context_pool,top_context,2,previous=primary)
    kept={id(s) for s in primary+context}
    for s in primary_pool+context_pool:
        if id(s) not in kept: s.exclusion_reason="over_limit_or_type_cap"; excluded.append(s)
    status="failed" if entries and len(failed)==len(entries) else "partial" if failed else "ok" if primary or context else "no_news"
    funnel={"classified":len(entries),"jev_failed":len(failed),"usable":len(entries)-len(failed),"primary":len(primary),"context":len(context),"excluded":len(excluded)}
    funnel.update({f"excluded_{k}":v for k,v in Counter(s.exclusion_reason for s in excluded).items()})
    return PostfilterResult(primary,context,excluded,failed,funnel,status,mode)

# ============================================================
# OUTPUT
# ============================================================

SENTIMENT_WORDS = {0: "very negative", 1: "negative", 2: "neutral", 3: "positive", 4: "very positive"}
MATERIALITY_WORDS = {0: "none", 1: "minor", 2: "moderate", 3: "major", 4: "critical"}


def _bucket(value: Optional[float], words: Dict[int, str]) -> Optional[str]:
    """Map a 0-4 score to its label, rounding halves UP.

    Python's round() is banker's rounding (2.5 -> 2, 3.5 -> 4), which would
    label 1.5 and 2.5 inconsistently. floor(x + 0.5) rounds every .5 up.
    """
    if value is None:
        return None
    return words[max(0, min(4, math.floor(value + 0.5)))]


def _summary_line(article: Dict, limit: int = 800) -> str:
    text = " ".join(str(article.get("summary") or "").split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "…"


def scored_to_dict(s: Scored) -> Dict:
    a = s.article
    return {
        "date": a.get("date"),
        "source": a.get("source"),
        "headline": a.get("headline"),
        "summary": _summary_line(a),
        "url": a.get("url"),
        "tier": s.tier or None,
        "event_type": s.event_type,
        "content_type": s.content_type,
        "story_type": s.story_type,
        "materiality": round(s.materiality, 2),
        "materiality_label": _bucket(s.materiality, MATERIALITY_WORDS),
        "sentiment": None if s.sentiment is None else round(s.sentiment, 2),
        "sentiment_label": _bucket(s.sentiment, SENTIMENT_WORDS),
        "subject_relevance": round(s.subject, 2),
        "financial_relevance": round(s.financial_relevance, 2),
        "evidence": s.evidence,
        "mmr_score": s.mmr_score,
        "cluster_size": s.cluster_size,
        "also_covered_by": s.cluster_headlines[:3],
        "rank_score": round(s.rank_score, 3),
        "exclusion_reason": s.exclusion_reason or None,
    }


@dataclass
class PipelineResult:
    ticker: str
    company_name: Optional[str]
    generated_at: str
    window_days: int
    prefilter_stats: Dict[str, int]
    jev_summary: Dict[str, Any]
    post: PostfilterResult

    def to_dict(self, *, include_excluded: bool = False) -> Dict:
        out = {
            "ticker": self.ticker,
            "status": self.post.status,
            "similarity_mode": self.post.similarity_mode,
            "company_name": self.company_name,
            "generated_at": self.generated_at,
            "window_days": self.window_days,
            "news": {
                "primary": [scored_to_dict(s) for s in self.post.primary],
                "context": [scored_to_dict(s) for s in self.post.context],
            },
            "funnel": {
                "prefilter": self.prefilter_stats,
                "jev": self.jev_summary,
                "postfilter": self.post.funnel,
            },
        }
        if include_excluded:
            out["excluded"] = [scored_to_dict(s) for s in self.post.excluded]
            out["failed"] = [
                {
                    "headline": f.get("article", {}).get("headline"),
                    "error": f.get("error"),
                }
                for f in self.post.failed
            ]
        return out


def render_context_block(result: PipelineResult) -> str:
    """Compact text for direct injection into an analysis agent's context."""
    d = result.to_dict()
    lines = [
        f"# News context — {d['ticker']}",
        f"Generated {d['generated_at'][:10]} · {d['window_days']}-day window · "
        f"{len(d['news']['primary']) + len(d['news']['context'])} items",
        f"Status: {d['status']} · Similarity: {d['similarity_mode']}",
        "Materiality: 0 none … 4 critical. Sentiment: 0 very negative … 4 very positive.",
        "",
    ]
    for label, key in (("Primary (company is the subject)", "primary"),
                       ("Context (peers, sector, secondary)", "context")):
        items = d["news"][key]
        if not items:
            continue
        lines.append(f"## {label}")
        for e in items:
            flags = [
                e["event_type"],
                e["content_type"],
                f"materiality {e['materiality_label']}",
                f"financial relevance {e['financial_relevance']}/4",
            ]
            if e["sentiment_label"]:
                flags.append(f"sentiment {e['sentiment_label']}")
            if e["cluster_size"] > 1:
                flags.append(f"{e['cluster_size']} similar articles")
            lines.append(f"- [{e['date']}] {e['headline']} ({e['source']}; {', '.join(flags)})")
            if e["summary"]:
                lines.append(f"  {e['summary']}")
            for evidence in e["evidence"][:5]:
                lines.append(f"  Evidence: {evidence.get('headline')} | {evidence.get('url')}")
        lines.append("")
    return "\n".join(lines).strip()


# ============================================================
# ORCHESTRATION
# ============================================================

def run_pipeline_from_raw(
    raw_news: Sequence[Dict],
    ticker: str,
    company_name: Optional[str] = None,
    *,
    aliases: Sequence[str] = (),
    jev: Any = None,
    concurrency: int = JEV_CONCURRENCY,
    max_clusters: int = pre.MAX_CLUSTERS_TO_JEV,
    semantic: bool = True,
    embedder: Any = None,
) -> PipelineResult:
    """Everything after the fetch. Synchronous; JEV calls run in a thread pool."""
    ticker = ticker.upper().strip()

    # 1. Prefilter.
    pre_result = pre.prefilter_articles(
        raw_news, ticker, company_name, aliases=aliases, max_clusters=max_clusters
    )
    print(f"[prefilter] {pre_result.stats}")
    jev_articles = pre.to_jev_articles(pre_result)


    # 2. JEV, in memory.
    print(f"[jev] classifying {len(jev_articles)} articles (concurrency={concurrency})")
    classified = classify_with_jev(jev_articles, ticker, concurrency=concurrency, jev=jev) if jev_articles else {"results": [], "successful": 0, "failed": 0, "average_request_ms": None}
    print(f"[jev] ok={classified['successful']} failed={classified['failed']} "
          f"avg={classified['average_request_ms']} ms")

    # 3. Postfilter.
    post = postfilter(classified, semantic=semantic, embedder=embedder)
    print(f"[postfilter] {post.funnel}")

    return PipelineResult(
        ticker=ticker,
        company_name=company_name,
        generated_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        window_days=pre_result.window_days,
        prefilter_stats=pre_result.stats,
        jev_summary={k: v for k, v in classified.items() if k != "results"},
        post=post,
    )


async def run_pipeline(
    ticker: str,
    company_name: Optional[str] = None,
    *,
    aliases: Sequence[str] = (),
    jev: Any = None,
    concurrency: int = JEV_CONCURRENCY,
    max_clusters: int = pre.MAX_CLUSTERS_TO_JEV,
    semantic: bool = True,
    embedder: Any = None,
) -> PipelineResult:
    """Fetch from Finnhub, then run the full pipeline."""
    ticker = ticker.upper().strip()
    import aiohttp

    async with aiohttp.ClientSession() as session:
        raw = await pre.fetch_finnhub_news(session, ticker, pre.WINDOW_DAYS)
    print(f"[fetch] {len(raw)} raw articles")

    # JEV is blocking and threaded; keep it off the event loop.
    return await asyncio.get_running_loop().run_in_executor(
        None,
        lambda: run_pipeline_from_raw(
            raw, ticker, company_name,
            aliases=aliases, jev=jev,
            concurrency=concurrency, max_clusters=max_clusters, semantic=semantic, embedder=embedder,
        ),
    )


# ============================================================
# CLI
# ============================================================

def _main(argv: List[str]) -> None:
    if len(argv) < 2:
        print("Usage: python news_pipeline.py <TICKER> [COMPANY_NAME] [--save out.json]")
        sys.exit(1)

    ticker = argv[1]
    company = argv[2] if len(argv) > 2 and not argv[2].startswith("--") else None
    save_path = argv[argv.index("--save") + 1] if "--save" in argv else None

    result = asyncio.run(run_pipeline(ticker, company, semantic="--no-embeddings" not in argv))
    print("\n" + render_context_block(result))

    if save_path:
        import json
        with open(save_path, "w", encoding="utf-8") as f:
            json.dump(result.to_dict(include_excluded=True), f, indent=2, ensure_ascii=False)
        print(f"\nSaved debug dump to {save_path}")


if __name__ == "__main__":
    _main(sys.argv)