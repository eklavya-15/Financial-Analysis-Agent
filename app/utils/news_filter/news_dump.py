"""Side-effect helper: dump Finnhub news snapshots to project root.

Mirrors app/utils/quant_data/metrics_dump.py, but for news.
Produces files like:
  news_META_raw_20260919_043000.json       (actual Finnhub API response)
  news_META_filtered_20260919_043000.json  (pipeline output)

Does not affect agent flow; failures must never break the run.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional


def _project_root() -> Path:
    # .../app/utils/news_filter/news_dump.py -> parents[3] == project root
    return Path(__file__).resolve().parents[3]


def _safe_name(ticker: str) -> str:
    return "".join(c for c in str(ticker).upper().strip() if c.isalnum()) or "UNKNOWN"


def dump_news_snapshot(
    ticker: str,
    payload: Any,
    kind: str = "filtered",
    root: Optional[Path] = None,
) -> Optional[str]:
    """Write `payload` as JSON into the project root. Returns filepath or None."""
    try:
        dest_dir = Path(root) if root is not None else _project_root()
        dest_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"news_{_safe_name(ticker)}_{kind}_{timestamp}.json"

        filepath = dest_dir / filename
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, default=str)
        return str(filepath)
    except Exception as e:
        print(f"[news_dump] skipped snapshot: {e}")
        return None


def dump_raw_finnhub_news(
    ticker: str,
    raw_news: List[dict],
    root: Optional[Path] = None,
) -> Optional[str]:
    """Dump the actual (unfiltered) Finnhub API response."""
    return dump_news_snapshot(ticker, raw_news, kind="raw", root=root)


def dump_filtered_news(
    ticker: str,
    filtered: dict,
    root: Optional[Path] = None,
) -> Optional[str]:
    """Dump the filtered pipeline output."""
    return dump_news_snapshot(ticker, filtered, kind="filtered", root=root)
