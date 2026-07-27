import asyncio
import pandas as pd
import yfinance as yf
from typing import Dict, List, Optional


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


# Helper to fetch a row by any of several candidate names
def _get_row(df: pd.DataFrame, candidates: List[str]) -> Optional[pd.Series]:
    if df is None or not isinstance(df, pd.DataFrame):
        return None
    for name in candidates:
        if name in df.index:
            return df.loc[name]
    return None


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


def analyze_net_margin(income: pd.DataFrame) -> Dict:
    metric = "net_margin"

    if not {"Total Revenue", "Net Income"} <= set(income.index):
        return _metric_error(metric, "Required rows missing")

    revenue = _safe_series(income.loc["Total Revenue"])
    net = _safe_series(income.loc["Net Income"])

    if revenue is None or net is None:
        return _metric_error(metric, "Insufficient revenue/net history")

    margins = (net / revenue * 100).dropna()
    if len(margins) < 2:
        return _metric_error(metric, "Insufficient margin history")

    latest, previous = margins.iloc[0], margins.iloc[1]
    change_bps = (latest - previous) * 100

    return {
        "metric": metric,
        "latest": round(float(latest), 2),
        "previous": round(float(previous), 2),
        "change_bps": int(round(change_bps)),
        "insight": f"Net margin changed {change_bps:+.0f} bps QoQ",
    }


def analyze_rd_intensity(income: pd.DataFrame) -> Dict:
    metric = "rd_as_pct_revenue"

    rd_row = _get_row(income, [
        "Research Development",
        "Research & Development",
        "ResearchAndDevelopment",
    ])
    if rd_row is None or "Total Revenue" not in income.index:
        return _metric_error(metric, "R&D or revenue missing")

    revenue = _safe_series(income.loc["Total Revenue"]) 
    rd = _safe_series(rd_row)

    if revenue is None or rd is None:
        return _metric_error(metric, "Insufficient R&D or revenue history")

    rd, revenue = rd.align(revenue, join="inner")
    latest = (rd.iloc[0] / revenue.iloc[0] * 100) if revenue.iloc[0] else 0

    return {
        "metric": metric,
        "latest": round(float(latest), 2),
        "insight": f"R&D intensity is {latest:.2f}% of revenue",
    }


def analyze_sga_ratio(income: pd.DataFrame) -> Dict:
    metric = "sga_as_pct_revenue"

    sga_row = _get_row(income, [
        "Selling General Administrative",
        "Selling General & Administrative",
        "SG&A Expense",
    ])
    if sga_row is None or "Total Revenue" not in income.index:
        return _metric_error(metric, "SG&A or revenue missing")

    revenue = _safe_series(income.loc["Total Revenue"]) 
    sga = _safe_series(sga_row)

    if revenue is None or sga is None:
        return _metric_error(metric, "Insufficient SG&A or revenue history")

    sga, revenue = sga.align(revenue, join="inner")
    latest = (sga.iloc[0] / revenue.iloc[0] * 100) if revenue.iloc[0] else 0

    return {
        "metric": metric,
        "latest": round(float(latest), 2),
        "insight": f"SG&A is {latest:.2f}% of revenue",
    }


def analyze_current_ratio(balance: pd.DataFrame) -> Dict:
    metric = "current_ratio"
    if balance is None or not isinstance(balance, pd.DataFrame):
        return _metric_error(metric, "Balance sheet unavailable")

    ca_row = _get_row(balance, ["Total Current Assets"]) 
    cl_row = _get_row(balance, ["Total Current Liabilities"]) 
    if ca_row is None or cl_row is None:
        return _metric_error(metric, "Current assets/liabilities missing")

    ca = _safe_series(ca_row)
    cl = _safe_series(cl_row)
    if ca is None or cl is None:
        return _metric_error(metric, "Insufficient current assets/liabilities history")

    ca, cl = ca.align(cl, join="inner")
    if cl.iloc[0] == 0:
        return _metric_error(metric, "Current liabilities zero")

    ratio = float(ca.iloc[0] / cl.iloc[0])
    return {
        "metric": metric,
        "latest": round(ratio, 2),
        "flag": bool(ratio < 1.0),
        "insight": f"Current ratio is {ratio:.2f}"
    }


def analyze_quick_ratio(balance: pd.DataFrame) -> Dict:
    metric = "quick_ratio"
    if balance is None or not isinstance(balance, pd.DataFrame):
        return _metric_error(metric, "Balance sheet unavailable")

    ca_row = _get_row(balance, ["Total Current Assets"]) 
    inv_row = _get_row(balance, ["Inventory"]) 
    cl_row = _get_row(balance, ["Total Current Liabilities"]) 
    if ca_row is None or cl_row is None:
        return _metric_error(metric, "Current assets/liabilities missing")

    ca = _safe_series(ca_row)
    inv = _safe_series(inv_row) if inv_row is not None else None
    cl = _safe_series(cl_row)
    if ca is None or cl is None:
        return _metric_error(metric, "Insufficient current assets/liabilities history")

    ca, cl = ca.align(cl, join="inner")
    inv = inv.reindex_like(ca).fillna(0) if inv is not None else pd.Series(0, index=ca.index)
    quick_assets = ca - inv
    if cl.iloc[0] == 0:
        return _metric_error(metric, "Current liabilities zero")

    ratio = float(quick_assets.iloc[0] / cl.iloc[0])
    return {
        "metric": metric,
        "latest": round(ratio, 2),
        "flag": bool(ratio < 0.8),
        "insight": f"Quick ratio is {ratio:.2f}"
    }


