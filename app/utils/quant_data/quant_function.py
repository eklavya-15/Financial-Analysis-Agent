"""Build normalized, JSON-safe quarterly financial context from Yahoo Finance.

Python 3.10+; dependencies: pandas, yfinance.
Public API: analyze_company_sync(symbol), await analyze_company(symbol).
The return value is one company's context (not wrapped in its ticker).
"""
from __future__ import annotations

import asyncio
import math
from datetime import datetime, timezone
from typing import Any

import pandas as pd


# Illustrative, configurable movement thresholds; not industry benchmarks.
WARNING_BPS = 500
CRITICAL_BPS = 1000
PERIOD_TOLERANCE_DAYS = 20  # permits 52/53-week fiscal calendars


def _number(value: Any) -> float | None:
    """Convert numeric values to finite Python floats, never NaN/Infinity."""
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _rounded(value: float | None, digits: int = 2) -> float | None:
    return round(value, digits) if value is not None else None


def _ratio(numerator: float | None, denominator: float | None,
           scale: float = 1.0) -> float | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return _number(numerator / denominator * scale)


def _growth(latest: float | None, previous: float | None) -> float | None:
    # Revenues must have a positive comparison base.
    if latest is None or previous is None or previous <= 0:
        return None
    return _ratio(latest - previous, previous, 100)


def _change_bps(latest: float | None, previous: float | None) -> int | None:
    if latest is None or previous is None:
        return None
    return round((latest - previous) * 100)


def _row(df: pd.DataFrame, *aliases: str) -> pd.Series:
    """Read a statement row, preserving actual reporting dates."""
    for name in aliases:
        if name not in df.index:
            continue
        raw = df.loc[name]
        if isinstance(raw, pd.DataFrame):
            raw = raw.iloc[0]
        dates = pd.to_datetime(raw.index, errors="coerce", utc=True)
        values = pd.Series([_number(v) for v in raw], index=dates, dtype=float)
        values = values[values.index.notna()]
        values.index = values.index.tz_convert(None).normalize() # pyright: ignore[reportAttributeAccessIssue]
        values = values[values.index.duplicated(keep="first") == False].dropna()
        if not values.empty:
            return values.sort_index(ascending=False)
    return pd.Series(dtype=float)


def _at(series: pd.Series, date: pd.Timestamp | None) -> float | None:
    return _number(series.get(date)) if date is not None else None


def _previous_period(series: pd.Series, latest: pd.Timestamp | None,
                     months: int) -> pd.Timestamp | None:
    """Find the actual comparable period, not merely the nth non-null row."""
    if latest is None or series.empty:
        return None
    target = latest - pd.DateOffset(months=months)
    dates = [date for date in series.index if date < latest]
    if not dates:
        return None
    nearest = min(dates, key=lambda date: abs(date - target))
    return nearest if abs(nearest - target).days <= PERIOD_TOLERANCE_DAYS else None


def _date_str(date: pd.Timestamp | None) -> str | None:
    return date.date().isoformat() if date is not None else None


def _read_frame(ticker: Any, attr: str, errors: dict[str, str]) -> pd.DataFrame:
    try:
        df = getattr(ticker, attr)
        if isinstance(df, pd.DataFrame) and not df.empty:
            return df
        errors[attr] = "Statement is empty or unavailable"
    except Exception as exc:
        errors[attr] = f"{type(exc).__name__}: {exc}"
    return pd.DataFrame()


def _alert(alerts: list[dict[str, Any]], metric: str,
           change: int | None, latest: float | None) -> None:
    if change is None or latest is None or abs(change) < WARNING_BPS:
        return
    alerts.append({
        "metric": metric,
        "change_bps": change,
        "severity": "critical" if abs(change) >= CRITICAL_BPS else "warning",
        "direction": "increase" if change > 0 else "decrease",
        "context": f"{metric} moved {change:+d} bps QoQ to {latest:.2f}%.",
    })


