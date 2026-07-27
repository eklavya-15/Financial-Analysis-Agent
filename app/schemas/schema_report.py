from dataclasses import dataclass
from typing import List, Literal

@dataclass
class Growth:
    revenue_qoq: str
    revenue_yoy: str

@dataclass
class Profitability:
    gross_margin: str
    operating_margin: str
    net_margin: str

@dataclass
class CashFlow:
    fcf_margin: str
    trend: str

@dataclass
class BalanceSheet:
    net_debt_equity: str
    interest_coverage: str

@dataclass
class Valuation:
    forward_pe: float
    ev_ebitda: float

@dataclass
class FinancialComparison:
    company: str
    growth: Growth
    profitability: Profitability
    cash_flow: CashFlow
    balance_sheet: BalanceSheet
    valuation: Valuation
    highlights: List[str]

@dataclass
class NewsImpact:
    event_type: str
    importance: int
    date: str
    headline: str
    summary: str
    source: str

@dataclass
class RationaleItem:
    text: str
    supports: List[str]

@dataclass
class CompanyScore:
    company: str
    score: int
    rationale: List[RationaleItem]

@dataclass
class CompanyOutlook:
    company: str
    outlook: Literal["Bullish", "Neutral", "Bearish"]

@dataclass
class ReportSchema:
    summary: str
    financial_comparison: List[FinancialComparison]
    news_impact: List[NewsImpact]
    scores: List[CompanyScore]
    outlooks: List[CompanyOutlook]
    confidence: Literal["High", "Medium", "Low"]
