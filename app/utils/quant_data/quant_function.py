from functools import lru_cache
import asyncio
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

_pd = None
_yf = None

def _load_quant_libs():
    global _pd, _yf
    if _pd is None or _yf is None:
        try:
            import pandas as pd
            import yfinance as yf
        except ImportError as e:
            raise RuntimeError(
                "Quant analysis dependencies are not installed. "
                "Install locally with: pip install pandas yfinance"
            ) from e
        _pd = pd
        _yf = yf
    return _pd, _yf


def analyze_gross_margin(income: "pd.DataFrame") -> dict:
    """Returns gross margin analysis (LLM-safe)."""
    
    required_rows = ["Total Revenue", "Gross Profit"]
    if not all(row in income.index for row in required_rows):
        return {"error": "Data not available"}
    
    # Need at least 2 quarters for delta, 4 for stats
    if income.shape[1] < 2:
        return {"error": "Insufficient quarterly data"}
    
    revenue = income.loc["Total Revenue"]
    gross_profit = income.loc["Gross Profit"]
    margins = (gross_profit / revenue * 100).dropna()
    
    latest = margins.iloc[0]
    previous = margins.iloc[1]
    change_bps = (latest - previous) * 100
    
    # Long-term stats (if available)
    mean = margins.mean()
    std = margins.std()
    z_score = (latest - mean) / std if std > 0 else 0
    
    return {
        "metric": "gross_margin_quarterly",
        "latest": round(float(latest), 2),
        "previous": round(float(previous), 2),
        "change_bps": int(round(change_bps)),
        "5q_avg": round(float(mean), 2),
        "std_dev": round(float(std), 2),
        "z_score": round(float(z_score), 2),
        "flag": bool(abs(z_score) > 2.0),
        "insight": (
            f"Gross margin is {latest:.2f}% vs {previous:.2f}% "
            f"last quarter ({change_bps:+.0f} bps)"
        )
    }


def analyze_revenue_growth(income: "pd.DataFrame") -> dict:

    if "Total Revenue" not in income.index or income.shape[1] < 5:
        return {"error": "Insufficient revenue data"}

    revenue = income.loc["Total Revenue"].dropna()

    latest = revenue.iloc[0]
    prev_q = revenue.iloc[1]
    prev_y = revenue.iloc[4]

    qoq = (latest - prev_q) / prev_q * 100
    yoy = (latest - prev_y) / prev_y * 100

    mean = revenue.pct_change().mean() * 100
    std = revenue.pct_change().std() * 100
    z_score = (qoq - mean) / std if std > 0 else 0

    return {
        "metric": "revenue_growth",
        "latest": float(round(latest, 2)),
        "previous_q": float(round(prev_q, 2)),
        "previous_y": float(round(prev_y, 2)),
        "qoq_pct": round(float(qoq), 2),
        "yoy_pct": round(float(yoy), 2),
        "mean_growth": round(float(mean), 2),
        "std_dev": round(float(std), 2),
        "z_score": round(float(z_score), 2),
        "flag": bool(abs(z_score) > 2),
        "insight": (
            f"Revenue changed {qoq:+.2f}% QoQ and {yoy:+.2f}% YoY"
        )
    }


def analyze_net_income_growth(income: "pd.DataFrame") -> dict:

    if "Net Income" not in income.index or income.shape[1] < 5:
        return {"error": "Insufficient net income data"}

    ni = income.loc["Net Income"].dropna()

    latest = ni.iloc[0]
    prev_q = ni.iloc[1]
    prev_y = ni.iloc[4]

    qoq = (latest - prev_q) / abs(prev_q) * 100
    yoy = (latest - prev_y) / abs(prev_y) * 100

    mean = ni.pct_change().mean() * 100
    std = ni.pct_change().std() * 100
    z_score = (qoq - mean) / std if std > 0 else 0

    return {
        "metric": "net_income_growth",
        "latest": round(float(latest), 2),
        "previous_q": round(float(prev_q), 2),
        "previous_y": round(float(prev_y), 2),
        "qoq_pct": round(float(qoq), 2),
        "yoy_pct": round(float(yoy), 2),
        "mean_growth": round(float(mean), 2),
        "std_dev": round(float(std), 2),
        "z_score": round(float(z_score), 2),
        "flag": bool(abs(z_score) > 2),
        "insight": (
            f"Net income changed {qoq:+.2f}% QoQ and {yoy:+.2f}% YoY"
        )
    }