def build_financial_context(
    ticker_symbol: str,
    income: pd.DataFrame,
    cashflow: pd.DataFrame,
    balance: pd.DataFrame,
    info: dict[str, Any],
    *,
    source_errors: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Pure calculation layer: independent of yfinance/network, easy to test.

    Quarterly statement metrics are aligned to the latest reported revenue date.
    Ticker.info return ratios and valuation are separate point-in-time snapshots.
    Missing inputs and undefined ratios produce None (JSON null).
    """
    symbol = ticker_symbol.strip().upper()
    revenue = _row(income, "Total Revenue", "Operating Revenue")
    gross = _row(income, "Gross Profit")
    operating = _row(income, "Operating Income")
    net_income = _row(income, "Net Income")
    interest = _row(income, "Interest Expense")
    rd = _row(income, "Research And Development", "Research Development", "Research & Development", "ResearchAndDevelopment")
    sga = _row(income, "Selling General And Administration", "Selling General Administrative", "Selling General & Administrative", "SG&A Expense")
    fcf = _row(cashflow, "Free Cash Flow")
    ocf = _row(cashflow, "Operating Cash Flow", "Total Cash From Operating Activities")
    capex = _row(cashflow, "Capital Expenditure", "Capital Expenditures")
    current_assets = _row(balance, "Current Assets", "Total Current Assets")
    current_liabilities = _row(balance, "Current Liabilities", "Total Current Liabilities")
    inventory = _row(balance, "Inventory")
    total_debt = _row(balance, "Total Debt")
    short_debt = _row(balance, "Current Debt And Capital Lease Obligation", "Current Debt", "Short Long Term Debt", "ShortTermDebt")
    long_debt = _row(balance, "Long Term Debt And Capital Lease Obligation", "Long Term Debt", "LongTermDebt")
    cash = _row(balance, "Cash And Cash Equivalents", "Cash")
    equity = _row(balance, "Stockholders Equity", "Total Stockholder Equity")

    latest = revenue.index[0] if not revenue.empty else None
    prev_q = _previous_period(revenue, latest, 3)
    prev_y = _previous_period(revenue, latest, 12)
    rev = _at(revenue, latest)
    qoq = _growth(rev, _at(revenue, prev_q))
    yoy = _growth(rev, _at(revenue, prev_y))

    def margin(series: pd.Series, date: pd.Timestamp | None) -> float | None:
        r = _at(revenue, date)
        return _ratio(_at(series, date), r, 100) if r is not None and r > 0 else None

    def free_cash_flow(date: pd.Timestamp | None) -> float | None:
        direct = _at(fcf, date)
        if direct is not None:
            return direct
        operating_cash, cap = _at(ocf, date), _at(capex, date)
        if operating_cash is None or cap is None:
            return None
        return _number(operating_cash - abs(cap))

    def fcf_margin(date: pd.Timestamp | None) -> float | None:
        r = _at(revenue, date)
        return _ratio(free_cash_flow(date), r, 100) if r is not None and r > 0 else None

    gross_pct, gross_prev = margin(gross, latest), margin(gross, prev_q)
    op_pct, op_prev = margin(operating, latest), margin(operating, prev_q)
    net_pct, net_prev = margin(net_income, latest), margin(net_income, prev_q)
    fcf_pct, fcf_prev = fcf_margin(latest), fcf_margin(prev_q)
    gross_bps = _change_bps(gross_pct, gross_prev)
    op_bps = _change_bps(op_pct, op_prev)
    net_bps = _change_bps(net_pct, net_prev)
    fcf_bps = _change_bps(fcf_pct, fcf_prev)

    ca, cl, inv = (_at(s, latest) for s in (current_assets, current_liabilities, inventory))
    current_ratio = _ratio(ca, cl) if cl is not None and cl > 0 else None
    quick_ratio = _ratio(ca - inv, cl) if ca is not None and inv is not None and cl is not None and cl > 0 else None
    debt = _at(total_debt, latest)
    if debt is None:
        short, long = _at(short_debt, latest), _at(long_debt, latest)
        if short is not None and long is not None:
            debt = _number(short + long)
    cash_value, eq = _at(cash, latest), _at(equity, latest)
    net_debt_equity = _ratio(debt - cash_value, eq) if debt is not None and cash_value is not None and eq is not None and eq > 0 else None
    ie = _at(interest, latest)
    coverage = _ratio(_at(operating, latest), abs(ie)) if ie is not None and ie != 0 else None

    financial_currency = info.get("financialCurrency")
    financials: dict[str, dict[str, Any]] = {
        "revenue": {
            "latest_bn": _rounded(_ratio(rev, 1e9), 3),
            "currency": financial_currency if isinstance(financial_currency, str) else None,
            "qoq_growth_pct": _rounded(qoq),
            "yoy_growth_pct": _rounded(yoy),
        },
        "margins": {
            "gross_pct": _rounded(gross_pct),
            "gross_qoq_bps": gross_bps,
            "operating_pct": _rounded(op_pct),
            "operating_qoq_bps": op_bps,
            "net_pct": _rounded(net_pct),
            "net_qoq_bps": net_bps,
        },
        "cash_flow": {
            "fcf_margin_pct": _rounded(fcf_pct),
            "previous_fcf_margin_pct": _rounded(fcf_prev),
            "fcf_margin_qoq_bps": fcf_bps,
        },
        "returns": {
            "roe_pct": _rounded(_ratio(_number(info.get("returnOnEquity")), 1, 100)),
            "roa_pct": _rounded(_ratio(_number(info.get("returnOnAssets")), 1, 100)),
        },
        "balance_sheet": {
            "net_debt_to_equity": _rounded(net_debt_equity),
            "interest_coverage": _rounded(coverage),
            "current_ratio": _rounded(current_ratio),
            "quick_ratio": _rounded(quick_ratio),
        },
        "operating_efficiency": {
            "rd_as_pct_revenue": _rounded(margin(rd, latest)),
            "sga_as_pct_revenue": _rounded(margin(sga, latest)),
        },
        "valuation": {
            name: _rounded(_number(info.get(key)))
            for name, key in {
                "trailing_pe": "trailingPE",
                "forward_pe": "forwardPE",
                "ps_ttm": "priceToSalesTrailing12Months",
                "ev_to_sales": "enterpriseToRevenue",
                "ev_to_ebitda": "enterpriseToEbitda",
            }.items()
        },
    }
    alerts: list[dict[str, Any]] = []
    for metric, bps, value in (
        ("gross_margin", gross_bps, gross_pct),
        ("operating_margin", op_bps, op_pct),
        ("net_margin", net_bps, net_pct),
        ("fcf_margin", fcf_bps, fcf_pct),
    ):
        _alert(alerts, metric, bps, value)
    alerts.sort(key=lambda a: (-abs(a["change_bps"]), a["metric"]))

    missing_fields = [f"financials.{group}.{key}" for group, values in financials.items() for key, value in values.items() if value is None]
    total_fields = sum(len(values) for values in financials.values())
    return {
        "ticker": symbol,
        # Calendar quarter of the period end; not necessarily company's fiscal quarter.
        "as_of": f"{latest.year}-Q{latest.quarter}" if latest is not None else None,
        "metadata": {
            "source": "Yahoo Finance via yfinance",
            "period_end": _date_str(latest),
            "previous_quarter_end": _date_str(prev_q),
            "previous_year_quarter_end": _date_str(prev_y),
            "snapshot_retrieved_at": datetime.now(timezone.utc).isoformat(),
            "snapshot_fields": ["returns", "valuation"],
            "quarter_label_type": "calendar",
            "alert_thresholds_bps": {"warning": WARNING_BPS, "critical": CRITICAL_BPS},
        },
        "financials": financials,
        "alerts": alerts,
        "data_quality": {
            "fields_available": total_fields - len(missing_fields),
            "fields_attempted": total_fields,
            "missing_fields": missing_fields,
            "source_errors": source_errors or {},
        },
    }


def analyze_company_sync(ticker_symbol: str) -> dict[str, Any]:
    """Fetch Yahoo Finance data and return a normalized per-company context."""
    import yfinance as yf

    symbol = ticker_symbol.strip().upper()
    if not symbol:
        raise ValueError("Ticker symbol must not be empty")
    ticker = yf.Ticker(symbol)
    errors: dict[str, str] = {}
    income = _read_frame(ticker, "quarterly_financials", errors)
    cashflow = _read_frame(ticker, "quarterly_cashflow", errors)
    balance = _read_frame(ticker, "quarterly_balance_sheet", errors)
    try:
        info = ticker.info or {}
        if not isinstance(info, dict) or not info:
            errors["info"] = "Ticker information unavailable"
            info = {}
    except Exception as exc:
        errors["info"] = f"{type(exc).__name__}: {exc}"
        info = {}
    return build_financial_context(symbol, income, cashflow, balance, info, source_errors=errors)


async def analyze_company(ticker_symbol: str) -> dict[str, Any]:
    """Avoid blocking the FastAPI event loop during synchronous Yahoo requests."""
    return await asyncio.to_thread(analyze_company_sync, ticker_symbol)


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tickers", nargs="+", help="Stock ticker symbols")
    args = parser.parse_args()
    result = {symbol.upper(): analyze_company_sync(symbol) for symbol in args.tickers}
    print(json.dumps(result, indent=2, allow_nan=False))
