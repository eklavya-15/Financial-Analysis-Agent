import json
from app.utils.llm import chat
from app.schemas.schema_report import (
    ReportSchema,
    FinancialComparison,
    NewsImpact,
    CompanyScore,
    CompanyOutlook,
    RationaleItem,
    Growth,
    Profitability,
    CashFlow,
    BalanceSheet,
    Valuation,
)

def _hydrate_report_schema(data: dict) -> ReportSchema:
    # Defensive hydration: coerce nested dicts/lists into dataclasses
    def _str(x, default=""):
        try:
            return str(x) if x is not None else default
        except Exception:
            return default

    def _int(x, default=0):
        try:
            return int(x)
        except Exception:
            return default

    def _float(x, default=0.0):
        try:
            # Allow strings like "21.6" or numbers
            return float(x)
        except Exception:
            return default

    # financial_comparison (expanded nested structure)
    fc_list = []
    for fc in (data.get("financial_comparison") or []):
        if not isinstance(fc, dict):
            continue

        growth = fc.get("growth") or {}
        profitability = fc.get("profitability") or {}
        cash_flow = fc.get("cash_flow") or {}
        balance_sheet = fc.get("balance_sheet") or {}
        valuation = fc.get("valuation") or {}

        fc_list.append(
            FinancialComparison(
                company=_str(fc.get("company")),
                growth=Growth(
                    revenue_qoq=_str(growth.get("revenue_qoq")),
                    revenue_yoy=_str(growth.get("revenue_yoy")),
                ),
                profitability=Profitability(
                    gross_margin=_str(profitability.get("gross_margin")),
                    operating_margin=_str(profitability.get("operating_margin")),
                    net_margin=_str(profitability.get("net_margin")),
                ),
                cash_flow=CashFlow(
                    fcf_margin=_str(cash_flow.get("fcf_margin")),
                    trend=_str(cash_flow.get("trend")),
                ),
                balance_sheet=BalanceSheet(
                    net_debt_equity=_str(balance_sheet.get("net_debt_equity")),
                    interest_coverage=_str(balance_sheet.get("interest_coverage")),
                ),
                valuation=Valuation(
                    forward_pe=_float(valuation.get("forward_pe"), 0.0),
                    ev_ebitda=_float(valuation.get("ev_ebitda"), 0.0),
                ),
                highlights=[
                    _str(h).strip()
                    for h in (fc.get("highlights") or [])
                    if isinstance(h, (str, int, float)) and _str(h).strip()
                ][:10],
            )
        )

    # news_impact (expanded structure)
    ni_list = []
    for ni in (data.get("news_impact") or []):
        if not isinstance(ni, dict):
            continue
        ni_list.append(
            NewsImpact(
                event_type=_str(ni.get("event_type")),
                importance=_int(ni.get("importance"), 0),
                date=_str(ni.get("date")),
                headline=_str(ni.get("headline")),
                summary=_str(ni.get("summary")),
                source=_str(ni.get("source")),
            )
        )

    # scores (with nested rationale)
    scores_list = []
    for sc in (data.get("scores") or []):
        if not isinstance(sc, dict):
            continue
        r_list = []
        for r in (sc.get("rationale") or []):
            if not isinstance(r, dict):
                continue
            supports = r.get("supports")
            if not isinstance(supports, list):
                supports = []
            supports = [
                _str(s).strip()
                for s in supports
                if isinstance(s, (str, int, float)) and _str(s).strip()
            ][:5]
            r_list.append(RationaleItem(text=_str(r.get("text")), supports=supports))

        scores_list.append(
            CompanyScore(
                company=_str(sc.get("company")),
                score=_int(sc.get("score"), 0),
                rationale=r_list,
            )
        )

    # outlooks
    allowed_outlooks = {"Bullish", "Neutral", "Bearish"}
    outlooks_list = []
    for o in (data.get("outlooks") or []):
        if not isinstance(o, dict):
            continue
        outlook_val = _str(o.get("outlook"), "").title()
        if outlook_val not in allowed_outlooks:
            # leave validation/derivation to normalizer if missing/invalid
            outlook_val = _str(o.get("outlook"), "")
        outlooks_list.append(
            CompanyOutlook(
                company=_str(o.get("company")),
                outlook=outlook_val if outlook_val in allowed_outlooks else "Neutral",
            )
        )

    confidence_val = _str(data.get("confidence"), "Medium").title()
    if confidence_val not in {"High", "Medium", "Low"}:
        confidence_val = "Medium"

    return ReportSchema(
        summary=_str(data.get("summary")),
        financial_comparison=fc_list,
        news_impact=ni_list,
        scores=scores_list,
        outlooks=outlooks_list,
        confidence=confidence_val,  # type: ignore[arg-type]
    )


async def generate_structured_report(system, payload, retries=2):
    last_error = None

    for attempt in range(retries + 1):
        print(f"Attempt {attempt + 1} to generate structured report...")
        resp = await chat(system=system, user_query=payload)
        raw = resp.choices[0].message.content.strip()

        try:
            data = json.loads(raw)
            # Deep-hydrate into nested dataclasses so downstream code can use attribute access
            return _hydrate_report_schema(data)
        except (json.JSONDecodeError, TypeError, ValueError) as e:
            last_error = str(e)
            system += f"\nInvalid output:\n{e}\nFix it."

    raise RuntimeError(f"Failed structured output:\n{last_error}")