def analyze_operating_margin(income: "pd.DataFrame") -> dict:

    required = ["Total Revenue", "Operating Income"]
    if not all(r in income.index for r in required) or income.shape[1] < 2:
        return {"error": "Insufficient data"}

    rev = income.loc["Total Revenue"]
    op = income.loc["Operating Income"]

    margins = (op / rev * 100).dropna()

    latest = margins.iloc[0]
    previous = margins.iloc[1]
    change_bps = (latest - previous) * 100

    mean = margins.mean()
    std = margins.std()
    z_score = (latest - mean) / std if std > 0 else 0

    return {
        "metric": "operating_margin",
        "latest": round(float(latest), 2),
        "previous": round(float(previous), 2),
        "change_bps": int(round(change_bps)),
        "mean": round(float(mean), 2),
        "std_dev": round(float(std), 2),
        "z_score": round(float(z_score), 2),
        "flag": bool(abs(z_score) > 2),
        "insight": (
            f"Operating margin is {latest:.2f}% vs {previous:.2f}% "
            f"({change_bps:+.0f} bps)"
        )
    }


def analyze_profitability_ratios(ticker) -> dict:
    info = ticker.info

    roe = info.get('returnOnEquity')
    roa = info.get('returnOnAssets')

    if roe is None or roa is None:
        return {"error": "Profitability ratios not available"}

    return {
        "metric": "profitability_ratios",
        "roe": round(float(roe * 100), 2),
        "roa": round(float(roa * 100), 2),
        "insight": (
            f"ROE is {roe*100:.2f}%, ROA is {roa*100:.2f}%"
        )
    }


def analyze_fcf_margin(cf: "pd.DataFrame", income: "pd.DataFrame") -> dict:
    required_cf = ["Free Cash Flow"]
    required_income = ["Total Revenue"]

    if not all(r in cf.index for r in required_cf) or \
       not all(r in income.index for r in required_income):
        return {"error": "Missing required fields"}

    # Extract and align by common quarters
    fcf = cf.loc["Free Cash Flow"]
    revenue = income.loc["Total Revenue"]

    # Align indices (CRITICAL)
    fcf, revenue = fcf.align(revenue, join="inner")

    if len(fcf) < 2:
        return {"error": "Insufficient aligned quarterly data"}

    margins = (fcf / revenue * 100).dropna()

    if len(margins) < 2:
        return {"error": "Insufficient margin data after cleaning"}

    latest = margins.iloc[0]
    previous = margins.iloc[1]
    change_bps = (latest - previous) * 100

    mean = margins.mean()
    std = margins.std()
    z_score = (latest - mean) / std if std > 0 else 0

    return {
        "metric": "fcf_margin",
        "latest": round(float(latest), 2),
        "previous": round(float(previous), 2),
        "change_bps": int(round(change_bps)),
        "mean": round(float(mean), 2),
        "std_dev": round(float(std), 2),
        "z_score": round(float(z_score), 2),
        "flag": bool(abs(z_score) > 2),
        "insight": (
            f"FCF margin is {latest:.2f}% vs {previous:.2f}% "
            f"({change_bps:+.0f} bps)"
        )
    }

@lru_cache(maxsize=128)
def analyze_company_sync(ticker_symbol: str) -> dict:
    """Runs financial analysis + fetches news."""

    pd, yf = _load_quant_libs()
    
    # Fetch data once
    ticker = yf.Ticker(ticker_symbol)

    if ticker is None:
        return {"error": "Ticker not found"}
    
    income_raw = ticker.quarterly_financials
    balance_raw = ticker.balance_sheet
    cf_raw = ticker.quarterly_cashflow

    # Normalize data
    income_dict = income_raw.to_dict('index')
    balance_dict = balance_raw.to_dict('index')
    cf_dict = cf_raw.to_dict('index')

    # income_clean = QuantDataNormalizer.normalize_dict(income_dict)
    # balance_clean = QuantDataNormalizer.normalize_dict(balance_dict)
    # cf_clean = QuantDataNormalizer.normalize_dict(cf_dict)

    income = pd.DataFrame.from_dict(income_dict, orient='index')
    balance = pd.DataFrame.from_dict(balance_dict, orient='index')
    cf = pd.DataFrame.from_dict(cf_dict, orient='index')
    # print(cf_dict)

    # Financial analyses
    analyses = {
        "gross_margin": analyze_gross_margin(income),
        "revenue_growth": analyze_revenue_growth(income),
        "net_income_growth": analyze_net_income_growth(income),
        "operating_margin": analyze_operating_margin(income),
        "profitability_ratios": analyze_profitability_ratios(ticker),
        "fcf_margin": analyze_fcf_margin(cf, income),
    }

    # Filter errors
    valid = {k: v for k, v in analyses.items() if "error" not in v}
    flagged = [v for v in valid.values() if v.get("flag")]
    return {
        "summary": {
            "total_metrics": len(valid),
            "alerts": len(flagged),
            "flagged_metrics": flagged,
        },
        "details": valid,
    }


async def analyze_company(ticker_symbol: str) -> dict:
    return await asyncio.to_thread(analyze_company_sync, ticker_symbol)

