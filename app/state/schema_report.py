# app/state/schema.py
from dataclasses import dataclass
from typing import List, Literal

@dataclass
class FinancialComparison:
    company: str
    revenue_summary: str
    key_insight: str

@dataclass
class NewsImpact:
    company: str
    summary: str
    financial_impact: str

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
