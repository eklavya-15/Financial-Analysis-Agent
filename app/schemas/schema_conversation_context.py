from dataclasses import dataclass, field
from typing import List, Dict, Any
from app.schemas.schema_report import ReportSchema

@dataclass
class ConversationContext:
    companies: List[str] = field(default_factory=list)
    ai_financial_highlights: str = field(default_factory=str)
    ai_news_insights: str = field(default_factory=str)
    