import asyncio
import pandas as pd
import yfinance as yf
from typing import Dict


def _safe_df(df: pd.DataFrame, name: str) -> pd.DataFrame | None:
    """Return df if valid, else None"""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None
    return df


def _safe_series(series: pd.Series, min_len: int = 2) -> pd.Series | None:
    """Return cleaned, sorted series if usable"""
    if series is None:
        return None

    series = series.dropna()

    if len(series) < min_len:
        return None

    # Yahoo columns are time-based → always sort explicitly
    return series.sort_index(ascending=False)


def _metric_error(metric: str, reason: str) -> Dict:
    return {
        "metric": metric,
        "error": reason
    }


# =========================
# Metric Calculations
# =========================

def analyze_gross_margin(income: pd.DataFrame) -> Dict:
    metric = "gross_margin_quarterly"

    if not {"Total Revenue", "Gross Profit"} <= set(income.index):
        return _metric_error(metric, "Required rows missing")

    revenue = _safe_series(income.loc["Total Revenue"])
    gross_profit = _safe_series(income.loc["Gross Profit"])

    if revenue is None or gross_profit is None:
        return _metric_error(metric, "Insufficient revenue or profit history")

    margins = (gross_profit / revenue * 100).dropna()

    if len(margins) < 2:
        return _metric_error(metric, "Insufficient margin history")

    latest, previous = margins.iloc[0], margins.iloc[1]
    change_bps = (latest - previous) * 100

    mean = margins.mean()
    std = margins.std()
    z = (latest - mean) / std if std and std > 0 else 0

    return {
        "metric": metric,
        "latest": round(float(latest), 2),
        "previous": round(float(previous), 2),
        "change_bps": int(round(change_bps)),
        "mean": round(float(mean), 2),
        "std_dev": round(float(std), 2),
        "z_score": round(float(z), 2),
        "flag": bool(abs(z) > 2),
        "insight": f"Gross margin changed {change_bps:+.0f} bps QoQ"
    }


def analyze_revenue_growth(income: pd.DataFrame) -> Dict:
    metric = "revenue_growth"

    if "Total Revenue" not in income.index:
        return _metric_error(metric, "Revenue data missing")

    revenue = _safe_series(income.loc["Total Revenue"], min_len=5)

    if revenue is None:
        return _metric_error(metric, "Insufficient revenue history")

    latest, prev_q, prev_y = revenue.iloc[0], revenue.iloc[1], revenue.iloc[4]

    qoq = (latest - prev_q) / prev_q * 100 if prev_q else 0
    yoy = (latest - prev_y) / prev_y * 100 if prev_y else 0

    growth = revenue.pct_change().dropna() * 100
    mean, std = growth.mean(), growth.std()
    z = (qoq - mean) / std if std and std > 0 else 0

    return {
        "metric": "revenue_growth",
        "latest": float(round(latest, 2)),
        "previous_q": float(round(prev_q, 2)),
        "previous_y": float(round(prev_y, 2)),
        "qoq_pct": round(float(qoq), 2),
        "yoy_pct": round(float(yoy), 2),
        "mean_growth": round(float(mean), 2),
        "std_dev": round(float(std), 2),
        "z_score": round(float(z), 2),
        "flag": bool(abs(z) > 2),
        "insight": (
            f"Revenue changed {qoq:+.2f}% QoQ and {yoy:+.2f}% YoY"
        )
    }


def analyze_operating_margin(income: pd.DataFrame) -> Dict:
    metric = "operating_margin"

    if not {"Total Revenue", "Operating Income"} <= set(income.index):
        return _metric_error(metric, "Required rows missing")

    revenue = _safe_series(income.loc["Total Revenue"])
    operating = _safe_series(income.loc["Operating Income"])

    if revenue is None or operating is None:
        return _metric_error(metric, "Insufficient operating data")

    margins = (operating / revenue * 100).dropna()

    if len(margins) < 2:
        return _metric_error(metric, "Insufficient margin history")

    latest, previous = margins.iloc[0], margins.iloc[1]
    change_bps = (latest - previous) * 100

    mean, std = margins.mean(), margins.std()
    z = (latest - mean) / std if std and std > 0 else 0

    return {
        "metric": metric,
        "latest": round(float(latest), 2),
        "change_bps": int(round(change_bps)),
        "z_score": round(float(z), 2),
        "flag": bool(abs(z) > 2),
        "insight": f"Operating margin changed {change_bps:+.0f} bps QoQ"
    }


def analyze_profitability_ratios(ticker: yf.Ticker) -> Dict:
    metric = "profitability_ratios"

    try:
        info = ticker.info or {}
    except Exception:
        return _metric_error(metric, "Ticker info unavailable")

    roe = info.get("returnOnEquity")
    roa = info.get("returnOnAssets")

    if roe is None or roa is None:
        return _metric_error(metric, "ROE/ROA unavailable")

    return {
        "metric": metric,
        "roe": round(float(roe * 100), 2),
        "roa": round(float(roa * 100), 2),
        "insight": (
            f"ROE is {roe*100:.2f}%, ROA is {roa*100:.2f}%"
        )
    }


def analyze_fcf_margin(cf: pd.DataFrame, income: pd.DataFrame) -> Dict:
    metric = "fcf_margin"

    if not {"Free Cash Flow"} <= set(cf.index):
        return _metric_error(metric, "FCF data missing")

    if not {"Total Revenue"} <= set(income.index):
        return _metric_error(metric, "Revenue data missing")

    fcf = _safe_series(cf.loc["Free Cash Flow"])
    revenue = _safe_series(income.loc["Total Revenue"])

    if fcf is None or revenue is None:
        return _metric_error(metric, "Insufficient aligned FCF data")

    fcf, revenue = fcf.align(revenue, join="inner")

    if len(fcf) < 2:
        return _metric_error(metric, "Insufficient aligned data")

    margins = (fcf / revenue * 100).dropna()

    latest, previous = margins.iloc[0], margins.iloc[1]
    change_bps = (latest - previous) * 100

    return {
        "metric": metric,
        "latest": round(float(latest), 2),
        "previous": round(float(previous), 2),
        "change_bps": int(round(change_bps)),
        "flag": bool(abs(change_bps) > 200),
        "insight": f"FCF margin changed {change_bps:+.0f} bps QoQ"
    }


# =========================
# Main Entry
# =========================

def analyze_company_sync(ticker_symbol: str) -> Dict:
    try:
        ticker = yf.Ticker(ticker_symbol)

        income_raw = _safe_df(ticker.quarterly_financials, "income")
        cf_raw = _safe_df(ticker.quarterly_cashflow, "cashflow")

        if income_raw is None:
            return {"error": "Quarterly financials unavailable"}

        income = income_raw.copy()
        cf = cf_raw.copy() if cf_raw is not None else None

        analyses = {
            "gross_margin": analyze_gross_margin(income),
            "revenue_growth": analyze_revenue_growth(income),
            "operating_margin": analyze_operating_margin(income),
            "profitability_ratios": analyze_profitability_ratios(ticker),
            "fcf_margin": analyze_fcf_margin(cf, income) 
        }


        valid = {k: v for k, v in analyses.items() if "error" not in v}
        flagged = [v for v in valid.values() if v.get("flag")]

        return {
            "summary": {
                "metrics_analyzed": len(valid),
                "alerts": len(flagged),
                "flagged_metrics": flagged,
            },
            "details": valid,

        }

    except Exception as e:
        return {"error": str(e)}


async def analyze_company(ticker_symbol: str) -> Dict:
    return await asyncio.to_thread(analyze_company_sync, ticker_symbol)