def analyze_net_debt_to_equity(balance: pd.DataFrame) -> Dict:
    metric = "net_debt_to_equity"
    if balance is None or not isinstance(balance, pd.DataFrame):
        return _metric_error(metric, "Balance sheet unavailable")

    ltd_row = _get_row(balance, ["Long Term Debt", "LongTermDebt"]) 
    std_row = _get_row(balance, ["Short Long Term Debt", "ShortTermDebt"])
    cash_row = _get_row(balance, ["Cash", "Cash And Cash Equivalents"]) 
    equity_row = _get_row(balance, ["Total Stockholder Equity", "Total Equity Gross Minority Interest"]) 

    if equity_row is None:
        return _metric_error(metric, "Equity missing")

    # Prepare series (missing rows treated as 0 where sensible)
    equity = _safe_series(equity_row)
    if equity is None:
        return _metric_error(metric, "Insufficient equity history")

    ltd = _safe_series(ltd_row) if ltd_row is not None else pd.Series(0, index=equity.index)
    std = _safe_series(std_row) if std_row is not None else pd.Series(0, index=equity.index)
    cash = _safe_series(cash_row) if cash_row is not None else pd.Series(0, index=equity.index)

    # Align to the same index
    ltd = ltd.reindex_like(equity).fillna(0)
    std = std.reindex_like(equity).fillna(0)
    cash = cash.reindex_like(equity).fillna(0)

    debt = ltd.iloc[0] + std.iloc[0]
    net_debt = float(debt - cash.iloc[0])
    if equity.iloc[0] == 0:
        return _metric_error(metric, "Equity zero")
    ratio = net_debt / float(equity.iloc[0])

    return {
        "metric": metric,
        "latest": round(ratio, 2),
        "flag": bool(ratio > 2.0),
        "insight": f"Net debt/equity is {ratio:.2f}x"
    }


def analyze_interest_coverage(income: pd.DataFrame) -> Dict:
    metric = "interest_coverage"
    if not {"Operating Income", "Interest Expense"} <= set(income.index):
        return _metric_error(metric, "Operating income or interest expense missing")

    op = _safe_series(income.loc["Operating Income"]).abs()
    ie = _safe_series(income.loc["Interest Expense"]).abs()
    if op is None or ie is None:
        return _metric_error(metric, "Insufficient coverage history")

    op, ie = op.align(ie, join="inner")
    if ie.iloc[0] == 0:
        return _metric_error(metric, "Interest expense zero")
    coverage = float(op.iloc[0] / ie.iloc[0])
    return {
        "metric": metric,
        "latest": round(coverage, 2),
        "flag": bool(coverage < 1.5),
        "insight": f"Interest coverage is {coverage:.2f}x",
    }


def analyze_valuation_multiples(ticker: yf.Ticker) -> Dict:
    metric = "valuation"
    try:
        info = ticker.info or {}
    except Exception:
        return _metric_error(metric, "Ticker info unavailable")

    values = {
        "trailing_pe": info.get("trailingPE"),
        "forward_pe": info.get("forwardPE"),
        "ps_ttm": info.get("priceToSalesTrailing12Months"),
        "ev_sales": info.get("enterpriseToRevenue"),
        "ev_ebitda": info.get("enterpriseToEbitda"),
    }

    # Remove Nones for clean output
    compact = {k: float(v) for k, v in values.items() if v is not None}
    if not compact:
        return _metric_error(metric, "Valuation fields unavailable")

    return {
        "metric": metric,
        "values": compact,
        "insight": "Valuation multiples snapshot captured",
    }


# =========================
# Main Entry
# =========================

def analyze_company_sync(ticker_symbol: str) -> Dict:
    try:
        ticker = yf.Ticker(ticker_symbol)

        income_raw = _safe_df(ticker.quarterly_financials, "income")
        cf_raw = _safe_df(ticker.quarterly_cashflow, "cashflow")
        bs_raw = _safe_df(ticker.quarterly_balance_sheet, "balance_sheet")

        if income_raw is None:
            return {"error": "Quarterly financials unavailable"}

        income = income_raw.copy()
        cf = cf_raw.copy() if cf_raw is not None else None
        bs = bs_raw.copy() if bs_raw is not None else None

        analyses = {
            "gross_margin": analyze_gross_margin(income),
            "revenue_growth": analyze_revenue_growth(income),
            "operating_margin": analyze_operating_margin(income),
            "profitability_ratios": analyze_profitability_ratios(ticker),
            "fcf_margin": analyze_fcf_margin(cf, income),
            "net_margin": analyze_net_margin(income),
            "rd_intensity": analyze_rd_intensity(income),
            "sga_ratio": analyze_sga_ratio(income),
            "current_ratio": analyze_current_ratio(bs),
            "quick_ratio": analyze_quick_ratio(bs),
            "net_debt_to_equity": analyze_net_debt_to_equity(bs),
            "interest_coverage": analyze_interest_coverage(income),
            "valuation": analyze_valuation_multiples(ticker),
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
